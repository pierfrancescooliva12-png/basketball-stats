"""Israele, Winner League (Ligat HaAl) dal sito della lega (basket.co.il) e da Segev Stats.

Il calendario della stagione viene dal servizio del sito della lega: per ogni partita giocata c'è il
codice della partita sul sistema di statistiche Segev, che pubblica il tabellino e la cronaca azione
per azione con i cambi, i tiri con la posizione sul campo e il tipo di tiro, palla persa e fallo.
Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

Posizione dei tiri (come la legge la pagina della partita del sito della lega): ``coordY`` è la
profondità in centimetri dalla linea di fondo dell'attacco, ``coordX`` la posizione lungo i 15 metri
di larghezza, registrata un po' «stretta»: si allarga del 12% dal centro.
"""
from __future__ import annotations

import html
import logging
import re

from . import genius as G
from .lba import _cognome
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

SITO = "https://basket.co.il"
SEGEV = "https://stats.segevstats.com/realtimestat_heb/api/"
LEGA = "isr"
TABELLONE = "5"                       # Winner League (stagione regolare e playoff)


# ------------------------------------------------------------------ calendario

def _anno(stagione: str) -> int:
    """«x2627» -> 2027: il sito chiama la stagione con l'anno in cui finisce."""
    return 2000 + int(stagione[3:5])


def _testo(s: str | None) -> str:
    """Il sito manda alcuni testi con i codici HTML («Ra&#39;anana»)."""
    return html.unescape(s or "").strip()


def _logo(u: str | None) -> str | None:
    if not u:
        return None
    return u.replace("https://www.basket.co.il", SITO)


def calendario_da_giochi(giochi: list[dict], campionato: str, stagione: str) -> list[dict]:
    """Le partite del servizio della lega nel formato di :func:`genius.partita`."""
    out = []
    for x in giochi:
        if str(x.get("BOARD_ID")) != TABELLONE:
            continue
        g, m, a = (x.get("game_date_txt") or "//").split("/")
        casa, osp = _testo(x.get("team1_name_eng")), _testo(x.get("team2_name_eng"))
        if not (casa and osp and a):
            continue
        p1, p2 = int(x.get("score_team1") or 0), int(x.get("score_team2") or 0)
        segev = str(x.get("ExternalID") or "0")
        finita = p1 + p2 > 0 and segev != "0"
        r = G.partita(LEGA, campionato, stagione, x["game_id"], int(x.get("gameNumber") or 0) or None,
                      f"{a}-{m}-{g}", (x.get("TimeOfGame") or "")[:5] or None, casa, osp,
                      stato="finished" if finita else "ready",
                      punti_casa=p1 if finita else None, punti_ospite=p2 if finita else None,
                      palazzetto=_testo(x.get("PlaceOfGame")) or None,
                      loghi={G.squadra_id(LEGA, n): _logo(u) for n, u in
                             ((casa, x.get("team1_logo")), (osp, x.get("team2_logo"))) if _logo(u)})
        r["segev"] = segev if segev != "0" else None
        out.append(r)
    out.sort(key=lambda r: (r["data"], r["ora"] or ""))
    return out


