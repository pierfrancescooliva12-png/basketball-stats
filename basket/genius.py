"""Partite dalle statistiche live FIBA (Genius Sports) senza un sito di lega di riferimento.

Molte leghe del mondo pubblicano le partite con FIBA LiveStats: per ogni partita il file
``fibalivestats.dcd.shared.geniussports.com/data/<id>/data.json`` contiene tabellino, cronaca
azione per azione con le coordinate dei tiri e i cambi. Qui il tabellino si ricava da quel file
(senza un secondo tabellino ufficiale come per la Lega Basket Femminile), la cronaca e i quintetti
con le stesse funzioni di :mod:`basket.lbf`.

Ogni lega ha bisogno solo del suo calendario, cioè degli id FIBA delle partite: lo fornisce un
«calendario» (una funzione per lega) nel formato di :func:`partita`.

Identificativi: il file FIBA non ha codici stabili per squadre e giocatori, quindi si ricavano dal
nome, separati per lega (famiglia di campionati): la stessa squadra resta la stessa tra una
stagione e l'altra finché non cambia nome.
"""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata

from . import db, lbf
from . import pbp as P

log = logging.getLogger(__name__)

FIBA = lbf.FIBA
PAGINA = "https://fibalivestats.dcd.shared.geniussports.com/u/{org}/{id}/"
BASE_SQUADRE = 600_000_000          # LNP fino a qualche milione, coppe da 700, Serie A 800, LBF 900


# lettere che la scomposizione Unicode non riduce a una lettera semplice
_LETTERE = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "đ": "d", "Đ": "d", "ß": "ss",
                          "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "ı": "i", "þ": "th", "ð": "d"})


def _chiave(s: str | None) -> str:
    s = (s or "").translate(_LETTERE)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _hash(*parti: str) -> int:
    return int(hashlib.sha1("|".join(parti).encode()).hexdigest()[:12], 16)


def squadra_id(lega: str, nome: str) -> int:
    """Codice ASSIST della squadra: dal nome, dentro la lega."""
    return BASE_SQUADRE + _hash(lega, _chiave(nome)) % 90_000_000


def giocatore_id(lega: str, nome: str, cognome: str) -> str:
    """Codice ASSIST del giocatore: dal nome, dentro la lega (es. GSXXXXXXXXXX)."""
    return "GS" + format(_hash(lega, _chiave(cognome), _chiave(nome)), "012x")[:10].upper()


def _minuti(s: str | None) -> float:
    """«26:10» -> 26,17 minuti."""
    if not s or ":" not in s:
        return 0.0
    m, sec = s.split(":", 1)
    try:
        return round(int(m) + int(sec) / 60, 2)
    except ValueError:
        return 0.0


def _riga(p: dict, pre: str = "s") -> dict:
    def g(k):
        return p.get(pre + k) or 0

    r = {"minuti": _minuti(p.get(pre + "Minutes")), "punti": g("Points"),
         "t2m": g("TwoPointersMade"), "t2a": g("TwoPointersAttempted"),
         "t3m": g("ThreePointersMade"), "t3a": g("ThreePointersAttempted"),
         "tlm": g("FreeThrowsMade"), "tla": g("FreeThrowsAttempted"),
         "rimb_off": g("ReboundsOffensive"), "rimb_dif": g("ReboundsDefensive"),
         "rimb_tot": g("ReboundsTotal"), "assist": g("Assists"), "perse": g("Turnovers"),
         "recuperate": g("Steals"), "stoppate": g("Blocks"), "stoppate_subite": g("BlocksReceived"),
         "falli_commessi": g("FoulsPersonal"), "falli_subiti": g("FoulsOn")}
    # valutazione (formula europea): positivi meno tiri sbagliati, perse, falli e stoppate subite
    r["valutazione"] = (r["punti"] + r["rimb_tot"] + r["assist"] + r["recuperate"] + r["stoppate"]
                        + r["falli_subiti"] - (r["t2a"] - r["t2m"]) - (r["t3a"] - r["t3m"])
                        - (r["tla"] - r["tlm"]) - r["perse"] - r["falli_commessi"] - r["stoppate_subite"])
    return r


