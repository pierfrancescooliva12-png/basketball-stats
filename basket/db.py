"""Database SQLite: schema e scrittura dei dati estratti."""

import gzip
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS campionati (
    campionato_id TEXT NOT NULL,          -- codice lega sul sito (ita2, ita3_a, ...)
    stagione      TEXT NOT NULL,          -- codice stagione sul sito (x2627)
    nome          TEXT NOT NULL,
    PRIMARY KEY (campionato_id, stagione)
);

CREATE TABLE IF NOT EXISTS squadre (
    squadra_id    INTEGER PRIMARY KEY,    -- id squadra del sito (stabile tra stagioni)
    nome          TEXT NOT NULL,          -- denominazione più recente
    campionato_id TEXT,
    stagione      TEXT
);

CREATE TABLE IF NOT EXISTS giocatori (
    giocatore_id  TEXT PRIMARY KEY,       -- codice giocatore del sito (es. A94671)
    nome          TEXT NOT NULL
);

-- Calendario completo, anche partite non ancora giocate
CREATE TABLE IF NOT EXISTS calendario (
    partita_id        TEXT PRIMARY KEY,   -- {stagione}_{gameid}
    gameid            TEXT NOT NULL,
    campionato_id     TEXT NOT NULL,
    stagione          TEXT NOT NULL,
    giornata          INTEGER NOT NULL,
    data              TEXT,
    ora               TEXT,
    squadra_casa_id   INTEGER NOT NULL,
    squadra_ospite_id INTEGER NOT NULL,
    punti_casa        INTEGER,
    punti_ospite      INTEGER,
    palazzetto        TEXT,
    stato             TEXT
);

-- Partite giocate con box score scaricato
CREATE TABLE IF NOT EXISTS partite (
    partita_id        TEXT PRIMARY KEY,
    gameid            TEXT NOT NULL,
    campionato_id     TEXT NOT NULL,
    stagione          TEXT NOT NULL,
    giornata          INTEGER NOT NULL,
    data              TEXT,
    ora               TEXT,
    squadra_casa_id   INTEGER NOT NULL REFERENCES squadre(squadra_id),
    squadra_ospite_id INTEGER NOT NULL REFERENCES squadre(squadra_id),
    punti_casa        INTEGER NOT NULL,
    punti_ospite      INTEGER NOT NULL,
    palazzetto        TEXT,
    parziali          TEXT,               -- JSON [{periodo, casa, ospite}]
    url               TEXT,
    scaricata_il      TEXT
);

CREATE TABLE IF NOT EXISTS box_giocatore (
    partita_id      TEXT NOT NULL REFERENCES partite(partita_id),
    giocatore_id    TEXT NOT NULL REFERENCES giocatori(giocatore_id),
    squadra_id      INTEGER NOT NULL REFERENCES squadre(squadra_id),
    numero          TEXT,
    quintetto       INTEGER,
    minuti          REAL,
    punti           INTEGER,
    t2m INTEGER, t2a INTEGER,
    t3m INTEGER, t3a INTEGER,
    tlm INTEGER, tla INTEGER,
    rimb_off INTEGER, rimb_dif INTEGER, rimb_tot INTEGER,
    assist INTEGER, perse INTEGER, recuperate INTEGER,
    stoppate INTEGER, stoppate_subite INTEGER,
    falli_commessi INTEGER, falli_subiti INTEGER,
    valutazione INTEGER,
    oer REAL,
    PRIMARY KEY (partita_id, giocatore_id)
);

-- Totali di squadra (comprendono la riga "Squadra": rimbalzi e perse di squadra)
CREATE TABLE IF NOT EXISTS box_squadra (
    partita_id      TEXT NOT NULL REFERENCES partite(partita_id),
    squadra_id      INTEGER NOT NULL REFERENCES squadre(squadra_id),
    avversario_id   INTEGER NOT NULL REFERENCES squadre(squadra_id),
    casa            INTEGER NOT NULL,     -- 1 = in casa, 0 = in trasferta
    minuti          REAL,
    punti           INTEGER,
    punti_subiti    INTEGER,
    t2m INTEGER, t2a INTEGER,
    t3m INTEGER, t3a INTEGER,
    tlm INTEGER, tla INTEGER,
    rimb_off INTEGER, rimb_dif INTEGER, rimb_tot INTEGER,
    assist INTEGER, perse INTEGER, recuperate INTEGER,
    stoppate INTEGER, stoppate_subite INTEGER,
    falli_commessi INTEGER, falli_subiti INTEGER,
    valutazione INTEGER,
    rimb_off_squadra INTEGER, rimb_dif_squadra INTEGER, perse_squadra INTEGER,
    PRIMARY KEY (partita_id, squadra_id)
);

