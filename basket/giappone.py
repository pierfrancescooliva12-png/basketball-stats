"""Giappone, B.LEAGUE PREMIER dal sito della lega (bleague.jp).

Calendario: la pagina «schedule» della lega, giorno per giorno (la pagina del mese elenca i giorni
con partite; quella del giorno le partite). Partita: la pagina «game_detail» contiene già nei suoi
dati tabellino (per giocatore, con il quintetto iniziale), cronaca azione per azione con i cambi e
coordinate dei tiri: qui si convertono nel formato del file FIBA, così tabellino, cronaca e
quintetti passano per :mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

I nomi delle squadre nel calendario sono le sigle giapponesi: si traducono con :data:`SQUADRE`
(i nomi inglesi della lega). I nomi dei giocatori vengono dal tabellino in inglese.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re

from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

SITO = "https://www.bleague.jp"
LEGA = "bleague"
CALENDARIO = SITO + "/schedule/?year={anno}&mon={mese:02d}&day={giorno}&event=2&club=&tab={tab}&ha=&fb="
MESE = SITO + "/schedule/?year={anno}&mon={mese:02d}&event=2&club=&tab={tab}&ha=&fb="
PARTITA = SITO + "/game_detail/?ScheduleKey={id}&tab=4"
# foto del giocatore: cartella della squadra e della stagione, file dal codice del giocatore
FOTO = "https://bleague.bl.kuroco-img.app/files/user/roster/{squadra}/{stagione}/{giocatore}_03.png"
MESI = (9, 10, 11, 12, 1, 2, 3, 4, 5)
# divisione del calendario della lega, per campionato: 1 = B.PREMIER, 2 = B.ONE
DIVISIONI = {"bleague": 1, "bone": 2}

# sigla giapponese del calendario -> nome della squadra (dalla lega, in inglese)
SQUADRE = {
    "北海道": "Levanga Hokkaido", "仙台": "Sendai 89ers", "秋田": "Akita Northern Happinets",
    "茨城": "Ibaraki Robots", "宇都宮": "Utsunomiya Brex", "群馬": "Gunma Crane Thunders",
    "A千葉": "Altiri Chiba", "千葉J": "Chiba Jets", "A東京": "Alvark Tokyo", "東京SR": "Tokyo Sunrockers",
    "川崎": "Kawasaki Brave Thunders", "横浜BC": "Yokohama B-Corsairs", "富山": "Toyama Grouses",
    "信州": "Shinshu Brave Warriors", "三遠": "San-en NeoPhoenix", "三河": "SeaHorses Mikawa",
    "名古屋D": "Nagoya Diamond Dolphins", "滋賀": "Shiga Lakes", "京都": "Kyoto Hannaryz",
    "大阪": "Osaka Evessa", "神戸": "Kobe Storks", "島根": "Shimane Susanoo Magic",
    "広島": "Hiroshima Dragonflies", "佐賀": "Saga Ballooners", "長崎": "Nagasaki Velca",
    "琉球": "Ryukyu Golden Kings",
    # B.ONE
    "青森": "Aomori Wat's", "岩手": "Iwate Big Bulls", "山形": "Yamagata Wyverns", "福島": "Fukushima Firebonds",
    "越谷": "Koshigaya Alphas", "埼玉": "Saitama Broncos", "八王子": "Tokyo Hachioji Bee Trains",
    "立川": "Tachikawa Dice", "東京U": "Tokyo United", "東京Z": "Earthfriends Tokyo Z",
    "横浜EX": "Yokohama Excellence", "新潟": "Niigata Albirex BB", "金沢": "Kanazawa Samuraiz",
    "福井": "Fukui Blowinds", "静岡": "Veltex Shizuoka", "岐阜": "Gifu Swoops", "FE名古屋": "Fighting Eagles Nagoya",
    "奈良": "Bambitious Nara", "岡山": "Tryhoop Okayama", "香川": "Kagawa Five Arrows",
    "徳島": "Tokushima Gambarous", "愛媛": "Ehime Orange Vikings", "福岡": "Rizing Zephyr Fukuoka",
    "熊本": "Kumamoto Volters", "鹿児島": "Kagoshima Rebnise",
}


def _n(v) -> int:
    m = re.match(r"\s*(-?\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else 0


def squadra(sigla: str) -> str:
    return SQUADRE.get(sigla.strip(), sigla.strip())


# ------------------------------------------------------------------ calendario

def giorni_del_mese(testo: str) -> list[str]:
    """I giorni con partite elencati nella pagina del mese (in ordine, senza ripetizioni)."""
    return list(dict.fromkeys(re.findall(r'data-day="(\d+)"', testo)))


def calendario_da_pagina(testo: str, campionato: str, stagione: str, data: str) -> list[dict]:
    """Le partite della divisione del campionato nella pagina di un giorno (``data`` = AAAA-MM-GG)."""
    tab = DIVISIONI.get(campionato, 1)
    m = re.search(rf'<ul class="round-list" id="schedule-b{tab}">(.*?)</ul>', testo, re.DOTALL)
    if not m:
        return []
    inizio = dt.date(2000 + int(stagione[1:3]), 9, 1)
    giornata = max(1, (dt.date.fromisoformat(data) - inizio).days // 7 + 1)   # settimana della stagione
    out = []
    for gid, corpo in re.findall(r'<li class="list-item" id="(\d+)">(.*?)</li>', m.group(1), re.DOTALL):
        sigle = re.findall(r'class="team-name">([^<]+)<', corpo)
        if len(sigle) != 2:
            continue
        ignote = [x.strip() for x in sigle if x.strip() not in SQUADRE]
        if ignote:
            # All-Star, selezioni giovanili, partite di esibizione (o una squadra nuova da aggiungere)
            log.info("bleague %s: squadre fuori dal campionato %s, partita esclusa", gid, ignote)
            continue
        casa, osp = squadra(sigle[0]), squadra(sigle[1])
        punti = re.findall(r'class="number (?:home|away)-score[^"]*"><span>(\d+)</span>', corpo)
        stato = re.search(r'class="info-scorestate">\s*<span>([^<]*)<', corpo)
        finita = bool(stato) and "FINAL" in stato.group(1).upper() and len(punti) == 2
        tavolino = "不戦" in corpo                    # vittoria a tavolino: nessuna statistica
        rinviata = "中止" in corpo or "延期" in corpo
        ora = re.search(r"<span>(\d{1,2}:\d{2})</span>", corpo)
        loghi = re.findall(r'<img src="([^"]+/logo/[^"]+)"', corpo)
        r = G.partita(LEGA, campionato, stagione, gid, giornata, data, ora.group(1) if ora else None, casa, osp,
                      stato="cancelled" if tavolino else "postponed" if rinviata else "finished" if finita else "ready",
                      punti_casa=int(punti[0]) if finita else None,
                      punti_ospite=int(punti[1]) if finita else None,
                      loghi={G.squadra_id(LEGA, n): (u if u.startswith("http") else SITO + u)
                             for n, u in zip((casa, osp), loghi, strict=False)})
        r["url"] = PARTITA.format(id=gid).replace("tab=4", "tab=2")
        out.append(r)
    return out


@G.calendario("bleague")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    anno = 2000 + int(stagione[1:3])
    tab = DIVISIONI.get(scheda["codice"], 1)
    out, visti = [], set()
    for mese in MESI:
        a = anno if mese >= 7 else anno + 1
        r = client.get(MESE.format(anno=anno, mese=mese, tab=tab))
        r.raise_for_status()
        for giorno in giorni_del_mese(r.content.decode("utf-8", "replace")):
            rg = client.get(CALENDARIO.format(anno=anno, mese=mese, giorno=giorno, tab=tab))
            rg.raise_for_status()
            data = f"{a}-{mese:02d}-{int(giorno):02d}"
            for g in calendario_da_pagina(rg.content.decode("utf-8", "replace"), scheda["codice"], stagione, data):
                if g["genius_id"] not in visti:
                    visti.add(g["genius_id"])
                    out.append(g)
    return out


# ------------------------------------------------------------------ partita -> formato FIBA

_DEC = json.JSONDecoder()


def dati_partita(testo: str) -> dict | None:
    """I dati della partita contenuti nella pagina (oggetto con Game, PlayByPlays, …Boxscores)."""
    i = testo.find('"PlayByPlays"')
    if i < 0:
        return None
    j = testo.rfind("_contexts_s3id.data", 0, i)
    s = testo.find("{", j)
    try:
        return _DEC.raw_decode(testo, s)[0]
    except ValueError:
        return None


_TOTALE = 18               # PeriodCategory del tabellino: 1-4 quarti, 15/16 tempi, 18 partita
_TIPI = (("ダンク", "dunk"), ("レイアップ", "layup"), ("フック", "hookshot"), ("ティップ", "tipin"),
         ("アリウープ", "alleyoop"), ("フローター", "floatingjumpshot"), ("ジャンプショット", "jumpshot"))
_SITUAZIONI = (("ファストブレイク", "fastbreak"), ("セカンドチャンス", "secondchance"),
               ("ポインツオフターンオーバー", "fromturnover"))
_FALLI = {22: "personal", 23: "offensive", 24: "unsportsmanlike", 25: "unsportsmanlike",
          26: "disqualifying", 91: "technical"}


def _sec(t: str | None) -> int:
    m = re.match(r"(\d+):(\d+)", t or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _giocatore(b: dict, stagione: str | None = None) -> dict:
    nome = str(b.get("PlayerNameE") or "").strip().split(" ", 1)
    m = re.match(r"(\d+):(\d+)", str(b.get("PlayTime") or ""))
    sec = int(m.group(1)) * 60 + int(m.group(2)) if m else 0
    m2, m3, ml = _n(b.get("PT2M")), _n(b.get("PT3M")), _n(b.get("FTM"))
    return {"firstName": nome[0] if len(nome) > 1 else "", "familyName": nome[-1],
            "shirtNumber": str(b.get("PlayerNo") or ""), "starter": int(_n(b.get("StartingFlg")) == 1),
            "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(b.get("Point")),
            "sTwoPointersMade": m2, "sTwoPointersAttempted": _n(b.get("PT2A")),
            "sThreePointersMade": m3, "sThreePointersAttempted": _n(b.get("PT3A")),
            "sFreeThrowsMade": ml, "sFreeThrowsAttempted": _n(b.get("FTA")),
            "sReboundsOffensive": _n(b.get("RB_OFF")), "sReboundsDefensive": _n(b.get("RB_DEF")),
            "sReboundsTotal": _n(b.get("RB_TOT")), "sAssists": _n(b.get("AS")), "sSteals": _n(b.get("ST")),
            "sBlocks": _n(b.get("BS")), "sBlocksReceived": _n(b.get("BSON")), "sTurnovers": _n(b.get("TO")),
            "sFoulsPersonal": _n(b.get("FOUL")), "sFoulsOn": _n(b.get("FOULON")),
            "photoS": FOTO.format(squadra=_n(b.get("TeamID")), giocatore=_n(b.get("PlayerID")),
                                  stagione=f"20{stagione[1:3]}-{stagione[3:5]}")
            if stagione and b.get("TeamID") and b.get("PlayerID") else None}


def fiba(dati: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dai dati della pagina."""
    partita = dati.get("Game") or {}
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    for k, chiave in (("1", "HomeBoxscores"), ("2", "AwayBoxscores")):
        for b in dati.get(chiave) or []:
            if _n(b.get("PeriodCategory")) == _TOTALE and b.get("PlayerID"):
                tm[k]["pl"][str(_n(b["PlayerID"]))] = _giocatore(b, g.get("stagione"))
    pbp, punti, n = [], [0, 0], 0
    iniziata = False

    def evento(q, sec, k, pno, az, sub="", ok=None, qual=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": _mmss(sec),
              "tno": int(k) if k else 0, "pno": _n(pno) if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": list(qual or [])}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        return ev

    azioni = sorted(dati.get("PlayByPlays") or [], key=lambda a: _n(a.get("No")))
    for a in azioni:
        cd, q, sec = _n(a.get("ActionCD1")), _n(a.get("Period")) or 1, _sec(a.get("RestTime"))
        k = {1: "1", 2: "2"}.get(_n(a.get("HomeAway")))
        pid, testo = _n(a.get("PlayerID1")), str(a.get("PlayText") or "")
        if cd == 80:
            iniziata = True
            evento(q, sec, None, 0, "game", "start")
            continue
        if cd == 81:
            continue
        if cd == 82:
            evento(q, sec, None, 0, "period", "start")
            continue
        if cd == 83:
            evento(q, 0, None, 0, "period", "end")
            continue
        if not k or not iniziata or cd in (84, 85):
            continue
        if cd in (86, 87):
            if pbp and pbp[-1]["actionType"] == "game":   # il quintetto iniziale prima dell'inizio
                continue
            if pid:
                evento(q, sec, k, pid, "substitution", "in" if cd == 86 else "out")
        elif 1 <= cd <= 8:
            az = "3pt" if cd <= 2 else ("freethrow" if cd >= 7 else "2pt")
            ok = cd in (1, 3, 4, 7)
            if ok:
                punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
            sc = re.match(r"\s*(\d+)\s*-\s*(\d+)", str(a.get("Score") or ""))
            if ok and sc:
                punti[:] = [int(sc.group(1)), int(sc.group(2))]                    # il punteggio della lega
            sub = "" if az == "freethrow" else next((v for c, v in _TIPI if c in testo),
                                                     "jumpshot" if az == "3pt" else "")
            qual = [v for c, v in _SITUAZIONI if c in testo]
            ev = evento(q, sec, k, pid, az, sub, ok, qual)
            if az != "freethrow" and a.get("X") is not None and a.get("Y") is not None:
                x, y = float(a["X"]), float(a["Y"])
                if x > 50:                                                         # canestro a sinistra
                    x, y = 100 - x, 100 - y
                tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": round(x, 2), "y": round(y, 2)})
        elif cd in (9, 10):
            evento(q, sec, k, pid, "rebound", "offensive" if cd == 10 else "defensive")
        elif cd in (18, 19):
            off = cd == 19
            evento(q, sec, k, 0, "rebound", "offensive" if off else "defensive")
            tm[k]["tot_sReboundsTeam" + ("Offensive" if off else "Defensive")] += 1
        elif cd == 11:
            evento(q, sec, k, pid, "block")
        elif cd == 12:
            evento(q, sec, k, pid, "assist")
        elif cd == 13:
            evento(q, sec, k, pid, "turnover", "offensive" if pbp and pbp[-1]["subType"] == "offensive"
                   and pbp[-1]["pno"] == pid else "other")
        elif cd == 17:
            evento(q, sec, k, 0, "turnover", "shotclock" if "24" in testo else "other")
            tm[k]["tot_sTurnoversTeam"] += 1
        elif cd == 14:
            evento(q, sec, k, pid, "steal")
        elif cd == 15:
            evento(q, sec, k, pid, "foulon")
        elif cd in _FALLI and pid:
            ev = evento(q, sec, k, pid, "foul", _FALLI[cd])
            if "シュートファウル" in testo:
                ev["qualifier"] = ["shooting"]
        elif cd in (20, 21):
            evento(q, sec, k, 0, "foul", "coachtechnical" if cd == 20 else "benchtechnical")
        elif cd == 88:
            evento(q, sec, k, 0, "timeout", "full")
    if not any("shooting" in e["qualifier"] for e in pbp):
        _falli_sul_tiro(pbp)
    if partita.get("GameEndedFlg") and pbp:
        ult = pbp[-1]
        qq = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        if not (ult["actionType"] == "period" and ult["subType"] == "end"):
            evento(qq, 0, None, 0, "period", "end")
        evento(qq, 0, None, 0, "game", "end")
    for k, lato in (("1", "Home"), ("2", "Away")):
        tm[k]["score"] = _n(partita.get(f"{lato}TeamScore")) if partita.get(f"{lato}TeamScore") is not None \
            else punti[int(k) - 1]
        for q in range(1, 10):
            v = partita.get(f"{lato}TeamScore{q:02d}")
            if v is not None:
                tm[k][f"p{q}_score"] = _n(v)
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("bleague")
def scarica(client, g: dict) -> dict | None:
    r = client.get(PARTITA.format(id=g["genius_id"]))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    testo = r.content.decode("utf-8", "replace")
    dati = dati_partita(testo)
    if not ((dati or {}).get("Game") or {}).get("GameEndedFlg"):
        # partita di oggi: finché non è chiusa la pagina non ha la cronaca (o non l'ha completa)
        raise ValueError("partita non ancora finita")
    if not dati.get("PlayByPlays"):
        return None
    return fiba(dati, g)
