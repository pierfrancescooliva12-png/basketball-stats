"""BNXT League (Paesi Bassi e Belgio), dal servizio statistiche del sito della lega (SportPress).

Il sito (bnxtleague.com) legge un servizio ``bnxt.sportpress.info/api/v1``, che chiede la chiave di
accesso scritta nel codice della pagina (intestazione ``X-Authorization``). La chiave non si salva:
a ogni aggiornamento si legge dal codice del sito, come fa il sito stesso. Dal servizio:

- ``schedule/club/<stagione>`` il calendario della stagione (2027 = 2026/27), con data, squadre,
  risultato, parziali e palazzetto;
- ``boxscore/game/<competizione>/<partita>`` il tabellino di ogni giocatore;
- ``film/game/<competizione>/<partita>`` la cronaca: ogni azione con codice, giocatore, tempo
  trascorso nel periodo, punteggio e, per i tiri, la posizione sul campo (0-100).

La partita si converte nel formato del file FIBA, come per le altre leghe.
"""
from __future__ import annotations

import re

from . import genius as G
from .inghilterra import per_settimana
from .plk import _falli_sul_tiro

LEGA = "bnxt"
SITO = "https://www.bnxtleague.com"
API = "https://bnxt.sportpress.info/api/v1/"
# stagione ASSIST -> (stagione del servizio, competizione)
STAGIONI = {"x2627": (2027, 25)}

# codici della cronaca (verificati sul tabellino): tiro segnato / sbagliato con il tipo di tiro
SEGNATO, SBAGLIATO = 1000, 1001
TIRI = {1: ("2pt", "layup"), 2: ("2pt", "jumpshot"), 5: ("2pt", "dunk"), 3: ("3pt", "jumpshot"),
        4: ("freethrow", "")}
RIMB_DIF, RIMB_OFF, RECUPERO, PERSA, FALLO_SUBITO, FALLO, ASSIST, STOPPATA, CAMBIO = (
    1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1011)
TIMEOUT = 1101
RIMB_SQUADRA, PERSA_SQUADRA = (2002, 2003), 2005
PERSE = {12: "travel", 14: "badpass", 22: "offensive"}
FALLI = {30: "offensive", 31: "personal"}
_SCARTO_MAX = 3            # punti di differenza tra cronaca e risultato oltre cui la cronaca si scarta

_chiave: dict[str, str] = {}


def chiave(client) -> str:
    """La chiave di accesso del servizio, letta dal codice del sito (una volta per aggiornamento)."""
    if "v" not in _chiave:
        r = client.get(f"{SITO}/en/")
        r.raise_for_status()
        js = re.search(r'src="(/js/app\.[0-9a-f]+\.js)"', r.text)
        if not js:
            raise ValueError("codice del sito BNXT non trovato")
        r = client.get(SITO + js.group(1))
        r.raise_for_status()
        m = re.search(r'headers\["X-Authorization"\]="([^"]+)"', r.text)
        if not m:
            raise ValueError("chiave del servizio BNXT non trovata nel codice del sito")
        _chiave["v"] = m.group(1)
    return _chiave["v"]


def _get(client, percorso: str, params: dict | None = None):
    r = client.get(API + percorso, params=params, headers={"X-Authorization": chiave(client),
                                                            "Accept": "application/json"})
    r.raise_for_status()
    return r.json().get("data")


def _squadre(x: dict) -> tuple[dict | None, dict | None]:
    lati = {c.get("side"): c for c in x.get("competitors") or []}
    return lati.get(1), lati.get(2)


def _logo(c: dict) -> str | None:
    return ((c.get("competition_team") or {}).get("team_logo") or {}).get("public_url")


