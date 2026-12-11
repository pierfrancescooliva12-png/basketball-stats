"""NCAA Division I (Stati Uniti), dal servizio pubblico delle statistiche di ESPN.

Le squadre sono più di 360: ogni conference è un campionato ASSIST (es. ``ncaam_acc``) che contiene
tutte le partite delle sue squadre, anche quelle fuori conference, così ogni squadra ha l'intera
stagione nel suo campionato. Una partita tra squadre di due conference sta in entrambi i campionati
(stessa partita ESPN, due codici): nel campionato che non è il suo una squadra è «ospite» (tabella
``iscritte``) e non entra in classifiche, medie e graduatorie.

Dal servizio (``site.api.espn.com``):

- ``scoreboard?dates=<anno>&groups=<conference>`` le partite di un anno solare delle squadre di una
  conference, con stato, risultato, palazzetto e la conference di ogni squadra;
- ``summary?event=<partita>`` il tabellino e la cronaca: ogni azione con tipo, testo, giocatori,
  orologio, punteggio e, per i tiri, la posizione (in piedi, su metà campo).

La partita si converte nel formato del file FIBA, come per le altre leghe. La maschile si gioca in
due tempi da 20 minuti: ogni tempo è diviso in due periodi da 10, così la partita ha i quattro
periodi delle altre leghe (i supplementari restano da 5 minuti). Date e ore sono quelle della costa
est degli Stati Uniti.
"""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config
from . import genius as G
from .inghilterra import per_settimana
from .plk import _falli_sul_tiro

SPORT = {"ncaam": "mens-college-basketball", "ncaaw": "womens-college-basketball"}
BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}"
PAGINA = "https://www.espn.com/{sport}/game/_/gameId/{id}"
EST = ZoneInfo("America/New_York")
CACHE = config.ROOT / ".cache" / "ncaa"
STATI = {"STATUS_FINAL": "finished", "STATUS_POSTPONED": "postponed", "STATUS_CANCELED": "cancelled",
         "STATUS_FORFEIT": "cancelled"}
_SCARTO_MAX = 3            # punti di differenza tra cronaca e risultato oltre cui la cronaca si scarta
_TOLLERANZA_MIN = 1.5      # i minuti del tabellino sono arrotondati all'intero: mezzo minuto in più
_METRO = 0.3048            # un piede

# tipi di azione di ESPN (gli altri si riconoscono dal testo)
TIRO_LIBERO, RIMB_DIF, RIMB_OFF, RIMB_MORTO, RECUPERO, STOPPATA, CAMBIO, FINE = (
    "540", "587", "586", "449", "607", "618", "584", "402")
# tipo di tiro dal testo dell'azione, dal più specifico
_TIRI = (("alley oop", "alleyoop"), ("tip in dunk", "tipindunk"), ("tip dunk", "tipindunk"),
         ("tip in", "tipinlayup"), ("tip shot", "tipinlayup"), ("dunk", "dunk"),
         ("driving layup", "drivinglayup"), ("reverse layup", "reverselayup"),
         ("finger roll", "layup"), ("layup", "layup"), ("hook", "hookshot"),
         ("step back", "stepbackjumpshot"), ("pullup", "pullupjumpshot"), ("pull up", "pullupjumpshot"),
         ("turnaround", "turnaroundjumpshot"), ("fadeaway", "fadeaway"), ("fade away", "fadeaway"),
         ("floating", "floatingjumpshot"), ("floater", "floatingjumpshot"))
_PERSE = (("bad pass", "badpass"), ("traveling", "travel"), ("lost ball", "ballhandling"),
          ("double dribble", "doubledribble"), ("offensive foul", "offensive"), ("charge", "offensive"),
          ("shot clock", "24sec"), ("out of bounds", "outofbounds"), ("3 second", "3sec"),
          ("5 second", "5sec"), ("10 second", "8sec"), ("backcourt", "backcourt"),
          ("back court", "backcourt"))


def anno(stagione: str) -> int:
    """La stagione di ESPN è l'anno in cui finisce: x2627 -> 2027."""
    return 2000 + int(stagione[3:5])


