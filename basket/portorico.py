"""Porto Rico, BSN (Baloncesto Superior Nacional), dall'API GraphQL del sito della lega.

Il sito bsnpr.com legge calendario, tabellini e cronaca (con le coordinate dei tiri) da
``/api/graphql``; la cronaca usa i tipi di azione del formato FIBA LiveStats. Le partite si
riconoscono dal codice del fornitore (``providerId``).

La BSN si gioca nell'anno solare (marzo-agosto): la stagione ASSIST 2026/27 è la BSN 2026, la
più recente prima dell'inizio della stagione europea.
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from . import genius as G
from .inghilterra import per_settimana
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

LEGA = "bsn"
API = "https://www.bsnpr.com/api/graphql"
# periodo delle partite della BSN di ogni stagione ASSIST
STAGIONI = {"x2627": ("2026-01-01", "2026-12-31"), "x2526": ("2025-01-01", "2025-12-31")}
ORA_LOCALE = ZoneInfo("America/Puerto_Rico")

_CALENDARIO = """query calendario($da: String!, $a: String!) {
  matches(fromDate: $da, toDate: $a) {
    providerId startAt status venue { name }
    homeTeam { code name score } visitorTeam { code name score }
  }
}"""
_SQUADRE = """query squadre($m: String!) {
  match(geniusMatchId: 0, providerMatchId: $m) {
    status homeTeam { providerId name score logoUrl } visitorTeam { providerId name score logoUrl }
  }
}"""
_RIGA = """player { providerId name shirtNumber playingPosition avatarUrl }
  boxscore { minutes points reboundsTotal offensiveRebounds assists threePointersMade
    threePointersAttempted twoPointersMade twoPointersAttempted freeThrowsMade freeThrowsAttempted
    foulsPersonal foulsDrawn steals blocks turnovers }"""
_CRONACA = """query cronaca($m: String!) {
  matchPlayByPlay(providerMatchId: $m) {
    period clock teamProviderId playerProviderId playerName eventType subType success
    homeScore visitorScore x y
  }
}"""
_PARTITA = """query partita($m: String!, $c: String!, $o: String!) {
  casa: matchPlayersBoxscore(geniusMatchId: 0, geniusTeamId: 0, providerMatchId: $m, providerTeamId: $c) { %s }
  ospite: matchPlayersBoxscore(geniusMatchId: 0, geniusTeamId: 0, providerMatchId: $m, providerTeamId: $o) { %s }
  matchPlayByPlay(providerMatchId: $m) {
    period clock teamProviderId playerProviderId playerName eventType subType success
    homeScore visitorScore x y
  }
}""".replace("%s", _RIGA)


def _chiedi(client, nome: str, query: str, variabili: dict) -> dict:
    r = client.post_json(API, {"operationName": nome, "variables": variabili, "query": query})
    r.raise_for_status()
    d = r.json()
    if d.get("errors"):
        raise ValueError(f"API BSN: {d['errors'][0].get('message')}")
    return d.get("data") or {}


def _n(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def _quando(testo: str | None) -> tuple[str | None, str | None]:
    """«2026-08-24 00:00:00+00:00» -> ("2026-08-23", "20:00"), ora di Porto Rico."""
    try:
        d = datetime.fromisoformat(str(testo)).astimezone(ORA_LOCALE)
    except (TypeError, ValueError):
        return None, None
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")


def calendario_da_elenco(partite: list[dict], campionato: str, stagione: str) -> list[dict]:
    """Le partite dell'API nel formato del calendario ASSIST (giornata = settimana)."""
    out = []
    for x in partite:
        casa, osp = x.get("homeTeam") or {}, x.get("visitorTeam") or {}
        if not x.get("providerId") or not casa.get("name") or not osp.get("name"):
            continue
        data, ora = _quando(x.get("startAt"))
        stato = str(x.get("status") or "").upper()
        finita = stato == "COMPLETE" and str(casa.get("score") or "").isdigit() and str(osp.get("score") or "").isdigit()
        punti = {"punti_casa": int(casa["score"]), "punti_ospite": int(osp["score"])} if finita else {}
        r = G.partita(LEGA, campionato, stagione, x["providerId"], 0, data, ora, casa["name"], osp["name"],
                      stato="finished" if finita else "cancelled" if "CANCEL" in stato
                      else "postponed" if "POSTPON" in stato else "ready",
                      palazzetto=(x.get("venue") or {}).get("name"), **punti)
        r["url"] = f"https://www.bsnpr.com/juegos/{x['providerId']}"
        out.append(r)
    return per_settimana(out)


