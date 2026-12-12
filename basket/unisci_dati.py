"""Scaricamento in parallelo: ogni gruppo di leghe lavora su una copia del database, poi si riunisce.

I raccoglitori delle varie leghe (LNP, femminile, Serie A, coppe, FIBA LiveStats, NCAA) parlano con
siti diversi ma scrivono tutti nello stesso database SQLite, che accetta un solo scrittore alla volta
e che ogni raccoglitore tiene occupato per tutto lo scaricamento. In sequenza l'aggiornamento durava
40-70 minuti; in parallelo ognuno scrive sulla propria copia e alla fine le copie si riuniscono:

- ``prepara(gruppi)``: una copia del database per gruppo (``data/parallelo/<gruppo>.sqlite``);
- ``unisci()``: per ogni copia, i campionati che il gruppo ha cambiato tornano nel database principale
  (tolte le righe vecchie di quei campionati, entrano quelle della copia); squadre, giocatori e
  anagrafica, comuni a tutti, si aggiornano riga per riga. Due gruppi che cambiano lo stesso
  campionato sono un errore: il database principale resta com'era.

Le cronache sono file separati (``data/cronaca``): i gruppi le scrivono direttamente al loro posto.

Da riga di comando: ``python -m basket.unisci_dati prepara lnp lbf …`` e ``python -m basket.unisci_dati unisci``.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from . import config, db

CARTELLA = config.DB_PATH.parent / "parallelo"

# tabelle che appartengono a un campionato: come trovare le righe di un campionato, nella copia o
# nel principale (``{s}`` = schema). Si sostituiscono per intero i campionati cambiati.
PER_CAMPIONATO = {
    "partite": "campionato_id = :c",
    "calendario": "campionato_id = :c",
    "iscritte": "campionato_id = :c",
    "box_squadra": "partita_id IN (SELECT partita_id FROM {s}.partite WHERE campionato_id = :c)",
    "box_giocatore": "partita_id IN (SELECT partita_id FROM {s}.partite WHERE campionato_id = :c)",
    "pbp_qualita": "partita_id IN (SELECT partita_id FROM {s}.partite WHERE campionato_id = :c)",
}
# tabelle comuni a tutte le leghe: si aggiornano solo le righe nuove o cambiate
COMUNI = ("campionati", "squadre", "giocatori", "giocatori_info")


def copia_di(gruppo: str, cartella: Path = CARTELLA) -> Path:
    return cartella / f"{gruppo}.sqlite"


def prepara(gruppi: list[str], principale: Path = config.DB_PATH, cartella: Path = CARTELLA) -> list[Path]:
    """Una copia coerente del database per ogni gruppo (le copie di un giro precedente si buttano)."""
    if cartella.exists():
        shutil.rmtree(cartella)
    cartella.mkdir(parents=True)
    db.connect(principale).close()          # tabelle e colonne aggiornate prima di copiare
    out = []
    for g in gruppi:
        dest = copia_di(g, cartella)
        sorgente = sqlite3.connect(principale)
        copia = sqlite3.connect(dest)
        sorgente.backup(copia)
        copia.close()
        sorgente.close()
        out.append(dest)
    return out


def _tabelle(conn, schema: str) -> set[str]:
    return {r[0] for r in conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type = 'table'")}


def _colonne(conn, tabella: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA main.table_info({tabella})")]


def campionati_cambiati(conn, schema: str) -> set[str]:
    """I campionati le cui righe nella copia (allegata come ``schema``) differiscono dal principale."""
    presenti = _tabelle(conn, schema) & _tabelle(conn, "main")
    cambiati: set[str] = set()
    for tabella in ("partite", "calendario", "iscritte"):
        if tabella not in presenti:
            continue
        cols = ", ".join(_colonne(conn, tabella))
        for a, b in ((schema, "main"), ("main", schema)):
            cambiati |= {r[0] for r in conn.execute(
                f"SELECT DISTINCT campionato_id FROM (SELECT {cols} FROM {a}.{tabella} "
                f"EXCEPT SELECT {cols} FROM {b}.{tabella})")}
    for tabella in ("box_squadra", "box_giocatore", "pbp_qualita"):
        if tabella not in presenti:
            continue
        cols = ", ".join(_colonne(conn, tabella))
        for a, b in ((schema, "main"), ("main", schema)):
            cambiati |= {r[0] for r in conn.execute(
                f"SELECT DISTINCT p.campionato_id FROM (SELECT {cols} FROM {a}.{tabella} "
                f"EXCEPT SELECT {cols} FROM {b}.{tabella}) d JOIN {a}.partite p ON p.partita_id = d.partita_id")}
    cambiati.discard(None)
    return cambiati


def _differenze_comuni(conn, schema: str) -> dict[str, str]:
    """Le righe delle tabelle comuni che la copia ha aggiunto o cambiato rispetto al principale, in
    tabelle temporanee: si calcolano per tutte le copie prima di toccare il principale, altrimenti una
    copia rimetterebbe le righe vecchie che un altro gruppo ha appena aggiornato."""
    presenti = _tabelle(conn, schema) & _tabelle(conn, "main")
    out = {}
    for tabella in COMUNI:
        if tabella in presenti:
            cols = ", ".join(_colonne(conn, tabella))
            tmp = f"diff_{schema}_{tabella}"
            conn.execute(f"DROP TABLE IF EXISTS temp.{tmp}")
            conn.execute(f"CREATE TEMP TABLE {tmp} AS SELECT {cols} FROM {schema}.{tabella} "
                         f"EXCEPT SELECT {cols} FROM main.{tabella}")
            out[tabella] = tmp
    return out


def _riporta(conn, schema: str, campionati: set[str], comuni: dict[str, str]) -> None:
    """Nel principale le righe dei ``campionati`` diventano quelle della copia; le tabelle comuni
    prendono le righe nuove o cambiate (``comuni``: tabella → righe calcolate prima)."""
    presenti = _tabelle(conn, schema) & _tabelle(conn, "main")
    # prima le tabelle che dipendono dalle partite (il filtro passa per le partite del principale)
    ordine = ["box_squadra", "box_giocatore", "pbp_qualita", "partite", "calendario", "iscritte"]
    for c in sorted(campionati):
        for tabella in ordine:
            if tabella in presenti:
                conn.execute(f"DELETE FROM main.{tabella} WHERE " + PER_CAMPIONATO[tabella].format(s="main"), {"c": c})
        for tabella in reversed(ordine):
            if tabella in presenti:
                cols = ", ".join(_colonne(conn, tabella))
                conn.execute(f"INSERT INTO main.{tabella} ({cols}) SELECT {cols} FROM {schema}.{tabella} WHERE "
                             + PER_CAMPIONATO[tabella].format(s=schema), {"c": c})
    for tabella, tmp in comuni.items():
        cols = ", ".join(_colonne(conn, tabella))
        conn.execute(f"INSERT OR REPLACE INTO main.{tabella} ({cols}) SELECT {cols} FROM temp.{tmp}")


def unisci(principale: Path = config.DB_PATH, cartella: Path = CARTELLA, togli: bool = True) -> dict[str, set[str]]:
    """Riporta nel principale quello che ogni copia ha cambiato: {gruppo: campionati}. Tutto in una
    transazione: se qualcosa non va (anche due gruppi sullo stesso campionato) il principale resta com'era."""
    copie = sorted(cartella.glob("*.sqlite")) if cartella.exists() else []
    if not copie:
        return {}
    conn = sqlite3.connect(principale, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = OFF")      # REPLACE cancella e reinserisce: niente controlli a metà
    esito: dict[str, set[str]] = {}
    try:
        # ogni copia con il suo nome: dentro una transazione non si può staccare un database
        schemi = {}
        for i, p in enumerate(copie):
            schemi[p.stem] = f"copia{i}"
            conn.execute(f"ATTACH DATABASE ? AS copia{i}", (str(p),))
        cambi = {g: campionati_cambiati(conn, s) for g, s in schemi.items()}
        for g, s in schemi.items():
            for t in sorted(_tabelle(conn, s) - set(PER_CAMPIONATO) - set(COMUNI)):
                if t in _tabelle(conn, "main") and conn.execute(
                        f"SELECT 1 FROM (SELECT * FROM {s}.{t} EXCEPT SELECT * FROM main.{t}) LIMIT 1").fetchone():
                    print(f"::warning::Gruppo {g}: la tabella {t} è cambiata ma non si riunisce (unisci_dati.py)")
        comuni = {g: _differenze_comuni(conn, s) for g, s in schemi.items()}
        visti: dict[str, str] = {}
        for g, camps in cambi.items():
            for c in camps:
                if c in visti:
                    raise RuntimeError(f"il campionato {c} è cambiato in due gruppi ({visti[c]} e {g})")
                visti[c] = g
        conn.execute("BEGIN")
        for g, s in schemi.items():
            _riporta(conn, s, cambi[g], comuni[g])
            esito[g] = cambi[g]
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        for nome in [r[1] for r in conn.execute("PRAGMA database_list") if r[1] not in ("main", "temp")]:
            conn.execute(f"DETACH DATABASE {nome}")
        conn.close()
    if togli:
        shutil.rmtree(cartella, ignore_errors=True)
    return esito


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="azione", required=True)
    p = sub.add_parser("prepara", help="una copia del database per ogni gruppo")
    p.add_argument("gruppi", nargs="+")
    sub.add_parser("unisci", help="riporta nel database principale le copie dei gruppi")
    args = ap.parse_args(argv)
    inizio = time.time()
    if args.azione == "prepara":
        for c in prepara(args.gruppi):
            print(c)
    else:
        for g, camps in unisci().items():
            print(f"{g}: {', '.join(sorted(camps)) or 'nessun campionato cambiato'}")
    print(f"({round(time.time() - inizio)} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