def tabellino(fiba: dict, lega: str, nomi: tuple[str, str] | None = None) -> dict:
    """Il box score nel formato di scraper.parse_boxscore, dal solo file FIBA.

    ``nomi`` (casa, ospite) sono i nomi del calendario della lega, se diversi da quelli FIBA."""
    periodi = max([int(e.get("period") or 0) for e in fiba.get("pbp") or []] + [4])
    minuti = 200 + 25 * max(0, periodi - 4)
    box = {}
    for k, lato in (("1", "casa"), ("2", "ospite")):
        t = fiba["tm"][k]
        nome = (nomi[0 if lato == "casa" else 1] if nomi else None) or t.get("name")
        giocatori = []
        for p in t.get("pl", {}).values():
            riga = _riga(p)
            if not riga["minuti"] and not any(v for c, v in riga.items() if c != "valutazione"):
                continue                                  # a referto ma non entrato
            giocatori.append({
                "giocatore_id": giocatore_id(lega, p.get("firstName", ""), p.get("familyName", "")),
                "nome": f"{p.get('firstName', '')} {p.get('familyName', '')}".strip(),
                "numero": p.get("shirtNumber"), "quintetto": bool(p.get("starter")), "oer": None, **riga})
        sq = {"rimb_off": t.get("tot_sReboundsTeamOffensive") or 0,
              "rimb_dif": t.get("tot_sReboundsTeamDefensive") or 0,
              "perse": t.get("tot_sTurnoversTeam") or 0}
        tot = {c: sum(g[c] for g in giocatori) for c in _riga({}) if c != "minuti"} | {"minuti": minuti}
        tot["punti"] = t.get("score", tot["punti"])
        # i totali ASSIST comprendono la riga «Squadra»
        tot["rimb_off"] += sq["rimb_off"]
        tot["rimb_dif"] += sq["rimb_dif"]
        tot["rimb_tot"] = tot["rimb_off"] + tot["rimb_dif"]
        tot["perse"] += sq["perse"]
        box[lato] = {"id": squadra_id(lega, nome), "nome": nome, "giocatori": giocatori,
                     "totali": tot, "riga_squadra": sq}
    box["parziali"] = [{"periodo": i, "casa": fiba["tm"]["1"].get(f"p{i}_score") or 0,
                        "ospite": fiba["tm"]["2"].get(f"p{i}_score") or 0}
                       for i in range(1, periodi + 1)
                       if f"p{i}_score" in fiba["tm"]["1"] or i <= 4]
    return box


def finita(fiba: dict | None) -> bool:
    """La partita è finita (l'ultima azione della cronaca è la fine della partita)."""
    pbp = (fiba or {}).get("pbp") or []
    return any(e.get("actionType") == "game" and e.get("subType") == "end" for e in pbp)


def partita(lega: str, campionato: str, stagione: str, genius_id: int | str, giornata: int,
            data: str | None, ora: str | None, casa: str, ospite: str, **extra) -> dict:
    """Una riga di calendario nel formato ASSIST (le squadre per nome, codici ricavati dal nome)."""
    return {"gameid": f"{campionato}_{genius_id}", "genius_id": str(genius_id), "lega": lega,
            "campionato": campionato, "stagione": stagione, "giornata": giornata, "data": data, "ora": ora,
            "squadra_casa_id": squadra_id(lega, casa), "squadra_casa": casa,
            "squadra_ospite_id": squadra_id(lega, ospite), "squadra_ospite": ospite,
            "punti_casa": extra.get("punti_casa"), "punti_ospite": extra.get("punti_ospite"),
            "palazzetto": extra.get("palazzetto"), "stato": extra.get("stato", "ready"),
            "stream_url": None, "loghi": extra.get("loghi", {}), "org": extra.get("org")}


def importa_partita(conn, client, g: dict, fiba: dict | None = None) -> dict:
    """Scarica (se serve) il file FIBA di una partita giocata e la salva. Restituisce la qualità."""
    fiba = fiba or lbf._json(client, FIBA.format(g["genius_id"]))
    if not fiba or not fiba.get("tm"):
        raise ValueError("statistiche FIBA non disponibili")
    if not finita(fiba):
        raise ValueError("partita non ancora finita")
    box = tabellino(fiba, g["lega"], (g["squadra_casa"], g["squadra_ospite"]))
    for lato, chiave in (("casa", "punti_casa"), ("ospite", "punti_ospite")):
        tot = box[lato]["totali"]["punti"]
        if g.get(chiave) is not None and g[chiave] != tot:
            raise ValueError(f"punti {lato}: FIBA {tot}, calendario {g[chiave]}")
        g[chiave] = tot
        somma = sum(x["punti"] for x in box[lato]["giocatori"])
        if somma != tot:
            log.warning("%s: punti %s dei giocatori %d, totale %d", g["gameid"], lato, somma, tot)
    url = PAGINA.format(org=g.get("org") or "ASSIST", id=g["genius_id"])
    db.save_partita(conn, g, box, url)
    if fiba.get("tm"):
        lbf.salva_foto(conn, fiba, lbf.abbina(fiba, box))
    if not fiba.get("pbp"):
        return {"cronaca": False}
    eventi, _ = lbf.cronaca(fiba, box)
    pid = db.partita_id(g["stagione"], g["gameid"])
    qual = P.quality(eventi, (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]))
    stints, q2 = lbf.quintetti(eventi, box)
    for s in stints:
        s["squadra_id"] = box[s["lato"]]["id"]
    qual |= {"zone_affidabili": True, "quintetti_ok": bool(q2["quintetti_ok"] and qual["punteggio_ok"]),
             "errore_minuti": q2["errore_minuti"]}
    db.save_pbp(conn, pid, box["casa"]["id"], box["ospite"]["id"], {"eventi": eventi}, stints, qual)
    return {"cronaca": True, **qual}
