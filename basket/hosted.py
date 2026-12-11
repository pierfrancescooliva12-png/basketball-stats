"""Leghe con calendario e statistiche nelle pagine «hosted» di Genius Sports, un girone (o una fase)
per pagina e senza giornate: ENBL (European North Basketball League: Paesi Bassi, Paesi nordici,
Baltico, Europa centrale), NBL neozelandese, LUB uruguaiana e IBL indonesiana.

Come per la Super League inglese (:mod:`basket.inghilterra`) ogni partita ha il file FIBA
LiveStats standard e serve solo il calendario: la pagina della competizione elenca le fasi,
ognuna con tutte le sue partite. La giornata è la settimana dalla prima partita.

NBL neozelandese e IBL si giocano nell'anno solare: la stagione ASSIST 2026/27 è quella del
2026, la più recente prima dell'inizio della stagione europea.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from . import genius as G
from . import inghilterra as H

BASE = "https://hosted.dcd.shared.geniussports.com/{codice}/en"
# lega ASSIST -> (codice Genius, competizione per stagione)
LEGHE = {
    "enbl": ("ENBL", {"x2627": 50063}),
    "nznbl": ("NZNBL", {"x2627": 47827}),
    "lub": ("FUBB", {"x2627": 48785}),
    "ibl": ("IBL", {"x2627": 47793}),
    "sbl": ("SBF", {"x2627": 48974}),         # Svezia, Basketligan (la stagione 2026/27 è «2026»)
    "sbld": ("SBF", {"x2627": 49288}),        # Svezia, Basketligan femminile
    "wbbl": ("WBBL", {"x2627": 49542}),       # Regno Unito, WBBL femminile (Championship)
    "nbl1": ("BBE", {"x2627": 50069}),        # Inghilterra, NBL Division One
}
# competizioni che mostrano una giornata per pagina (la pagina iniziale ha solo il turno corrente)
PER_TURNO = {"wbbl"}


def fasi(testo: str) -> list[str]:
    """I nomi delle fasi (gironi, stagione regolare, playoff) elencati nella pagina del calendario."""
    visti: list[str] = []
    for n in re.findall(r"schedule\?phaseName=([^&\"]+)&", testo):
        if n not in visti:
            visti.append(n)
    return visti


def turni(testo: str) -> dict[str, int]:
    """Le pagine dei singoli turni, quando la competizione mostra una giornata per pagina (WBBL):
    {parametri della pagina: numero del turno}."""
    out = {}
    for q, n in re.findall(r"schedule\?((?:phaseName|poolNumber|matchType)[^\"']*?roundNumber=(\d+))&", testo):
        if int(n) >= 1:
            out[q.replace("&amp;", "&")] = int(n)
    return out


def calendario_lega(client, lega: str, campionato: str, stagione: str) -> list[dict]:
    codice, competizioni = LEGHE[lega]
    comp = competizioni.get(stagione)
    if comp is None:
        return []
    hosted = BASE.format(codice=codice)
    base = f"{hosted}/competition/{comp}/schedule"
    r = client.get(base)
    r.raise_for_status()
    if lega in PER_TURNO and (per_turno := turni(r.text)):
        viste: dict[str, dict] = {}
        for q, n in sorted(per_turno.items(), key=lambda x: x[1]):
            p = client.get(f"{base}?{q}")
            p.raise_for_status()
            for x in H.calendario_da_pagina(p.text, campionato, stagione, n, lega=lega, hosted=hosted, comp=comp):
                viste[x["gameid"]] = x
        return list(viste.values())
    pagine = [r.text]
    for n in fasi(r.text):
        p = client.get(f"{base}?phaseName={quote(n)}")
        p.raise_for_status()
        pagine.append(p.text)
    viste: dict[str, dict] = {}
    for testo in pagine:
        for x in H.calendario_da_pagina(testo, campionato, stagione, 0, lega=lega, hosted=hosted, comp=comp):
            viste[x["gameid"]] = x
    return H.per_settimana(list(viste.values()))


def _registra(lega: str):
    def calendario(client, scheda: dict, stagione: str) -> list[dict]:
        return calendario_lega(client, lega, scheda["codice"], stagione)
    calendario.__name__ = f"calendario_{lega}"
    return G.calendario(lega)(calendario)


CALENDARI = {lega: _registra(lega) for lega in LEGHE}
calendario_enbl = CALENDARI["enbl"]
calendario_nznbl = CALENDARI["nznbl"]
