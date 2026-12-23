"""Svizzera, SB League maschile e femminile dal gestionale della federazione (basketplan.ch).

Il sito della federazione (swiss.basketball) non pubblica le statistiche delle partite. Il suo
gestionale pubblico, Basketplan, elenca però per ogni campionato tutte le partite della stagione
(``showLeagueSchedule.do``): data, giornata («Day 12»), palazzetto, squadre, risultato e il
collegamento alla partita su FIBA LiveStats. Tabellino, cronaca, quintetti, posizione dei tiri,
loghi e foto arrivano poi dal file FIBA standard, come per le altre leghe di :mod:`basket.genius`.

Ogni fase del campionato (stagione regolare, poi le fasi finali) è un elenco a sé: si leggono
tutte quelle con il nome del campionato nell'elenco della stagione (``findAllLeagueHoldings.do``).

La partita si riconosce dal codice di Basketplan, che esiste dal giorno in cui entra in calendario;
il codice FIBA compare solo quando la partita è collegata alle statistiche.
"""
from __future__ import annotations

import html as _html
import logging
import re

from . import genius as G
from . import lbf

log = logging.getLogger(__name__)

SITO = "https://www.basketplan.ch"
LEGA = "sui"
LEGA_F = "suif"                         # club con squadra maschile e femminile (GC Zürich)
ORG = "SUI"
FEDERAZIONE = 12                        # «SBL» nell'elenco delle federazioni di Basketplan
# codice ASSIST -> nome del campionato nell'elenco di Basketplan
NOMI = {"suisbl": "SB League", "suisblf": "SB League Women"}
# stagione ASSIST -> stagione di Basketplan
STAGIONI = {"x2627": 31, "x2526": 30, "x2425": 29}

_RIGA = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_FASE = re.compile(r"showLeagueSchedule\.do\?leagueHoldingId=(\d+)")
_QUANDO = re.compile(r"(\d\d)\.(\d\d)\.(\d\d)(?:\s+(\d\d):(\d\d))?")
_GIORNATA = re.compile(r"leaguedaysId=\d+[^>]*>\s*([^<]*?)\s*</a>")
_PARTITA = re.compile(r"showGameOverview\.do\?gameId=(\d+)")
_PALAZZETTO = re.compile(r'findLocationById\.do\?locationId=\d+"[^>]*>([^<]+)<')
_SQUADRA = re.compile(r'findTeamById\.do\?teamId=\d+"[^>]*>([^<]+)<')
_PUNTI = re.compile(r'align="right">\s*(\d+)\s*</td>\s*<td[^>]*>\s*:\s*</td>\s*<td[^>]*>\s*(\d+)\s*</td>')
_FIBA = re.compile(r"fibalivestats\.dcd\.shared\.geniussports\.com/u/([A-Za-z0-9]+)/(\d+)")


def _testo(pezzo: str) -> str:
    return " ".join(_html.unescape(_TAG.sub(" ", pezzo)).split())


def fasi(elenco: str, campionato: str) -> list[int]:
    """I codici delle fasi del campionato nell'elenco dei campionati della stagione, nell'ordine
    della pagina (che è quello in cui si giocano)."""
    nome = NOMI[campionato]
    out = []
    for riga in _RIGA.findall(elenco):
        m = _FASE.search(riga)
        # la prima cella è il nome del campionato: «SB League» non deve prendere «SB League Women»
        celle = [_testo(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", riga, re.DOTALL)]
        if m and nome in celle and int(m.group(1)) not in out:
            out.append(int(m.group(1)))
    return out


def _data_ora(testo: str) -> tuple[str | None, str | None]:
    """«Sa 26.09.26 17:30» -> ("2026-09-26", "17:30"); senza data (partita da fissare) -> (None, None)."""
    m = _QUANDO.search(testo)
    if not m:
        return None, None
    g, mese, a, hh, mm = m.groups()
    return f"20{a}-{mese}-{g}", f"{hh}:{mm}" if hh else None


def calendario_da_pagina(testo: str, campionato: str, stagione: str, prima_giornata: int = 0) -> list[dict]:
    """Le partite dell'elenco di una fase nel formato di :func:`genius.partita`.

    ``prima_giornata``: giornate già giocate nelle fasi precedenti (la numerazione di ogni fase
    riparte da 1)."""
    lega = LEGA_F if campionato.endswith("f") else LEGA
    out = []
    for riga in _RIGA.findall(testo):
        cod = _PARTITA.search(riga)
        squadre = [_html.unescape(s).strip() for s in _SQUADRA.findall(riga)]
        if not cod or len(squadre) < 2:
            continue
        data, ora = _data_ora(_testo(riga.split("</td>", 1)[0]))
        g = _GIORNATA.search(riga)
        n = re.search(r"\d+", g.group(1)) if g else None
        punti = _PUNTI.search(riga)
        fiba = _FIBA.search(riga)
        pal = _PALAZZETTO.search(riga)
        r = G.partita(lega, campionato, stagione, cod.group(1), prima_giornata + int(n.group()) if n else 0,
                      data, ora, squadre[0], squadre[1],
                      stato="finished" if punti else "ready",
                      punti_casa=int(punti.group(1)) if punti else None,
                      punti_ospite=int(punti.group(2)) if punti else None,
                      palazzetto=(_testo(pal.group(1)).strip("() ") and _testo(pal.group(1))) if pal else None,
                      org=fiba.group(1) if fiba else ORG)
        # la partita resta la stessa prima e dopo il collegamento alle statistiche: il codice FIBA
        # non entra nel codice della partita
        r["genius_id"] = fiba.group(2) if fiba else None
        out.append(r)
    return out


@G.calendario("sui")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    if stagione not in STAGIONI:
        return []
    camp = scheda["codice"]
    r = client.get(f"{SITO}/findAllLeagueHoldings.do",
                   params={"federationId": FEDERAZIONE, "seasonId": STAGIONI[stagione]})
    r.raise_for_status()
    out: list[dict] = []
    for fase in fasi(r.text, camp):
        p = client.get(f"{SITO}/showLeagueSchedule.do",
                       params={"leagueHoldingId": fase, "federationId": FEDERAZIONE})
        p.raise_for_status()
        out += calendario_da_pagina(p.text, camp, stagione, max((g["giornata"] for g in out), default=0))
    return out


def loghi(fiba: dict, g: dict) -> dict:
    """I loghi delle due squadre dal file FIBA (la prima è quella di casa)."""
    out = {}
    for n, nome in (("1", g["squadra_casa"]), ("2", g["squadra_ospite"])):
        tm = (fiba.get("tm") or {}).get(n) or {}
        url = ((tm.get("logoS") or {}).get("url") or (tm.get("logoT") or {}).get("url")
               or (tm.get("logo") if isinstance(tm.get("logo"), str) else None))
        if url:
            out[G.squadra_id(g["lega"], nome)] = url
    return out


@G.scaricatore("sui")
def scarica(client, g: dict) -> dict | None:
    """Il file FIBA della partita, con i loghi delle squadre."""
    if not g.get("genius_id"):
        if g.get("stato") != "finished":            # rinviata o non ancora collegata alle statistiche
            raise ValueError("partita non ancora finita")
        return None                                   # giocata ma senza statistiche: si riprova
    fiba = lbf._json(client, G.FIBA.format(g["genius_id"]))
    if fiba and fiba.get("tm"):
        fiba["loghi"] = loghi(fiba, g)
    return fiba
