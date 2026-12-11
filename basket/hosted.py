"""Leghe con calendario e statistiche nelle pagine «hosted» di Genius Sports, un girone (o una fase)
per pagina e senza giornate: ENBL (European North Basketball League: Paesi Bassi, Paesi nordici,
Baltico, Europa centrale) e NBL neozelandese.

Come per la Super League inglese (:mod:`basket.inghilterra`) ogni partita ha il file FIBA
LiveStats standard e serve solo il calendario: la pagina della competizione elenca le fasi,
ognuna con tutte le sue partite. La giornata è la settimana dalla prima partita.

La NBL neozelandese si gioca nell'anno solare (aprile-agosto): la stagione ASSIST 2026/27 è la
NBL 2026, la più recente prima dell'inizio della stagione europea.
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
}


def fasi(testo: str) -> list[str]:
    """I nomi delle fasi (gironi, stagione regolare, playoff) elencati nella pagina del calendario."""
    visti: list[str] = []
    for n in re.findall(r"schedule\?phaseName=([^&\"]+)&", testo):
        if n not in visti:
            visti.append(n)
    return visti


def calendario_lega(client, lega: str, campionato: str, stagione: str) -> list[dict]:
    codice, competizioni = LEGHE[lega]
    comp = competizioni.get(stagione)
    if comp is None:
        return []
    hosted = BASE.format(codice=codice)
    base = f"{hosted}/competition/{comp}/schedule"
    r = client.get(base)
    r.raise_for_status()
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


@G.calendario("enbl")
def calendario_enbl(client, scheda: dict, stagione: str) -> list[dict]:
    return calendario_lega(client, "enbl", scheda["codice"], stagione)


@G.calendario("nznbl")
def calendario_nznbl(client, scheda: dict, stagione: str) -> list[dict]:
    return calendario_lega(client, "nznbl", scheda["codice"], stagione)