@G.calendario("bsn")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    periodo = STAGIONI.get(stagione)
    if not periodo:
        return []
    d = _chiedi(client, "calendario", _CALENDARIO, {"da": periodo[0], "a": periodo[1]})
    return calendario_da_elenco(d.get("matches") or [], scheda["codice"], stagione)


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _sec(clock: str | None) -> int:
    """«9:43» -> 583 secondi al termine del periodo."""
    m, _, s = str(clock or "0:00").partition(":")
    return _n(m) * 60 + _n(s)


def _giocatore(r: dict, nomi: dict) -> dict:
    p, s = r.get("player") or {}, r.get("boxscore") or {}
    nome = nomi.get(p.get("providerId")) or str(p.get("name") or "").strip()
    nome_proprio, _, cognome = nome.partition(" ")
    m2, a2 = _n(s.get("twoPointersMade")), _n(s.get("twoPointersAttempted"))
    m3, a3 = _n(s.get("threePointersMade")), _n(s.get("threePointersAttempted"))
    ml, al = _n(s.get("freeThrowsMade")), _n(s.get("freeThrowsAttempted"))
    minuti = float(s.get("minutes") or 0)
    sec = round(minuti * 60)
    rt, ro = _n(s.get("reboundsTotal")), _n(s.get("offensiveRebounds"))
    return {"firstName": nome_proprio if cognome else "", "familyName": cognome or nome,
            "shirtNumber": str(p.get("shirtNumber") or ""), "starter": 0,
            "playingPosition": p.get("playingPosition") or "", "photoS": p.get("avatarUrl") or None,
            "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(s.get("points")) or 2 * m2 + 3 * m3 + ml,
            "sTwoPointersMade": m2, "sTwoPointersAttempted": a2, "sThreePointersMade": m3,
            "sThreePointersAttempted": a3, "sFreeThrowsMade": ml, "sFreeThrowsAttempted": al,
            "sReboundsOffensive": ro, "sReboundsDefensive": rt - ro, "sReboundsTotal": rt,
            "sAssists": _n(s.get("assists")), "sSteals": _n(s.get("steals")), "sBlocks": _n(s.get("blocks")),
            "sBlocksReceived": 0, "sTurnovers": _n(s.get("turnovers")), "sFoulsPersonal": _n(s.get("foulsPersonal")),
            "sFoulsOn": 0, "assistId": G.giocatore_id(LEGA, f"id{p.get('providerId')}", "")}


