"""Germania, easyCredit BBL (prima serie) dalle pagine partita del sito della lega (easycredit-bbl.de).

Ogni pagina partita (``/spiele/<id>``) porta nei dati della pagina (``__NEXT_DATA__``) la partita
(squadre, data, risultato e parziali) e le sue statistiche: il tabellino di ogni giocatore e tutta la
cronaca, con i cambi, i tiri con la posizione sul campo e il tipo di tiro, palla persa e fallo, e
l'assistenza. Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti
passano per :mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

Calendario. Il sito non pubblica il calendario in una pagina: lo legge da un'API riservata. Ogni pagina
però porta le partite delle giornate vicine a oggi (quella appena giocata, quella in corso e la
prossima), e le partite della stagione hanno codici vicini tra loro (in un blocco con la coppa).
Partendo dalle partite vicine si leggono quindi i codici accanto, in su e in giù, finché se ne
trovano molti di fila senza partita; ogni partita non ancora in archivio si legge dalla sua pagina
una volta sola, e le pagine già lette servono anche per scaricare la partita.

Posizione dei tiri: la stessa del live della ProA (metà campo di 270 × 175 punti, 18 punti per metro,
canestro a x ≈ 140, y ≈ 40), vedi :func:`basket.proa._sul_campo`.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import genius as G
from .plk import _falli_sul_tiro
from .proa import _SCARTO_MAX, _mmss, _n, _sul_campo

log = logging.getLogger(__name__)

SITO = "https://www.easycredit-bbl.de"
LEGA = "bbl"
COMPETIZIONE = "BBL"
_BUCO = 15                    # codici di fila senza partita oltre i quali la stagione è finita
_FINITE = {"OFFICIAL", "ENDED", "FINISHED", "FINAL", "CLOSED"}
_ANNULLATE = {"CANCELLED", "CANCELED", "ABANDONED"}
_RINVIATE = {"POSTPONED"}

_PAGINE: dict[str, dict] = {}     # pagine partita già lette in questa esecuzione (codice -> pageProps)


# ------------------------------------------------------------------ pagine del sito

_NEXT = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.DOTALL)


def dati_pagina(testo: str) -> dict:
    """I dati della pagina (``props.pageProps`` di ``__NEXT_DATA__``)."""
    m = _NEXT.search(testo)
    if not m:
        raise ValueError("pagina senza dati")
    return json.loads(m.group(1))["props"]["pageProps"]


def pagina_partita(client, gid: str) -> dict | None:
    gid = str(gid)
    if gid not in _PAGINE:
        r = client.get(f"{SITO}/spiele/{gid}")
        if r.status_code in (400, 404):              # codice senza partita
            return None
        r.raise_for_status()
        pp = dati_pagina(r.text)
        # si tengono solo partita e statistiche (il resto della pagina è menu e notizie)
        _PAGINE[gid] = {k: pp[k] for k in ("initialGameData", "initialGameStats") if k in pp}
    return _PAGINE[gid]


def partite_vicine(pp: dict) -> list[dict]:
    """Le partite (oggetti con ``id``, ``matchDay``, squadre e data) che una pagina porta con sé."""
    out: dict[str, dict] = {}

    def cerca(o):
        if isinstance(o, dict):
            if {"id", "matchDay", "homeTeam", "guestTeam", "scheduledTime"} <= o.keys():
                out[str(o["id"])] = o
                return
            for v in o.values():
                cerca(v)
        elif isinstance(o, list):
            for v in o:
                cerca(v)

    cerca(pp)
    return list(out.values())


# ------------------------------------------------------------------ calendario

def _anno(stagione: str) -> int:
    """«x2627» -> 2026, come la lega chiama la stagione."""
    return int(f"20{stagione[1:3]}")


def _quando(iso: str | None) -> tuple[str | None, str | None]:
    if not iso:
        return None, None
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Berlin"))
    return t.date().isoformat(), t.strftime("%H:%M")


def stato(gd: dict) -> str:
    s = str(gd.get("status") or "").upper()
    if s in _ANNULLATE:
        return "cancelled"
    if s in _RINVIATE:
        return "postponed"
    ris = gd.get("result") or {}
    if s in _FINITE and ris.get("homeTeamFinalScore") is not None:
        return "finished"
    return "ready"


def partita(gd: dict, campionato: str, stagione: str) -> dict:
    """Una partita del sito nel formato di :func:`genius.partita`."""
    data, ora = _quando(gd.get("scheduledTime"))
    casa, osp = gd["homeTeam"], gd["guestTeam"]
    st = stato(gd)
    ris = gd.get("result") or {}
    venue = gd.get("venue")
    r = G.partita(LEGA, campionato, stagione, str(gd["id"]), _n(gd.get("matchDay")), data, ora,
                  casa["name"], osp["name"], stato=st,
                  punti_casa=ris.get("homeTeamFinalScore") if st == "finished" else None,
                  punti_ospite=ris.get("guestTeamFinalScore") if st == "finished" else None,
                  palazzetto=venue.get("name") if isinstance(venue, dict) else venue,
                  loghi={G.squadra_id(LEGA, t["name"]): t.get("logoUrl") for t in (casa, osp)})
    r["url"] = f"{SITO}/spiele/{gd['id']}"
    return r


def _noti(conn, campionato: str, stagione: str) -> dict[str, dict]:
    """Le partite già in calendario nell'archivio (codice -> riga nel formato di :func:`genius.partita`)."""
    if conn is None:
        return {}
    rows = conn.execute(
        "SELECT c.gameid, c.giornata, c.data, c.ora, sc.nome, so.nome, c.punti_casa, c.punti_ospite, "
        "c.palazzetto, c.stato FROM calendario c JOIN squadre sc ON sc.squadra_id = c.squadra_casa_id "
        "JOIN squadre so ON so.squadra_id = c.squadra_ospite_id "
        "WHERE c.campionato_id = ? AND c.stagione = ?", (campionato, stagione)).fetchall()
    out = {}
    for gameid, giornata, data, ora, casa, osp, pc, po, pal, st in rows:
        gid = str(gameid).rsplit("_", 1)[-1]
        r = G.partita(LEGA, campionato, stagione, gid, giornata, data, ora, casa, osp, stato=st,
                      punti_casa=pc, punti_ospite=po, palazzetto=pal)
        r["url"] = f"{SITO}/spiele/{gid}"
        out[gid] = r
    return out


