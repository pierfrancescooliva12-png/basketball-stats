"""Grecia, Stoiximan GBL, dal sito della lega (esake.gr) e dai widget statistici Basket Hotel.

- Il calendario è la pagina dei risultati di esake.gr, una giornata alla volta (``EsakeResults?...
  &series=<giornata>``): codice della partita (``idgame``, esadecimale), giornata, data, palazzetto,
  squadre (in alfabeto greco: qui si traslitterano), loghi e risultato.
- Tabellino e cronaca vengono dai widget Basket Hotel che il sito usa per la pagina della partita
  (``widgets.baskethotel.com/widget-service/show``), indicando la partita con il suo codice esterno
  (quello del sito, in decimale): il tabellino di ogni giocatore e la cronaca azione per azione, con
  tempo di gioco trascorso, punteggio e tipo di tiro. Il servizio non dà la posizione dei tiri.

Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` come le altre leghe.
"""
from __future__ import annotations

import html
import logging
import re
import unicodedata

import requests

from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

LEGA = "gbl"
SITO = "https://www.esake.gr"
RISULTATI = SITO + "/el/action/EsakeResults?idchampionship={camp}&idteam=&idseason=&series={giornata}"
PARTITA = SITO + "/el/action/EsakegameView?idgame={id}&mode=3"
WIDGET = "https://widgets.baskethotel.com/widget-service/show"
API = "55b4cf328e78a7a16e07aefd9518ccb2fb1afa29"
LEGA_BH = "30409"
CAMPIONATI = {"x2627": ("184645B9", 2026), "x2526": ("44B80BEB", 2025)}
AZIONI = ("shot_made,shot_missed,shot_blocked,rebound_off,rebound_def,fthrow,foul,turnover,steal,block,"
          "assist,subst,timeout,quarter")

# --- traslitterazione dei nomi delle squadre (ΑΡΗΣ -> Aris) ---------------------------------------
_LETTERE = dict(zip("ΑΒΓΔΕΖΗΙΚΛΜΝΞΟΠΡΣΤΥΦΩ", "AVGDEZIIKLMNXOPRSTYFO")) | {"Θ": "TH", "Χ": "CH", "Ψ": "PS"}
_SORDE = set("ΘΚΞΠΣΤΦΧΨ")
_SIGLE = {"AEK", "PAOK", "BC", "H", "ASK"}


def traslittera(testo: str) -> str:
    """Nome di squadra dal greco all'alfabeto latino, con le iniziali maiuscole."""
    t = unicodedata.normalize("NFD", testo.upper())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")          # toglie accenti e dieresi
    t = t.replace("ΟΥ", "OU")
    t = re.sub(r"(?<![Α-Ω])ΜΠ", "B", t)
    t = re.sub(r"(?<![Α-Ω])ΝΤ", "D", t)
    out, i = [], 0
    while i < len(t):
        c = t[i]
        if c in "ΑΕ" and t[i + 1:i + 2] == "Υ":                         # ΑΥ/ΕΥ: AF/EF o AV/EV
            dopo = t[i + 2:i + 3]
            out.append(_LETTERE[c] + ("F" if not dopo.strip() or dopo in _SORDE else "V"))
            i += 2
            continue
        out.append(_LETTERE.get(c, c))
        i += 1
    parole = "".join(out).split()
    return " ".join(p if p in _SIGLE else p.capitalize() for p in parole)


# --- calendario ---------------------------------------------------------------------------------
_MESI = {"ιαν": 1, "φεβ": 2, "μαρ": 3, "απρ": 4, "μαι": 5, "μαϊ": 5, "ιουν": 6, "ιουλ": 7, "αυγ": 8,
         "σεπ": 9, "οκτ": 10, "νοε": 11, "δεκ": 12}


