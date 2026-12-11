"""Germania, ProA (seconda serie) dal sito della lega (2basketballbundesliga.de) e dal suo live.

Il calendario della stagione è la pagina «Spielplan» del sito della lega: per ogni partita giocata
c'è il collegamento al live della lega, che pubblica la rosa (``/init/<id>``) e tutta la partita
come sequenza di messaggi (``history``) con le azioni, i cambi, i tiri con la posizione sul campo e
il tipo di tiro, palla persa e fallo, e il tabellino di ogni giocatore.
Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

Posizione dei tiri (come la disegna il live della lega): metà campo di 270 × 252 punti, 18 punti per
metro; ``y`` è la profondità dalla linea di fondo dell'attacco (il canestro è a ``y`` ≈ 40),
``x`` la posizione lungo i 15 metri di larghezza (il canestro è a ``x`` ≈ 140).
"""
from __future__ import annotations

import html
import json
import logging
import re

from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

SITO = "https://www.2basketballbundesliga.de"
LIVE = "https://live.2basketballbundesliga.de"
FOTO = "https://api.2basketballbundesliga.de/pics2/{stagione}/{tipo}/{id}"
LEGA = "proa"


# ------------------------------------------------------------------ calendario

def _stagione_lega(stagione: str) -> str:
    """«x2627» -> «2026_2027», come la chiama il live per loghi e foto."""
    return f"20{stagione[1:3]}_20{stagione[3:5]}"