@G.calendario("bbl")
def calendario(client, scheda: dict, stagione: str, conn=None, oggi: date | None = None) -> list[dict]:
    anno = _anno(stagione)
    r = client.get(f"{SITO}/")
    r.raise_for_status()
    vicine = [g for g in partite_vicine(dati_pagina(r.text))
              if str(g.get("competition") or "").upper() == COMPETIZIONE and _n(g.get("seasonId")) == anno]
    if not vicine:
        return []                 # la stagione chiesta non è quella in corso
    camp = scheda["codice"]
    oggi_s = (oggi or datetime.now(ZoneInfo("Europe/Rome")).date()).isoformat()
    per_codice = {str(g["id"]): partita(g, camp, stagione) for g in vicine}
    noti = _noti(conn, camp, stagione)

    def leggi(gid: str) -> bool:
        """Mette in calendario la partita ``gid`` se è della stagione. False se il codice è vuoto."""
        if gid in per_codice:
            return True
        n = noti.get(gid)
        if n and (n["stato"] in ("finished", "cancelled") or (n["data"] or "9999") > oggi_s):
            per_codice[gid] = n
            return True
        pp = pagina_partita(client, gid)
        if pp is None:
            return False
        gd = pp.get("initialGameData")
        if not gd:
            return False
        if str(gd.get("competition") or "").upper() == COMPETIZIONE and _n(gd.get("seasonId")) == anno:
            per_codice[gid] = partita(gd, camp, stagione)
        if gid not in per_codice or per_codice[gid]["stato"] != "finished":
            _PAGINE.pop(gid, None)               # la pagina serve solo per scaricare le partite finite
        return True                              # una partita c'è (anche se di un'altra competizione)

    numeri = sorted(int(x) for x in (*per_codice, *noti) if x.isdigit())
    if numeri:
        for i in range(numeri[0], numeri[-1] + 1):
            leggi(str(i))
        for passo, da in ((-1, numeri[0] - 1), (1, numeri[-1] + 1)):
            i, vuoti = da, 0
            while vuoti < _BUCO:
                vuoti = 0 if leggi(str(i)) else vuoti + 1
                i += passo
    out = list(per_codice.values())
    out.sort(key=lambda p: (p["data"] or "9999", p["ora"] or "", p["genius_id"]))
    return out


# ------------------------------------------------------------------ partita -> formato FIBA

_TIRO = {"JUMP_SHOT": "jumpshot", "LAYUP": "layup", "DUNK": "dunk", "TIP_IN": "tipinlayup",
         "ALLEY_OOP": "alleyoop", "HOOK_SHOT": "hookshot", "HOOK": "hookshot", "FADEAWAY": "fadeaway",
         "PULL_UP": "pullupjumpshot", "STEP_BACK": "stepbackjumpshot", "FLOATER": "floatingjumpshot"}