-- Qualità della cronaca di ogni partita
CREATE TABLE IF NOT EXISTS pbp_qualita (
    partita_id      TEXT PRIMARY KEY REFERENCES partite(partita_id),
    n_eventi        INTEGER,
    punteggio_ok    INTEGER,              -- il punteggio della cronaca coincide col box score
    zone_affidabili INTEGER,              -- i canestri da 2 distinguono area / fuori area
    quintetti_ok    INTEGER,              -- minuti ricostruiti coerenti col box score
    errore_minuti   REAL                  -- scarto massimo (minuti) su un giocatore
);

-- Anagrafica giocatori (pagina giocatore del sito)
CREATE TABLE IF NOT EXISTS giocatori_info (
    giocatore_id  TEXT PRIMARY KEY REFERENCES giocatori(giocatore_id),
    data_nascita  TEXT,
    nazionalita   TEXT,
    altezza_cm    INTEGER,
    peso_kg       INTEGER,
    societa       TEXT,
    aggiornato_il TEXT
);

-- Squadre iscritte ai campionati che contengono anche partite contro squadre di altri campionati
-- (conference NCAA): le altre squadre di quelle partite sono «ospiti»
CREATE TABLE IF NOT EXISTS iscritte (
    campionato_id TEXT NOT NULL,
    stagione      TEXT NOT NULL,
    squadra_id    INTEGER NOT NULL,
    PRIMARY KEY (campionato_id, stagione, squadra_id)
);

