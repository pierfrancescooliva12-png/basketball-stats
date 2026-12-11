"""Inghilterra, Super League Basketball (SLB) dalle pagine Genius Sports della lega.

Il sito della lega (superleaguebasketballm.co.uk) mostra calendario e statistiche con le pagine
«hosted» di Genius Sports. Ogni partita ha il file FIBA LiveStats standard (tabellino, cronaca
con i cambi e tiri con la posizione), che :mod:`basket.genius` legge senza conversioni: qui serve
solo il calendario.

Calendario: una pagina per giornata della stagione regolare; la pagina senza giornata elenca i
numeri delle giornate.
"""
from __future__ import annotations

import html as _html
import logging
import re
from datetime import datetime

from . import genius as G

log = logging.getLogger(__name__)

LEGA = "slb"
HOSTED = "https://hosted.dcd.shared.geniussports.com/SLB/en"
SITO = "https://www.superleaguebasketballm.co.uk"
# competizione Genius della stagione regolare, per stagione
COMPETIZIONI = {"x2627": 49597}
_PARAMETRI = "phaseName=Regular%20season&poolNumber=0&matchType=REGULAR"

_BLOCCO = re.compile(r'<div class="match-wrap ([A-Z_]+)" id\s*=\s*"extfix_(\d+)"(.*?)(?=<div class="match-wrap |\Z)',
                     re.DOTALL)
_QUANDO = re.compile(r'<div class="match-time">.*?<span>([^<]+)</span>', re.DOTALL)
_SQUADRA = re.compile(r'<span class="team-name-full">([^<]*)</span>')
_LOGO = re.compile(r'<div class="(home|away)-team-logo team-logo">.*?<img src\s*=\s*"([^"]+)"', re.DOTALL)
_PUNTI = re.compile(r'team-score (home|away)score">\s*<div class="fake-cell">\s*(\d*)\s*<')
_PALAZZETTO = re.compile(r'class="venuename">([^<]*)<')


def giornate(testo: str) -> list[int]:
    """I numeri delle giornate elencati nella pagina del calendario."""
    return sorted({int(n) for n in re.findall(r"roundNumber=(\d+)", testo)})


def _data_ora(testo: str) -> tuple[str | None, str | None]:
    """«Sep 18, 2026, 7:30 PM» -> ("2026-09-18", "19:30") (ora locale inglese)."""
    try:
        d = datetime.strptime(testo.strip(), "%b %d, %Y, %I:%M %p")  # noqa: DTZ007 (ora locale)
    except ValueError:
        try:
            return datetime.strptime(testo.strip(), "%b %d, %Y").date().isoformat(), None  # noqa: DTZ007
        except ValueError:
            return None, None
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")


def calendario_da_pagina(testo: str, campionato: str, stagione: str, giornata: int) -> list[dict]:
    """Le partite della pagina di una giornata nel formato di :func:`genius.partita`."""
    out = []
    for stato, gid, b in _BLOCCO.findall(testo):
        nomi = [_html.unescape(n).strip() for n in _SQUADRA.findall(b)]
        if len(nomi) < 2:
            continue
        casa, osp = nomi[0], nomi[1]
        q = _QUANDO.search(b)
        data, ora = _data_ora(_html.unescape(q.group(1))) if q else (None, None)
        punti = dict(_PUNTI.findall(b))
        finita = stato == "STATUS_COMPLETE" and punti.get("home") and punti.get("away")
        loghi = dict(_LOGO.findall(b))
        stato_g = ("finished" if finita else "cancelled" if "CANCEL" in stato
                   else "postponed" if "POSTPON" in stato else "ready")
        pal = _PALAZZETTO.search(b)
        r = G.partita(LEGA, campionato, stagione, gid, giornata, data, ora, casa, osp, stato=stato_g,
                      punti_casa=int(punti["home"]) if finita else None,
                      punti_ospite=int(punti["away"]) if finita else None,
                      palazzetto=_html.unescape(pal.group(1)).strip() if pal else None,
                      loghi={G.squadra_id(LEGA, casa): loghi.get("home"),
                             G.squadra_id(LEGA, osp): loghi.get("away")})
        r["url"] = f"{HOSTED}/competition/{COMPETIZIONI.get(stagione, '')}/match/{gid}/boxscore"
        out.append(r)
    return out


@G.calendario("slb")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    comp = COMPETIZIONI.get(stagione)
    if comp is None:
        return []
    base = f"{HOSTED}/competition/{comp}/schedule"
    r = client.get(base)
    r.raise_for_status()
    out = []
    for n in giornate(r.text):
        p = client.get(f"{base}?{_PARAMETRI}&roundNumber={n}")
        p.raise_for_status()
        out += calendario_da_pagina(p.text, scheda["codice"], stagione, n)
    return out
