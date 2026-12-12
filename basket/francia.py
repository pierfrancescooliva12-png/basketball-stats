"""Francia, LNB Betclic Élite, dal servizio statistiche della lega (Sportradar, widget «Atrium»).

Il sito della lega (lnb.fr) mostra calendario e partite con i widget di Sportradar, che leggono un
servizio pubblico (``embed-api.eui.connect.sportradar.com``):

- ``fixtures?seasonId=<stagione>`` le partite da giocare, ``&sub=RESULTS`` quelle giocate, con
  giornata («Round: 11»), data, squadre, risultato e palazzetto;
- ``fixture_detail?fixtureId=<partita>`` il tabellino di ogni giocatore;
- ``fixture_detail?fixtureId=<partita>&sub=pbp`` la cronaca: ogni azione con giocatore, squadra,
  tempo che resta, punteggio e, per i tiri, il tipo e la posizione sul campo.

Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` come le altre leghe.
"""
from __future__ import annotations

import logging
import re

from . import genius as G
from .inghilterra import per_settimana
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

LEGA = "lnb"
API = "https://embed-api.eui.connect.sportradar.com/v1/embed/12/"
# Lo stesso servizio serve altre leghe, ognuna con il suo codice sito: Austria (Superliga 260,
# Superliga femminile 261, Zweite Liga 262) e Finlandia (Korisliiga, Naisten Korisliiga e
# I-divisioona A, sito 322, con il codice della stagione). Senza codice della stagione il servizio dà quella in corso.
# Bulgaria (NBL, sito 311), Montenegro (CKL, sito 326) e Lettonia (LBL2, sito 120) allo stesso modo.
SITI = {"atsl": 260, "atslf": 261, "atb2l": 262, "fikl": 322, "fiklf": 322, "fi1a": 322,
        "bgnbl": 311, "mneckl": 326, "lvlbl2": 120}
# codici delle squadre: dentro la lega (la seconda serie ha le stesse squadre di chi sale e scende)
LEGHE = {"atsl": "aut", "atslf": "autf", "atb2l": "aut", "fikl": "fin", "fiklf": "finf", "fi1a": "fin",
         "bgnbl": "bul", "mneckl": "mne", "lvlbl2": "lva"}
CORRENTE = {"atsl": "x2627", "atslf": "x2627", "atb2l": "x2627"}
SITI_WEB = {"atsl": "https://www.basketballaustria.at/index.html?bewerb=260",
            "atslf": "https://www.basketballaustria.at/index.html?bewerb=261",
            "atb2l": "https://www.basketballaustria.at/index.html?bewerb=262",
            "fikl": "https://basket.fi/sarjat/sarjat/korisliiga/",
            "fiklf": "https://basket.fi/sarjat/sarjat/naisten-korisliiga/",
            "fi1a": "https://basket.fi/sarjat/sarjat/miesten-i-divisioona-a/",
            "bgnbl": "https://basketball.bg/", "mneckl": "https://www.kscg.me/", "lvlbl2": "https://www.basket.lv/"}


def _api(campionato: str) -> str:
    sito = SITI.get(campionato)
    return f"https://embed-api.eui.connect.sportradar.com/v1/embed/{sito}/" if sito else API


def _locale(campionato: str) -> str:
    return "en" if campionato in SITI else "fr"


# codice della stagione nel servizio, per campionato (Betclic Élite, Élite 2) e stagione
STAGIONI = {
    "lnb": {"x2627": "4e3b2f66-6a4c-11f1-a5ad-25baed35874f", "x2526": "df310a05-51ad-11f0-bd89-c735508e1e09"},
    "lnb2": {"x2627": "95e6448b-6a4c-11f1-a9a9-4739aa510fe1"},
    "fikl": {"x2627": "12a43729-9bb6-11f1-9fef-97a68955b80f"},
    "fiklf": {"x2627": "d8401af6-a1ed-11f1-9649-4f3837a57c22"},
    "fi1a": {"x2627": "85b95a62-a1ef-11f1-9388-bf40fc38c4ea"},
    "bgnbl": {"x2627": "82efe64f-b74a-11f1-8cb6-256d030dc581"},
    "mneckl": {"x2627": "8482b83b-cbc3-11f1-81b8-e328f766bb53"},
    "lvlbl2": {"x2627": "a60432f8-9a2b-11f1-b5e1-d9d221ebbf47"},
}
PAGINE = {"lnb": "elite", "lnb2": "elite-2"}


