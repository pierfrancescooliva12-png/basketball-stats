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
import sqlite3
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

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
    # nel file FIBA i supplementari ricominciano da 1 («periodType» OVERTIME)
    periodi = max([int(e.get("period") or 0) + (4 if e.get("periodType") == "OVERTIME" else 0)
                   for e in fiba.get("pbp") or []] + [4])
    minuti = 200 + 25 * max(0, periodi - 4)
    box = {}
    visti = set()
    for k, lato in (("1", "casa"), ("2", "ospite")):
        t = fiba["tm"][k]
        nome = (nomi[0 if lato == "casa" else 1] if nomi else None) or t.get("name")
        giocatori = []
        for n, p in t.get("pl", {}).items():
            riga = _riga(p)
            if not riga["minuti"] and not any(v for c, v in riga.items() if c != "valutazione"):
                continue                                  # a referto ma non entrato
            # «assistId»: codice già pronto, per le leghe con nomi abbreviati (possibili omonimi)
            gid = p.get("assistId") or giocatore_id(lega, p.get("firstName", ""), p.get("familyName", ""))
            if gid in visti:              # due giocatori con lo stesso nome nella partita: uno per codice
                gid = p["assistId"] = giocatore_id(lega, p.get("firstName", ""),
                                                   f"{p.get('familyName', '')} #{k}-{p.get('shirtNumber') or n}")
            visti.add(gid)
            giocatori.append({
                "giocatore_id": gid,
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


_DALLA_FONTE = re.compile(r"statistiche (FIBA )?non disponibili|tabellino non disponibile|"
                          r"punti (casa|ospite): FIBA \d+, calendario \d+")


def dalla_fonte(exc: Exception) -> bool:
    """L'errore viene dalla fonte (dati non ancora pubblicati o incoerenti, sito non raggiungibile),
    non dal codice: la partita si riprova al prossimo aggiornamento."""
    if isinstance(exc, requests.RequestException):
        codice = getattr(getattr(exc, "response", None), "status_code", None)
        return codice is None or codice in (403, 404, 408, 429) or codice >= 500
    if isinstance(exc, RuntimeError) and str(exc).startswith("Impossibile scaricare"):
        return True                         # sito che non risponde dopo i tentativi del client
    return isinstance(exc, ValueError) and bool(_DALLA_FONTE.search(str(exc)))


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
    url = g.get("url") or PAGINA.format(org=g.get("org") or "ASSIST", id=g["genius_id"])
    db.save_partita(conn, g, box, url)
    if fiba.get("tm"):
        lbf.salva_foto(conn, fiba, lbf.abbina(fiba, box))
    if not fiba.get("pbp"):
        return {"cronaca": False}
    eventi, _ = lbf.cronaca(fiba, box)
    if not eventi:                               # cronaca vuota: resta il tabellino
        return {"cronaca": False}
    pid = db.partita_id(g["stagione"], g["gameid"])
    qual = P.quality(eventi, (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]))
    # «tolleranza_minuti»: le fonti con i minuti del tabellino arrotondati all'intero (NCAA)
    stints, q2 = lbf.quintetti(eventi, box, fiba.get("tolleranza_minuti", 1.0))
    for s in stints:
        s["squadra_id"] = box[s["lato"]]["id"]
    qual |= {"zone_affidabili": True, "quintetti_ok": bool(q2["quintetti_ok"] and qual["punteggio_ok"]),
             "errore_minuti": q2["errore_minuti"]}
    db.save_pbp(conn, pid, box["casa"]["id"], box["ospite"]["id"], {"eventi": eventi}, stints, qual)
    return {"cronaca": True, **qual}


# Calendari: per ogni lega una funzione (client, scheda, stagione) -> righe di :func:`partita`.
# La scheda è quella di config.CAMPIONATI_GENIUS (con il codice in «codice»); la funzione si
# registra con @calendario("nome") e la scheda la richiama con {"calendario": "nome"}.
CALENDARI: dict = {}
# Leghe che non pubblicano il file FIBA: una funzione (client, riga di calendario) -> partita nel
# formato del file FIBA (tm, pbp), registrata con @scaricatore("nome") come il calendario.
SCARICATORI: dict = {}


def calendario(nome: str):
    def registra(fn):
        CALENDARI[nome] = fn
        return fn
    return registra


def scaricatore(nome: str):
    def registra(fn):
        SCARICATORI[nome] = fn
        return fn
    return registra


def _carica_leghe() -> None:
    """Importa i moduli delle leghe, che registrano calendari e scaricatori."""
    from . import (  # noqa: F401
        aba,
        argentina,
        bbl,
        bnxt,
        brasile,
        feb,
        francia,
        giappone,
        grecia,
        hosted,
        inghilterra,
        israele,
        ncaa,
        plk,
        portorico,
        proa,
        romania,
        spagna,
        svizzera,
        ungheria,
    )


def aggiorna(conn, client, camp: str, stagione: str, partite: list[dict], oggi: date | None = None,
             scarica=None) -> dict:
    """Salva il calendario e importa le partite finite non ancora in archivio."""
    from . import config
    stats = {"nuove": 0, "errori": [], "dalla_fonte": [], "loghi": {}}
    db.upsert_campionato(conn, camp, stagione, config.CAMPIONATI.get(camp, camp))
    for g in partite:
        stats["loghi"].update({k: v for k, v in g.get("loghi", {}).items() if v})
    db.save_calendario(conn, partite)
    conn.commit()
    if partite and config.CAMPIONATI_GENIUS.get(camp, {}).get("calendario_intero"):
        tolte = db.togli_partite_sparite(conn, camp, stagione, {g["gameid"] for g in partite})
        if tolte:
            log.info("%s: %d partite non più in calendario tolte", camp, tolte)
    gia = db.downloaded_ids(conn)
    oggi = (oggi or datetime.now(ZoneInfo("Europe/Rome")).date()).isoformat()
    for g in partite:
        pid = db.partita_id(stagione, g["gameid"])
        giocata = g.get("stato") == "finished" or (g.get("data") or "9999") <= oggi
        if pid in gia or not giocata or g.get("stato") in ("cancelled", "postponed"):
            continue
        try:
            dati = scarica(client, g) if scarica else None
            if scarica and not dati:
                raise ValueError("statistiche non disponibili")
            # gli scaricatori possono dare i loghi che il calendario non ha
            stats["loghi"].update({k: v for k, v in ((dati or {}).pop("loghi", None) or {}).items() if v})
            q = importa_partita(conn, client, g, dati)
        except (requests.RequestException, ValueError, KeyError, StopIteration, sqlite3.IntegrityError) as exc:
            if isinstance(exc, sqlite3.IntegrityError):   # dati della partita incoerenti: solo lei salta
                conn.rollback()
            if "non ancora finita" in str(exc):
                continue
            # partita di oggi non ancora chiusa nel calendario: il file FIBA non è ancora pubblico
            codice = getattr(getattr(exc, "response", None), "status_code", None)
            if codice in (403, 404) and g.get("stato") != "finished":
                continue
            if dalla_fonte(exc):
                log.warning("%s: %s", pid, exc)
                stats["dalla_fonte"].append(f"{pid}: {exc}")
            else:
                log.error("%s: %s", pid, exc)
                stats["errori"].append(f"{pid}: {exc}")
            continue
        g["stato"] = "finished"
        db.save_calendario(conn, [g])            # risultato e stato in calendario
        conn.commit()
        gia.add(pid)
        stats["nuove"] += 1
        log.info("%s %s: %s %s-%s %s · cronaca %s", camp, g["giornata"], g["squadra_casa"], g["punti_casa"],
                 g["punti_ospite"], g["squadra_ospite"],
                 ("quintetti esatti" if q.get("quintetti_ok") else "quintetti da verificare")
                 if q.get("cronaca") else "assente")
    return stats


def main(argv=None) -> int:
    import argparse
    import inspect
    import sys

    from . import config
    from .client import RateLimitedClient
    ap = argparse.ArgumentParser(description="Aggiorna i campionati con le statistiche FIBA LiveStats")
    ap.add_argument("--campionati", default=",".join(config.CAMPIONATI_GENIUS))
    ap.add_argument("--stagione", default=config.STAGIONE)
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    scelti = [c.strip() for c in args.campionati.split(",") if c.strip() in config.CAMPIONATI_GENIUS]
    if not scelti:
        log.info("Nessun campionato FIBA LiveStats da aggiornare")
        return 0
    _carica_leghe()
    client = RateLimitedClient(min_interval=lbf.INTERVALLO_S)
    conn = db.connect(args.db)
    errori, fonte = [], []
    for camp in scelti:
        scheda = {"codice": camp, **config.CAMPIONATI_GENIUS[camp]}
        fn = CALENDARI.get(scheda.get("calendario", ""))
        if fn is None:
            errori.append(f"{camp}: calendario «{scheda.get('calendario')}» non disponibile")
            continue
        try:
            # i calendari che lo chiedono leggono anche le partite già in archivio
            extra = {"conn": conn} if "conn" in inspect.signature(fn).parameters else {}
            partite = fn(client, scheda, args.stagione, **extra)
        except Exception as exc:  # noqa: BLE001 - una lega che non risponde non ferma le altre
            (fonte if dalla_fonte(exc) else errori).append(f"{camp}: calendario non letto ({exc})")
            continue
        try:
            s = aggiorna(conn, client, camp, args.stagione, partite,
                         scarica=SCARICATORI.get(scheda.get("calendario", "")))
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            (fonte if dalla_fonte(exc) else errori).append(f"{camp}: aggiornamento interrotto ({exc})")
            continue
        log.info("%s: %d partite in calendario, %d nuove, %d errori", camp, len(partite), s["nuove"], len(s["errori"]))
        db.salva_loghi(conn, s["loghi"])
        errori += s["errori"]
        fonte += s["dalla_fonte"]
    conn.close()
    log.info("Richieste HTTP effettuate: %d", client.n_requests)
    if fonte:
        # problemi della fonte (statistiche non ancora pubblicate, punteggi diversi tra calendario e
        # tabellino, sito irraggiungibile): si riprova a ogni aggiornamento e non fanno fallire l'esito
        log.warning("Partite in attesa della fonte (%d), si riprova al prossimo aggiornamento:\n  %s",
                    len(fonte), "\n  ".join(fonte))
    if errori:
        log.error("Partite non importate (%d):\n  %s", len(errori), "\n  ".join(errori))
        return 1
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    # con «python -m» questo file è «__main__»: le leghe si registrano nel modulo basket.genius,
    # quindi si usa la main di quel modulo
    from basket.genius import main as _main
    raise SystemExit(_main())