_PERSA = {"BAD_PASS": "badpass", "BALL_CONTROL": "ballhandling", "TRAVELING_VIOLATION": "travel",
          "BACKCOURT_VIOLATION": "backcourt", "OFF_COURT": "outofbounds", "OUT_OF_BOUNDS": "outofbounds",
          "THREE_SECONDS": "3sec", "TIMEOUT_3": "3sec", "FIVE_SECONDS": "5sec", "TIMEOUT_5": "5sec",
          "EIGHT_SECONDS": "8sec", "TIMEOUT_8": "8sec", "SHOT_CLOCK": "24sec", "TIMEOUT_24": "24sec",
          "DOUBLE_DRIBBLE": "doubledribble", "OFFENSIVE_GOALTENDING": "offensivegoaltending"}
_FALLO = (("OFFENSIVE", "offensive"), ("UNSPORTSMANLIKE", "unsportsmanlike"), ("TECHNICAL_FOUL", "technical"),
          ("TECHNICAL", "technical"), ("DISQUALIFICATION", "disqualifying"), ("DISQUALIFYING", "disqualifying"))


def _sec(gt: str | None) -> int:
    """«00:09:45» (tempo che resta nel periodo) -> secondi."""
    parti = [_n(x) for x in str(gt or "0").split(":")]
    sec = 0
    for p in parti:
        sec = sec * 60 + p
    return sec


def _lato(a: dict, casa: str) -> str | None:
    t = str(a.get("seasonTeamId") or "0")
    if t == "0":
        return None
    return "1" if t == casa else "2"


def _in_campo_a_inizio_periodo(azioni: list[dict], casa: str) -> dict[tuple[int, str], list[int]]:
    """Per ogni periodo e squadra, chi era in campo all'inizio secondo le azioni del periodo: chi agisce
    (o esce) prima di essere entrato. La lega non registra i cambi fatti tra un periodo e l'altro."""
    visti: dict[tuple[int, str], list[int]] = {}
    entrati: dict[tuple[int, str], set[int]] = {}
    for a in azioni:
        k = _lato(a, casa)
        if not k:
            continue
        q = _n(a.get("period")) or 1
        chiave = (q, k)
        v, e = visti.setdefault(chiave, []), entrati.setdefault(chiave, set())
        if a.get("type") == "SUBSTITUTION":
            fuori, dentro = _n(a.get("seasonPlayerId")), _n(a.get("assistingSeasonPlayerId"))
            if fuori and fuori not in e and fuori not in v:
                v.append(fuori)
            if dentro:
                e.add(dentro)
            continue
        for campo in ("seasonPlayerId", "assistingSeasonPlayerId"):
            p = _n(a.get(campo))
            if p and p not in e and p not in v:
                v.append(p)
    return {c: v[:5] for c, v in visti.items()}


def _entrati(azioni: list[dict], casa: str, q: int, k: str) -> set[int]:
    return {_n(a.get("assistingSeasonPlayerId")) for a in azioni
            if a.get("type") == "SUBSTITUTION" and _n(a.get("period")) == q and _lato(a, casa) == k}


def _giocatore(ps: dict) -> dict:
    sp = ps.get("seasonPlayer") or {}
    sec = _n(ps.get("secondsPlayed"))
    ro, rd = _n(ps.get("offensiveRebounds")), _n(ps.get("defensiveRebounds"))
    return {
        "firstName": sp.get("firstName") or "", "familyName": sp.get("lastName") or "",
        "shirtNumber": str(ps.get("shirtNumber") or sp.get("shirtNumber") or ""),
        "starter": int(bool(ps.get("isStartingFive"))), "photoS": sp.get("imageUrl"),
        "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(ps.get("points")),
        "sTwoPointersMade": _n(ps.get("twoPointShotsMade")),
        "sTwoPointersAttempted": _n(ps.get("twoPointShotsAttempted")),
        "sThreePointersMade": _n(ps.get("threePointShotsMade")),
        "sThreePointersAttempted": _n(ps.get("threePointShotsAttempted")),
        "sFreeThrowsMade": _n(ps.get("freeThrowsMade")), "sFreeThrowsAttempted": _n(ps.get("freeThrowsAttempted")),
        "sReboundsOffensive": ro, "sReboundsDefensive": rd, "sReboundsTotal": ro + rd,
        "sAssists": _n(ps.get("assists")), "sTurnovers": _n(ps.get("turnovers")), "sSteals": _n(ps.get("steals")),
        "sBlocks": _n(ps.get("blocks")), "sBlocksReceived": 0,
        "sFoulsPersonal": _n(ps.get("foulsCommitted")), "sFoulsOn": _n(ps.get("foulsReceived"))}


