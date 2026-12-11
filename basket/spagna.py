"""Spagna, Liga Endesa (ACB) dai siti della lega (acb.com e live.acb.com).

Calendario: la pagina «calendario» di acb.com contiene nei dati della pagina (Next.js) le squadre e
tutte le giornate con le partite. Partita: le pagine «estadisticas» (tabellino per giocatore con il
quintetto iniziale) e «jugadas» (cronaca azione per azione con i cambi) di live.acb.com; qui si
convertono nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

La cronaca ACB non ha le coordinate dei tiri né il tipo di tiro (a parte le schiacciate) e di palla
persa: il campionato è quindi senza mappa di tiro e con la cronaca «non dettagliata».
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
from zoneinfo import ZoneInfo

from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

LEGA = "acb"
CALENDARIO = "https://www.acb.com/calendario"
LIVE = "https://live.acb.com/partidos/{id}/{pagina}"
PARTITA = "https://live.acb.com/partidos/{id}/estadisticas"
_FUSO = ZoneInfo("Europe/Madrid")
_DEC = json.JSONDecoder()

# codici delle azioni della cronaca ACB (verificati sul tabellino ufficiale)
_TIRI = {92: ("freethrow", True), 96: ("freethrow", False), 93: ("2pt", True), 100: ("2pt", True),
         97: ("2pt", False), 533: ("2pt", False), 94: ("3pt", True), 98: ("3pt", False)}
_SCHIACCIATE = {100, 533}
_ASSIST = {107, 108, 119}
_FALLI = {159: "personal", 160: "personal", 161: "personal", 109: "offensive"}


def _n(v) -> int:
    m = re.match(r"\s*(-?\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else 0


# ------------------------------------------------------------------ dati delle pagine Next.js

def dati_pagina(html: str) -> str:
    """Il testo dei dati Next.js della pagina (i pezzi ``self.__next_f.push([1, "..."])`` uniti)."""
    pezzi = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    return "".join(json.loads('"' + p + '"') for p in pezzi)


def _valore(testo: str, chiave: str, valido=lambda v: v is not None):
    """Il primo valore JSON di ``"chiave":`` nel testo che soddisfa ``valido`` (None se non c'è)."""
    i = testo.find(f'"{chiave}":')
    while i >= 0:
        try:
            v = _DEC.raw_decode(testo, i + len(chiave) + 3)[0]
        except ValueError:
            v = None
        if valido(v):
            return v
        i = testo.find(f'"{chiave}":', i + 1)
    return None


def _elenco_di(campo: str):
    """Controllo per :func:`_valore`: un elenco (non vuoto) di oggetti con ``campo``."""
    return lambda v: isinstance(v, list) and bool(v) and all(isinstance(x, dict) and campo in x for x in v)


# ------------------------------------------------------------------ calendario

def _indice(rif) -> int | None:
    """``"$4f:props:data:teams:14"`` -> 14 (la posizione della squadra nell'elenco della pagina)."""
    m = re.search(r"teams:(\d+)$", str(rif or ""))
    return int(m.group(1)) if m else None


def calendario_da_pagina(testo: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite della stagione dai dati della pagina del calendario."""
    squadre = _valore(testo, "teams", _elenco_di("fullName")) or []
    giornate = _valore(testo, "rounds", _elenco_di("matches")) or []
    anno = 2000 + int(stagione[1:3])
    out = []
    for gr in giornate:
        for m in gr.get("matches") or []:
            if m.get("seasonStartYear") not in (None, anno):
                return []                       # la pagina è di un'altra stagione
            ic, io = _indice(m.get("homeTeam")), _indice(m.get("awayTeam"))
            if ic is None or io is None or max(ic, io) >= len(squadre):
                continue
            casa, osp = squadre[ic]["fullName"], squadre[io]["fullName"]
            data = ora = None
            if m.get("startDateTime"):
                t = dt.datetime.fromisoformat(m["startDateTime"].replace("Z", "+00:00")).astimezone(_FUSO)
                data, ora = t.date().isoformat(), t.strftime("%H:%M")
            stato = m.get("matchStatus")
            finita = stato == "FINALIZED" and m.get("homeTeamScore") is not None
            r = G.partita(LEGA, campionato, stagione, m["id"], _n(gr.get("roundNumber")) or 1, data, ora, casa, osp,
                          stato="finished" if finita else "postponed" if stato == "UNSCHEDULED" else "ready",
                          punti_casa=_n(m["homeTeamScore"]) if finita else None,
                          punti_ospite=_n(m["awayTeamScore"]) if finita else None,
                          loghi={G.squadra_id(LEGA, s["fullName"]): s.get("logo")
                                 for s in (squadre[ic], squadre[io]) if s.get("logo")})
            r["url"] = PARTITA.format(id=m["id"])
            out.append(r)
    return out


@G.calendario("acb")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(CALENDARIO)
    r.raise_for_status()
    return calendario_da_pagina(dati_pagina(r.content.decode("utf-8", "replace")), scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _giocatore(p: dict) -> dict:
    g = p.get("player") or {}
    m = re.match(r"(\d+):(\d+)", str(p.get("playTime") or ""))
    sec = int(m.group(1)) * 60 + int(m.group(2)) if m else 0
    out = {"firstName": str(g.get("firstName") or "").strip(), "familyName": str(g.get("lastName") or "").strip(),
           "shirtNumber": str(g.get("shirtNumber") or ""), "starter": int(bool(p.get("isStarted"))),
           "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(p.get("points")),
           "sTwoPointersMade": _n(p.get("twoPointersMade")), "sTwoPointersAttempted": _n(p.get("twoPointersAttempted")),
           "sThreePointersMade": _n(p.get("threePointersMade")),
           "sThreePointersAttempted": _n(p.get("threePointersAttempted")),
           "sFreeThrowsMade": _n(p.get("freeThrowsMade")), "sFreeThrowsAttempted": _n(p.get("freeThrowsAttempted")),
           "sReboundsOffensive": _n(p.get("offRebounds")), "sReboundsDefensive": _n(p.get("defRebounds")),
           "sReboundsTotal": _n(p.get("totalRebounds")), "sAssists": _n(p.get("assists")),
           "sSteals": _n(p.get("steals")), "sBlocks": _n(p.get("blocks")),
           "sBlocksReceived": _n(p.get("receivedBlocks")), "sTurnovers": _n(p.get("turnovers")),
           "sFoulsPersonal": _n(p.get("personalFouls")), "sFoulsOn": _n(p.get("foulsDrawn"))}
    if g.get("headshotImageUrl"):
        out["photoS"] = g["headshotImageUrl"]
    if g.get("id"):
        # il codice dalla licenza della lega: due giocatori con lo stesso nome restano distinti
        out["assistId"] = G.giocatore_id(LEGA, "", f"#{g['id']}")
    return out


def fiba(stat: dict, azioni: list[dict], g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dal tabellino e dalla cronaca ACB."""
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    for k, tb in zip(("1", "2"), stat.get("teamBoxscores") or [], strict=False):
        periodi = {p.get("quarter"): p.get("stats") or {} for p in tb.get("statsByPeriods") or []}
        for p in (periodi.get(0) or {}).get("players") or []:
            pid = (p.get("player") or {}).get("id")
            if pid:
                tm[k]["pl"][str(pid)] = _giocatore(p)
        tm[k]["score"] = _n(((periodi.get(0) or {}).get("total") or {}).get("points"))
        for q, s in periodi.items():
            if q:
                tm[k][f"p{q}_score"] = _n((s.get("total") or {}).get("points"))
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

    aperto = 0                                  # il periodo in corso (0 = nessuno)
    for a in sorted(azioni, key=lambda x: _n(x.get("order"))):
        cd, q = _n(a.get("playType")), _n(a.get("quarter")) or 1
        sec = _n(a.get("minute")) * 60 + _n(a.get("second"))
        k = "1" if a.get("local") is True else "2" if a.get("local") is False else None
        pid = a.get("playerLicenseId")
        if cd in (599, 178, 179):               # quintetto iniziale e palla a due
            continue
        if q != aperto and cd not in (116, 123):
            if aperto:
                evento(aperto, 0, None, 0, "period", "end")
            if not iniziata:
                iniziata = True
                evento(q, sec, None, 0, "game", "start")
            evento(q, sec, None, 0, "period", "start")
            aperto = q
        if cd in (121, 116):
            if cd == 116 and aperto:
                evento(aperto, 0, None, 0, "period", "end")
                aperto = 0
            continue
        if cd == 123 or not k:
            continue
        if cd in (112, 115):
            if pid:
                evento(q, sec, k, pid, "substitution", "in" if cd == 112 else "out")
        elif cd in _TIRI:
            az, ok = _TIRI[cd]
            if ok and a.get("scoreHome") is not None:
                punti[:] = [_n(a["scoreHome"]), _n(a["scoreAway"])]           # il punteggio della lega
            evento(q, sec, k, pid, az, "dunk" if cd in _SCHIACCIATE else "", ok)
        elif cd in (101, 104):
            sub = "offensive" if cd == 101 else "defensive"
            if pid:
                evento(q, sec, k, pid, "rebound", sub)
            else:
                evento(q, sec, k, 0, "rebound", sub)
                tm[k]["tot_sReboundsTeam" + sub.capitalize()] += 1
        elif cd == 102 and pid:
            evento(q, sec, k, pid, "block")
        elif cd in _ASSIST and pid:
            evento(q, sec, k, pid, "assist")
        elif cd == 106:
            if pid:
                off = bool(pbp) and pbp[-1]["subType"] == "offensive" and pbp[-1]["pno"] == _n(pid)
                evento(q, sec, k, pid, "turnover", "offensive" if off else "other")
            else:
                evento(q, sec, k, 0, "turnover", "other")
                tm[k]["tot_sTurnoversTeam"] += 1
        elif cd == 103 and pid:
            evento(q, sec, k, pid, "steal")
        elif cd == 110 and pid:
            evento(q, sec, k, pid, "foulon")
        elif cd in _FALLI and pid:
            evento(q, sec, k, pid, "foul", _FALLI[cd])
        elif cd == 113:
            evento(q, sec, k, 0, "timeout", "full")
    _falli_sul_tiro(pbp)
    if stat.get("matchFinished") and pbp:
        ult = pbp[-1]
        qq = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        if not (ult["actionType"] == "period" and ult["subType"] == "end"):
            evento(qq, 0, None, 0, "period", "end")
        evento(qq, 0, None, 0, "game", "end")
    return {"tm": tm, "pbp": pbp}


def _pagina(client, gid, pagina: str, chiave: str, valido=lambda v: v is not None):
    r = client.get(LIVE.format(id=gid, pagina=pagina))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return _valore(dati_pagina(r.content.decode("utf-8", "replace")), chiave, valido)


@G.scaricatore("acb")
def scarica(client, g: dict) -> dict | None:
    stat = _pagina(client, g["genius_id"], "estadisticas", "initialStatistics", lambda v: isinstance(v, dict))
    if not stat or not stat.get("teamBoxscores"):
        if g.get("stato") != "finished":       # partita di oggi non ancora cominciata
            raise ValueError("partita non ancora finita")
        return None
    if not stat.get("matchFinished"):
        raise ValueError("partita non ancora finita")
    azioni = _pagina(client, g["genius_id"], "jugadas", "plays", _elenco_di("playType"))
    if not azioni:
        return None
    return fiba(stat, azioni, g)