def _dalla_cronaca(pid: str, nome: str, cronaca: list[dict]) -> dict:
    """La riga di tabellino di un giocatore che l'API non dà (capita): statistiche e minuti dalla
    cronaca (in campo a inizio periodo se la sua prima azione del periodo non è un'entrata)."""
    s = {k: 0 for k in ("points", "reboundsTotal", "offensiveRebounds", "assists", "twoPointersMade",
                        "twoPointersAttempted", "threePointersMade", "threePointersAttempted", "freeThrowsMade",
                        "freeThrowsAttempted", "foulsPersonal", "foulsDrawn", "steals", "blocks", "turnovers")}
    secondi, dentro_da, periodo = 0, None, None
    for e in cronaca:
        q = _n(e.get("period"))
        if q != periodo:                                  # periodo nuovo: si chiude il precedente
            if dentro_da is not None:
                secondi += dentro_da
            periodo, dentro_da = q, None
            primo = next((x for x in cronaca if _n(x.get("period")) == q and x.get("playerProviderId") == pid), None)
            if primo and not (primo.get("eventType") == "substitution" and primo.get("subType") == "in"):
                dentro_da = 600 if q <= 4 else 300
        if e.get("playerProviderId") != pid:
            continue
        tipo, sub, ok = e.get("eventType"), e.get("subType"), bool(e.get("success"))
        t = _sec(e.get("clock"))
        if tipo == "substitution":
            if sub == "in" and dentro_da is None:
                dentro_da = t
            elif sub == "out" and dentro_da is not None:
                secondi += dentro_da - t
                dentro_da = None
        elif tipo in ("2pt", "3pt"):
            pre = "twoPointers" if tipo == "2pt" else "threePointers"
            s[pre + "Attempted"] += 1
            if ok:
                s[pre + "Made"] += 1
                s["points"] += 2 if tipo == "2pt" else 3
        elif tipo == "freeThrow":
            s["freeThrowsAttempted"] += 1
            if ok:
                s["freeThrowsMade"] += 1
                s["points"] += 1
        elif tipo == "rebound":
            s["reboundsTotal"] += 1
            s["offensiveRebounds"] += sub == "offensive"
        elif tipo == "foul":
            s["foulsDrawn" if sub == "drawn" else "foulsPersonal"] += 1
        elif tipo in ("assist", "steal", "block", "turnover"):
            s[{"assist": "assists", "steal": "steals", "block": "blocks", "turnover": "turnovers"}[tipo]] += 1
    if dentro_da is not None:
        secondi += dentro_da
    return {"player": {"providerId": pid, "name": nome}, "boxscore": s | {"minutes": secondi / 60}}


def _gioca(r: dict) -> bool:
    s = r.get("boxscore") or {}
    return float(s.get("minutes") or 0) > 0 or any(_n(s.get(k)) for k in ("points", "reboundsTotal", "foulsPersonal"))


_FALLI = {"personal": "personal", "offensive": "offensive", "unsportsmanlike": "unsportsmanlike",
          "flagrant": "unsportsmanlike", "technical": "technical", "disqualifying": "disqualifying"}