def _parziali(ris: dict) -> dict[tuple[int, str], int]:
    out = {}
    for q in range(1, 14):
        nome = f"Q{q}" if q <= 4 else f"OT{q - 4}"
        c, o = ris.get(f"homeTeam{nome}Score"), ris.get(f"guestTeam{nome}Score")
        if c is None or o is None:
            continue
        if q > 4 and not c and not o:
            continue
        out[(q, "1")], out[(q, "2")] = _n(c), _n(o)
    return out


def fiba(gd: dict, gs: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dai dati della pagina partita."""
    casa = str((gd.get("homeTeam") or {}).get("seasonTeamId") or (gs.get("homeTeam") or {}).get("id"))
    azioni = sorted(gs.get("actions") or [], key=lambda a: _n(a.get("orderId")))
    tm = {}
    for k, chiave, nome in (("1", "homeTeam", g["squadra_casa"]), ("2", "guestTeam", g["squadra_ospite"])):
        pl = {}
        for ps in (gs.get(chiave) or {}).get("playerStats") or []:
            pid = str((ps.get("seasonPlayer") or {}).get("id") or "")
            if pid:
                pl[pid] = _giocatore(ps)
        tm[k] = {"name": nome, "pl": pl, "shot": [], "score": None, "tot_sReboundsTeamOffensive": 0,
                 "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
    inizio = _in_campo_a_inizio_periodo(azioni, casa)
    in_campo = {k: [int(p) for p, x in tm[k]["pl"].items() if x["starter"]] for k in ("1", "2")}
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}
    iniziati: set[int] = set()
    fine_partita = False

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": _mmss(sec),
              "tno": int(k) if k else 0, "pno": _n(pno) if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        periodi[q] = list(punti)
        return ev

    def inizia(q, sec):
        if q in iniziati:
            return
        iniziati.add(q)
        if q == 1:
            evento(q, sec, None, 0, "game", "start")
        evento(q, sec, None, 0, "period", "start")
        if q == 1:
            return
        for k in ("1", "2"):                    # cambi fatti tra un periodo e l'altro
            nuovi = list(inizio.get((q, k), []))
            for p in in_campo[k]:
                if len(nuovi) >= 5:
                    break
                if p not in nuovi and (q, k) in inizio and p not in _entrati(azioni, casa, q, k):
                    nuovi.append(p)
            if len(nuovi) != 5:
                continue
            for p in in_campo[k]:
                if p not in nuovi:
                    evento(q, sec, k, p, "substitution", "out")
            for p in nuovi:
                if p not in in_campo[k]:
                    evento(q, sec, k, p, "substitution", "in")
            in_campo[k] = nuovi

    for a in azioni:
        tipo = a.get("type")
        q, sec = _n(a.get("period")) or 1, _sec(a.get("gameTime"))
        qual = set(a.get("qualifiers") or [])
        if tipo == "START":
            inizia(q, sec)
            continue
        if tipo == "END":
            inizia(q, sec)
            evento(q, 0, None, 0, "period", "end")
            continue
        k = _lato(a, casa)
        if not k:
            continue
        inizia(q, sec)
        p1, p2 = a.get("seasonPlayerId"), a.get("assistingSeasonPlayerId")
        if tipo in ("TWO_POINT_THROW", "THREE_POINT_THROW", "FREE_THROW"):
            az = {"TWO_POINT_THROW": "2pt", "THREE_POINT_THROW": "3pt", "FREE_THROW": "freethrow"}[tipo]
            ok = bool(a.get("isSuccessful"))
            if ok:
                punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
            if a.get("homeTeamPoints") is not None and a.get("guestTeamPoints") is not None:
                punti[:] = [_n(a["homeTeamPoints"]), _n(a["guestTeamPoints"])]    # il punteggio della lega
            sub = ""
            if az != "freethrow":
                sub = next((_TIRO[x] for x in a.get("qualifiers") or [] if x in _TIRO),
                           "jumpshot" if az == "3pt" else "")
            ev = evento(q, sec, k, p1, az, sub, ok)
            if az != "freethrow":
                c = a.get("coordinates") or {}
                pos = _sul_campo(c.get("x"), c.get("y"))
                if pos:
                    tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": pos[0], "y": pos[1]})
            if ok and _n(p2):
                evento(q, sec, k, p2, "assist")
        elif tipo == "FOUL":
            fallo = next((v for chiave, v in _FALLO if chiave in qual), "personal")
            if not _n(p1):
                evento(q, sec, k, 0, "foul", "coachtechnical" if fallo == "technical" else "benchtechnical")
            else:
                evento(q, sec, k, p1, "foul", fallo)
                if fallo == "offensive":           # il fallo in attacco è anche palla persa
                    evento(q, sec, k, p1, "turnover", "offensive")
        elif tipo == "RECEIVED_FOUL":
            evento(q, sec, k, p1, "foulon")
        elif tipo == "REBOUND":
            evento(q, sec, k, p1, "rebound", "offensive" if "OFFENSIVE" in qual else "defensive")
        elif tipo == "TEAM_REBOUND":
            off = "OFFENSIVE" in qual
            evento(q, sec, k, 0, "rebound", "offensive" if off else "defensive")
            tm[k]["tot_sReboundsTeam" + ("Offensive" if off else "Defensive")] += 1
        elif tipo == "TURN_OVER":
            evento(q, sec, k, p1, "turnover", next((_PERSA[x] for x in qual if x in _PERSA), "other"))
        elif tipo == "TEAM_TURN_OVER":
            evento(q, sec, k, 0, "turnover", next((_PERSA[x] for x in qual if x in _PERSA), "other"))
            tm[k]["tot_sTurnoversTeam"] += 1
        elif tipo == "STEAL":
            evento(q, sec, k, p1, "steal")
        elif tipo == "BLOCK":
            evento(q, sec, k, p1, "block")
        elif tipo == "TIME_OUT":
            evento(q, sec, k, 0, "timeout", "full")
        elif tipo == "SUBSTITUTION":
            fuori, dentro = _n(p1), _n(p2)
            if fuori not in in_campo[k] and dentro in in_campo[k]:
                fuori, dentro = dentro, fuori        # se la lega li scrive al contrario
            if fuori:
                evento(q, sec, k, fuori, "substitution", "out")
                in_campo[k] = [p for p in in_campo[k] if p != fuori]
            if dentro:
                evento(q, sec, k, dentro, "substitution", "in")
                in_campo[k] = [*(p for p in in_campo[k] if p != dentro), dentro]
    _falli_sul_tiro(pbp)
    ris = gd.get("result") or {}
    finita = stato(gd) == "finished"
    ufficiale = (_n(ris.get("homeTeamFinalScore")), _n(ris.get("guestTeamFinalScore"))) if finita else None
    if finita and pbp and not (pbp[-1]["actionType"] == "game" and pbp[-1]["subType"] == "end"):
        ult = pbp[-1]
        qq = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        if not (ult["actionType"] == "period" and ult["subType"] == "end"):
            evento(qq, 0, None, 0, "period", "end")
        evento(qq, 0, None, 0, "game", "end")
        fine_partita = True
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    prima = [0, 0]
    for q in sorted(periodi):
        fine = periodi[q]
        tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    for (q, k), v in _parziali(ris).items():
        tm[k][f"p{q}_score"] = v
    if ufficiale:
        tm["1"]["score"], tm["2"]["score"] = ufficiale
        con_azioni = {_n(a.get("period")) for a in azioni if _lato(a, casa)}
        scarto = max(abs(a - b) for a, b in zip(punti, ufficiale, strict=True))
        if scarto > _SCARTO_MAX or not {1, 2, 3, 4} <= con_azioni:
            log.warning("%s: cronaca incompleta (punti %s, ufficiali %s)", g.get("gameid"), punti,
                        list(ufficiale))
            for k in ("1", "2"):
                tm[k]["shot"] = []
            pbp = [{"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00", "tno": 0,
                    "pno": 0, "actionType": "game", "subType": "end", "s1": ufficiale[0],
                    "s2": ufficiale[1], "qualifier": []}]
    elif not fine_partita:
        pass                       # partita non finita: genius la salta
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("bbl")
def scarica(client, g: dict) -> dict | None:
    pp = pagina_partita(client, g["genius_id"])
    if not pp or not pp.get("initialGameData") or not pp.get("initialGameStats"):
        return None
    gd, gs = pp["initialGameData"], pp["initialGameStats"]
    if stato(gd) != "finished":
        _PAGINE.pop(str(g["genius_id"]), None)     # da rileggere quando sarà finita
    return fiba(gd, gs, g)