def calendario_da_elenco(partite: list[dict], campionato: str, stagione: str) -> list[dict]:
    out = []
    for x in partite:
        casa, ospite = _squadre(x)
        if not x.get("id") or not casa or not ospite:
            continue
        nc, no = casa["competition_team"]["name"], ospite["competition_team"]["name"]
        quando = x.get("game_time") or ""
        finita = x.get("status") == "finished"
        punti = {}
        if finita and isinstance(casa.get("finalScore"), int) and isinstance(ospite.get("finalScore"), int):
            punti = {"punti_casa": casa["finalScore"], "punti_ospite": ospite["finalScore"]}
        r = G.partita(LEGA, campionato, stagione, str(x["id"]), 0, quando[:10] or None, quando[11:16] or None,
                      nc, no, stato="finished" if finita else "ready",
                      palazzetto=(x.get("arena") or {}).get("name"),
                      loghi={G.squadra_id(LEGA, nc): _logo(casa), G.squadra_id(LEGA, no): _logo(ospite)}, **punti)
        r["url"] = f"{SITO}/en/game-report/{x['id']}"
        out.append(r)
    return per_settimana(out)


@G.calendario("bnxt")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    if stagione not in STAGIONI:
        return []
    anno, _ = STAGIONI[stagione]
    fasi = _get(client, f"phase/season/{anno}") or []
    regolare = [f["id"] for c in fasi for f in c.get("phases") or [] if not re.search(r"(?i)play", f.get("name") or "")]
    partite = []
    for fase in regolare or [None]:
        params = {"clubs[0]": 1, "clubs[1]": 2, "month": -1}
        if fase:
            params["phase_id"] = fase
        partite += _get(client, f"schedule/club/{anno}", params) or []
    return calendario_da_elenco(partite, scheda["codice"], stagione)


def _giocatore(p: dict) -> dict:
    g = p.get("player") or {}
    m2, a2 = p.get("two_point_made") or 0, p.get("two_point_all") or 0
    m3, a3 = p.get("three_point_made") or 0, p.get("three_point_all") or 0
    ml, al = p.get("free_throw_made") or 0, p.get("free_throw_all") or 0
    return {"firstName": g.get("first_name") or "", "familyName": g.get("last_name") or "",
            "shirtNumber": str(p.get("jersey") or ""), "starter": int(bool(p.get("starter"))),
            "playingPosition": ((p.get("position") or {}).get("name") or ""),
            "photoS": (g.get("profile_image") or {}).get("public_url"),
            "sMinutes": f"{p.get('minute') or 0}:00", "sPoints": p.get("points") or 2 * m2 + 3 * m3 + ml,
            "sTwoPointersMade": m2, "sTwoPointersAttempted": a2, "sThreePointersMade": m3,
            "sThreePointersAttempted": a3, "sFreeThrowsMade": ml, "sFreeThrowsAttempted": al,
            "sReboundsOffensive": p.get("offensive_rebound") or 0,
            "sReboundsDefensive": p.get("defensive_rebound") or 0, "sReboundsTotal": p.get("total_rebound") or 0,
            "sAssists": p.get("assist") or 0, "sSteals": p.get("steal") or 0, "sBlocks": p.get("block") or 0,
            "sBlocksReceived": p.get("block_against") or 0, "sTurnovers": p.get("turnover") or 0,
            "sFoulsPersonal": p.get("foul") or 0, "sFoulsOn": p.get("defensive_foul") or 0,
            "assistId": G.giocatore_id(LEGA, f"id{g.get('id')}", "")}