def fiba(squadre: dict, dati: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) da tabellini e cronaca dell'API."""
    lati = {(squadre.get("homeTeam") or {}).get("providerId"): "1",
            (squadre.get("visitorTeam") or {}).get("providerId"): "2"}
    cronaca = dati.get("matchPlayByPlay") or []
    nomi = {e.get("playerProviderId"): str(e.get("playerName") or "").strip()
            for e in cronaca if e.get("playerProviderId") and e.get("playerName")}
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    numeri: dict[str, int] = {}
    for chiave, k in (("casa", "1"), ("ospite", "2")):
        righe = list(dati.get(chiave) or [])
        nel_tabellino = {(r.get("player") or {}).get("providerId") for r in righe}
        squadra = next((c for c, lato in lati.items() if lato == k), None)
        mancanti = {e["playerProviderId"]: nomi.get(e["playerProviderId"], "") for e in cronaca
                    if e.get("teamProviderId") == squadra and e.get("playerProviderId")
                    and e["playerProviderId"] not in nel_tabellino}
        for pid, nome in mancanti.items():
            log.info("%s: %s non è nel tabellino, righe dalla cronaca", g.get("genius_id"), nome)
            righe.append(_dalla_cronaca(pid, nome, cronaca))
        for r in righe:
            pid = (r.get("player") or {}).get("providerId")
            if pid and _gioca(r) and pid not in numeri:
                numeri[pid] = len(numeri) + 1
                tm[k]["pl"][str(numeri[pid])] = _giocatore(r, nomi)
    # titolari: chi agisce o esce nel primo periodo prima di essere entrato
    for k in ("1", "2"):
        visti, entrati = [], set()
        for e in cronaca:
            if _n(e.get("period")) != 1:
                break
            pno = numeri.get(e.get("playerProviderId"))
            if lati.get(e.get("teamProviderId")) != k or not pno or str(pno) not in tm[k]["pl"]:
                continue
            if e.get("eventType") == "substitution" and e.get("subType") == "in":
                entrati.add(pno)
            elif pno not in entrati and pno not in visti:
                visti.append(pno)
        for pno in visti[:5]:
            tm[k]["pl"][str(pno)]["starter"] = 1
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

    for e in cronaca:
        tipo, sub = e.get("eventType"), e.get("subType") or ""
        q = _n(e.get("period")) or 1
        sec = _sec(e.get("clock"))
        if tipo == "period":
            if sub == "start" and q == 1:
                evento(q, sec, None, 0, "game", "start")
            evento(q, sec, None, 0, "period", "start" if sub == "start" else "end")
            continue
        k = lati.get(e.get("teamProviderId"))
        if not k:
            continue
        pno = numeri.get(e.get("playerProviderId"), 0)
        if pno and str(pno) not in tm[k]["pl"]:
            pno = 0
        if tipo in ("2pt", "3pt", "freeThrow"):
            ok = bool(e.get("success"))
            az = "freethrow" if tipo == "freeThrow" else tipo
            if ok:
                punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
                if isinstance(e.get("homeScore"), int) and isinstance(e.get("visitorScore"), int):
                    punti[:] = [e["homeScore"], e["visitorScore"]]          # il punteggio della lega
            ev = evento(q, sec, k, pno, az, sub.lower(), ok)
            if az != "freethrow" and e.get("x") is not None:
                x, y = float(e["x"]), float(e.get("y") if e.get("y") is not None else 50)
                if x > 50:                                                  # canestro a sinistra, come FIBA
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
    _falli_sul_tiro(pbp)
    if pbp and g.get("stato") == "finished":
        ult = pbp[-1]
        evento(ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0), 0, None, 0, "game", "end")
    for k, chiave in (("1", "homeTeam"), ("2", "visitorTeam")):
        ufficiale = (squadre.get(chiave) or {}).get("score")
        tm[k]["score"] = _n(ufficiale) if str(ufficiale or "").isdigit() else punti[int(k) - 1]
    for q, p in periodi.items():                                   # punteggio a fine periodo
        for k in ("1", "2"):
            tm[k][f"p{q}_score"] = p[int(k) - 1] - sum(tm[k].get(f"p{i}_score", 0) for i in range(1, q))
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("bsn")
def scarica(client, g: dict) -> dict | None:
    if g.get("stato") != "finished":
        raise ValueError("partita non ancora finita")
    squadre = _chiedi(client, "squadre", _SQUADRE, {"m": g["genius_id"]}).get("match") or {}
    c, o = (squadre.get("homeTeam") or {}).get("providerId"), (squadre.get("visitorTeam") or {}).get("providerId")
    if not c or not o:
        return None
    try:
        dati = _chiedi(client, "partita", _PARTITA, {"m": g["genius_id"], "c": c, "o": o})
    except ValueError as exc:
        if "box score" not in str(exc):
            raise
        # partita senza tabellini nell'API: tutte le righe dalla cronaca
        dati = _chiedi(client, "cronaca", _CRONACA, {"m": g["genius_id"]})
    if not dati.get("matchPlayByPlay"):
        return None
    out = fiba(squadre, dati, g)
    if not all(out["tm"][k]["pl"] for k in ("1", "2")):
        return None                                  # cronaca con una squadra che non si riconosce
    out["loghi"] = {G.squadra_id(LEGA, g["squadra_casa"]): (squadre.get("homeTeam") or {}).get("logoUrl"),
                    G.squadra_id(LEGA, g["squadra_ospite"]): (squadre.get("visitorTeam") or {}).get("logoUrl")}
    return out