def _pulisci(s: str) -> str:
    s = re.sub(r'<span class="responsive-table-tag">[^<]*</span>', "", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


_GIORNATA = re.compile(r'<h3 class="slide-entry-title entry-title"[^>]*>(.*?)</h3>(.*?)(?=<h3 class="slide-entry-title|\Z)',
                       re.DOTALL)
_RIGA = re.compile(r'<tr class="myteam-table myteam-(\d+) myteam-(\d+)">(.*?)</tr>', re.DOTALL)
_CELLA = re.compile(r"<td[^>]*>(.*?)</td>", re.DOTALL)
_LIVE = re.compile(r"live\.2basketballbundesliga\.de/g/(\d+)")


def calendario_da_pagina(testo: str, campionato: str, stagione: str, lega: str = LEGA) -> list[dict]:
    """Le partite della pagina «Spielplan» nel formato di :func:`genius.partita` (solo le giornate
    del campionato, non la coppa)."""
    out = []
    incontri: dict[tuple, int] = {}
    for titolo, corpo in _GIORNATA.findall(testo):
        m = re.fullmatch(r"\s*Spieltag\s+(\d+)\s*", _pulisci(titolo))
        if not m:
            continue
        giornata = int(m.group(1))
        for id_c, id_o, riga in _RIGA.findall(corpo):
            celle = [_pulisci(c) for c in _CELLA.findall(riga)]
            if len(celle) < 5:
                continue
            data, ora, casa, osp, ris = celle[:5]
            d = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", data)
            if not (d and casa and osp):
                continue
            punti = re.fullmatch(r"(\d+):(\d+)", ris)
            live = _LIVE.search(riga)
            finita = bool(punti and live) and int(punti.group(1)) + int(punti.group(2)) > 0
            n = incontri[(id_c, id_o)] = incontri.get((id_c, id_o), 0) + 1
            r = G.partita(lega, campionato, stagione, f"{id_c}-{id_o}-{n}", giornata,
                          f"{d.group(3)}-{d.group(2)}-{d.group(1)}", (re.search(r"\d{1,2}:\d{2}", ora) or [None])[0],
                          casa, osp, stato="finished" if finita else "ready",
                          punti_casa=int(punti.group(1)) if finita else None,
                          punti_ospite=int(punti.group(2)) if finita else None,
                          loghi={G.squadra_id(lega, nome): FOTO.format(stagione=_stagione_lega(stagione),
                                                                        tipo="lo", id=i)
                                 for nome, i in ((casa, id_c), (osp, id_o))})
            r["live"] = live.group(1) if live else None
            r["url"] = f"{LIVE}/g/{live.group(1)}" if live else None
            out.append(r)
    out.sort(key=lambda r: (r["data"], r["ora"] or ""))
    return out


@G.calendario("proa")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(f"{SITO}/spielplan/")
    r.raise_for_status()
    partite = calendario_da_pagina(r.text, scheda["codice"], stagione)
    # la pagina mostra solo la stagione in corso: per le altre non c'è calendario
    if partite and partite[0]["data"][:4] not in (f"20{stagione[1:3]}", f"20{stagione[3:5]}"):
        return []
    return partite


# ProB (terza serie): stessa lega, stesso live; una pagina con i due gironi uno dopo l'altro
GIRONI_PROB = {"prob_nord": "ProB Nord", "prob_sued": "ProB Süd"}


def girone(testo: str, titolo: str) -> str:
    """La parte della pagina dei calendari ProB con il girone (dal suo titolo al titolo seguente)."""
    i = testo.find(f">{titolo}</h3>")
    if i < 0:
        return ""
    j = testo.find('<h3 class="av-special-heading-tag"', i + len(titolo))
    return testo[i:j if j > 0 else len(testo)]


@G.calendario("prob")
def calendario_prob(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(f"{SITO}/spielplaene-prob/")
    r.raise_for_status()
    partite = calendario_da_pagina(girone(r.text, GIRONI_PROB[scheda["codice"]]), scheda["codice"], stagione,
                                   lega="prob")
    if partite and partite[0]["data"][:4] not in (f"20{stagione[1:3]}", f"20{stagione[3:5]}"):
        return []
    return partite


# ------------------------------------------------------------------ partita -> formato FIBA

_PUNTI_METRO = 18.0
_CANESTRO = (140.0, 40.0)             # x, y del canestro nel disegno del live
_DAL_FONDO = 1.575                    # metri tra la linea di fondo e il centro del canestro


def _sul_campo(x, y) -> tuple[float, float] | None:
    """Coordinate del live -> percentuali del campo come FIBA (canestro a sinistra)."""
    if not x and not y:
        return None
    prof = (float(y) - _CANESTRO[1]) / _PUNTI_METRO + _DAL_FONDO
    lat = 7.5 + (float(x) - _CANESTRO[0]) / _PUNTI_METRO
    fx, fy = prof / 28 * 100, lat / 15 * 100
    return round(min(max(fx, 0.0), 100.0), 2), round(min(max(fy, 0.0), 100.0), 2)


_TIRO = {51: "jumpshot", 52: "layup", 53: "dunk", 54: "alleyoop", 55: "tipinlayup"}
_PERSA = {10: "3sec", 11: "ballhandling", 12: "badpass", 13: "outofbounds", 14: "travel", 15: "backcourt",
          16: "5sec", 17: "8sec", 18: "24sec"}
_FALLO = {1: "offensive", 3: "technical", 4: "unsportsmanlike", 5: "disqualifying", 19: "technical"}


def messaggi(testo: str) -> list[list]:
    """I messaggi della partita dalla risposta del live (``42[<id>,[...]]`` uno dopo l'altro)."""
    dec, i, out = json.JSONDecoder(), 0, []
    while (j := testo.find("42[", i)) >= 0:
        try:
            o, i = dec.raw_decode(testo, j + 2)
        except ValueError:
            i = j + 3
            continue
        if isinstance(o, list) and len(o) == 2 and isinstance(o[1], list) and o[1]:
            out.append(o[1])
    return out


def _n(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _mmss(sec: int) -> str:
    sec = max(_n(sec), 0)
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _in_campo_a_inizio_periodo(msg: list[list]) -> dict[tuple[int, str], list[int]]:
    """Chi è in campo all'inizio di ogni periodo, per squadra (il live non registra i cambi fatti tra
    un periodo e l'altro), ricavato dalle azioni del periodo: chi esce prima di entrare o fa
    un'azione prima di qualsiasi cambio era in campo, chi entra per primo no. Se ne restano meno di
    5 si usa il quintetto del periodo mandato dal live, quando c'è (non sempre è aggiornato), o si
    completano con chi era in campo alla fine del periodo prima."""
    stato: dict[tuple[int, str], dict[int, bool]] = {}
    dal_live: dict[tuple[int, str], list[int]] = {}
    for m in msg:                       # il quintetto d'inizio periodo mandato dal live
        if m[0] == 7 and len(m) >= 8 and all(_n(p) for p in m[3:8]):
            dal_live.setdefault((_n(m[1]), str(m[2])), [_n(p) for p in m[3:8]])
    for m in msg:
        if m[0] != 1 or len(m) < 18 or str(m[3]) not in ("1", "2"):
            continue
        q, k, p1, p2, tipo = _n(m[2]) or 1, str(m[3]), _n(m[4]), _n(m[5]), m[9]
        s = stato.setdefault((q, k), {})
        if tipo == 13:
            if p1:
                s.setdefault(p1, True)
            if p2:
                s.setdefault(p2, False)
        elif tipo in (2, 3, 4, 5, 6, 7, 9, 10, 11) and p1:
            s.setdefault(p1, True)
            if tipo in (3, 4) and m[13] == 1 and p2:    # chi fa l'assist
                s.setdefault(p2, True)
    out = {chiave: [p for p, sì in s.items() if sì][:5] for chiave, s in stato.items()}
    for chiave, cinque in dal_live.items():         # quello del live solo se dalle azioni non basta
        if len(out.get(chiave, [])) < 5:
            out[chiave] = cinque
    return out


def fiba(init: dict, msg: list[list], g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dalla rosa (``init``) e dai messaggi
    del live. Nel live «1» è la squadra di casa, come nel calendario."""
    anag = init.get("player") or {}
    inizio = _in_campo_a_inizio_periodo(msg)
    quintetto = {k: {str(p) for p in inizio.get((1, k), [])} for k in ("1", "2")}
    tm = {}
    for k in ("1", "2"):
        pl = {}
        for m in msg:
            if m[0] != 4 or str(m[2]) != k or len(m) < 28:
                continue
            pid = str(m[3])
            a = anag.get(pid) or {}
            nome, cognome = (a.get("name") or ""), (a.get("sname") or "")
            if nome.endswith(cognome) and cognome:
                nome = nome[: -len(cognome)].strip()
            sec = _n(m[24])
            ro, rd = _n(m[27]), _n(m[26])
            pl[pid] = {
                "firstName": nome, "familyName": cognome, "shirtNumber": str(m[5] or a.get("num") or ""),
                "starter": int(pid in quintetto[k]),
                "photoS": FOTO.format(stagione=_stagione_lega(g["stagione"]), tipo="pl", id=pid),
                "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(m[6]),
                "sTwoPointersMade": _n(m[10]), "sTwoPointersAttempted": _n(m[11]),
                "sThreePointersMade": _n(m[13]), "sThreePointersAttempted": _n(m[14]),
                "sFreeThrowsMade": _n(m[7]), "sFreeThrowsAttempted": _n(m[8]),
                "sReboundsOffensive": ro, "sReboundsDefensive": rd, "sReboundsTotal": ro + rd,
                "sAssists": _n(m[18]), "sTurnovers": _n(m[21]), "sSteals": _n(m[20]),
                "sBlocks": _n(m[19]), "sBlocksReceived": 0,
                "sFoulsPersonal": _n(m[16]), "sFoulsOn": 0}
            if not (nome or cognome):
                # il live a volte non ha il nome (succede in ProB): codice dal numero del live, così
                # i giocatori senza nome non diventano lo stesso giocatore
                pl[pid]["familyName"] = f"#{pl[pid]['shirtNumber'] or pid}"
                pl[pid]["assistId"] = G.giocatore_id(g.get("lega") or LEGA, f"id{pid}", "")
        tm[k] = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": pl, "shot": [],
                 "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
                 "tot_sTurnoversTeam": 0}
    in_campo = {k: [int(p) for p, x in tm[k]["pl"].items() if x["starter"]] for k in ("1", "2")}
    annullati = _annullati(msg)
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}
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

    for m in msg:
        if m[0] == 3 and len(m) >= 5:                     # inizio e fine del periodo
            q = _n(m[2]) or 1
            if _n(m[4]) == 0:
                if q == 1:
                    evento(q, m[3], None, 0, "game", "start")
                evento(q, m[3], None, 0, "period", "start")
                if q > 1:                                  # cambi fatti tra un periodo e l'altro
                    for k in ("1", "2"):
                        nuovi = list(inizio.get((q, k), []))
                        for p in in_campo[k]:
                            if len(nuovi) >= 5:
                                break
                            if p not in nuovi and (q, k) in inizio and p not in _entrati(msg, q, k):
                                nuovi.append(p)
                        if len(nuovi) != 5:
                            continue
                        for p in in_campo[k]:
                            if p not in nuovi:
                                evento(q, m[3], k, p, "substitution", "out")
                        for p in nuovi:
                            if p not in in_campo[k]:
                                evento(q, m[3], k, p, "substitution", "in")
                        in_campo[k] = nuovi
            else:
                evento(q, 0, None, 0, "period", "end")
                if _n(m[4]) == 2:
                    evento(q, 0, None, 0, "game", "end")
                    fine_partita = True
            continue
        if m[0] != 1 or len(m) < 18:
            continue
        q, k, p1, p2, sec, tipo, sub = _n(m[2]) or 1, str(m[3]), m[4], m[5], m[6], m[9], m[10]
        if k not in ("1", "2"):
            continue
        if tipo in (2, 3, 4):
            az = {2: "freethrow", 3: "2pt", 4: "3pt"}[tipo]
            ok = m[13] == 1
            if m[1] in annullati:
                continue                   # canestro annullato: non cambia il punteggio della partita
            if ok:
                punti[int(k) - 1] += {2: 1, 3: 2, 4: 3}[tipo]
            ev = evento(q, sec, k, p1, az, _TIRO.get(m[12], "jumpshot" if tipo == 4 else "")
                        if tipo != 2 else "", ok)
            if tipo != 2:
                pos = _sul_campo(m[16], m[17])
                if pos:
                    tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": pos[0], "y": pos[1]})
            if ok and _n(p2):
                evento(q, sec, k, p2, "assist")
        elif tipo == 5:
            fallo = _FALLO.get(sub, "personal")
            evento(q, sec, k, p1, "foul", "benchtechnical" if sub == 19 else fallo)
            if fallo == "offensive" and _n(p1):            # il fallo in attacco è anche palla persa
                evento(q, sec, k, p1, "turnover", "offensive")
        elif tipo == 6:
            evento(q, sec, k, p1, "foulon")
        elif tipo == 7:
            evento(q, sec, k, p1, "rebound", "offensive" if sub == 1 else "defensive")
        elif tipo == 8:
            evento(q, sec, k, 0, "rebound", "offensive" if sub == 1 else "defensive")
            tm[k]["tot_sReboundsTeam" + ("Offensive" if sub == 1 else "Defensive")] += 1
        elif tipo == 9:
            evento(q, sec, k, p1, "turnover", _PERSA.get(sub, "other"))
        elif tipo == 15:
            evento(q, sec, k, 0, "turnover", _PERSA.get(sub, "other"))
            tm[k]["tot_sTurnoversTeam"] += 1
        elif tipo == 10:
            evento(q, sec, k, p1, "steal")
        elif tipo == 11:
            evento(q, sec, k, p1, "block")
        elif tipo == 12:
            evento(q, sec, k, 0, "timeout", "full")
        elif tipo == 13:
            if _n(p1) not in in_campo[k] and _n(p2) in in_campo[k]:
                p1, p2 = p2, p1                # a volte il live scrive prima chi entra e poi chi esce
            if _n(p1):
                evento(q, sec, k, p1, "substitution", "out")
                in_campo[k] = [p for p in in_campo[k] if p != _n(p1)]
            if _n(p2):
                evento(q, sec, k, p2, "substitution", "in")
                in_campo[k] = [*(p for p in in_campo[k] if p != _n(p2)), _n(p2)]
        elif tipo == 14:
            evento(q, sec, k, 0, "foul", "coachtechnical")
    _falli_sul_tiro(pbp)
    # falli subiti dalla cronaca (il tabellino del live non li ha)
    for e in pbp:
        if e["actionType"] == "foulon" and e["pno"]:
            p = tm[str(e["tno"])]["pl"].get(str(e["pno"]))
            if p:
                p["sFoulsOn"] += 1
    _senza_tabellino(tm, pbp, anag, g)
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    if not fine_partita and pbp and punti == [g.get("punti_casa"), g.get("punti_ospite")]:
        ult = pbp[-1]
        q = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        evento(q, 0, None, 0, "game", "end")
    prima = [0, 0]
    for q in sorted(periodi):
        fine = periodi[q]
        tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    ufficiale, parziali = _punteggio_ufficiale(msg)
    for (q, k), v in parziali.items():                    # i parziali del live a fine periodo
        tm[k][f"p{q}_score"] = v
    if ufficiale:
        tm["1"]["score"], tm["2"]["score"] = ufficiale
        con_azioni = {_n(m[2]) for m in msg if m[0] == 1}
        scarto = max(abs(a - b) for a, b in zip(punti, ufficiale, strict=True))
        if scarto > _SCARTO_MAX or not {1, 2, 3, 4} <= con_azioni:
            # la cronaca è incompleta (manca un periodo o troppi canestri): resta il tabellino
            log.warning("%s: cronaca incompleta (punti %s, ufficiali %s)", g.get("gameid"), punti,
                        list(ufficiale))
            for k in ("1", "2"):
                tm[k]["shot"] = []
            pbp = [{"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00", "tno": 0,
                    "pno": 0, "actionType": "game", "subType": "end", "s1": ufficiale[0],
                    "s2": ufficiale[1], "qualifier": []}]
    return {"tm": tm, "pbp": pbp}


_SCARTO_MAX = 3            # punti di differenza tra cronaca e risultato oltre cui la cronaca si scarta


def _punteggio_ufficiale(msg: list[list]) -> tuple[tuple[int, int] | None, dict[tuple[int, str], int]]:
    """Il risultato (ultimo messaggio del punteggio) e i parziali dei periodi mandati dal live."""
    finale = None
    parziali: dict[tuple[int, str], int] = {}
    for m in msg:
        if m[0] == 0 and len(m) >= 6:
            finale = (_n(m[4]), _n(m[5]))
        elif m[0] == 3 and len(m) >= 7 and _n(m[4]) in (1, 2):
            parziali[(_n(m[2]), "1")], parziali[(_n(m[2]), "2")] = _n(m[5]), _n(m[6])
    return finale, parziali


def _senza_tabellino(tm: dict, pbp: list[dict], anag: dict, g: dict) -> None:
    """Il live a volte non manda la riga di tabellino di un giocatore: si ricava dalla cronaca."""
    for e in pbp:
        k, pid = str(e["tno"]), str(e["pno"])
        if not e["pno"] or k not in tm or pid in tm[k]["pl"]:
            continue
        a = anag.get(pid) or {}
        cognome = a.get("sname") or ""
        nome = (a.get("name") or "").removesuffix(cognome).strip() if cognome else a.get("name") or ""
        tm[k]["pl"][pid] = {
            "firstName": nome, "familyName": cognome, "shirtNumber": str(a.get("num") or ""), "starter": 0,
            "photoS": FOTO.format(stagione=_stagione_lega(g["stagione"]), tipo="pl", id=pid),
            "sMinutes": "0:00", **{c: 0 for c in (
                "sPoints", "sTwoPointersMade", "sTwoPointersAttempted", "sThreePointersMade",
                "sThreePointersAttempted", "sFreeThrowsMade", "sFreeThrowsAttempted", "sReboundsOffensive",
                "sReboundsDefensive", "sReboundsTotal", "sAssists", "sTurnovers", "sSteals", "sBlocks",
                "sBlocksReceived", "sFoulsPersonal", "sFoulsOn")}}
        for f in pbp:
            if str(f["tno"]) != k or str(f["pno"]) != pid:
                continue
            r, az, ok = tm[k]["pl"][pid], f["actionType"], f.get("success") == 1
            if az in ("2pt", "3pt", "freethrow"):
                c = {"2pt": "TwoPointers", "3pt": "ThreePointers", "freethrow": "FreeThrows"}[az]
                r[f"s{c}Attempted"] += 1
                if ok:
                    r[f"s{c}Made"] += 1
                    r["sPoints"] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
            elif az == "rebound":
                r["sReboundsOffensive" if f["subType"] == "offensive" else "sReboundsDefensive"] += 1
                r["sReboundsTotal"] += 1
            elif az in ("assist", "turnover", "steal", "block"):
                r[{"assist": "sAssists", "turnover": "sTurnovers", "steal": "sSteals",
                   "block": "sBlocks"}[az]] += 1
            elif az == "foul":
                r["sFoulsPersonal"] += 1
            elif az == "foulon":
                r["sFoulsOn"] += 1


def _annullati(msg: list[list]) -> set[int]:
    """I canestri registrati e poi annullati. Il live non li toglie: restano con il punteggio della
    partita a zero. Ma a volte manca il punteggio anche su canestri buoni, quindi si tolgono solo
    quelli che fanno superare i punti del periodo che il live dà a fine periodo."""
    ufficiali: dict[tuple[int, str], int] = {}
    for m in msg:
        if m[0] == 3 and len(m) >= 7 and _n(m[4]) in (1, 2):
            ufficiali[(_n(m[2]), "1")], ufficiali[(_n(m[2]), "2")] = _n(m[5]), _n(m[6])
    fatti: dict[tuple[int, str], int] = {}
    dubbi: dict[tuple[int, str], list[list]] = {}
    for m in msg:
        if m[0] == 1 and len(m) >= 18 and m[9] in (2, 3, 4) and m[13] == 1:
            chiave = (_n(m[2]) or 1, str(m[3]))
            fatti[chiave] = fatti.get(chiave, 0) + {2: 1, 3: 2, 4: 3}[m[9]]
            if not (_n(m[14]) or _n(m[15])):
                dubbi.setdefault(chiave, []).append(m)
    via = set()
    for chiave, lista in dubbi.items():
        troppi = fatti[chiave] - ufficiali.get(chiave, fatti[chiave])
        for m in reversed(lista):
            valore = {2: 1, 3: 2, 4: 3}[m[9]]
            if troppi >= valore:
                via.add(m[1])
                troppi -= valore
    return via


def _entrati(msg: list[list], q: int, k: str) -> set[int]:
    """Chi entra in campo con un cambio nel periodo."""
    return {_n(m[5]) for m in msg if m[0] == 1 and len(m) >= 18 and m[9] == 13 and _n(m[2]) == q
            and str(m[3]) == k}


def storia(client, gid: str) -> str:
    """Tutti i messaggi della partita dal live (socket.io, trasporto «polling»)."""
    s = client.session
    url = f"{LIVE}/socket.io/?EIO=4&transport=polling&game={gid}"
    client._wait()
    r = s.get(url, timeout=30)
    r.raise_for_status()
    sid = json.loads(r.text[r.text.index("{"):])["sid"]
    url += f"&sid={sid}"
    s.post(url, data="40", timeout=30).raise_for_status()
    s.get(url, timeout=30)
    s.post(url, data=f'42["history",{gid}]', timeout=30).raise_for_status()
    testo = ""
    for _ in range(5):
        t = s.get(url, timeout=30).text
        testo += t
        if f"42[{gid}," in t and len(t) > 1000:
            break
    return testo


@G.scaricatore("proa")
@G.scaricatore("prob")
def scarica(client, g: dict) -> dict | None:
    if not g.get("live"):
        return None
    r = client.get(f"{LIVE}/init/{g['live']}")
    r.raise_for_status()
    init = r.json()
    msg = messaggi(storia(client, g["live"]))
    if not msg:
        return None
    return fiba(init, msg, g)
