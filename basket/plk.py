"""Polonia, PLK (Polska Liga Koszykówki) dal sito plk.pl.

Il sito pubblica per ogni partita tabellino, cronaca azione per azione con i cambi e la mappa di
tiro (coordinate in percentuale del campo, come FIBA LiveStats). I dati stanno nella pagina
(componenti React serializzati): qui si leggono e si convertono nel formato del file FIBA, così
tabellino, cronaca e quintetti passano per :mod:`basket.genius` e :mod:`basket.lbf` come le altre
leghe.

Calendario: la pagina «terminarz» con tutte le partite della stagione regolare.
"""
from __future__ import annotations

import json
import logging
import re

from . import genius as G

log = logging.getLogger(__name__)

SITO = "https://plk.pl"
LEGA = "plk"
INTERVALLO_S = 2.0

_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.DOTALL)
_DEC = json.JSONDecoder()


# ------------------------------------------------------------------ lettura della pagina

def dati(html: str) -> str:
    """Il testo dei componenti serializzati della pagina (dove stanno i dati)."""
    return "".join(json.loads('"' + p + '"') for p in _PUSH.findall(html))


def _oggetti(raw: str, chiave: str) -> list:
    """Tutti gli oggetti JSON che contengono la chiave (es. '"shots":[') nel testo della pagina."""
    out, pos = [], 0
    while (i := raw.find(chiave, pos)) >= 0:
        j, trovato = i, None
        while j > 0 and trovato is None:
            j = raw.rfind("{", 0, j)
            try:
                o, fine = _DEC.raw_decode(raw, j)
            except ValueError:
                continue
            if fine > i:
                trovato = (o, fine)
        if trovato is None:
            break
        out.append(trovato[0])
        pos = trovato[1]
    return out


def _liste(raw: str, chiave: str) -> list:
    """Gli elementi di tutte le liste JSON che seguono la chiave (es. '"games":')."""
    out, pos = [], 0
    while (i := raw.find(chiave, pos)) >= 0:
        pos = i + len(chiave)
        while raw[pos:pos + 1].isspace():
            pos += 1
        try:
            v = _DEC.raw_decode(raw, pos)[0]
        except ValueError:
            continue
        if isinstance(v, list):
            out.extend(v)
    return out


# ------------------------------------------------------------------ calendario

def _giornata(nome: str | None) -> int:
    m = re.search(r"(\d+)", nome or "")
    return int(m.group(1)) if m else 0