def _n(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _sec(t: str | None) -> int:
    """«PT9M46S» -> 586 secondi."""
    m = re.match(r"PT(?:(\d+)M)?(?:(\d+)(?:\.\d+)?S)?", t or "")
    return (_n(m.group(1)) * 60 + _n(m.group(2))) if m else 0


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _giornata(testo: str | None) -> int:
    m = re.search(r"(\d+)", testo or "")
    return int(m.group(1)) if m else 0


def calendario_da_elenco(partite: list[dict], campionato: str, stagione: str) -> list[dict]:
    """Le partite dell'elenco del servizio nel formato del calendario ASSIST."""
    lega = LEGHE.get(campionato, LEGA)
    out = []
    for x in partite:
        squadre = {c.get("isHome"): c for c in x.get("competitors") or []}
        casa, ospite = squadre.get(True), squadre.get(False)
        if not x.get("fixtureId") or not casa or not ospite:
            continue
        quando = x.get("startTimeLocal") or ""
        stato = (x.get("status") or {}).get("value")
        finita = stato == "CONFIRMED"
        punti = {}
        if finita and str(casa.get("score") or "").isdigit() and str(ospite.get("score") or "").isdigit():
            punti = {"punti_casa": int(casa["score"]), "punti_ospite": int(ospite["score"])}
        r = G.partita(lega, campionato, stagione, x["fixtureId"], _giornata(x.get("round")),
                      quando[:10] or None, quando[11:16] or None, casa["name"], ospite["name"],
                      stato="finished" if finita else "ready", palazzetto=x.get("venue"),
                      loghi={G.squadra_id(lega, casa["name"]): casa.get("logo"),
                             G.squadra_id(lega, ospite["name"]): ospite.get("logo")}, **punti)
        r["url"] = SITI_WEB.get(campionato) or \
            f"https://www.lnb.fr/{PAGINE.get(campionato, 'elite')}/game-center?fixtureId={x['fixtureId']}"
        out.append(r)
    return out


@G.calendario("lnb")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    camp = scheda["codice"]
    sid = STAGIONI.get(camp, {}).get(stagione)
    if sid:
        filtro = f"seasonId={sid}&"
    elif CORRENTE.get(camp) == stagione:
        filtro = ""                                   # la stagione in corso
    else:
        return []
    viste: dict[str, dict] = {}
    for sub in ("", "&sub=RESULTS"):
        r = client.get(f"{_api(camp)}fixtures?{filtro}locale={_locale(camp)}{sub}")
        r.raise_for_status()
        for x in (r.json().get("data") or {}).get("fixtures") or []:
            viste[x.get("fixtureId")] = x
    partite = calendario_da_elenco(list(viste.values()), scheda["codice"], stagione)
    if partite and not any(g["giornata"] for g in partite):
        partite = per_settimana(partite)             # il servizio non dà la giornata (Lettonia)
    return partite


def _durata(t: str | None) -> str:
    sec = _sec(t)
    return f"{sec // 60}:{sec % 60:02d}"


def _giocatore(r: dict) -> dict:
    s = r.get("statistics") or {}
    m2, a2 = _n(s.get("pointsTwoMade")), _n(s.get("pointsTwoAttempted"))
    m3, a3 = _n(s.get("pointsThreeMade")), _n(s.get("pointsThreeAttempted"))
    ml, al = _n(s.get("freeThrowsMade")), _n(s.get("freeThrowsAttempted"))
    nome = str(r.get("personName") or "").strip()
    nome_proprio, _, cognome = nome.partition(" ")
    return {"firstName": nome_proprio if cognome else "", "familyName": cognome or nome,
            "shirtNumber": str(r.get("bib") or ""), "starter": int(bool(r.get("starter"))),
            "playingPosition": r.get("position") or "", "photoS": r.get("personImage") or None,
            "sMinutes": _durata(s.get("minutes")), "sPoints": _n(s.get("points")) or 2 * m2 + 3 * m3 + ml,
            "sTwoPointersMade": m2, "sTwoPointersAttempted": a2, "sThreePointersMade": m3,
            "sThreePointersAttempted": a3, "sFreeThrowsMade": ml, "sFreeThrowsAttempted": al,
            "sReboundsOffensive": _n(s.get("reboundsOffensive")), "sReboundsDefensive": _n(s.get("reboundsDefensive")),
            "sReboundsTotal": _n(s.get("rebounds")), "sAssists": _n(s.get("assists")), "sSteals": _n(s.get("steals")),
            "sBlocks": _n(s.get("blocks")), "sBlocksReceived": _n(s.get("blocksReceived")),
            "sTurnovers": _n(s.get("turnovers")), "sFoulsPersonal": _n(s.get("foulsTotal")), "sFoulsOn": 0,
            "assistId": G.giocatore_id(LEGA, f"id{r.get('personId')}", "")}


_FALLI = {"personal": "personal", "offensive": "offensive", "flagrant": "unsportsmanlike",
          "unsportsmanlike": "unsportsmanlike", "disruptive": "unsportsmanlike", "technical": "technical",
          "disqualifying": "disqualifying"}


def _periodi(cronaca: dict) -> list[tuple[int, dict]]:
    """I periodi in ordine, numerati 1-4 e poi 5, 6, … per i supplementari (il servizio li chiama
    11, 12, …)."""
    out, supplementari = [], 0
    for p in sorted(cronaca.get("periodData") or [], key=lambda p: _n(p.get("periodId"))):
        pid = _n(p.get("periodId")) or 1
        if p.get("isOvertime") or pid > 4:
            supplementari += 1
            out.append((4 + supplementari, p))
        else:
            out.append((pid, p))
    return out


def _titolari(tm: dict, numeri: dict, lati: dict, cronaca: dict) -> None:
    """Se per una squadra i titolari del tabellino non sono cinque (capita che la fonte registri due
    volte lo stesso giocatore), li ricava dalla cronaca: chi agisce o esce nel primo periodo prima di
    essere entrato."""
    for k in ("1", "2"):
        if sum(x["starter"] for x in tm[k]["pl"].values()) == 5:
            continue
        visti, entrati = [], set()
        primo = next((p for q, p in _periodi(cronaca) if q == 1), {})
        for e in primo.get("events") or []:
            pno = numeri.get(e.get("personId"))
            if lati.get(e.get("entityId")) != k or not pno or str(pno) not in tm[k]["pl"]:
                continue
            if e.get("eventType") == "substitution" and e.get("eventSubType") == "in":
                entrati.add(pno)
            elif pno not in entrati and pno not in visti:
                visti.append(pno)
        if len(visti) >= 5:
            for pno, x in tm[k]["pl"].items():
                x["starter"] = int(int(pno) in visti[:5])


def fiba(dettaglio: dict, cronaca: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) da tabellino e cronaca del servizio."""
    fx = dettaglio.get("fixture") or cronaca.get("fixture") or {}
    lati = {c.get("entityId"): ("1" if c.get("isHome") else "2") for c in fx.get("competitors") or []}
    base = ((dettaglio.get("statistics") or {}).get("data") or {}).get("base") or {}
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    numeri: dict[str, int] = {}
    in_cronaca = {e.get("personId") for p in cronaca.get("periodData") or [] for e in p.get("events") or []}
    for lato, k in (("home", "1"), ("away", "2")):
        righe = [r for gruppo in (base.get(lato) or {}).get("persons") or [] for r in gruppo.get("rows") or []
                 if r.get("personId") and r.get("participated")]
        # la fonte a volte registra due volte lo stesso giocatore (stesso numero, statistiche uguali):
        # resta quello che compare nella cronaca
        maglie: dict[str, list[dict]] = {}
        for r in righe:
            maglie.setdefault(str(r.get("bib") or ""), []).append(r)
        doppi = {id(r) for b, rr in maglie.items() if b and len(rr) > 1 and any(x["personId"] in in_cronaca for x in rr)
                 for r in rr if r["personId"] not in in_cronaca}
        for r in righe:
            if id(r) in doppi:
                continue
            numeri[r["personId"]] = len(numeri) + 1
            tm[k]["pl"][str(numeri[r["personId"]])] = _giocatore(r)
    _titolari(tm, numeri, lati, cronaca)
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": _mmss(sec),
              "tno": int(k) if k else 0, "pno": pno if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        periodi[q] = list(punti)
        return ev

    periodi_cronaca = _periodi(cronaca)
    for q, p in periodi_cronaca:
        durata = 600 if q <= 4 else 300
        if q == 1:
            evento(q, durata, None, 0, "game", "start")
        evento(q, durata, None, 0, "period", "start")
        for e in p.get("events") or []:
            tipo, sub = e.get("eventType"), e.get("eventSubType") or ""
            k = lati.get(e.get("entityId"))
            if not k:
                continue
            sec = _sec(e.get("clock"))
            pno = numeri.get(e.get("personId"), 0)
            if pno and str(pno) not in tm[k]["pl"]:
                pno = 0
            sc = e.get("scores") or {}
            if tipo in ("2pt", "3pt", "freeThrow"):
                ok = bool(e.get("success"))
                az = "freethrow" if tipo == "freeThrow" else tipo
                if ok:
                    punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
                    nuovi = [sc.get(c) for c in sorted(lati, key=lati.get)]
                    if all(isinstance(v, int) for v in nuovi):
                        punti[:] = nuovi                                   # il punteggio della lega
                ev = evento(q, sec, k, pno, az, sub.lower(), ok)
                if az != "freethrow" and e.get("x") is not None:
                    x, y = float(e["x"]), float(e.get("y") if e.get("y") is not None else 50)
                    if x > 50:                                             # canestro a sinistra, come FIBA
                        x, y = 100 - x, 100 - y
                    tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": round(x, 2), "y": round(y, 2)})
            elif tipo == "assist":
                evento(q, sec, k, pno, "assist")
            elif tipo == "rebound":
                off = sub == "offensive"
                evento(q, sec, k, pno, "rebound", "offensive" if off else "defensive")
                if not pno:
                    tm[k]["tot_sReboundsTeam" + ("Offensive" if off else "Defensive")] += 1
            elif tipo == "foul":
                if sub == "drawn":
                    evento(q, sec, k, pno, "foulon")
                    if pno:
                        tm[k]["pl"][str(pno)]["sFoulsOn"] += 1
                elif pno:
                    evento(q, sec, k, pno, "foul", _FALLI.get(sub, "personal"))
                else:
                    evento(q, sec, k, 0, "foul", "coachtechnical" if sub == "technical" else "benchtechnical")
            elif tipo == "turnover":
                evento(q, sec, k, pno, "turnover", sub.lower() or "other")
                if not pno:
                    tm[k]["tot_sTurnoversTeam"] += 1
            elif tipo == "steal":
                evento(q, sec, k, pno, "steal")
            elif tipo == "block":
                evento(q, sec, k, pno, "block")
            elif tipo == "timeOut":
                evento(q, sec, k, 0, "timeout", "full")
            elif tipo == "substitution" and pno and sub in ("in", "out"):
                evento(q, sec, k, pno, "substitution", sub)
        evento(q, 0, None, 0, "period", "end")
    _falli_sul_tiro(pbp)
    if pbp and (fx.get("status") == "CONFIRMED" or g.get("stato") == "finished"):
        ult = pbp[-1]
        evento(ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0), 0, None, 0, "game", "end")
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    for q, p in periodi_cronaca:                               # i parziali ufficiali
        ts = p.get("teamScore") or {}
        for c, k in lati.items():
            if q and isinstance(ts.get(c), int):
                tm[k][f"p{q}_score"] = ts[c]
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("lnb")
def scarica(client, g: dict) -> dict | None:
    if g.get("stato") != "finished":
        # partita di oggi non ancora confermata dal servizio: si riprende all'aggiornamento successivo
        raise ValueError("partita non ancora finita")
    parti = []
    for sub in ("", "&sub=pbp"):
        r = client.get(f"{_api(g['campionato'])}fixture_detail?fixtureId={g['genius_id']}"
                       f"&locale={_locale(g['campionato'])}{sub}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        parti.append(r.json().get("data") or {})
    if not (parti[1].get("periodData") or []):
        return None
    return fiba(parti[0], parti[1], g)