def _campionato(lega: str, gruppo) -> str | None:
    """Il campionato ASSIST di una conference di ESPN (None se non è tra quelle in piattaforma)."""
    for codice, scheda in config.CAMPIONATI_GENIUS.items():
        if scheda.get("lega") == lega and str(scheda.get("gruppo")) == str(gruppo or ""):
            return codice
    return None


def _intero(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def calendario_da_eventi(eventi: list[dict], scheda: dict, stagione: str) -> tuple[list[dict], set[int]]:
    """(righe di calendario, squadre iscritte alla conference) dalle partite di ESPN."""
    lega, camp = scheda["lega"], scheda["codice"]
    righe, iscritte = [], set()
    for e in eventi:
        gara = (e.get("competitions") or [{}])[0]
        lati = {c.get("homeAway"): c for c in gara.get("competitors") or []}
        casa, ospite = lati.get("home"), lati.get("away")
        if not casa or not ospite:
            continue
        nomi = [(c.get("team") or {}).get("displayName") or "" for c in (casa, ospite)]
        if not all(nomi) or "TBD" in nomi:                 # tabellone non ancora definito
            continue
        quando = None
        if e.get("date"):
            quando = datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(EST)
        stato = STATI.get(((e.get("status") or {}).get("type") or {}).get("name"), "ready")
        punti = {}
        if stato == "finished":
            punti = {"punti_casa": _intero(casa.get("score")), "punti_ospite": _intero(ospite.get("score"))}
        ids = [G.squadra_id(lega, n) for n in nomi]
        r = G.partita(lega, camp, stagione, e["id"], 0, quando.strftime("%Y-%m-%d") if quando else None,
                      quando.strftime("%H:%M") if quando else None, nomi[0], nomi[1], stato=stato,
                      palazzetto=(gara.get("venue") or {}).get("fullName"),
                      loghi={i: (c.get("team") or {}).get("logo") for i, c in zip(ids, (casa, ospite), strict=True)},
                      **punti)
        r["url"] = PAGINA.format(sport=SPORT[lega], id=e["id"])
        # ogni squadra resta legata alla sua conference, anche quando gioca in casa di un'altra
        for lato, c, i in (("casa", casa, ids[0]), ("ospite", ospite, ids[1])):
            suo = _campionato(lega, (c.get("team") or {}).get("conferenceId"))
            r[f"campionato_{lato}"] = suo or camp
            if suo == camp:
                iscritte.add(i)
        righe.append(r)
    return per_settimana(righe), iscritte


@G.calendario("ncaa")
def calendario(client, scheda: dict, stagione: str, conn=None) -> list[dict]:
    a = anno(stagione)
    eventi = {}
    for solare in (a - 1, a):                    # la stagione va da novembre ad aprile
        r = client.get(BASE.format(sport=SPORT[scheda["lega"]]) + "/scoreboard",
                       params={"dates": solare, "groups": scheda["gruppo"], "limit": 1000})
        r.raise_for_status()
        for e in r.json().get("events") or []:
            s = e.get("season") or {}
            if s.get("year") == a and s.get("type") in (2, 3):
                eventi[e["id"]] = e
    righe, iscritte = calendario_da_eventi(list(eventi.values()), scheda, stagione)
    if conn is not None and iscritte:
        from . import db
        db.salva_iscritte(conn, scheda["codice"], stagione, iscritte)
    return righe


def _coppia(v) -> tuple[int, int]:
    """«5-12» -> (5, 12)."""
    a, _, b = str(v or "0-0").partition("-")
    return _intero(a), _intero(b)


def _giocatore(a: dict, v: dict, lega: str) -> dict:
    atleta = a.get("athlete") or {}
    nome, _, cognome = (atleta.get("displayName") or "").strip().partition(" ")
    fgm, fga = _coppia(v.get("fieldGoalsMade-fieldGoalsAttempted"))
    m3, a3 = _coppia(v.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
    ml, al = _coppia(v.get("freeThrowsMade-freeThrowsAttempted"))
    off, dif = _intero(v.get("offensiveRebounds")), _intero(v.get("defensiveRebounds"))
    return {"firstName": nome, "familyName": cognome, "shirtNumber": str(atleta.get("jersey") or ""),
            "starter": int(bool(a.get("starter"))),
            "playingPosition": (atleta.get("position") or {}).get("abbreviation") or "",
            "photoS": (atleta.get("headshot") or {}).get("href"),
            "sMinutes": f"{_intero(v.get('minutes'))}:00", "sPoints": _intero(v.get("points")),
            "sTwoPointersMade": fgm - m3, "sTwoPointersAttempted": fga - a3,
            "sThreePointersMade": m3, "sThreePointersAttempted": a3,
            "sFreeThrowsMade": ml, "sFreeThrowsAttempted": al,
            "sReboundsOffensive": off, "sReboundsDefensive": dif,
            "sReboundsTotal": _intero(v.get("rebounds")) or off + dif,
            "sAssists": _intero(v.get("assists")), "sSteals": _intero(v.get("steals")),
            "sBlocks": _intero(v.get("blocks")), "sBlocksReceived": 0,
            "sTurnovers": _intero(v.get("turnovers")), "sFoulsPersonal": _intero(v.get("fouls")),
            "sFoulsOn": 0, "assistId": G.giocatore_id(lega, f"id{atleta.get('id')}", "")}


def _orologio(testo: str | None) -> int:
    """Secondi rimasti nel tempo: «19:41», «0:04» oppure «41.3»."""
    t = (testo or "0").strip()
    if ":" in t:
        m, _, s = t.partition(":")
        return _intero(m) * 60 + _intero(s)
    return _intero(t)


def _periodo(numero: int, rimasti: int, tempi: int) -> tuple[int, int]:
    """(periodo ASSIST, secondi rimasti nel periodo). Con due tempi da 20 minuti ogni tempo vale due
    periodi da 10; i supplementari (da 5 minuti) sono i periodi dal quinto in poi."""
    if numero > tempi:
        return 4 + numero - tempi, rimasti
    if tempi == 2:
        return (2 * numero - 1, rimasti - 600) if rimasti > 600 else (2 * numero, rimasti)
    return numero, rimasti


def _posizione(c: dict | None) -> tuple[float, float] | None:
    """La posizione del tiro in percentuale del campo FIBA (canestro a sinistra). ESPN la dà in piedi
    su metà campo: x lungo la linea di fondo (25 = centro), y la distanza dalla linea del canestro."""
    if not c or c.get("x") is None or c.get("y") is None:
        return None
    x, y = float(c["x"]), float(c["y"])
    if not (0 <= x <= 50 and -6 <= y <= 90):               # valore assente (numeri fuori campo)
        return None
    lungo = 1.575 + y * _METRO                             # dalla linea di fondo, canestro a 1,575 m
    largo = 7.5 + (x - 25) * _METRO
    return (round(min(100.0, max(0.0, lungo / 28 * 100)), 2),
            round(min(100.0, max(0.0, largo / 15 * 100)), 2))


def _dal_testo(testo: str, voci: tuple, altrimenti: str) -> str:
    return next((v for k, v in voci if k in testo), altrimenti)


def fiba(s: dict, g: dict) -> dict | None:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dal riepilogo di ESPN."""
    lega = g["lega"]
    gara = ((s.get("header") or {}).get("competitions") or [{}])[0]
    lati = {c.get("homeAway"): c for c in gara.get("competitors") or []}
    if "home" not in lati or "away" not in lati:
        return None
    lato = {str(lati["home"]["team"]["id"]): "1", str(lati["away"]["team"]["id"]): "2"}
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": _intero(lati["home" if k == "1" else "away"].get("score")),
              "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    box = s.get("boxscore") or {}
    atleti: dict[str, tuple[str, int]] = {}            # atleta ESPN -> (squadra, numero nel file)
    for t in box.get("players") or []:
        k = lato.get(str((t.get("team") or {}).get("id")))
        st = (t.get("statistics") or [{}])[0]
        if k is None:
            continue
        for a in st.get("athletes") or []:
            aid = str((a.get("athlete") or {}).get("id") or "")
            if not aid or a.get("didNotPlay") or not a.get("stats"):
                continue
            v = dict(zip(st.get("keys") or [], a["stats"], strict=False))
            atleti[aid] = (k, len(tm[k]["pl"]) + 1)
            tm[k]["pl"][str(atleti[aid][1])] = _giocatore(a, v, lega)
    if not tm["1"]["pl"] or not tm["2"]["pl"]:
        return None
    # riga «Squadra»: i totali ufficiali meno la somma dei giocatori
    for t in box.get("teams") or []:
        k = lato.get(str((t.get("team") or {}).get("id")))
        if k is None:
            continue
        tot = {x.get("name"): _intero(x.get("displayValue")) for x in t.get("statistics") or []}
        gioc = tm[k]["pl"].values()
        for voce, mia, nel_box in (("offensiveRebounds", "tot_sReboundsTeamOffensive", "sReboundsOffensive"),
                                   ("defensiveRebounds", "tot_sReboundsTeamDefensive", "sReboundsDefensive"),
                                   ("totalTurnovers", "tot_sTurnoversTeam", "sTurnovers")):
            if voce in tot:
                tm[k][mia] = max(0, tot[voce] - sum(p[nel_box] for p in gioc))

    tempi = _intero(((s.get("format") or {}).get("regulation") or {}).get("periods")) or 2
    pbp, punti, n = [], [0, 0], 0
    parziali: dict[int, list[int]] = {}
    ultimo_tiro: tuple[str, int] | None = None         # (squadra, numero) dell'ultimo tiro sbagliato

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

    q = 1
    for p in s.get("plays") or []:
        tipo = str((p.get("type") or {}).get("id") or "")
        nome_tipo = ((p.get("type") or {}).get("text") or "").lower()
        testo = " ".join((p.get("text") or "").split()).lower()
        q, sec = _periodo(_intero((p.get("period") or {}).get("number")) or 1,
                          _orologio((p.get("clock") or {}).get("displayValue")), tempi)
        chi = [str((x.get("athlete") or {}).get("id")) for x in p.get("participants") or [] if x.get("athlete")]
        k = lato.get(str((p.get("team") or {}).get("id")))
        pno = 0
        if chi and chi[0] in atleti:
            k, pno = atleti[chi[0]]
        if p.get("homeScore") is not None and p.get("awayScore") is not None:
            punti[:] = [_intero(p["homeScore"]), _intero(p["awayScore"])]
        if tipo == FINE:
            continue
        if k is None:
            continue
        if tipo == TIRO_LIBERO or "free throw" in testo:
            m = re.search(r"(\d) of (\d)", testo)
            evento(q, sec, k, pno, "freethrow", f"{m.group(1)}of{m.group(2)}" if m else "", bool(p.get("scoringPlay")))
        elif p.get("shootingPlay"):
            ok = bool(p.get("scoringPlay"))
            da_tre = p.get("pointsAttempted") == 3 or p.get("scoreValue") == 3 or "three point" in testo
            ev = evento(q, sec, k, pno, "3pt" if da_tre else "2pt", _dal_testo(testo, _TIRI, "jumpshot"), ok)
            pos = _posizione(p.get("coordinate"))
            if pos:
                tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": pos[0], "y": pos[1]})
            ultimo_tiro = None if ok else (k, pno)
            if ok and len(chi) > 1 and "assist" in testo and atleti.get(chi[1], ("", 0))[0] == k:
                evento(q, sec, k, atleti[chi[1]][1], "assist")
        elif tipo in (RIMB_DIF, RIMB_OFF):
            evento(q, sec, k, pno, "rebound", "offensive" if tipo == RIMB_OFF else "defensive")
        elif tipo == RIMB_MORTO:
            continue                                   # palla morta dopo un libero: non è un rimbalzo
        elif tipo == RECUPERO:
            evento(q, sec, k, pno, "steal")
        elif tipo == STOPPATA:
            evento(q, sec, k, pno, "block")
            if ultimo_tiro and ultimo_tiro[0] != k and ultimo_tiro[1]:
                tm[ultimo_tiro[0]]["pl"][str(ultimo_tiro[1])]["sBlocksReceived"] += 1
            ultimo_tiro = None
        elif "turnover" in nome_tipo or "turnover" in testo:
            evento(q, sec, k, pno, "turnover", _dal_testo(testo, _PERSE, "other"))
        elif "foul" in nome_tipo:
            sub = ("technical" if "technical" in nome_tipo else "flagrant" if "flagrant" in nome_tipo
                   else "offensive" if "offensive" in nome_tipo else "personal")
            evento(q, sec, k, pno, "foul", sub)
        elif tipo == CAMBIO:
            if pno and ("subbing in" in testo or "subbing out" in testo):
                evento(q, sec, k, pno, "substitution", "in" if "subbing in" in testo else "out")
        elif "timeout" in nome_tipo:
            evento(q, sec, k, 0, "timeout", "full")
    _falli_in_attacco(pbp)
    _falli_sul_tiro(pbp)
    ufficiale = [tm["1"]["score"], tm["2"]["score"]]
    finita = ((gara.get("status") or {}).get("type") or {}).get("completed") or g.get("stato") == "finished"
    if not pbp or max(abs(a - b) for a, b in zip(punti, ufficiale, strict=True)) > _SCARTO_MAX:
        # cronaca assente o incompleta: resta il tabellino, con i punti di ogni tempo
        for k, c in (("1", lati["home"]), ("2", lati["away"])):
            tm[k]["shot"] = []
            for i, x in enumerate(c.get("linescores") or [], start=1):
                per = 2 * i if tempi == 2 and i <= 2 else 4 + i - tempi if i > tempi else i
                tm[k][f"p{per}_score"] = _intero(x.get("displayValue"))
        return {"tm": tm, "pbp": [{"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00",
                                   "tno": 0, "pno": 0, "actionType": "game", "subType": "end",
                                   "s1": ufficiale[0], "s2": ufficiale[1], "qualifier": []}] if finita else []}
    if finita:
        evento(q, 0, None, 0, "game", "end")
    prima = [0, 0]
    for per in sorted(parziali):
        for i, k in enumerate(("1", "2")):
            tm[k][f"p{per}_score"] = parziali[per][i] - prima[i]
        prima = parziali[per]
    return {"tm": tm, "pbp": pbp, "tolleranza_minuti": _TOLLERANZA_MIN}


def _falli_in_attacco(pbp: list[dict]) -> None:
    """ESPN registra il fallo in attacco come un fallo e, nello stesso istante, una palla persa
    dello stesso giocatore: tutti e due prendono il tipo «in attacco»."""
    for i, e in enumerate(pbp):
        if e["actionType"] != "foul" or e["subType"] != "personal" or not e["pno"]:
            continue
        for f in pbp[max(0, i - 3):i + 4]:
            if (f["actionType"] == "turnover" and f["subType"] == "other" and f["gt"] == e["gt"]
                    and f["period"] == e["period"] and f["periodType"] == e["periodType"]
                    and (f["tno"], f["pno"]) == (e["tno"], e["pno"])):
                e["subType"] = f["subType"] = "offensive"
                break


def _in_cache(g: dict) -> Path:
    return CACHE / f"{g['lega']}_{g['genius_id']}.json.gz"


@G.scaricatore("ncaa")
def scarica(client, g: dict) -> dict | None:
    if g.get("stato") != "finished":
        raise ValueError("partita non ancora finita")
    # una partita tra due conference si importa in entrambi i campionati: si scarica una volta sola
    f = _in_cache(g)
    if f.exists():
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    r = client.get(BASE.format(sport=SPORT[g["lega"]]) + "/summary", params={"event": g["genius_id"]})
    r.raise_for_status()
    dati = fiba(r.json(), g)
    if dati and G.finita(dati):
        f.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(f, "wt", encoding="utf-8") as fh:
            json.dump(dati, fh)
    return dati
