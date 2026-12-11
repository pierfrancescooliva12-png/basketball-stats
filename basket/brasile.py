"""Brasile, NBB (Novo Basquete Brasil) dal sito della lega (lnb.com.br).

Il calendario della stagione è la pagina «tabela de jogos» del campionato: una riga per partita con
il codice della partita (``data-real-id``), giornata («8ª RODADA»), data, squadre e risultato.
Per ogni partita la lega pubblica un file con tutta la cronaca (``/ws/tempo_real_bybr/json/<id>_
tempo_real.json``): azioni con giocatore, squadra, tempo che resta, punteggio e, per i tiri, la
posizione sul campo; più il tabellino di ogni giocatore (totale e per quarto).
Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` come le altre leghe.
"""
from __future__ import annotations

import html
import json
import logging
import re

from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

SITO = "https://lnb.com.br"
LEGA = "nbb"
CRONACA = SITO + "/ws/tempo_real_bybr/json/{id}_tempo_real.json"


def _testo(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _n(v) -> int:
    m = re.match(r"\s*(-?\d+)", str(v or ""))
    return int(m.group(1)) if m else 0


# ------------------------------------------------------------------ calendario

_RIGA = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_ETICHETTA = re.compile(r'<td[^>]*data-label="([^"]*)"[^>]*>(.*?)</td>', re.DOTALL)


def calendario_da_pagina(testo: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite della «tabela de jogos» nel formato di :func:`genius.partita` (solo la stagione
    regolare: le righe con la giornata)."""
    anni = f"20{stagione[1:3]}/20{stagione[3:5]}"
    out, visti = [], set()
    for riga in _RIGA.findall(testo):
        idm = re.search(r'data-real-id="(\d+)"', riga)
        if not idm or idm.group(1) in visti:
            continue
        celle: dict[str, str] = {}
        for etichetta, valore in _ETICHETTA.findall(riga):
            celle.setdefault(etichetta, valore)
        g = re.match(r"(\d+)ª\s*RODADA", _testo(celle.get("RODADA", "")))
        if not g or _testo(celle.get("CAMPEONATO", "")) not in ("", anni):
            continue
        visti.add(idm.group(1))
        casa, osp = _testo(celle.get("CASA", "")), _testo(celle.get("VISITANTE", ""))
        quando = re.search(r"(\d{2})/(\d{2})/(\d{4})\s*(\d{1,2}:\d{2})?", _testo(celle.get("DATA", "")))
        punti = re.search(r'class="home">\s*(\d+)\s*</span>.*?class="away">\s*(\d+)', riga, re.DOTALL)
        finita = bool(punti) and int(punti.group(1)) + int(punti.group(2)) > 0
        loghi = re.findall(r'<td class="logo_(home|visitor|away)_team[^"]*">\s*<img[^>]*src="([^"]+)"', riga)
        link = re.search(r'href="(https://lnb\.com\.br/partidas/[^"]+)"', riga)
        r = G.partita(LEGA, campionato, stagione, idm.group(1), int(g.group(1)),
                      f"{quando.group(3)}-{quando.group(2)}-{quando.group(1)}" if quando else None,
                      quando.group(4) if quando else None, casa, osp,
                      stato="finished" if finita else "ready",
                      punti_casa=int(punti.group(1)) if finita else None,
                      punti_ospite=int(punti.group(2)) if finita else None,
                      palazzetto=_testo(celle.get("GINÁSIO", "")) or None,
                      loghi={G.squadra_id(LEGA, casa if lato == "home" else osp): u for lato, u in loghi})
        r["url"] = link.group(1) if link else None
        out.append(r)
    return out


@G.calendario("nbb")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(f"{SITO}/nbb/tabela-de-jogos/")
    r.raise_for_status()
    # il sito non dichiara la codifica: senza, «8ª RODADA» non si legge
    return calendario_da_pagina(r.content.decode("utf-8", "replace"), scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

_TIRI = {"A2C": ("2pt", "", True), "A2E": ("2pt", "", False), "A3C": ("3pt", "jumpshot", True),
         "A3E": ("3pt", "jumpshot", False), "ENT": ("2pt", "dunk", True), "ENE": ("2pt", "dunk", False),
         "LLC": ("freethrow", "", True), "LLE": ("freethrow", "", False)}
_PERSE = (("andou", "travel"), ("saída de quadra", "outofbounds"), ("saida de quadra", "outofbounds"),
          ("24 segundos", "24sec"), ("3 segundos", "3sec"), ("5 segundos", "5sec"), ("8 segundos", "8sec"),
          ("volta", "backcourt"), ("dois dribles", "doubledribble"), ("condução", "ballhandling"),
          ("passe", "badpass"))


def _sec(t: str | None) -> int:
    m = re.match(r"(\d+):(\d+)", t or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _fatti(v) -> tuple[int, int]:
    """«5/7 (71.4)» -> (5, 7)."""
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)", str(v or ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _giocatore(p: dict) -> dict:
    tot = {k: (v[0] if isinstance(v, list) and v else v) for k, v in p.items()}
    m2, a2 = _fatti(tot.get("p2"))
    m3, a3 = _fatti(tot.get("p3"))
    ml, al = _fatti(tot.get("ll"))
    ro, rd = (_n(x) for x in (str(tot.get("reb") or "0+0").split("+") + ["0"])[:2])
    minuti = re.match(r"(\d+):(\d+)", str(tot.get("tempo") or ""))
    sec = int(minuti.group(1)) * 60 + int(minuti.group(2)) if minuti else 0
    return {"firstName": "", "familyName": str(p.get("nome") or "").strip(),
            "shirtNumber": str(p.get("numero") or ""), "starter": int(bool(p.get("titular"))),
            "photoS": p.get("avatar") or None, "sMinutes": f"{sec // 60}:{sec % 60:02d}",
            "sPoints": 2 * m2 + 3 * m3 + ml, "sTwoPointersMade": m2, "sTwoPointersAttempted": a2,
            "sThreePointersMade": m3, "sThreePointersAttempted": a3, "sFreeThrowsMade": ml,
            "sFreeThrowsAttempted": al, "sReboundsOffensive": ro, "sReboundsDefensive": rd,
            "sReboundsTotal": ro + rd, "sAssists": _n(tot.get("ass")), "sSteals": _n(tot.get("br")),
            "sBlocks": _n(tot.get("to")), "sBlocksReceived": 0, "sTurnovers": _n(tot.get("er")),
            "sFoulsPersonal": _n(tot.get("faltas")), "sFoulsOn": _n(tot.get("fr"))}


_QUINTETTO_INIZIALE = 100_000      # le righe del quintetto iniziale hanno codici bassi (9000, 9001, …)


def _in_campo_a_inizio_periodo(azioni: list[dict], lati: dict) -> tuple[dict, dict]:
    """Per periodo e squadra: chi era in campo all'inizio (chi agisce o esce prima di entrare) e chi
    è entrato nel periodo. La lega non registra i cambi fatti tra un periodo e l'altro."""
    visti: dict[tuple[int, str], list[int]] = {}
    entrati: dict[tuple[int, str], set[int]] = {}
    for j in azioni:
        k, p = lati.get(str(j.get("equipe"))), _n(j.get("id_jogador"))
        if not k or not p:
            continue
        chiave = ((_n(j.get("quarto")) or 1), k)
        v, e = visti.setdefault(chiave, []), entrati.setdefault(chiave, set())
        if j.get("tipo") == "SBE":
            e.add(p)
        elif p not in e and p not in v:
            v.append(p)
    return {c: v[:5] for c, v in visti.items()}, entrati


def _ordine(j: dict) -> tuple:
    """Le azioni arrivano dalla più recente: periodo, tempo che resta (decrescente), codice."""
    return (_n(j.get("quarto")) or 1, -_sec(j.get("tempo")), _n(j.get("id")))


def fiba(dati: dict, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dal file della cronaca."""
    lati = {str((dati.get("equipe1") or {}).get("id")): "1", str((dati.get("equipe2") or {}).get("id")): "2"}
    tm = {k: {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
              "score": None, "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0,
              "tot_sTurnoversTeam": 0} for k in ("1", "2")}
    for p in dati.get("jogadores") or []:
        k = lati.get(str(p.get("equipe")))
        if k and p.get("id"):
            # i nomi sono abbreviati («Lucas»): il codice del giocatore viene da quello della lega
            tm[k]["pl"][str(p["id"])] = _giocatore(p) | {"assistId": G.giocatore_id(LEGA, f"id{p['id']}", "")}
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}
    iniziati: set[int] = set()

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

    azioni = [j for j in sorted(dati.get("jogadas") or [], key=_ordine)
              if not (j.get("tipo") in ("SBE", "SBS") and _n(j.get("id")) < _QUINTETTO_INIZIALE)]
    inizio, entrati = _in_campo_a_inizio_periodo(azioni, lati)
    in_campo = {k: [int(p) for p, x in tm[k]["pl"].items() if x["starter"]] for k in ("1", "2")}

    def inizia(q):
        if q in iniziati:
            return
        iniziati.add(q)
        if q == 1:
            evento(q, 600, None, 0, "game", "start")
        sec = 600 if q <= 4 else 300
        evento(q, sec, None, 0, "period", "start")
        if q == 1:
            return
        for k in ("1", "2"):                    # cambi fatti tra un periodo e l'altro (non registrati)
            nuovi = list(inizio.get((q, k), []))
            for p in in_campo[k]:
                if len(nuovi) >= 5:
                    break
                if p not in nuovi and p not in entrati.get((q, k), set()):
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

    for j in azioni:
        tipo, q, sec = j.get("tipo"), _n(j.get("quarto")) or 1, _sec(j.get("tempo"))
        k, pid = lati.get(str(j.get("equipe"))), j.get("id_jogador") or ""
        desc = (j.get("desc") or "").lower()
        if tipo == "IQU":
            inizia(q)
            continue
        if tipo == "FIQ":
            inizia(q)
            evento(q, 0, None, 0, "period", "end")
            continue
        inizia(q)
        if not k:
            continue
        if tipo in _TIRI:
            az, sub, ok = _TIRI[tipo]
            if ok:
                punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[az]
            pl = re.match(r"\s*(\d+)\s*x\s*(\d+)", j.get("placar") or "")
            if ok and pl:
                punti[:] = [int(pl.group(1)), int(pl.group(2))]          # il punteggio della lega
            ev = evento(q, sec, k, pid, az, sub, ok)
            if az != "freethrow" and j.get("posXPerc") not in (None, ""):
                x, y = float(j["posXPerc"]), float(j.get("posYPerc") or 50)
                if x > 50:                                                # canestro a sinistra, come FIBA
                    x, y = 100 - x, 100 - y
                tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": round(x, 2), "y": round(y, 2)})
        elif tipo == "ASS":
            evento(q, sec, k, pid, "assist")
        elif tipo in ("RED", "REO"):
            evento(q, sec, k, pid, "rebound", "offensive" if tipo == "REO" else "defensive")
        elif tipo in ("RDE", "ROE"):
            off = tipo == "ROE"
            evento(q, sec, k, 0, "rebound", "offensive" if off else "defensive")
            tm[k]["tot_sReboundsTeam" + ("Offensive" if off else "Defensive")] += 1
        elif tipo == "FAC":
            evento(q, sec, k, pid, "foul", "offensive" if "ataque" in desc else "personal")
        elif tipo == "FAT":
            evento(q, sec, k, pid, "foul", "technical") if pid else evento(q, sec, k, 0, "foul", "coachtechnical")
        elif tipo in ("FAD", "FAA"):
            evento(q, sec, k, pid, "foul", "unsportsmanlike")
        elif tipo == "FAQ":
            evento(q, sec, k, pid, "foul", "disqualifying")
        elif tipo == "FAR":
            evento(q, sec, k, pid, "foulon")
        elif tipo in ("ERR", "VIA", "VSQ"):
            sub = next((v for chiave, v in _PERSE if chiave in desc), "other")
            if pid:
                evento(q, sec, k, pid, "turnover", sub)
            else:
                evento(q, sec, k, 0, "turnover", sub)
                tm[k]["tot_sTurnoversTeam"] += 1
        elif tipo == "BOR":
            evento(q, sec, k, pid, "steal")
        elif tipo == "TOC":
            evento(q, sec, k, pid, "block")
        elif tipo == "TET":
            evento(q, sec, k, 0, "timeout", "full")
        elif tipo in ("SBE", "SBS") and pid:
            evento(q, sec, k, pid, "substitution", "in" if tipo == "SBE" else "out")
            p = _n(pid)
            in_campo[k] = [x for x in in_campo[k] if x != p] + ([p] if tipo == "SBE" else [])
    _falli_sul_tiro(pbp)
    finita = str((dati.get("partida") or {}).get("status")) == "2"
    if finita and pbp:
        ult = pbp[-1]
        qq = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        if not (ult["actionType"] == "period" and ult["subType"] == "end"):
            evento(qq, 0, None, 0, "period", "end")
        evento(qq, 0, None, 0, "game", "end")
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    prima = [0, 0]
    for q in sorted(periodi):
        fine = periodi[q]
        tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    for qd in (dati.get("placar") or {}).get("quartos") or []:          # i parziali ufficiali
        q = _n(qd.get("quarto"))
        if q:
            tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = _n(qd.get("pontos1")), _n(qd.get("pontos2"))
    return {"tm": tm, "pbp": pbp}


@G.scaricatore("nbb")
def scarica(client, g: dict) -> dict | None:
    r = client.get(CRONACA.format(id=g["genius_id"]))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return fiba(json.loads(r.content.decode("utf-8", "replace")), g)