def calendario_da_pagina(raw: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite della pagina «terminarz» nel formato di :func:`genius.partita`."""
    visti, out = set(), []
    for chiave in ('"games":', '"matches":'):
        for g in _liste(raw, chiave):
            if not isinstance(g, dict) or "homeTeam" not in g or str(g.get("id")) in visti:
                continue
            if (g.get("league") or {}).get("id") not in (None, 2):          # solo la PLK
                continue
            visti.add(str(g["id"]))
            data, ora = (g.get("dateLocal") or " ").split(" ")[:2] if g.get("dateLocal") else (None, None)
            casa, osp = g["homeTeam"]["name"], g["guestTeam"]["name"]
            finita = bool(g.get("isFinished"))
            r = G.partita(LEGA, campionato, stagione, g["id"], _giornata((g.get("queue") or {}).get("name")),
                          data, ora, casa, osp, stato="finished" if finita else "ready",
                          punti_casa=g.get("resultHome") if finita else None,
                          punti_ospite=g.get("resultGuest") if finita else None,
                          loghi={G.squadra_id(LEGA, casa): g["homeTeam"].get("logoUrl"),
                                 G.squadra_id(LEGA, osp): g["guestTeam"].get("logoUrl")})
            r["url"] = f"{SITO}/mecz/{g['id']}/{g.get('slug') or ''}"
            r["plk_casa"], r["plk_ospite"] = g["homeTeam"]["id"], g["guestTeam"]["id"]
            r["parziali"] = g.get("quarters") or []
            out.append(r)
    return out


@G.calendario("plk")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(f"{SITO}/terminarz")
    r.raise_for_status()
    from . import config
    if stagione != config.STAGIONE:          # il sito mostra la stagione in corso
        return []
    return calendario_da_pagina(dati(r.text), scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

def _tiro(sotto: str) -> tuple[str, str]:
    """(actionType FIBA, subType FIBA) di un tiro dalla descrizione polacca."""
    s = sotto.lower()
    if "rzut wolny" in s:
        return "freethrow", ""
    tipo = "3pt" if "za 3" in s else "2pt"
    for chiave, sub in (("dobitka wsad", "tipindunk"), ("dobitka", "tipinlayup"), ("alley-oop", "alleyoop"),
                        ("wsad", "dunk"), ("z drugiej strony", "reverselayup"), ("lay-up", "layup"),
                        ("hakiem", "hookshot"), ("z obrotu", "turnaroundjumpshot"), ("z odchylenia", "fadeaway"),
                        ("z odskoku", "stepbackjumpshot"), ("po zatrzymaniu", "pullupjumpshot"),
                        ("z biegu", "floatingjumpshot"), ("z wejścia", "drivinglayup"),
                        ("z wyskoku", "jumpshot")):
        if chiave in s:
            return tipo, sub
    return tipo, ""


_PERSE = (("złe podanie", "badpass"), ("kozłowania", "ballhandling"), ("podwójn", "doubledribble"),
          ("kroków", "travel"), ("poza boisk", "outofbounds"), ("24 sekund", "24sec"), ("3 sekund", "3sec"),
          ("5 sekund", "5sec"), ("8 sekund", "8sec"), ("pole obrony", "backcourt"), ("w ataku", "offensive"))
_FALLI = (("w ataku", "offensive"), ("niesportow", "unsportsmanlike"), ("dyskwalifik", "disqualifying"),
          ("techniczn", "technical"), ("trenera", "coachtechnical"), ("ławki", "benchtechnical"),
          ("osobist", "personal"))


def _azione(sotto: str) -> tuple[str, str, bool | None] | None:
    """(actionType, subType, riuscito) FIBA dell'azione polacca; None se non serve."""
    s = (sotto or "").strip().lower()
    if s.startswith(("celny ", "niecelny ")):
        a, sub = _tiro(s)
        return a, sub, s.startswith("celny ")
    if s.startswith("zbiórka"):
        return "rebound", "offensive" if "atak" in s else "defensive", None
    if s == "asysta":
        return "assist", "", None
    if s == "przechwyt":
        return "steal", "", None
    if s == "blok":
        return "block", "", None
    if s == "faulowany":
        return "foulon", "", None
    if s.startswith("faul"):
        return "foul", next((v for k, v in _FALLI if k in s), "personal"), None
    if s.startswith("strata"):
        return "turnover", next((v for k, v in _PERSE if k in s), "other"), None
    if s.startswith("zmiana"):
        return "substitution", "in" if "wejście" in s else "out", None
    if "przerwa na żądanie" in s:
        return "timeout", "full", None
    if s in ("koniec meczu", "start meczu"):
        return "game", "end" if s.startswith("koniec") else "start", None
    if s in ("koniec części gry", "start części gry", "początek części gry"):
        return "period", "end" if s.startswith("koniec") else "start", None
    return None


def _orologio(t: str | None) -> str:
    """«08:04:00» (minuti, secondi, centesimi che mancano) -> «08:04»."""
    p = (t or "00:00").split(":")
    return f"{int(p[0]):02d}:{int(p[1]):02d}" if len(p) >= 2 else "00:00"


def _mmss(sec) -> str:
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def fiba(raw: str, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp), dai dati della pagina."""
    squadre = {o["teamId"]: o for o in _oggetti(raw, '"shots":[') if isinstance(o, dict) and "teamId" in o}
    i = raw.find('"quarters":[{')
    periodi = _DEC.raw_decode(raw, i + len('"quarters":'))[0] if i >= 0 else []
    lati = {g["plk_casa"]: "1", g["plk_ospite"]: "2"}
    tm = {}
    for tid, k in lati.items():
        o = squadre.get(tid) or {}
        anag = {p["id"]: p for p in o.get("players") or []}
        pl = {}
        for s in o.get("playersStats") or []:
            p = anag.get(s["playerId"], {})
            pl[str(s["playerId"])] = {
                "firstName": p.get("firstName", ""), "familyName": p.get("lastName", ""),
                "shirtNumber": p.get("shirtNumber"), "starter": int(s.get("isStart5") or 0),
                "photoS": p.get("photoUrl"), "sMinutes": _mmss(s.get("playTimeSeconds")),
                "sPoints": s.get("points"), "sTwoPointersMade": s.get("madeTwoPts"),
                "sTwoPointersAttempted": s.get("attemptTwoPts"), "sThreePointersMade": s.get("madeThreePts"),
                "sThreePointersAttempted": s.get("attemptThreePts"), "sFreeThrowsMade": s.get("madeFreeThrowPts"),
                "sFreeThrowsAttempted": s.get("attemptFreeThrowPts"),
                "sReboundsOffensive": s.get("reboundsOffensive"), "sReboundsDefensive": s.get("reboundsDefensive"),
                "sReboundsTotal": s.get("reboundsTotal"), "sAssists": s.get("assists"),
                "sTurnovers": s.get("turnovers"), "sSteals": s.get("steals"), "sBlocks": s.get("blocks"),
                "sBlocksReceived": s.get("blocksReveived"), "sFoulsPersonal": s.get("foulsPersonal"),
                "sFoulsOn": s.get("foulsOn")}
        tm[k] = {"name": o.get("teamName") or (g["squadra_casa"] if k == "1" else g["squadra_ospite"]),
                 "pl": pl, "shot": [{"actionNumber": s.get("actionNumber"), "x": s.get("x"), "y": s.get("y")}
                                    for s in o.get("shots") or []],
                 "score": g.get("punti_casa") if k == "1" else g.get("punti_ospite"),
                 "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
    for i, q in enumerate(periodi, start=1):
        tm["1"][f"p{i}_score"] = q.get("resultHome")
        tm["2"][f"p{i}_score"] = q.get("resultAway")
    pbp, punti = [], (0, 0)
    for q in periodi:
        n = int(q.get("quarterNumber") or 1)
        per, tipo_per = (n, "REGULAR") if n <= 4 else (n - 4, "OVERTIME")
        for e in q.get("playByPlay") or []:
            az = _azione(e.get("actionSubType") or e.get("actionType"))
            if az is None:
                continue
            a, sub, ok = az
            if e.get("isPointsChanged"):                     # il punteggio c'è solo quando cambia
                punti = (int(e.get("pointsHome") or 0), int(e.get("pointsGuest") or 0))
            k = lati.get(e.get("teamId"))
            pno = int(e.get("playerId") or 0) if k else 0
            ev = {"actionNumber": e.get("actionNumber"), "period": per, "periodType": tipo_per,
                  "gt": _orologio(e.get("time")), "tno": int(k) if k else 0, "pno": pno,
                  "actionType": a, "subType": sub, "s1": punti[0], "s2": punti[1],
                  "qualifier": []}
            if ok is not None:
                ev["success"] = 1 if ok else 0
            if k and not pno:                                # azioni di squadra (riga «Squadra»)
                if a == "rebound":
                    tm[k]["tot_sReboundsTeam" + ("Offensive" if sub == "offensive" else "Defensive")] += 1
                elif a == "turnover":
                    tm[k]["tot_sTurnoversTeam"] += 1
            pbp.append(ev)
    _falli_sul_tiro(pbp)
    return {"tm": tm, "pbp": pbp}


def _falli_sul_tiro(pbp: list[dict]) -> None:
    """Il sito non dice se un fallo è sul tiro: lo è se nello stesso istante l'altra squadra tira
    liberi (o segna con fallo) e la squadra che lo commette non era ancora in bonus nel periodo."""
    falli: dict[tuple, int] = {}
    for i, e in enumerate(pbp):
        if e["actionType"] != "foul" or e["subType"] != "personal":
            continue
        chiave = (e["tno"], e["period"], e["periodType"])
        prima = falli.get(chiave, 0)
        falli[chiave] = prima + 1
        if prima >= 4:
            continue
        for f in pbp[i + 1:i + 8]:
            if f["gt"] != e["gt"] or f["period"] != e["period"]:
                break
            if f["tno"] and f["tno"] != e["tno"] and f["actionType"] in ("freethrow", "2pt", "3pt"):
                e["qualifier"] = ["shooting"]
                break


@G.scaricatore("plk")
def scarica(client, g: dict) -> dict | None:
    r = client.get(g["url"] + "/mapa-rzutow")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return fiba(dati(r.text), g)