@G.calendario("isr")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(f"{SITO}/ws/ws.asmx/Games", params={
        "league_id": 0, "team_uid": 0, "cYear": _anno(stagione), "board_id": TABELLONE, "board_round": 0,
        "team_id": 0, "game_id": 0})
    r.raise_for_status()
    return calendario_da_giochi(r.json().get("games") or [], scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

_CM = (2800.0, 1500.0)                # campo in centimetri
_LARGHEZZA = 1.12                     # la larghezza registrata va allargata dal centro


def _sul_campo(coord_x, coord_y) -> tuple[float, float]:
    """Coordinate Segev -> percentuali del campo come FIBA (canestro a sinistra)."""
    prof = float(coord_y)
    lat = _CM[1] / 2 + (float(coord_x) - _CM[1] / 2) * _LARGHEZZA
    fx, fy = prof / _CM[0] * 100, lat / _CM[1] * 100
    return round(min(max(fx, 0.0), 100.0), 2), round(min(max(fy, 0.0), 100.0), 2)


_TIRO = {"jump-shot": "jumpshot", "lay-up": "layup", "dunk": "dunk", "hook-shot": "hookshot",
         "tip-in": "tipinlayup", "alley-oop": "alleyoop"}
_PERSA = {"bad-pass": "badpass", "ball-handling": "ballhandling", "travelling": "travel",
          "out-of-bounds": "outofbounds", "24-seconds-violation": "24sec", "3-seconds-violation": "3sec",
          "5-seconds-violation": "5sec", "8-seconds-violation": "8sec", "backcourt": "backcourt",
          "offensive-foul": "offensive", "double-dribble": "doubledribble"}


def _fallo(p: dict) -> str:
    t = (p.get("type") or "personal").lower()
    if t.startswith("technical"):
        return "technical"
    if t.startswith("unsportsmanlike"):
        return "unsportsmanlike"
    if t.startswith("disqualifying"):
        return "disqualifying"
    return "offensive" if p.get("kind") == "offensive" else "personal"


def _nome(s: str | None) -> str:
    """Nome in maiuscolo di Segev in forma leggibile; le sigle senza vocali e i numeri romani restano
    maiuscoli («TJ», «DJ», «III»)."""
    t = _cognome(s or "")
    t = re.sub(r"\b(Ii|Iii|Iv)\b", lambda m: m.group(1).upper(), t)         # «III», non «Iii»
    return re.sub(r"\b([A-Z][a-z])\b", lambda m: m.group(1).upper()
                  if not re.search(r"[aeiouy]", m.group(1).lower()) else m.group(1), t)


def _n(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _lati(azioni: dict, box: dict, g: dict) -> dict[str, str]:
    """Codice squadra Segev -> lato FIBA ("1" casa del calendario, "2" ospite)."""
    info = box.get("gameInfo") or {}
    casa_s, osp_s = str(info.get("homeTeamId") or ""), str(info.get("awayTeamId") or "")
    if not casa_s:
        gi = azioni.get("gameInfo") or {}
        casa_s, osp_s = str((gi.get("homeTeam") or {}).get("id")), str((gi.get("awayTeam") or {}).get("id"))
    hs, as_ = _n(info.get("homeScore")), _n(info.get("awayScore"))
    pc, po = g.get("punti_casa"), g.get("punti_ospite")
    if pc is not None and (hs, as_) == (po, pc) and hs != as_:
        return {casa_s: "2", osp_s: "1"}          # Segev ha casa e ospite invertiti
    return {casa_s: "1", osp_s: "2"}


_COLLEGATE = {"assist", "steal", "block", "foulon"}


def _tempo(a: dict, az: str, tempi: dict) -> str | None:
    """Il tempo dell'azione; per quelle collegate, il tempo dell'azione a cui si riferiscono."""
    if az in _COLLEGATE and a.get("parentActionId") in tempi:
        return tempi[a["parentActionId"]]
    return a.get("quarterTime")


def fiba(azioni: dict, box: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dalle risposte di Segev
    (``getActions`` e ``getBoxScore``)."""
    lati = _lati(azioni, box, g)
    gi = azioni.get("gameInfo") or {}
    anag = {}
    for chiave in ("homeTeam", "awayTeam"):
        for p in (gi.get(chiave) or {}).get("players") or []:
            anag[str(p.get("id"))] = p
    tm = {}
    for chiave_box, chiave_info in (("homeTeam", "homeTeamId"), ("awayTeam", "awayTeamId")):
        k = lati.get(str((box.get("gameInfo") or {}).get(chiave_info)), "1" if chiave_box == "homeTeam" else "2")
        pl = {}
        for s in (box.get(chiave_box) or {}).get("players") or []:
            pid = str(s.get("playerId"))
            p = anag.get(pid, {})
            m2, m3, ml = _n(s.get("fg_2m")), _n(s.get("fg_3m")), _n(s.get("ft_m"))
            ro, rd = _n(s.get("reb_o")), _n(s.get("reb_d"))
            pl[pid] = {
                "firstName": _nome(p.get("firstName")), "familyName": _nome(p.get("lastName")),
                "shirtNumber": s.get("jerseyNumber") or p.get("jerseyNumber"),
                "starter": int(bool(s.get("starter"))), "photoS": None,
                "sMinutes": s.get("minutes") or "0:00", "sPoints": _n(s.get("points")),
                "sTwoPointersMade": m2, "sTwoPointersAttempted": m2 + _n(s.get("fg_2mis")),
                "sThreePointersMade": m3, "sThreePointersAttempted": m3 + _n(s.get("fg_3mis")),
                "sFreeThrowsMade": ml, "sFreeThrowsAttempted": ml + _n(s.get("ft_mis")),
                "sReboundsOffensive": ro, "sReboundsDefensive": rd, "sReboundsTotal": ro + rd,
                "sAssists": _n(s.get("ast")), "sTurnovers": _n(s.get("to")), "sSteals": _n(s.get("stl")),
                "sBlocks": _n(s.get("blk")), "sBlocksReceived": _n(s.get("blk_against")),
                "sFoulsPersonal": _n(s.get("f")), "sFoulsOn": _n(s.get("f_drawn"))}
        tm[k] = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": pl, "shot": [],
                 "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
                 "tot_sTurnoversTeam": 0}
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}
    # assist, recuperi, stoppate e falli subiti sono registrati qualche secondo dopo l'azione a cui
    # si riferiscono: prendono il tempo di quell'azione, come nelle altre cronache
    tempi = {a.get("id"): a.get("quarterTime") for a in azioni.get("actions") or []}
    for a in azioni.get("actions") or []:
        tipo, p = a.get("type"), a.get("parameters") or {}
        q = _n(a.get("quarter")) or 1
        k = lati.get(str(a.get("teamId") or ""))
        pno = _n(a.get("playerId")) if k else 0
        ok = None
        quals: list[str] = []
        if tipo == "game":
            az, sub = "game", "start" if "start" in (p.get("type") or "") else "end"
        elif tipo == "quarter":
            az, sub = "period", "start" if "start" in (p.get("type") or "") else "end"
        elif tipo == "substitution":
            az, sub = "substitution", "in" if p.get("playerIn") is not None else "out"
        elif tipo == "shot":
            az = "3pt" if _n(p.get("points")) == 3 else "2pt"
            sub, ok = _TIRO.get(p.get("type") or "", ""), p.get("made") == "made"
        elif tipo == "freeThrow":
            az, sub, ok = "freethrow", "", p.get("made") == "made"
        elif tipo == "rebound":
            az, sub = "rebound", "offensive" if p.get("type") == "offensive" else "defensive"
        elif tipo in ("assist", "steal", "block"):
            az, sub = tipo, ""
        elif tipo == "turnover":
            az, sub = "turnover", _PERSA.get(p.get("type") or "", "other")
        elif tipo == "foul":
            az, sub = "foul", _fallo(p)
        elif tipo == "foul-drawn":
            az, sub = "foulon", ""
        elif tipo == "timeout":
            az, sub = "timeout", "full"
        else:
            continue
        if az in ("2pt", "3pt", "freethrow"):
            for chiave, nome in (("fastBreak", "fastbreak"), ("secondChancePoints", "secondchance"),
                                 ("pointsFromTurnover", "fromturnover")):
                if p.get(chiave) is True:
                    quals.append(nome)
            if ok and k:
                punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": (_tempo(a, az, tempi) or "00:00")[:5],
              "tno": int(k) if k else 0, "pno": pno, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": quals}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        if az in ("2pt", "3pt") and k and p.get("coordX") is not None and p.get("coordY") is not None:
            x, y = _sul_campo(p["coordX"], p["coordY"])
            tm[k]["shot"].append({"actionNumber": n, "x": x, "y": y})
        if k and not pno:                                 # azioni di squadra (riga «Squadra»)
            if az == "rebound":
                tm[k]["tot_sReboundsTeam" + ("Offensive" if sub == "offensive" else "Defensive")] += 1
            elif az == "turnover":
                tm[k]["tot_sTurnoversTeam"] += 1
        periodi[q] = list(punti)
        pbp.append(ev)
    _falli_sul_tiro(pbp)
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    # a volte la partita su Segev non viene «chiusa»: è finita se il punteggio è quello ufficiale
    chiusa = any(e["actionType"] == "game" and e["subType"] == "end" for e in pbp)
    if not chiusa and pbp and punti == [g.get("punti_casa"), g.get("punti_ospite")]:
        ult = pbp[-1]
        pbp.append({"actionNumber": n + 1, "period": ult["period"], "periodType": ult["periodType"],
                    "gt": "00:00", "tno": 0, "pno": 0, "actionType": "game", "subType": "end",
                    "s1": punti[0], "s2": punti[1], "qualifier": []})
    prima = [0, 0]
    for q in sorted(periodi):
        fine = periodi[q]
        tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    return {"tm": tm, "pbp": pbp}


def _segev(client, metodo: str, gid: str) -> dict | None:
    r = client.get(SEGEV, params={"method": metodo, "game_id": gid})
    r.raise_for_status()
    d = r.json()
    if d.get("error") or not d.get("result"):
        return None
    return d["result"]


@G.scaricatore("isr")
def scarica(client, g: dict) -> dict | None:
    if not g.get("segev"):
        return None
    azioni = _segev(client, "getActions", g["segev"])
    box = _segev(client, "getBoxScore", g["segev"])
    if not azioni or not box:
        return None
    return fiba(azioni, box.get("boxscore") or {}, g)
