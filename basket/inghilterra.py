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
    """«Sep 18, 2026, 7:30 PM» o «9 Apr 2026, 7:00 pm» -> ("2026-09-18", "19:30") (ora locale)."""
    t = testo.strip()
    for formato in ("%b %d, %Y, %I:%M %p", "%d %b %Y, %I:%M %p"):
        try:
            d = datetime.strptime(t, formato)  # noqa: DTZ007 (ora locale)
        except ValueError:
            continue
        return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")
    for formato in ("%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(t, formato).date().isoformat(), None  # noqa: DTZ007
        except ValueError:
            continue
    return None, None


def calendario_da_pagina(testo: str, campionato: str, stagione: str, giornata: int | None,
                         lega: str = LEGA, hosted: str = HOSTED, comp: int | None = None) -> list[dict]:
    """Le partite della pagina di una giornata nel formato di :func:`genius.partita`.

    Vale per ogni lega con le pagine «hosted» di Genius Sports (``lega``, ``hosted`` e ``comp``
    indicano lega, indirizzo e competizione). Senza ``giornata`` la giornata è la settimana dalla
    prima partita della pagina."""
    out = []
    comp = comp or COMPETIZIONI.get(stagione, "")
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
        r = G.partita(lega, campionato, stagione, gid, giornata, data, ora, casa, osp, stato=stato_g,
                      punti_casa=int(punti["home"]) if finita else None,
                      punti_ospite=int(punti["away"]) if finita else None,
                      palazzetto=_html.unescape(pal.group(1)).strip() if pal else None,
                      loghi={G.squadra_id(lega, casa): loghi.get("home"),
                             G.squadra_id(lega, osp): loghi.get("away")})
        r["url"] = f"{hosted}/competition/{comp}/match/{gid}/boxscore"
        out.append(r)
    return per_settimana(out) if giornata is None else out


def per_settimana(righe: list[dict]) -> list[dict]:
    """Per le leghe senza giornate: la giornata è la settimana dalla prima partita (1, 2, …)."""
    date_ = sorted(r["data"] for r in righe if r["data"])
    inizio = datetime.fromisoformat(date_[0]) if date_ else None
    for r in righe:
        r["giornata"] = (datetime.fromisoformat(r["data"]) - inizio).days // 7 + 1 if r["data"] and inizio else 0
    return righe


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