def fiba(box: list[dict], film: list[dict], g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) da tabellino e cronaca del servizio."""
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    numeri: dict[int, int] = {}
    for t in box:
        k = "1" if t.get("is_home") else "2"
        for p in t.get("players") or []:
            pid = (p.get("player") or {}).get("id")
            if pid is None or not (p.get("minute") or p.get("starter") or p.get("points")):
                continue
            numeri[pid] = len(numeri) + 1
            tm[k]["pl"][str(numeri[pid])] = _giocatore(p)
    pbp, punti, n = [], [0, 0], 0
    parziali: dict[int, list[int]] = {}

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": f"{sec // 60:02d}:{sec % 60:02d}",
              "tno": int(k) if k else 0, "pno": pno if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        parziali[q] = list(punti)
        return ev

    ultimo_tiro: dict[int, str] = {}
    quarto = 0
    for e in sorted(film, key=lambda e: (e.get("period") or 0, e.get("order") or 0)):
        q = e.get("period") or 1
        durata = 600 if q <= 4 else 300
        while quarto < q:
            if quarto:
                evento(quarto, 0, None, 0, "period", "end")
            quarto += 1
            if quarto == 1:
                evento(1, 600, None, 0, "game", "start")
            evento(quarto, 600 if quarto <= 4 else 300, None, 0, "period", "start")
        k = "1" if e.get("is_home") else "2"
        sec = max(0, durata - (e.get("minute") or 0) * 60 - (e.get("second") or 0))
        pno = numeri.get((e.get("player") or {}).get("id"), 0)
        codice, sub = e.get("event_code"), e.get("event_subcode")
        if codice in (SEGNATO, SBAGLIATO) and sub in TIRI:
            az, tipo = TIRI[sub]
            ok = codice == SEGNATO
            if ok:
                punti[:] = [e.get("current_home_score") or 0, e.get("current_away_score") or 0]
            ev = evento(q, sec, k, pno, az, tipo, ok)
            if az != "freethrow":
                ultimo_tiro[q] = k
                x, y = float(e.get("x") or 0), float(e.get("y") or 0)
                if x or y:
                    if x > 50:                                             # canestro a sinistra, come FIBA
                        x, y = 100 - x, 100 - y
                    tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": x, "y": y})
        elif codice in (RIMB_DIF, RIMB_OFF):
            evento(q, sec, k, pno, "rebound", "offensive" if codice == RIMB_OFF else "defensive")
        elif codice in RIMB_SQUADRA:
            off = ultimo_tiro.get(q) == k
            evento(q, sec, k, 0, "rebound", "offensive" if off else "defensive")
            tm[k]["tot_sReboundsTeam" + ("Offensive" if off else "Defensive")] += 1
        elif codice == RECUPERO:
            evento(q, sec, k, pno, "steal")
        elif codice == PERSA:
            evento(q, sec, k, pno, "turnover", PERSE.get(sub, "other"))
        elif codice == PERSA_SQUADRA:
            evento(q, sec, k, 0, "turnover", "other")
            tm[k]["tot_sTurnoversTeam"] += 1
        elif codice == FALLO_SUBITO:
            evento(q, sec, k, pno, "foulon")
        elif codice == FALLO:
            evento(q, sec, k, pno, "foul", FALLI.get(sub, "personal"))
        elif codice == ASSIST:
            evento(q, sec, k, pno, "assist")
        elif codice == STOPPATA:
            evento(q, sec, k, pno, "block")
        elif codice == TIMEOUT:
            evento(q, sec, k, 0, "timeout", "full")
        elif codice == CAMBIO:
            fuori = numeri.get((e.get("player2") or {}).get("id"), 0)
            if fuori:
                evento(q, sec, k, fuori, "substitution", "out")
            if pno:
                evento(q, sec, k, pno, "substitution", "in")
    if quarto:
        evento(quarto, 0, None, 0, "period", "end")
    _falli_sul_tiro(pbp)
    if pbp and g.get("stato") == "finished":
        evento(quarto, 0, None, 0, "game", "end")
    finale = [g.get("punti_casa"), g.get("punti_ospite")]
    for i, k in enumerate(("1", "2")):
        tm[k]["score"] = finale[i] if isinstance(finale[i], int) else punti[i]
    ufficiale = [tm["1"]["score"], tm["2"]["score"]]
    if not film or max(abs(a - b) for a, b in zip(punti, ufficiale, strict=True)) > _SCARTO_MAX:
        # cronaca assente o incompleta: resta il tabellino
        for k in ("1", "2"):
            tm[k]["shot"] = []
        pbp = [{"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00", "tno": 0, "pno": 0,
                "actionType": "game", "subType": "end", "s1": ufficiale[0], "s2": ufficiale[1], "qualifier": []}]
        return {"tm": tm, "pbp": pbp}
    prima = [0, 0]
    for q in sorted(parziali):
        for i, k in enumerate(("1", "2")):
            tm[k][f"p{q}_score"] = parziali[q][i] - prima[i]
        prima = parziali[q]
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("bnxt")
def scarica(client, g: dict) -> dict | None:
    if g.get("stato") != "finished":
        raise ValueError("partita non ancora finita")
    comp = STAGIONI.get(g.get("stagione"), (None, 25))[1]
    box = _get(client, f"boxscore/game/{comp}/{g['genius_id']}") or []
    if not box:
        return None
    film = _get(client, f"film/game/{comp}/{g['genius_id']}") or []
    return fiba(box, film, g)