CREATE INDEX IF NOT EXISTS idx_box_giocatore_giocatore ON box_giocatore(giocatore_id);
CREATE INDEX IF NOT EXISTS idx_box_giocatore_squadra ON box_giocatore(squadra_id);
CREATE INDEX IF NOT EXISTS idx_partite_campionato ON partite(campionato_id, stagione);
"""

BOX_FIELDS = [
    "minuti", "punti", "t2m", "t2a", "t3m", "t3a", "tlm", "tla",
    "rimb_off", "rimb_dif", "rimb_tot", "assist", "perse", "recuperate",
    "stoppate", "stoppate_subite", "falli_commessi", "falli_subiti", "valutazione",
]


# Colonne aggiunte dopo la prima versione: (tabella, colonna, tipo)
MIGRATIONS = [
    ("calendario", "stream_url", "TEXT"),
    ("giocatori_info", "ruolo", "TEXT"),
    ("giocatori_info", "maglia", "TEXT"),
    ("giocatori_info", "foto_url", "TEXT"),       # indirizzo della foto sul sito (non salvata)
    ("giocatori_info", "versione", "INTEGER"),    # 2: con ruolo, maglia e foto
    ("squadre", "logo_url", "TEXT"),              # indirizzo del logo (campionati femminili)
]
VERSIONE_INFO = 2


def connect(path: Path | str = config.DB_PATH, readonly: bool = False) -> sqlite3.Connection:
    path = Path(path)
    if readonly:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.executescript(SCHEMA)
        for table, col, typ in MIGRATIONS:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# tabelle con le partite: per ognuna come restringerla ai campionati scelti
_PER_CAMPIONATO = {
    "partite": "campionato_id IN ({c})",
    "calendario": "campionato_id IN ({c})",
    "previsioni": "campionato_id IN ({c})",
    "box_squadra": "partita_id IN (SELECT partita_id FROM main.partite WHERE campionato_id IN ({c}))",
    "box_giocatore": "partita_id IN (SELECT partita_id FROM main.partite WHERE campionato_id IN ({c}))",
    "pbp_qualita": "partita_id IN (SELECT partita_id FROM main.partite WHERE campionato_id IN ({c}))",
}


def campionati_presenti(conn: sqlite3.Connection) -> list[str]:
    """I campionati con partite o calendario in archivio."""
    return [r[0] for r in conn.execute("SELECT campionato_id FROM main.partite UNION "
                                       "SELECT campionato_id FROM main.calendario")]


def limita(conn: sqlite3.Connection, campionati, senza: tuple[str, ...] = ()) -> sqlite3.Connection:
    """La connessione vede solo le partite dei campionati scelti: viste temporanee con lo stesso
    nome delle tabelle (in SQLite hanno la precedenza), anche su un database in sola lettura.
    Squadre, giocatori e anagrafica restano interi. ``senza``: tabelle da lasciare intere (quelle
    su cui la stessa connessione deve scrivere)."""
    camps = [str(c) for c in campionati]
    elenco = ",".join("'" + c.replace("'", "''") + "'" for c in camps)
    esistenti = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")}
    for tabella, filtro in _PER_CAMPIONATO.items():
        if tabella in esistenti and tabella not in senza:
            conn.execute(f"DROP VIEW IF EXISTS temp.{tabella}")
            conn.execute(f"CREATE TEMP VIEW {tabella} AS SELECT * FROM main.{tabella} "
                         f"WHERE {filtro.format(c=elenco)}")
    return conn


def aggiungi_squadra(conn: sqlite3.Connection, campionato: str, squadra_id: int) -> str | None:
    """Sulla connessione già ristretta a ``campionato`` (limita) la squadra di un altro campionato con
    squadre ospiti entra come se fosse iscritta a questo, con tutta la sua stagione: le sue partite
    dell'altro campionato compaiono qui (senza quelle già presenti, giocate contro le iscritte) e le sue
    avversarie restano ospiti. Serve allo scouting di un'avversaria fuori conference della NCAA: il
    confronto è con le squadre del campionato di chi la studia. Rende il campionato di provenienza
    (None, senza cambiare nulla, se la squadra è già iscritta o non ha un campionato con ospiti)."""
    sid = int(squadra_id)
    r = conn.execute("SELECT campionato_id FROM main.iscritte WHERE squadra_id = ? AND campionato_id != ? "
                     "ORDER BY stagione DESC LIMIT 1", (sid, campionato)).fetchone() if ha_iscritte(conn) else None
    if r is None or conn.execute("SELECT 1 FROM main.iscritte WHERE squadra_id = ? AND campionato_id = ?",
                                 (sid, campionato)).fetchone():
        return None
    suo = r[0]
    qa, qs = "'" + campionato.replace("'", "''") + "'", "'" + suo.replace("'", "''") + "'"
    # la stessa partita nei due campionati ha lo stesso numero in fondo all'identificativo
    # (stagione_campionato_numero): si tiene la copia del campionato di chi studia
    numero = "substr(p.partita_id, length(p.stagione) + length(p.campionato_id) + 3)"
    for tabella in ("partite", "calendario"):
        colonne = [c[1] for c in conn.execute(f"PRAGMA main.table_info({tabella})")]
        scelte = ", ".join(f"{qa} AS campionato_id" if c == "campionato_id" else f"p.{c}" for c in colonne)
        conn.execute(f"DROP VIEW IF EXISTS temp.{tabella}")
        conn.execute(
            f"CREATE TEMP VIEW {tabella} AS SELECT * FROM main.{tabella} WHERE campionato_id = {qa} "
            f"UNION ALL SELECT {scelte} FROM main.{tabella} p WHERE p.campionato_id = {qs} "
            f"AND (p.squadra_casa_id = {sid} OR p.squadra_ospite_id = {sid}) AND NOT EXISTS ("
            f"SELECT 1 FROM main.{tabella} q WHERE q.campionato_id = {qa} AND q.stagione = p.stagione "
            f"AND q.partita_id = p.stagione || '_' || {qa} || '_' || {numero})")
    for tabella in ("box_squadra", "box_giocatore", "pbp_qualita"):
        conn.execute(f"DROP VIEW IF EXISTS temp.{tabella}")
        conn.execute(f"CREATE TEMP VIEW {tabella} AS SELECT * FROM main.{tabella} "
                     "WHERE partita_id IN (SELECT partita_id FROM temp.partite)")
    conn.execute("DROP VIEW IF EXISTS temp.iscritte")
    conn.execute(f"CREATE TEMP VIEW iscritte AS SELECT campionato_id, stagione, squadra_id FROM main.iscritte "
                 f"UNION SELECT {qa}, stagione, squadra_id FROM main.iscritte "
                 f"WHERE campionato_id = {qs} AND squadra_id = {sid}")
    return suo


def lega_intera(conn: sqlite3.Connection, lega: str, campionati) -> sqlite3.Connection:
    """La connessione vede una lega a conference come un campionato solo, con il codice ``lega``: tutte
    le partite e il calendario dei suoi ``campionati``, ognuna una volta (le partite tra conference
    diverse sono in archivio due volte: resta la copia con il primo identificativo), e iscritte tutte
    le squadre delle conference. Tabelle temporanee (anche su un database in sola lettura): si compongono
    una volta per connessione. Classifiche e graduatorie nazionali della NCAA."""
    q = "'" + lega.replace("'", "''") + "'"
    elenco = ",".join("'" + str(c).replace("'", "''") + "'" for c in campionati)
    esistenti = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")}
    # la stessa partita in due conference ha lo stesso numero in fondo (stagione_campionato_numero)
    numero = "substr({a}.partita_id, length({a}.stagione) + length({a}.campionato_id) + 3)"
    for tabella in ("partite", "calendario"):
        colonne = [c[1] for c in conn.execute(f"PRAGMA main.table_info({tabella})")]
        scelte = ", ".join(f"{q} AS campionato_id" if c == "campionato_id" else f"p.{c}" for c in colonne)
        conn.execute(f"DROP VIEW IF EXISTS temp.{tabella}")
        conn.execute(f"DROP TABLE IF EXISTS temp.{tabella}")
        conn.execute(
            f"CREATE TEMP TABLE {tabella} AS SELECT {scelte} FROM main.{tabella} p "
            f"WHERE p.campionato_id IN ({elenco}) AND p.partita_id IN ("
            f"SELECT MIN(x.partita_id) FROM main.{tabella} x WHERE x.campionato_id IN ({elenco}) "
            f"GROUP BY x.stagione, {numero.format(a='x')})")
        conn.execute(f"CREATE INDEX temp.ix_lega_{tabella} ON {tabella}(partita_id)")
    for tabella in ("box_squadra", "box_giocatore", "pbp_qualita"):
        if tabella in esistenti:
            conn.execute(f"DROP VIEW IF EXISTS temp.{tabella}")
            conn.execute(f"CREATE TEMP VIEW {tabella} AS SELECT * FROM main.{tabella} "
                         "WHERE partita_id IN (SELECT partita_id FROM temp.partite)")
    if "previsioni" in esistenti:
        conn.execute("DROP VIEW IF EXISTS temp.previsioni")
        conn.execute("CREATE TEMP VIEW previsioni AS SELECT * FROM main.previsioni WHERE 0")
    conn.execute("DROP VIEW IF EXISTS temp.iscritte")
    conn.execute(f"CREATE TEMP VIEW iscritte AS SELECT DISTINCT {q} AS campionato_id, stagione, squadra_id "
                 f"FROM main.iscritte WHERE campionato_id IN ({elenco})")
    return conn


def squadra_aggiunta(conn: sqlite3.Connection) -> tuple[int, str] | None:
    """(squadra, campionato) della squadra aggiunta a un campionato su questa connessione
    (aggiungi_squadra); None se non ce n'è."""
    try:
        r = conn.execute("SELECT squadra_id, campionato_id FROM temp.iscritte EXCEPT "
                         "SELECT squadra_id, campionato_id FROM main.iscritte").fetchone()
    except sqlite3.OperationalError:                 # nessuna squadra aggiunta
        return None
    return (int(r[0]), r[1]) if r else None