def _testo(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _data_ora(testo: str, anno: int) -> tuple[str | None, str | None]:
    """«Σαβ 5 Δεκ - 17:30» -> ("2026-12-05", "17:30"); la stagione inizia in estate."""
    m = re.search(r"(\d{1,2})\s+([^\s\d-]+)\s*-\s*(\d{1,2}:\d{2})", testo)
    if not m:
        return None, None
    chiave = unicodedata.normalize("NFD", m.group(2).lower())
    chiave = "".join(c for c in chiave if unicodedata.category(c) != "Mn")
    mese = next((n for k, n in _MESI.items() if chiave.startswith(k)), None)
    if not mese:
        return None, None
    a = anno if mese >= 7 else anno + 1
    return f"{a}-{mese:02d}-{int(m.group(1)):02d}", m.group(3).zfill(5)


def calendario_da_pagina(testo: str, campionato: str, stagione: str, anno: int) -> list[dict]:
    out = []
    for blocco in re.split(r'<div class="esake-program-game">', testo)[1:]:
        gid = re.search(r"idgame=([0-9A-F]+)", blocco)
        punteggio = re.search(r'esake-program-game-final-score row equal">(.*?)esake-program-game-hidden-row',
                              blocco, re.DOTALL)
        if not gid or not punteggio:
            continue
        colonne = re.findall(r'<div class="col-[^"]*text-(?:right|center|left)">(.*?)</div>', punteggio.group(1),
                             re.DOTALL)
        if len(colonne) != 3:
            continue
        casa, ris, osp = (_testo(re.sub(r"<br\s*/?>", " ", c)) for c in colonne)
        casa, osp = traslittera(casa), traslittera(osp)
        loghi = re.findall(r'<img src="(/dat/esaketeam/[^"]+)"', punteggio.group(1))
        giornata = re.search(r"<h5>\s*(\d+)", blocco)
        quando = re.search(r'clock\.svg[^>]*>([^<]+)<', blocco)
        luogo = re.search(r'pointer\.svg[^>]*>([^<]+)<', blocco)
        data, ora = _data_ora(_testo(quando.group(1)) if quando else "", anno)
        punti = re.match(r"(\d+)\s*-\s*(\d+)$", ris)
        extra = {"punti_casa": int(punti.group(1)), "punti_ospite": int(punti.group(2))} if punti else {}
        r = G.partita(LEGA, campionato, stagione, gid.group(1), int(giornata.group(1)) if giornata else 0,
                      data, ora, casa, osp, stato="finished" if punti else "ready",
                      palazzetto=traslittera(_testo(luogo.group(1))) if luogo else None,
                      loghi={G.squadra_id(LEGA, n): SITO + u for n, u in zip((casa, osp), loghi)}, **extra)
        r["url"] = PARTITA.format(id=gid.group(1))
        out.append(r)
    return out


@G.calendario("gbl")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    camp, anno = CAMPIONATI.get(stagione, (None, None))
    if not camp:
        return []
    out, viste = [], set()
    for giornata in range(1, 41):
        r = client.get(RISULTATI.format(camp=camp, giornata=giornata))
        r.raise_for_status()
        partite = [g for g in calendario_da_pagina(r.content.decode("utf-8", "replace"), scheda["codice"], stagione, anno)
                   if g["genius_id"] not in viste]
        if not partite:
            break
        viste.update(g["genius_id"] for g in partite)
        out += partite
    return out


# --- tabellino e cronaca dai widget Basket Hotel -------------------------------------------------
def _widget(client, gid: int, parte: str, **filtro) -> str:
    """L'HTML di una parte del widget della partita (il servizio risponde con JavaScript)."""
    q = {"api": API, "lang": "en", "request[0][container]": "c", "request[0][widget]": "400",
         "request[0][part]": parte, "request[0][param][game_id]": str(gid),
         "request[0][param][league_id]": LEGA_BH, "request[0][param][use_external_game_ids]": "1"}
    q |= {f"request[0][param][filter][{k}]": v for k, v in filtro.items()}
    r = client.get(WIDGET, params=q)
    r.raise_for_status()
    t = r.content.decode("utf-8", "replace")
    if "triggerError" in t[:200]:
        raise ValueError(_testo(t)[:120])
    return (t.replace('\\"', '"').replace("\\/", "/").replace("\\r\\n", "\n").replace("\\n", "\n")
            .replace("\\t", " ").replace("\\'", "'"))


def _celle(riga: str) -> list[str]:
    return [_testo(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", riga, re.DOTALL)]


def _n(v) -> int:
    try:
        return int(str(v).strip() or 0)
    except ValueError:
        return 0


def _fatti(v: str) -> tuple[int, int]:
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)", v or "")
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _nome(testo: str) -> tuple[str, str]:
    """«Eric-Michael LIDDELL JR» -> ("Eric-Michael", "Liddell Jr"): il cognome è in maiuscolo."""
    parole = testo.split()
    i = next((k for k, p in enumerate(parole) if len(p) > 1 and p.upper() == p and any(c.isalpha() for c in p)),
             len(parole) - 1)
    cognome = " ".join(p.title() if p.upper() == p else p for p in parole[i:])
    return " ".join(parole[:i]), cognome


def tabellini(testo: str) -> list[dict]:
    """Le due squadre del tabellino (casa, ospite): giocatori per numero di maglia e righe di squadra."""
    squadre = []
    for tabella in re.findall(r"<table.*?</table>", testo, re.DOTALL):
        righe = [_celle(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tabella, re.DOTALL)]
        if not any(len(c) >= 24 and re.match(r"\d+$", c[0]) for c in righe):
            continue
        sq = {"giocatori": {}, "rimb_off": 0, "rimb_dif": 0, "perse": 0}
        for c in righe:
            if len(c) >= 24 and re.match(r"\d+$", c[0]):
                m2, a2 = _fatti(c[3])
                m3, a3 = _fatti(c[5])
                ml, al = _fatti(c[9])
                nome = c[1].lstrip("*").strip()
                proprio, cognome = _nome(nome)
                sq["giocatori"][c[0]] = {
                    "firstName": proprio, "familyName": cognome, "shirtNumber": c[0],
                    "starter": int(c[1].startswith("*")), "sMinutes": c[2] if ":" in c[2] else "0:00",
                    "sPoints": _n(c[23]) or 2 * m2 + 3 * m3 + ml, "sTwoPointersMade": m2,
                    "sTwoPointersAttempted": a2, "sThreePointersMade": m3, "sThreePointersAttempted": a3,
                    "sFreeThrowsMade": ml, "sFreeThrowsAttempted": al, "sReboundsOffensive": _n(c[11]),
                    "sReboundsDefensive": _n(c[12]), "sReboundsTotal": _n(c[13]), "sAssists": _n(c[14]),
                    "sFoulsPersonal": _n(c[15]), "sFoulsOn": _n(c[16]), "sTurnovers": _n(c[17]),
                    "sSteals": _n(c[18]), "sBlocks": _n(c[19]), "sBlocksReceived": _n(c[20]),
                    "assistId": G.giocatore_id(LEGA, proprio, cognome)}
            elif c and c[0] == "Team" and len(c) >= 17:
                sq["rimb_off"], sq["rimb_dif"], sq["perse"] = _n(c[10]), _n(c[11]), _n(c[16])
        squadre.append(sq)
    return squadre[:2]


def _sec(t: str) -> int:
    m = re.match(r"(\d+):(\d+)", t or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _inizio(q: int) -> int:
    """Secondi di gioco trascorsi all'inizio del periodo q (5, 6, … i supplementari da 5 minuti)."""
    return 600 * (q - 1) if q <= 4 else 2400 + 300 * (q - 5)


_TIRI = (("alley-oop", "alleyoop"), ("tip", "tipin"), ("dunk", "dunk"), ("driving", "drivinglayup"),
         ("reverse", "reverselayup"), ("lay-up", "layup"), ("layup", "layup"), ("hook", "hookshot"),
         ("step back", "stepbackjumpshot"), ("pull up", "pullupjumpshot"), ("pull-up", "pullupjumpshot"),
         ("fadeaway", "fadeaway"), ("turnaround", "turnaroundjumpshot"), ("floating", "floatingjumpshot"),
         ("floater", "floatingjumpshot"), ("jump shot", "jumpshot"))
_PERSE = (("bad pass", "badpass"), ("ball handling", "ballhandling"), ("out of bounds", "outofbounds"),
          ("travel", "travel"), ("3 sec", "3sec"), ("three sec", "3sec"), ("5 sec", "5sec"),
          ("8 sec", "8sec"), ("24 sec", "24sec"), ("shot clock", "24sec"), ("offensive goaltending", "offgoaltending"),
          ("double dribble", "doubledribble"), ("backcourt", "backcourt"))
_GIOCATORE = re.compile(r"\((\d+)\)\s*")


def righe_cronaca(testo: str) -> list[tuple[int, str, str, str]]:
    """(secondi trascorsi, punteggio, lato «1»/«2»/«», testo) per ogni riga della cronaca, in ordine."""
    out = []
    for riga in re.findall(r'<tr class="row\d">(.*?)</tr>', testo, re.DOTALL):
        celle = re.findall(r"<td([^>]*)>(.*?)</td>", riga, re.DOTALL)
        if len(celle) < 3:
            continue
        tempo, punteggio = _testo(celle[0][1]), _testo(celle[1][1])
        if "colspan" in celle[2][0] or len(celle) < 4:
            out.append((_sec(tempo), punteggio, "", _testo(celle[2][1])))
        else:
            casa, osp = _testo(celle[2][1]), _testo(celle[3][1])
            out.append((_sec(tempo), punteggio, "1" if casa else "2", casa or osp))
    return out


def fiba(box: list[dict], cronaca: list[tuple[int, str, str, str]], g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp)."""
    tm = {}
    for k, sq in zip(("1", "2"), box):
        tm[k] = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "shot": [], "score": None,
                 "pl": {str(i + 1): x for i, x in enumerate(sq["giocatori"].values())},
                 "tot_sReboundsTeamOffensive": sq["rimb_off"], "tot_sReboundsTeamDefensive": sq["rimb_dif"],
                 "tot_sTurnoversTeam": sq["perse"]}
    maglia = {(k, x["shirtNumber"]): int(p) for k in tm for p, x in tm[k]["pl"].items()}
    pbp, punti, n, q = [], [0, 0], 0, 0
    periodi: dict[int, list[int]] = {}

    def evento(sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        durata = 600 if q <= 4 else 300
        resta = max(0, min(durata, durata - (sec - _inizio(q))))
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": _mmss(resta),
              "tno": int(k) if k else 0, "pno": pno if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        periodi[q] = list(punti)
        return ev

    iniziata = finita = False
    for sec, punteggio, k, testo in cronaca:
        basso = testo.lower()
        if not k:
            if basso.startswith("start of game"):
                iniziata = True
                q = 1
                evento(sec, None, 0, "game", "start")
            elif basso.startswith("start of"):
                mq = re.search(r"quarter\s*(\d+)", basso)
                q = int(mq.group(1)) if mq else max(q + 1, 5)          # supplementari: 5, 6, …
                evento(sec, None, 0, "period", "start")
            elif basso.startswith("end of game"):
                finita = True
            elif basso.startswith("end of"):
                evento(_inizio(q) + (600 if q <= 4 else 300), None, 0, "period", "end")
            continue
        if not iniziata:                          # il quintetto iniziale: viene dal tabellino
            continue
        m = _GIOCATORE.match(testo)
        pno = maglia.get((k, m.group(1)), 0) if m else 0
        azione = basso[m.end():] if m else basso
        mp = re.match(r"\s*\d+\s*:\s*\d+", punteggio)
        if "timeout" in azione:
            evento(sec, k, 0, "timeout", "full")
        elif "entered the court" in azione and pno:
            evento(sec, k, pno, "substitution", "in")
        elif "left the court" in azione and pno:
            evento(sec, k, pno, "substitution", "out")
        elif "free throw" in azione:
            ok = "made" in azione
            fm = re.search(r"\((\d) of (\d)\)", azione)
            if ok:
                punti[int(k) - 1] += 1
            evento(sec, k, pno, "freethrow", f"{fm.group(1)}of{fm.group(2)}" if fm else "", ok)
        elif re.search(r"[23] points?", azione):
            az = "3pt" if re.search(r"3 points?", azione) else "2pt"
            ok = "performed" in azione or ("made" in azione and "attempt" not in azione)
            sub = next((v for chiave, v in _TIRI if chiave in azione), "jumpshot")
            if ok:
                punti[int(k) - 1] += 2 if az == "2pt" else 3
            evento(sec, k, pno, az, sub, ok)
        elif "assist" in azione:
            evento(sec, k, pno, "assist")
        elif "rebound" in azione:
            evento(sec, k, pno, "rebound", "offensive" if "offensive" in azione else "defensive")
        elif "steal" in azione:
            evento(sec, k, pno, "steal")
        elif "blocked a shot" in azione:
            evento(sec, k, pno, "block")
        elif "foul" in azione:
            if "offensive" in azione:
                sub = "offensive"
            elif "unsportsmanlike" in azione:
                sub = "unsportsmanlike"
            elif "disqualif" in azione:
                sub = "disqualifying"
            elif "technical" in azione:
                sub = "technical" if pno else "coachtechnical"
            else:
                sub = "personal"
            evento(sec, k, pno, "foul", sub)
            subito = _GIOCATORE.search(azione)
            altro = "2" if k == "1" else "1"
            if subito and (altro, subito.group(1)) in maglia:
                evento(sec, altro, maglia[(altro, subito.group(1))], "foulon")
        elif any(c in azione for c, _ in _PERSE) or "turnover" in azione or "violation" in azione:
            evento(sec, k, pno, "turnover", next((v for c, v in _PERSE if c in azione), "other"))
        if mp:                                    # il punteggio della lega, quando c'è
            a, b = (int(x) for x in re.findall(r"\d+", punteggio)[:2])
            punti[:] = [a, b]
            if pbp:
                pbp[-1]["s1"], pbp[-1]["s2"] = a, b
                periodi[q] = [a, b]
    _falli_sul_tiro(pbp)
    if finita and pbp:
        if not (pbp[-1]["actionType"] == "period" and pbp[-1]["subType"] == "end"):
            evento(_inizio(q) + (600 if q <= 4 else 300), None, 0, "period", "end")
        evento(_inizio(q) + (600 if q <= 4 else 300), None, 0, "game", "end")
    for k, sq in tm.items():
        sq["score"] = punti[int(k) - 1]
    prima = [0, 0]
    for qq in sorted(periodi):
        fine = periodi[qq]
        for k, sq in tm.items():
            sq[f"p{qq}_score"] = fine[int(k) - 1] - prima[int(k) - 1]
        prima = fine
    return {"tm": tm, "pbp": pbp}


def foto_da_pagina(testo: str) -> list[dict[str, str]]:
    """Le foto dei giocatori nel tabellino della pagina della partita di esake.gr: per squadra
    (casa, ospite, nell'ordine della pagina), numero di maglia -> indirizzo della foto."""
    squadre: dict[str, dict[str, str]] = {}
    for team, maglia, src in re.findall(
            r'EsakeplayerView\?idplayer=\w+&mode=\d&idteam=(\w+)[^"]*">#(\d+)<div[^>]*>\s*<img src="([^"]+)"', testo):
        squadre.setdefault(team, {}).setdefault(maglia, src if src.startswith("http") else SITO + src)
    return list(squadre.values())[:2]


def id_partita(esadecimale: str) -> int:
    """Il codice della partita per i widget: l'esadecimale di esake.gr letto come intero con segno a 32 bit."""
    n = int(esadecimale, 16)
    return n - 2**32 if n >= 2**31 else n


@G.scaricatore("gbl")
def scarica(client, g: dict) -> dict | None:
    gid = id_partita(g["genius_id"])
    box = tabellini(_widget(client, gid, "boxscore"))
    if len(box) != 2 or not all(sq["giocatori"] for sq in box):
        return None
    filtri = _widget(client, gid, "play_by_play")
    giocatori = {lato: ",".join(re.findall(rf'name="filter\[{lato}\]\[\]" value="(\d+)"', filtri))
                 for lato in ("player_a", "player_b")}
    azioni = _widget(client, gid, "play-by-play-actions", quarter="1,2,3,4,5,6,7,8", action=AZIONI,
                     player_a=giocatori["player_a"], player_b=giocatori["player_b"])
    cronaca = righe_cronaca(azioni)
    if not cronaca:
        return None
    f = fiba(box, cronaca, g)
    try:
        r = client.get(PARTITA.format(id=g["genius_id"]))
        foto = foto_da_pagina(r.content.decode("utf-8", "replace")) if r.status_code == 200 else []
    except requests.RequestException:
        foto = []
    for k, per_maglia in zip(("1", "2"), foto, strict=False):
        for p in f["tm"][k]["pl"].values():
            p["photoS"] = per_maglia.get(str(p.get("shirtNumber")))
    return f
