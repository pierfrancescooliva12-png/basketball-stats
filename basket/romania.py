"""Romania, Liga Națională maschile e femminile dal sito della federazione (romania.basketball).

La pagina di ogni campionato contiene, tra i componenti serializzati, l'elenco completo delle
partite della stagione: squadre, data, giornata, punteggio e il codice della partita su FIBA
LiveStats. Tabellino, cronaca e quintetti arrivano poi dal file FIBA standard, come per le altre
leghe di :mod:`basket.genius`.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from . import genius as G
from .plk import _liste, dati

SITO = "https://www.romania.basketball"
LEGA = "rom"
LEGA_F = "romf"                         # squadre femminili con lo stesso nome di quelle maschili
ORG = "FRB"
PAGINE = {
    "lnbm": "/campionat-masculin/liga-nationala-de-baschet-masculin",
    "lnbf": "/campionat-feminin/liga-nationala-de-baschet-feminin",
}
_FUSO = ZoneInfo("Europe/Bucharest")


def _quando(iso: str | None) -> tuple[str | None, str | None]:
    """«2026-12-11T18:00:00.000Z» -> ("2026-12-11", "20:00"), ora di Bucarest."""
    if not iso:
        return None, None
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(_FUSO)
    return t.strftime("%Y-%m-%d"), t.strftime("%H:%M")


def _giornata(x: dict) -> int:
    try:
        return int(str(x.get("roundCode") or x.get("roundLabel") or "0").strip())
    except ValueError:
        return 0


def calendario_da_pagina(html: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite della pagina del campionato nel formato di :func:`genius.partita`."""
    lega = LEGA_F if campionato == "lnbf" else LEGA
    partite: dict[int, dict] = {}
    for x in _liste(dati(html), '"matches":'):
        # nei componenti serializzati la stessa partita torna più volte, a volte con le squadre
        # come riferimento («$…») invece che per esteso: si tengono solo le righe complete
        if isinstance(x, dict) and x.get("id") and isinstance(x.get("home"), dict) \
                and isinstance(x.get("away"), dict) and x["home"].get("name") and x["away"].get("name"):
            partite[x["id"]] = partite.get(x["id"], {}) | x
    out = []
    for x in sorted(partite.values(), key=lambda p: (p.get("startsAt") or "", p["id"])):
        casa, osp = x["home"], x["away"]
        data, ora = _quando(x.get("startsAt"))
        finita = x.get("state") == "final" and casa.get("score") is not None and osp.get("score") is not None
        r = G.partita(lega, campionato, stagione, x["id"], _giornata(x), data, ora,
                      casa["name"].strip(), osp["name"].strip(),
                      stato="finished" if finita else "ready",
                      punti_casa=casa["score"] if finita else None,
                      punti_ospite=osp["score"] if finita else None,
                      palazzetto=x.get("venue"), org=ORG,
                      loghi={G.squadra_id(lega, s["name"].strip()): s["logoUrl"]
                             for s in (casa, osp) if s.get("logoUrl")})
        out.append(r)
    return out


@G.calendario("rom")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    if stagione != "x2627":            # la pagina mostra solo la stagione in corso
        return []
    r = client.get(SITO + PAGINE[scheda["codice"]])
    r.raise_for_status()
    return calendario_da_pagina(r.text, scheda["codice"], stagione)