def senza_campionati_con_ospiti(conn: sqlite3.Connection, senza: tuple[str, ...] = ()) -> sqlite3.Connection:
    """La connessione non vede i campionati con squadre ospiti (le conference NCAA): hanno migliaia di
    partite, ripetute nelle due conference, e si aprono solo con il loro gruppo di campionati.
    Non cambia nulla se in archivio non ce ne sono."""
    if config.CON_OSPITI and ha_iscritte(conn):
        limita(conn, [c for c in campionati_presenti(conn) if c not in config.CON_OSPITI], senza)
    return conn


def senza_partite(conn: sqlite3.Connection, partite) -> sqlite3.Connection:
    """La connessione non vede più le partite indicate (tabellini, cronaca, calendario): viste temporanee
    sopra quelle già presenti (limita, aggiungi_squadra, lega_intera…) o sopra le tabelle. Serve ai filtri
    della piattaforma: le analisi di una squadra sulle sole partite scelte, con il resto del campionato
    com'è."""
    ids = sorted({str(x) for x in partite})
    if not ids:
        return conn
    elenco = ",".join("'" + x.replace("'", "''") + "'" for x in ids)
    esistenti = {r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")}
    viste = dict(conn.execute("SELECT name, sql FROM sqlite_temp_master WHERE type = 'view'").fetchall())
    for tabella in ("partite", "calendario", "box_squadra", "box_giocatore", "pbp_qualita"):
        if tabella not in esistenti:
            continue
        if tabella in viste:                       # la vista che c'è già diventa la base di quella nuova
            corpo = viste[tabella].split(" AS ", 1)[1]
            conn.execute(f"DROP VIEW temp.{tabella}")
        else:
            corpo = f"SELECT * FROM main.{tabella}"
        conn.execute(f"CREATE TEMP VIEW {tabella} AS SELECT * FROM ({corpo}) WHERE partita_id NOT IN ({elenco})")
    return conn


def partita_id(season: str, gameid: str) -> str:
    return f"{season}_{gameid}"


def upsert_campionato(conn, campionato_id: str, stagione: str, nome: str):
    conn.execute(
        "INSERT INTO campionati VALUES (?, ?, ?) "
        "ON CONFLICT(campionato_id, stagione) DO UPDATE SET nome = excluded.nome",
        (campionato_id, stagione, nome),
    )


def salva_loghi(conn, loghi: dict) -> None:
    """Indirizzo del logo per squadra (solo dove il sito lo pubblica, es. Lega Basket Femminile)."""
    conn.executemany("UPDATE squadre SET logo_url = ? WHERE squadra_id = ?",
                     [(u, int(s)) for s, u in loghi.items() if u])
    conn.commit()


def upsert_squadra(conn, squadra_id: int, nome: str, campionato_id: str, stagione: str):
    conn.execute(
        "INSERT INTO squadre (squadra_id, nome, campionato_id, stagione) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(squadra_id) DO UPDATE SET "
        "nome = excluded.nome, campionato_id = excluded.campionato_id, stagione = excluded.stagione "
        "WHERE excluded.stagione >= squadre.stagione",  # conserva i dati della stagione più recente
        (squadra_id, nome, campionato_id, stagione),
    )


def salva_iscritte(conn, campionato_id: str, stagione: str, squadre) -> None:
    """Le squadre iscritte a un campionato che contiene anche partite contro squadre di altri."""
    conn.execute("DELETE FROM iscritte WHERE campionato_id = ? AND stagione = ?", (campionato_id, stagione))
    conn.executemany("INSERT INTO iscritte VALUES (?, ?, ?)",
                     [(campionato_id, stagione, int(s)) for s in sorted(squadre)])


# le squadre di una partita che non sono iscritte al campionato della partita (solo per i campionati
# che hanno iscritte): si usa nelle interrogazioni come «AND NOT <ospite>» con le tabelle p e b
# («iscritte» senza «main.»: una connessione con una squadra aggiunta ha la sua vista, aggiungi_squadra)
OSPITE_SQL = ("(EXISTS (SELECT 1 FROM iscritte i WHERE i.campionato_id = p.campionato_id "
              "AND i.stagione = p.stagione) AND NOT EXISTS (SELECT 1 FROM iscritte i "
              "WHERE i.campionato_id = p.campionato_id AND i.stagione = p.stagione "
              "AND i.squadra_id = b.squadra_id))")


def ha_iscritte(conn) -> bool:
    """L'archivio ha campionati con squadre ospiti (tabella «iscritte» non vuota)."""
    try:
        return conn.execute("SELECT 1 FROM main.iscritte LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:                 # archivio senza la tabella
        return False


def ospiti(conn, stagione: str | None = None) -> set[tuple[str, str, int]]:
    """(stagione, campionato, squadra) delle squadre «ospiti»: giocano partite di un campionato a cui
    non sono iscritte. Vuoto per i campionati senza iscritte (tutte le squadre sono del campionato)."""
    if not ha_iscritte(conn):
        return set()
    righe = conn.execute(
        "SELECT DISTINCT p.stagione, p.campionato_id, b.squadra_id FROM box_squadra b "
        "JOIN partite p USING (partita_id) WHERE (:s IS NULL OR p.stagione = :s) AND " + OSPITE_SQL,
        {"s": stagione}).fetchall()
    return {(s, c, int(q)) for s, c, q in righe}


_ORA = re.compile(r"\d{1,2}:\d{2}")


def ora_valida(ora) -> str | None:
    """L'orario «HH:MM», oppure None: alcune leghe scrivono «da definire» al posto dell'orario
    (per esempio in ebraico) e un orario non leggibile rompeva il calendario della diretta."""
    ora = str(ora or "").strip()[:5]
    return ora if _ORA.fullmatch(ora) else None


def save_calendario(conn, games: list[dict]):
    for g in games:
        # «campionato_casa/ospite»: il campionato della squadra, se diverso da quello della partita
        upsert_squadra(conn, g["squadra_casa_id"], g["squadra_casa"],
                       g.get("campionato_casa") or g["campionato"], g["stagione"])
        upsert_squadra(conn, g["squadra_ospite_id"], g["squadra_ospite"],
                       g.get("campionato_ospite") or g["campionato"], g["stagione"])
        conn.execute(
            "INSERT OR REPLACE INTO calendario (partita_id, gameid, campionato_id, stagione, "
            "giornata, data, ora, squadra_casa_id, squadra_ospite_id, punti_casa, punti_ospite, "
            "palazzetto, stato, stream_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (partita_id(g["stagione"], g["gameid"]), g["gameid"], g["campionato"], g["stagione"],
             g["giornata"], g["data"], ora_valida(g["ora"]), g["squadra_casa_id"], g["squadra_ospite_id"],
             g["punti_casa"], g["punti_ospite"], g["palazzetto"], g["stato"],
             g.get("stream_url")),
        )


def togli_doppioni_calendario(conn, campionato: str, stagione: str) -> int:
    """La Lega a volte ripubblica le stesse partite con un codice nuovo e quello vecchio resta in
    calendario (dicembre 2026, Serie B: tutte le partite dalla 12ª giornata in poi due volte). Per
    ogni partita (giornata, data, casa, ospite) se ne tiene una sola: quella scaricata se c'è,
    altrimenti quella col codice più basso. Toglie anche le previsioni delle copie. Righe tolte."""
    rows = conn.execute(
        "SELECT c.partita_id, c.giornata, c.data, c.squadra_casa_id, c.squadra_ospite_id, "
        "p.partita_id IS NOT NULL FROM calendario c LEFT JOIN partite p USING (partita_id) "
        "WHERE c.campionato_id = ? AND c.stagione = ?", (campionato, stagione)).fetchall()

    def ordine(r):                    # prima le scaricate, poi il codice numerico più basso
        coda = str(r[0]).rsplit("_", 1)[-1]
        return (not r[5], int(coda) if coda.isdigit() else float("inf"), str(r[0]))

    gruppi: dict[tuple, list] = {}
    for r in rows:
        gruppi.setdefault((r[1], r[2], r[3], r[4]), []).append(r)
    via = [r[0] for g in gruppi.values() if len(g) > 1 for r in sorted(g, key=ordine)[1:] if not r[5]]
    if not via:
        return 0
    conn.executemany("DELETE FROM calendario WHERE partita_id = ?", [(x,) for x in via])
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'previsioni'").fetchone():
        conn.executemany("DELETE FROM previsioni WHERE partita_id = ?", [(x,) for x in via])
    conn.commit()
    return len(via)


def togli_partite_sparite(conn, campionato: str, stagione: str, gameids: set[str]) -> int:
    """Toglie dal calendario le partite da giocare che la fonte non pubblica più (es. All-Star o
    esibizioni escluse dopo), con le loro previsioni e le squadre rimaste senza partite in nessun
    campionato. Solo per le fonti che danno sempre il calendario intero. Righe tolte."""
    rows = conn.execute(
        "SELECT c.partita_id, c.gameid FROM calendario c LEFT JOIN partite p USING (partita_id) "
        "WHERE c.campionato_id = ? AND c.stagione = ? AND p.partita_id IS NULL "
        "AND COALESCE(c.stato, '') != 'finished'",
        (campionato, stagione)).fetchall()
    via = [r[0] for r in rows if r[1] not in gameids]
    if not via:
        return 0
    conn.executemany("DELETE FROM calendario WHERE partita_id = ?", [(x,) for x in via])
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'previsioni'").fetchone():
        conn.executemany("DELETE FROM previsioni WHERE partita_id = ?", [(x,) for x in via])
    conn.execute(
        "DELETE FROM squadre WHERE campionato_id = ? AND squadra_id NOT IN ("
        "SELECT squadra_casa_id FROM calendario UNION SELECT squadra_ospite_id FROM calendario "
        "UNION SELECT squadra_casa_id FROM partite UNION SELECT squadra_ospite_id FROM partite "
        "UNION SELECT squadra_id FROM box_squadra)", (campionato,))
    conn.commit()
    return len(via)


def downloaded_ids(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT partita_id FROM partite")}


def save_partita(conn, game: dict, box: dict, url: str):
    """Salva una partita e i suoi box score in un'unica transazione."""
    pid = partita_id(game["stagione"], game["gameid"])
    ids = {"casa": game["squadra_casa_id"], "ospite": game["squadra_ospite_id"]}
    for side in ("casa", "ospite"):
        if box[side]["id"] is not None and box[side]["id"] != ids[side]:
            raise ValueError(
                f"{pid}: squadra {side} nel box score ({box[side]['id']}) "
                f"diversa dal calendario ({ids[side]})")
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO partite VALUES (" + ",".join("?" * 15) + ")",
            (pid, game["gameid"], game["campionato"], game["stagione"], game["giornata"],
             game["data"], game["ora"], ids["casa"], ids["ospite"],
             box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"],
             game["palazzetto"], json.dumps(box["parziali"]), url,
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.execute("DELETE FROM box_giocatore WHERE partita_id = ?", (pid,))
        conn.execute("DELETE FROM box_squadra WHERE partita_id = ?", (pid,))
        for side, other in (("casa", "ospite"), ("ospite", "casa")):
            team = box[side]
            for p in team["giocatori"]:
                conn.execute(
                    "INSERT INTO giocatori VALUES (?, ?) "
                    "ON CONFLICT(giocatore_id) DO UPDATE SET nome = CASE WHEN trim(excluded.nome) <> '' "
                    "THEN excluded.nome ELSE giocatori.nome END",
                    (p["giocatore_id"], p["nome"]),
                )
                _insert(
                    conn, "box_giocatore",
                    (pid, p["giocatore_id"], ids[side], p["numero"], int(p["quintetto"]),
                     *[p[f] for f in BOX_FIELDS], p["oer"]),
                )
            tot, sq = team["totali"], team["riga_squadra"] or {}
            _insert(
                conn, "box_squadra",
                (pid, ids[side], ids[other], int(side == "casa"), tot["minuti"], tot["punti"],
                 box[other]["totali"]["punti"],
                 *[tot[f] for f in BOX_FIELDS[2:]],
                 sq.get("rimb_off") or 0, sq.get("rimb_dif") or 0, sq.get("perse") or 0),
            )


def _insert(conn, table: str, values: tuple):
    conn.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(values))})", values)


def pbp_ids(conn) -> set[str]:
    return {r[0] for r in conn.execute("SELECT partita_id FROM pbp_qualita")}


EVENT_FIELDS = ["n", "periodo", "secondi", "squadra_id", "giocatore_id", "tipo", "zona",
                "di_squadra", "punti_casa", "punti_ospite"]
EVENT_EXTRA = ["x", "y", "sotto", "situazioni"]
STINT_FIELDS = ["squadra_id", "inizio", "fine", "quintetto", "punti_fatti", "punti_subiti",
                "poss_fatti", "poss_subiti"]


def cronaca_path(stagione: str, gameid: str, base: Path | None = None) -> Path:
    return (base or config.CRONACA_DIR) / stagione / f"{gameid}.json.gz"


def save_pbp(conn, pid: str, home_id: int, away_id: int, pbp: dict, stints: list[dict],
             quality: dict, base: Path | None = None):
    """Salva cronaca e frazioni di gioco in un file compresso e la qualità nel database."""
    stagione, gameid = conn.execute("SELECT stagione, gameid FROM partite WHERE partita_id = ?",
                                    (pid,)).fetchone()
    ids = {"casa": home_id, "ospite": away_id}
    # campi in più quando la fonte li ha (cronaca FIBA: coordinate del tiro, tipo di azione, situazioni)
    extra = [f for f in EVENT_EXTRA if any(e.get(f) is not None for e in pbp["eventi"])]
    eventi = [[e["n"], e["periodo"], e["secondi"], ids[e["lato"]], e["giocatore_id"], e["tipo"],
               e["zona"], int(e["di_squadra"]), e["punti_casa"], e["punti_ospite"], *[e.get(f) for f in extra]]
              for e in pbp["eventi"]]
    data = {"partita_id": pid, "eventi": {"campi": EVENT_FIELDS + extra, "righe": eventi},
            "stint": {"campi": STINT_FIELDS,
                      "righe": [[s[f] for f in STINT_FIELDS] for s in stints]}}
    path = cronaca_path(stagione, gameid, base)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, separators=(",", ":")).encode()
    with gzip.GzipFile(path, "wb", mtime=0) as fh:   # mtime=0: file identico se riscritto
        fh.write(raw)
    with conn:
        conn.execute("DELETE FROM pbp_qualita WHERE partita_id = ?", (pid,))
        _insert(conn, "pbp_qualita", (pid, quality["n_eventi"], int(quality["punteggio_ok"]),
                                      int(quality["zone_affidabili"]),
                                      int(quality["quintetti_ok"]), quality["errore_minuti"]))


def load_pbp_file(stagione: str, gameid: str, base: Path | None = None) -> dict | None:
    path = cronaca_path(stagione, gameid, base)
    if not path.exists():
        return None
    with gzip.open(path, "rb") as fh:
        return json.loads(fh.read())


def players_without_info(conn) -> list[str]:
    """Giocatori senza anagrafica o con quella della versione precedente (senza ruolo e foto),
    prima quelli della stagione in corso."""
    return [r[0] for r in conn.execute(
        "SELECT g.giocatore_id FROM giocatori g LEFT JOIN giocatori_info i USING (giocatore_id) "
        "WHERE (i.giocatore_id IS NULL OR COALESCE(i.versione, 1) < ?) "
        "AND g.giocatore_id NOT LIKE 'LBF%' AND g.giocatore_id NOT LIKE 'LBA%' "  # LBF e Serie A: non sul sito LNP
        "ORDER BY EXISTS (SELECT 1 FROM box_giocatore b JOIN partite p USING (partita_id) "
        "                 WHERE b.giocatore_id = g.giocatore_id AND p.stagione = ?) DESC, "
        "         g.giocatore_id", (VERSIONE_INFO, config.STAGIONE))]


def save_player_info(conn, giocatore_id: str, info: dict):
    conn.execute(
        "INSERT OR REPLACE INTO giocatori_info (giocatore_id, data_nascita, nazionalita, altezza_cm, "
        "peso_kg, societa, aggiornato_il, ruolo, maglia, foto_url, versione) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (giocatore_id, info.get("data_nascita"), info.get("nazionalita"), info.get("altezza_cm"),
         info.get("peso_kg"), info.get("societa"),
         datetime.now(timezone.utc).isoformat(timespec="seconds"), info.get("ruolo"),
         info.get("maglia"), info.get("foto_url"), VERSIONE_INFO))
    conn.commit()
