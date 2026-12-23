"""Archivio dello staff: note su giocatori e squadre, liste di osservati, obiettivi.

Ogni dato appartiene a un club: un club non vede mai i dati di un altro.

Dove vengono salvati:
- se nei secrets di Streamlit c'è  [database] url = "postgresql+psycopg2://..."  (per esempio un
  database gratuito su Supabase o Neon), i dati sono permanenti e condivisi tra dispositivi;
- altrimenti in un file locale (data/note_locali.sqlite), che su Streamlit Cloud si perde
  a ogni riavvio dell'app: va bene solo per provare.
"""

import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import create_engine, text

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS note (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        club TEXT NOT NULL, tipo TEXT NOT NULL, riferimento TEXT NOT NULL,
        testo TEXT NOT NULL, autore TEXT, creata_il TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS osservati (
        club TEXT NOT NULL, lista TEXT NOT NULL, giocatore_id TEXT NOT NULL,
        giocatore TEXT, aggiunto_da TEXT, aggiunto_il TEXT NOT NULL,
        PRIMARY KEY (club, lista, giocatore_id))""",
    """CREATE TABLE IF NOT EXISTS obiettivi (
        club TEXT NOT NULL, metrica TEXT NOT NULL, valore REAL NOT NULL,
        PRIMARY KEY (club, metrica))""",
    """CREATE TABLE IF NOT EXISTS giochi (
        club TEXT NOT NULL, gioco_id TEXT NOT NULL, riferimento TEXT NOT NULL,
        nome TEXT, dati TEXT NOT NULL, autore TEXT, aggiornato_il TEXT NOT NULL,
        PRIMARY KEY (club, gioco_id))""",
    # programmi di allenamento (sedute, esercizi, cosa stampare): un JSON per programma
    """CREATE TABLE IF NOT EXISTS programmi (
        club TEXT NOT NULL, programma_id TEXT NOT NULL, nome TEXT, dati TEXT NOT NULL,
        autore TEXT, aggiornato_il TEXT NOT NULL,
        PRIMARY KEY (club, programma_id))""",
    # esercizi creati dallo staff del club (stessi campi della libreria)
    """CREATE TABLE IF NOT EXISTS esercizi_club (
        club TEXT NOT NULL, esercizio_id TEXT NOT NULL, nome TEXT, dati TEXT NOT NULL,
        autore TEXT, aggiornato_il TEXT NOT NULL,
        PRIMARY KEY (club, esercizio_id))""",
    # playbook: elenchi ordinati di giochi della lavagna (solo gli id dei giochi, in "dati")
    """CREATE TABLE IF NOT EXISTS playbook (
        club TEXT NOT NULL, playbook_id TEXT NOT NULL, nome TEXT, dati TEXT NOT NULL,
        autore TEXT, aggiornato_il TEXT NOT NULL,
        PRIMARY KEY (club, playbook_id))""",
    # giochi e playbook mandati da un allenatore all'utente di un altro club (casella «Ricevuti»)
    """CREATE TABLE IF NOT EXISTS giochi_ricevuti (
        invio_id TEXT PRIMARY KEY, club TEXT NOT NULL, destinatario TEXT NOT NULL,
        mittente TEXT, mittente_club TEXT, nome TEXT, dati TEXT NOT NULL,
        inviato_il TEXT NOT NULL, aperti TEXT)""",
    """CREATE TABLE IF NOT EXISTS video_sync (
        club TEXT NOT NULL, partita_id TEXT NOT NULL, inizi TEXT NOT NULL,
        PRIMARY KEY (club, partita_id))""",
    # video tagging: etichette delle segnalazioni del club ("etichette") e, per ogni partita
    # ("partita:<id>"), segnalazioni dello staff e sincronizzazione dei video (mai il video)
    """CREATE TABLE IF NOT EXISTS video_dati (
        club TEXT NOT NULL, chiave TEXT NOT NULL, dati TEXT NOT NULL, aggiornato_il TEXT NOT NULL,
        PRIMARY KEY (club, chiave))""",
    # demo guidata: pagine già viste da ogni utente (solo il nome della pagina)
    """CREATE TABLE IF NOT EXISTS guida_vista (
        utente TEXT NOT NULL, pagina TEXT NOT NULL, vista_il TEXT NOT NULL,
        PRIMARY KEY (utente, pagina))""",
    # utenti dei club gestiti dall'Amministrazione (solo l'hash della password)
    """CREATE TABLE IF NOT EXISTS utenti (
        username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, club TEXT, ruolo TEXT NOT NULL,
        attivo INTEGER NOT NULL DEFAULT 1, cambio_password INTEGER NOT NULL DEFAULT 1,
        creato_il TEXT NOT NULL, creato_da TEXT, ultimo_accesso TEXT)""",
    # colori e logo corretti per il brand del club
    """CREATE TABLE IF NOT EXISTS brand (
        squadra_id INTEGER PRIMARY KEY, primario TEXT, secondario TEXT, logo_url TEXT,
        aggiornato_il TEXT NOT NULL, autore TEXT)""",
    # email personale a cui mandare i report (facoltativa): una riga per utente. La riga senza
    # indirizzo vuol dire "già chiesto, non ora": al primo accesso non si chiede due volte
    """CREATE TABLE IF NOT EXISTS email_report (
        utente TEXT PRIMARY KEY, club TEXT, email TEXT, post_partita INTEGER NOT NULL DEFAULT 1,
        scouting INTEGER NOT NULL DEFAULT 1, aggiornato_il TEXT NOT NULL,
        settimanale INTEGER NOT NULL DEFAULT 1, inserita_da TEXT)""",
    # report già inviati: solo impronte (hash di indirizzo, tipo di report e partita)
    """CREATE TABLE IF NOT EXISTS invii_email (chiave TEXT PRIMARY KEY, inviato_il TEXT NOT NULL)""",
    # attività degli utenti dei club per l'Amministrazione: ogni accesso (tipo "accesso") e ogni
    # pagina aperta (tipo "pagina", solo il titolo della pagina, non cosa c'è dentro)
    # accessi ricordati dal browser: solo impronte del codice e della password, con la scadenza
    """CREATE TABLE IF NOT EXISTS sessioni (
        codice TEXT PRIMARY KEY, utente TEXT NOT NULL, password TEXT NOT NULL,
        creata_il TEXT NOT NULL, scade_il TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS attivita (
        utente TEXT NOT NULL, tipo TEXT NOT NULL, pagina TEXT, quando TEXT NOT NULL)""",
    # area del giocatore e della squadra (basket/condivisioni.py): i link dati ai giocatori (solo
    # l'impronta del codice, con scadenza e revoca) e i materiali pubblicati dallo staff
    """CREATE TABLE IF NOT EXISTS condivisioni (
        impronta TEXT PRIMARY KEY, club TEXT NOT NULL, tipo TEXT NOT NULL, squadra_id TEXT NOT NULL,
        giocatore_id TEXT, nome TEXT, stagione TEXT, opzioni TEXT, creato_da TEXT, creato_il TEXT NOT NULL,
        scade_il TEXT NOT NULL, aperture INTEGER NOT NULL DEFAULT 0, ultima_apertura TEXT)""",
    """CREATE TABLE IF NOT EXISTS condivisi (
        id TEXT PRIMARY KEY, club TEXT NOT NULL, squadra_id TEXT NOT NULL, destinatario TEXT NOT NULL,
        tipo TEXT NOT NULL, titolo TEXT, dati TEXT NOT NULL, autore TEXT, creato_il TEXT NOT NULL)""",
]


def normalizza_url(url: str) -> str:
    """Accetta la connection string così come la dà Neon o Supabase ("postgresql://..." o
    "postgres://...", anche con "psql '...'" davanti) e la adatta al driver psycopg2."""
    u = str(url).strip().strip("'\"")
    if u.startswith("psql "):
        u = u[5:].strip().strip("'\"")
    u = "".join(u.split())                  # a capo o spazi entrati copiando una riga spezzata
    for prefisso in ("postgresql://", "postgres://"):
        if u.startswith(prefisso):
            return "postgresql+psycopg2://" + u[len(prefisso):]
    return u


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Archivio:
    def __init__(self, url: str):
        self.url = url
        self.permanente = not url.startswith("sqlite")
        self.engine = create_engine(url, pool_pre_ping=True)
        with self.engine.begin() as c:
            for stmt in SCHEMA:
                if self.permanente and "AUTOINCREMENT" in stmt:   # PostgreSQL
                    stmt = stmt.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                c.execute(text(stmt))
        self._aggiungi_colonne()
        if self.permanente:
            self._proteggi()

    TABELLE = [re.search(r"CREATE TABLE IF NOT EXISTS (\w+)", s).group(1) for s in SCHEMA]

    def _proteggi(self):
        """Su PostgreSQL le tabelle si leggono solo dal server della piattaforma.

        Supabase pubblica in automatico ogni tabella con un'API web (ruoli «anon» e «authenticated»,
        chiave pubblica): con la Row Level Security attiva e senza regole quei ruoli non leggono né
        scrivono niente, e si tolgono loro anche i permessi. La piattaforma si collega come
        proprietaria delle tabelle, che la RLS non blocca. Su Neon e sugli altri PostgreSQL non
        cambia nulla. Ogni passo è facoltativo: se non riesce (permessi), l'archivio funziona lo stesso."""
        def prova(sql):
            try:
                with self.engine.begin() as c:
                    c.execute(text(sql))
            except Exception:
                pass
        try:
            with self.engine.connect() as c:
                ruoli = {r[0] for r in c.execute(text(
                    "SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')"))}
        except Exception:
            ruoli = set()
        for t in self.TABELLE:
            prova(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            if ruoli:
                prova(f"REVOKE ALL ON TABLE {t} FROM {', '.join(sorted(ruoli))}")

    # colonne arrivate dopo la prima versione delle tabelle (le tabelle esistenti non si ricreano)
    COLONNE_NUOVE = {"email_report": {"settimanale": "INTEGER NOT NULL DEFAULT 1", "inserita_da": "TEXT"},
                     # accesso dimostrativo: l'utente guarda ma non salva, non scarica e non apre gli strumenti
                     "utenti": {"sola_lettura": "INTEGER NOT NULL DEFAULT 0"}}

    def _aggiungi_colonne(self):
        from sqlalchemy import inspect
        ispeziona = inspect(self.engine)
        for tabella, colonne in self.COLONNE_NUOVE.items():
            presenti = {c["name"] for c in ispeziona.get_columns(tabella)}
            for nome, tipo in colonne.items():
                if nome not in presenti:
                    try:
                        with self.engine.begin() as c:
                            c.execute(text(f"ALTER TABLE {tabella} ADD COLUMN {nome} {tipo}"))
                    except Exception:
                        # due processi partiti insieme (piattaforma e un comando): la colonna l'ha già
                        # aggiunta l'altro. Se invece manca davvero, l'errore deve uscire
                        if nome not in {c["name"] for c in inspect(self.engine).get_columns(tabella)}:
                            raise

    # ------------------------------------------------------------ note
    def add_note(self, club: str, tipo: str, riferimento: str, testo: str, autore: str):
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO note (club, tipo, riferimento, testo, autore, creata_il) "
                           "VALUES (:c, :t, :r, :x, :a, :d)"),
                      {"c": club, "t": tipo, "r": str(riferimento), "x": testo.strip(),
                       "a": autore, "d": _now()})

    def notes(self, club: str, tipo: str | None = None, riferimento=None) -> pd.DataFrame:
        q = "SELECT id, tipo, riferimento, testo, autore, creata_il FROM note WHERE club = :c"
        p = {"c": club}
        if tipo:
            q += " AND tipo = :t"
            p["t"] = tipo
        if riferimento is not None:
            q += " AND riferimento = :r"
            p["r"] = str(riferimento)
        with self.engine.connect() as c:
            return pd.read_sql_query(text(q + " ORDER BY creata_il DESC"), c, params=p)

    def delete_note(self, club: str, note_id: int):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM note WHERE club = :c AND id = :i"),
                      {"c": club, "i": int(note_id)})

    # ------------------------------------------------------------ osservati
    def watch(self, club: str, lista: str, giocatore_id: str, giocatore: str, autore: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM osservati WHERE club = :c AND lista = :l "
                           "AND giocatore_id = :g"), {"c": club, "l": lista, "g": giocatore_id})
            c.execute(text("INSERT INTO osservati VALUES (:c, :l, :g, :n, :a, :d)"),
                      {"c": club, "l": lista, "g": giocatore_id, "n": giocatore, "a": autore,
                       "d": _now()})

    def unwatch(self, club: str, lista: str, giocatore_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM osservati WHERE club = :c AND lista = :l "
                           "AND giocatore_id = :g"), {"c": club, "l": lista, "g": giocatore_id})

    def watchlist(self, club: str) -> pd.DataFrame:
        with self.engine.connect() as c:
            return pd.read_sql_query(
                text("SELECT lista, giocatore_id, giocatore, aggiunto_da, aggiunto_il "
                     "FROM osservati WHERE club = :c ORDER BY lista, giocatore"), c,
                params={"c": club})

    # ------------------------------------------------------------ obiettivi
    def set_goals(self, club: str, valori: dict):
        with self.engine.begin() as c:
            for k, v in valori.items():
                c.execute(text("DELETE FROM obiettivi WHERE club = :c AND metrica = :m"),
                          {"c": club, "m": k})
                c.execute(text("INSERT INTO obiettivi VALUES (:c, :m, :v)"),
                          {"c": club, "m": k, "v": float(v)})

    def goals(self, club: str) -> dict:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT metrica, valore FROM obiettivi WHERE club = :c"),
                             {"c": club}).fetchall()
        return {m: v for m, v in rows}

    # ------------------------------------------------------------ giochi (lavagna)
    def save_play(self, club: str, riferimento, gioco: dict, autore: str):
        """Salva (o sostituisce) un gioco disegnato sulla lavagna. riferimento: la squadra a
        cui appartiene il gioco (la propria o un'avversaria)."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM giochi WHERE club = :c AND gioco_id = :g"),
                      {"c": club, "g": str(gioco["id"])})
            c.execute(text("INSERT INTO giochi VALUES (:c, :g, :r, :n, :d, :a, :t)"),
                      {"c": club, "g": str(gioco["id"]), "r": str(riferimento),
                       "n": gioco.get("nome", ""), "d": json.dumps(gioco), "a": autore,
                       "t": _now()})

    def plays(self, club: str, riferimento) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT dati FROM giochi WHERE club = :c AND riferimento = :r "
                                  "ORDER BY nome"), {"c": club, "r": str(riferimento)}).fetchall()
        return [json.loads(r[0]) for r in rows]

    # ------------------------------------------------------------ programmi di allenamento
    def save_program(self, club: str, programma: dict, autore: str):
        """Salva (o sostituisce) un programma di allenamento."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM programmi WHERE club = :c AND programma_id = :p"),
                      {"c": club, "p": str(programma["id"])})
            c.execute(text("INSERT INTO programmi VALUES (:c, :p, :n, :d, :a, :t)"),
                      {"c": club, "p": str(programma["id"]), "n": programma.get("nome", ""),
                       "d": json.dumps(programma), "a": autore, "t": _now()})

    def programs(self, club: str) -> list[dict]:
        """Programmi del club, il più recente prima."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT dati FROM programmi WHERE club = :c ORDER BY aggiornato_il DESC"),
                             {"c": club}).fetchall()
        return [json.loads(r[0]) for r in rows]

    def delete_program(self, club: str, programma_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM programmi WHERE club = :c AND programma_id = :p"),
                      {"c": club, "p": str(programma_id)})

    def save_exercise(self, club: str, esercizio: dict, autore: str):
        """Salva (o sostituisce) un esercizio creato dallo staff."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM esercizi_club WHERE club = :c AND esercizio_id = :e"),
                      {"c": club, "e": str(esercizio["id"])})
            c.execute(text("INSERT INTO esercizi_club VALUES (:c, :e, :n, :d, :a, :t)"),
                      {"c": club, "e": str(esercizio["id"]), "n": esercizio.get("nome", ""),
                       "d": json.dumps(esercizio), "a": autore, "t": _now()})

    def exercises(self, club: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT dati FROM esercizi_club WHERE club = :c ORDER BY nome"),
                             {"c": club}).fetchall()
        return [json.loads(r[0]) for r in rows]

    def delete_exercise(self, club: str, esercizio_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM esercizi_club WHERE club = :c AND esercizio_id = :e"),
                      {"c": club, "e": str(esercizio_id)})

    # ------------------------------------------------------------ sincronizzazione video
    def set_video_sync(self, club: str, partita_id: str, inizi: dict):
        """Minuto del video (in secondi) in cui inizia ogni periodo: {periodo: secondi}."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM video_sync WHERE club = :c AND partita_id = :p"),
                      {"c": club, "p": partita_id})
            c.execute(text("INSERT INTO video_sync VALUES (:c, :p, :i)"),
                      {"c": club, "p": partita_id,
                       "i": json.dumps({str(k): v for k, v in inizi.items() if v is not None})})

    def video_sync(self, club: str, partita_id: str) -> dict:
        with self.engine.connect() as c:
            r = c.execute(text("SELECT inizi FROM video_sync WHERE club = :c AND partita_id = :p"),
                          {"c": club, "p": partita_id}).fetchone()
        return {int(k): v for k, v in json.loads(r[0]).items()} if r else {}

    def set_video_dati(self, club: str, chiave: str, dati):
        """Dati del video tagging (JSON): chiave "etichette" o "partita:<id>"."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM video_dati WHERE club = :c AND chiave = :k"), {"c": club, "k": chiave})
            c.execute(text("INSERT INTO video_dati VALUES (:c, :k, :d, :t)"),
                      {"c": club, "k": chiave, "d": json.dumps(dati), "t": _now()})

    def video_dati_tutti(self, club: str, prefisso: str) -> dict:
        """{chiave: dati} delle chiavi del club che iniziano con prefisso (per esempio "partita:")."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT chiave, dati FROM video_dati WHERE club = :c AND chiave LIKE :k"),
                             {"c": club, "k": prefisso.replace("%", "") + "%"}).fetchall()
        return {k: json.loads(d) for k, d in rows}

    def video_dati(self, club: str, chiave: str):
        with self.engine.connect() as c:
            r = c.execute(text("SELECT dati FROM video_dati WHERE club = :c AND chiave = :k"),
                          {"c": club, "k": chiave}).fetchone()
        return json.loads(r[0]) if r else None

    # ------------------------------------------------------------ demo guidata
    def guida_viste(self, utente: str) -> list[str]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT pagina FROM guida_vista WHERE utente = :u"), {"u": utente}).fetchall()
        return [r[0] for r in rows]

    def segna_guida(self, utente: str, pagina: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM guida_vista WHERE utente = :u AND pagina = :p"), {"u": utente, "p": pagina})
            c.execute(text("INSERT INTO guida_vista VALUES (:u, :p, :t)"), {"u": utente, "p": pagina, "t": _now()})

    def azzera_guida(self, utente: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM guida_vista WHERE utente = :u"), {"u": utente})

    # ------------------------------------------------------------ utenti
    UTENTI_TTL = 60          # secondi: l'elenco degli utenti attivi si rilegge al massimo ogni minuto

    def users(self, anche_disattivi: bool = False) -> dict:
        """{username: {password_hash, club, ruolo, attivo, cambio_password, ...}}
        Gli utenti attivi servono a ogni clic: restano in memoria per un minuto (e si rileggono
        subito dopo ogni modifica), così non si interroga il database esterno a ogni pagina."""
        if not anche_disattivi:
            mem = getattr(self, "_utenti_mem", None)
            if mem and time.monotonic() - mem[0] < self.UTENTI_TTL:
                return {k: dict(v) for k, v in mem[1].items()}
            out = self._users(False)
            self._utenti_mem = (time.monotonic(), out)
            return {k: dict(v) for k, v in out.items()}
        return self._users(True)

    def _dimentica_utenti(self):
        self._utenti_mem = None

    def _users(self, anche_disattivi: bool) -> dict:
        q = "SELECT * FROM utenti" + ("" if anche_disattivi else " WHERE attivo = 1")
        with self.engine.connect() as c:
            rows = c.execute(text(q)).mappings().all()
        return {r["username"]: {**dict(r), "attivo": bool(r["attivo"]),
                                "cambio_password": bool(r["cambio_password"]),
                                "sola_lettura": bool(r.get("sola_lettura"))} for r in rows}

    def add_user(self, username: str, password_hash: str, club: str | None, ruolo: str,
                 autore: str | None = None, sola_lettura: bool = False):
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO utenti (username, password_hash, club, ruolo, attivo, "
                           "cambio_password, creato_il, creato_da, sola_lettura) "
                           "VALUES (:u, :h, :c, :r, 1, 1, :d, :a, :s)"),
                      {"u": username.strip().lower(), "h": password_hash, "c": club, "r": ruolo,
                       "d": _now(), "a": autore, "s": int(bool(sola_lettura))})
        self._dimentica_utenti()

    def set_sola_lettura(self, username: str, sola_lettura: bool):
        """Accesso dimostrativo (solo visualizzazione) acceso o spento per un utente."""
        with self.engine.begin() as c:
            c.execute(text("UPDATE utenti SET sola_lettura = :s WHERE username = :u"),
                      {"u": username, "s": int(bool(sola_lettura))})
        self._dimentica_utenti()

    def set_password(self, username: str, password_hash: str, cambio: bool):
        """Nuova password; cambio=True obbliga a cambiarla al prossimo accesso."""
        with self.engine.begin() as c:
            c.execute(text("UPDATE utenti SET password_hash = :h, cambio_password = :x "
                           "WHERE username = :u"),
                      {"u": username, "h": password_hash, "x": int(cambio)})
        self._dimentica_utenti()

    def set_active(self, username: str, attivo: bool):
        with self.engine.begin() as c:
            c.execute(text("UPDATE utenti SET attivo = :a WHERE username = :u"),
                      {"u": username, "a": int(attivo)})
        self._dimentica_utenti()

    # ------------------------------------------------------------ email dei report
    def email_report(self, utente: str) -> dict | None:
        """{email, post_partita, scouting, settimanale, club, inserita_da} dell'utente; None se non gli è
        mai stato chiesto."""
        with self.engine.connect() as c:
            r = c.execute(text("SELECT * FROM email_report WHERE utente = :u"), {"u": utente}).mappings().first()
        if r is None:
            return None
        return {"email": r["email"] or "", "post_partita": bool(r["post_partita"]),
                "scouting": bool(r["scouting"]), "settimanale": bool(r["settimanale"]), "club": r["club"],
                "inserita_da": r["inserita_da"]}

    def set_email_report(self, utente: str, club: str | None, email: str | None,
                         post_partita: bool = True, scouting: bool = True, settimanale: bool = True,
                         inserita_da: str | None = None):
        """Salva (o toglie, con email vuota) l'indirizzo a cui l'utente riceve i report. inserita_da:
        chi l'ha abbinato (l'amministratore o il comando automatico); vuoto se l'ha scritto l'utente."""
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM email_report WHERE utente = :u"), {"u": utente})
            c.execute(text("INSERT INTO email_report (utente, club, email, post_partita, scouting, settimanale, "
                           "inserita_da, aggiornato_il) VALUES (:u, :c, :e, :p, :s, :w, :i, :d)"),
                      {"u": utente, "c": club, "e": (email or "").strip().lower() or None,
                       "p": int(post_partita), "s": int(scouting), "w": int(settimanale), "i": inserita_da,
                       "d": _now()})

    def iscritti_email(self) -> list[dict]:
        """Gli indirizzi abbinati alle utenze: [{utente, club, email, post_partita, scouting, settimanale,
        inserita_da, aggiornato_il}]."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT * FROM email_report WHERE email IS NOT NULL AND email <> '' "
                                  "ORDER BY utente")).mappings().all()
        return [{"utente": r["utente"], "club": r["club"], "email": r["email"],
                 "post_partita": bool(r["post_partita"]), "scouting": bool(r["scouting"]),
                 "settimanale": bool(r["settimanale"]), "inserita_da": r["inserita_da"],
                 "aggiornato_il": r["aggiornato_il"]} for r in rows]

    def invii_fatti(self) -> set:
        with self.engine.connect() as c:
            return {r[0] for r in c.execute(text("SELECT chiave FROM invii_email"))}

    def segna_invii(self, chiavi: list[str]):
        with self.engine.begin() as c:
            for k in chiavi:
                c.execute(text("DELETE FROM invii_email WHERE chiave = :k"), {"k": k})
                c.execute(text("INSERT INTO invii_email VALUES (:k, :d)"), {"k": k, "d": _now()})

    def touch_login(self, username: str):
        d = _now()
        with self.engine.begin() as c:
            c.execute(text("UPDATE utenti SET ultimo_accesso = :d WHERE username = :u"),
                      {"u": username, "d": d})
            c.execute(text("INSERT INTO attivita (utente, tipo, pagina, quando) VALUES (:u, 'accesso', NULL, :d)"),
                      {"u": username, "d": d})

    def crea_sessione(self, codice: str, utente: str, password: str, giorni: int, massimo: int | None = None):
        """``massimo``: quanti dispositivi possono restare dentro insieme con questa utenza; gli accessi
        ricordati più vecchi si chiudono (1 = sessione unica: chi entra fa uscire gli altri)."""
        adesso = datetime.now(timezone.utc)
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM sessioni WHERE scade_il < :d"), {"d": adesso.isoformat(timespec="seconds")})
            if massimo:
                vecchie = [r[0] for r in c.execute(text(
                    "SELECT codice FROM sessioni WHERE utente = :u ORDER BY creata_il DESC, codice"), {"u": utente})]
                for k in vecchie[max(massimo - 1, 0):]:
                    c.execute(text("DELETE FROM sessioni WHERE codice = :k"), {"k": k})
                self._sessioni_mem = {}
            c.execute(text("INSERT INTO sessioni VALUES (:k, :u, :p, :d, :s)"),
                      {"k": codice, "u": utente, "p": password, "d": adesso.isoformat(timespec="seconds"),
                       "s": (adesso + timedelta(days=giorni)).isoformat(timespec="seconds")})

    def sessione(self, codice: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(text("SELECT utente, password FROM sessioni WHERE codice = :k AND scade_il > :d"),
                          {"k": codice, "d": _now()}).first()
        return {"utente": r[0], "password": r[1]} if r else None

    SESSIONE_TTL = 30        # secondi: quanto resta in memoria la risposta di sessione_viva

    def sessione_viva(self, codice: str) -> bool:
        """L'accesso ricordato esiste ancora (non è stato chiuso da un accesso da un altro dispositivo).
        Serve a ogni clic: la risposta resta in memoria per qualche secondo; chi entra con la sessione
        unica svuota la memoria, così gli altri dispositivi escono al clic successivo."""
        mem = self.__dict__.setdefault("_sessioni_mem", {})
        visto = mem.get(codice)
        if visto and time.monotonic() - visto[0] < self.SESSIONE_TTL:
            return visto[1]
        viva = self.sessione(codice) is not None
        if len(mem) > 2000:
            mem.clear()
        mem[codice] = (time.monotonic(), viva)
        return viva

    def chiudi_sessione(self, codice: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM sessioni WHERE codice = :k"), {"k": codice})
        self.__dict__.get("_sessioni_mem", {}).pop(codice, None)

    def registra_ritmo(self, username: str, dettaglio: str):
        """Avviso di ritmo: l'utenza ha aperto troppe pagine in poco tempo ed è stata messa in pausa."""
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO attivita (utente, tipo, pagina, quando) VALUES (:u, 'ritmo', :p, :d)"),
                      {"u": username, "p": str(dettaglio)[:120], "d": _now()})

    def avvisi_ritmo(self, giorni: int = 30) -> list[dict]:
        """Gli avvisi di ritmo degli ultimi giorni, dal più recente: utente, quando, dettaglio."""
        da = (datetime.now(timezone.utc) - timedelta(days=giorni)).isoformat(timespec="seconds")
        with self.engine.connect() as c:
            righe = c.execute(text("SELECT utente, quando, pagina FROM attivita WHERE tipo = 'ritmo' AND quando >= :d "
                                   "ORDER BY quando DESC"), {"d": da}).fetchall()
        return [{"utente": r[0], "quando": r[1], "dettaglio": r[2]} for r in righe]

    def registra_pagina(self, username: str, pagina: str):
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO attivita (utente, tipo, pagina, quando) VALUES (:u, 'pagina', :p, :d)"),
                      {"u": username, "p": str(pagina)[:120], "d": _now()})

    def statistiche_accessi(self) -> dict:
        """Per utente: numero di accessi e data del primo (dal registro delle attività)."""
        with self.engine.connect() as c:
            righe = c.execute(text("SELECT utente, COUNT(*), MIN(quando) FROM attivita "
                                   "WHERE tipo = 'accesso' GROUP BY utente")).fetchall()
        return {r[0]: {"accessi": int(r[1]), "primo": r[2]} for r in righe}

    def pagine_aperte(self) -> pd.DataFrame:
        """Pagine aperte da ogni utente: quante volte e l'ultima volta."""
        with self.engine.connect() as c:
            return pd.read_sql_query(text(
                "SELECT utente, pagina, COUNT(*) AS volte, MAX(quando) AS ultima FROM attivita "
                "WHERE tipo = 'pagina' GROUP BY utente, pagina ORDER BY utente, volte DESC"), c)

    # ------------------------------------------------------------ brand
    def brand(self, squadra_id: int) -> dict:
        with self.engine.connect() as c:
            r = c.execute(text("SELECT primario, secondario, logo_url FROM brand "
                               "WHERE squadra_id = :s"), {"s": int(squadra_id)}).mappings().first()
        return {k: v for k, v in dict(r).items() if v} if r else {}

    def set_brand(self, squadra_id: int, valori: dict, autore: str | None = None):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM brand WHERE squadra_id = :s"), {"s": int(squadra_id)})
            c.execute(text("INSERT INTO brand VALUES (:s, :p, :x, :l, :d, :a)"),
                      {"s": int(squadra_id), "p": valori.get("primario"),
                       "x": valori.get("secondario"), "l": valori.get("logo_url"),
                       "d": _now(), "a": autore})

    def delete_play(self, club: str, gioco_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM giochi WHERE club = :c AND gioco_id = :g"),
                      {"c": club, "g": str(gioco_id)})

    def all_plays(self, club: str) -> list[dict]:
        """Tutti i giochi del club (propri e delle avversarie), con la squadra a cui appartengono
        in "_riferimento"."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT riferimento, dati FROM giochi WHERE club = :c ORDER BY nome"),
                             {"c": club}).fetchall()
        return [{**json.loads(d), "_riferimento": r} for r, d in rows]

    # ------------------------------------------------------------ playbook
    def save_playbook(self, club: str, playbook: dict, autore: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM playbook WHERE club = :c AND playbook_id = :p"),
                      {"c": club, "p": str(playbook["id"])})
            c.execute(text("INSERT INTO playbook VALUES (:c, :p, :n, :d, :a, :t)"),
                      {"c": club, "p": str(playbook["id"]), "n": playbook.get("nome", ""),
                       "d": json.dumps(playbook), "a": autore, "t": _now()})

    def playbooks(self, club: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT dati FROM playbook WHERE club = :c ORDER BY nome"),
                             {"c": club}).fetchall()
        return [json.loads(r[0]) for r in rows]

    def delete_playbook(self, club: str, playbook_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM playbook WHERE club = :c AND playbook_id = :p"),
                      {"c": club, "p": str(playbook_id)})

    # ------------------------------------------------------------ giochi ricevuti
    def send_plays(self, club: str, destinatario: str, mittente: str, mittente_club: str,
                   pacchetto: dict) -> str:
        """Mette il pacchetto (basket.playbook.pacchetto) nella casella del club destinatario."""
        invio = "i" + secrets.token_hex(8)
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO giochi_ricevuti VALUES (:i, :c, :d, :m, :mc, :n, :x, :t, NULL)"),
                      {"i": invio, "c": club, "d": destinatario, "m": mittente, "mc": mittente_club,
                       "n": pacchetto.get("nome", ""),
                       "x": json.dumps(pacchetto), "t": _now()})
        return invio

    def sent_today(self, mittente_club: str) -> int:
        da = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
        with self.engine.connect() as c:
            return c.execute(text("SELECT COUNT(*) FROM giochi_ricevuti WHERE mittente_club = :m "
                                  "AND inviato_il >= :d"), {"m": mittente_club, "d": da}).scalar() or 0

    def received(self, club: str) -> list[dict]:
        """Casella del club, il più recente prima: {invio_id, mittente, mittente_club, nome,
        pacchetto, inviato_il, aperti (id delle copie salvate, se già aperto)}."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT * FROM giochi_ricevuti WHERE club = :c "
                                  "ORDER BY inviato_il DESC"), {"c": club}).mappings().all()
        out = []
        for r in rows:
            out.append({"invio_id": r["invio_id"], "destinatario": r["destinatario"],
                        "mittente": r["mittente"], "mittente_club": r["mittente_club"],
                        "nome": r["nome"], "pacchetto": json.loads(r["dati"]),
                        "inviato_il": r["inviato_il"],
                        "aperti": json.loads(r["aperti"]) if r["aperti"] else None})
        return out

    def mark_opened(self, club: str, invio_id: str, aperti: list[str]):
        with self.engine.begin() as c:
            c.execute(text("UPDATE giochi_ricevuti SET aperti = :a WHERE club = :c AND invio_id = :i"),
                      {"a": json.dumps(aperti), "c": club, "i": invio_id})

    def delete_received(self, club: str, invio_id: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM giochi_ricevuti WHERE club = :c AND invio_id = :i"),
                      {"c": club, "i": invio_id})

    # ------------------------------------------------------------ area del giocatore e della squadra
    def crea_condivisione(self, club: str, tipo: str, squadra_id, giocatore_id: str | None, nome: str | None,
                          stagione: str, autore: str, giorni: int | None = None, opzioni: dict | None = None) -> str:
        """Crea il link (tipo "giocatore" o "squadra") e restituisce il codice in chiaro: nell'archivio resta
        solo la sua impronta. Il link precedente per lo stesso giocatore (o per la squadra) smette di funzionare."""
        from . import condivisioni as CD
        codice = CD.nuovo_codice()
        adesso = datetime.now(timezone.utc)
        gid = str(giocatore_id) if tipo == "giocatore" else None
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM condivisioni WHERE scade_il < :d"), {"d": adesso.isoformat(timespec="seconds")})
            c.execute(text("DELETE FROM condivisioni WHERE club = :c AND tipo = :t AND squadra_id = :s "
                           "AND COALESCE(giocatore_id, '') = :g"),
                      {"c": club, "t": tipo, "s": str(squadra_id), "g": gid or ""})
            c.execute(text("INSERT INTO condivisioni (impronta, club, tipo, squadra_id, giocatore_id, nome, stagione, "
                           "opzioni, creato_da, creato_il, scade_il, aperture, ultima_apertura) "
                           "VALUES (:i, :c, :t, :s, :g, :n, :st, :o, :a, :d, :sc, 0, NULL)"),
                      {"i": CD.impronta(codice), "c": club, "t": tipo, "s": str(squadra_id), "g": gid, "n": nome,
                       "st": stagione, "o": json.dumps(opzioni or {}), "a": autore,
                       "d": adesso.isoformat(timespec="seconds"),
                       "sc": (adesso + timedelta(days=giorni or CD.GIORNI)).isoformat(timespec="seconds")})
        return codice

    @staticmethod
    def _condivisione(r) -> dict:
        d = dict(r)
        d["opzioni"] = json.loads(d.get("opzioni") or "{}")
        return d

    def condivisioni(self, club: str, squadra_id=None) -> list[dict]:
        """I link attivi del club (senza il codice, che non è nell'archivio)."""
        q, p = "SELECT * FROM condivisioni WHERE club = :c AND scade_il > :d", {"c": club, "d": _now()}
        if squadra_id is not None:
            q += " AND squadra_id = :s"
            p["s"] = str(squadra_id)
        with self.engine.connect() as c:
            return [self._condivisione(r) for r in c.execute(text(q + " ORDER BY creato_il"), p).mappings().all()]

    def condivisione(self, codice: str) -> dict | None:
        """Il link a cui corrisponde il codice, se esiste e non è scaduto o revocato."""
        from . import condivisioni as CD
        if not codice or len(str(codice)) > 200:
            return None
        with self.engine.connect() as c:
            r = c.execute(text("SELECT * FROM condivisioni WHERE impronta = :i AND scade_il > :d"),
                          {"i": CD.impronta(codice), "d": _now()}).mappings().first()
        return self._condivisione(r) if r else None

    def revoca_condivisione(self, club: str, impronta: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM condivisioni WHERE club = :c AND impronta = :i"), {"c": club, "i": impronta})

    def tocca_condivisione(self, impronta: str):
        """Segna un'apertura del link (lo staff vede se e quando il giocatore lo ha aperto)."""
        with self.engine.begin() as c:
            c.execute(text("UPDATE condivisioni SET aperture = aperture + 1, ultima_apertura = :d "
                           "WHERE impronta = :i"), {"d": _now(), "i": impronta})

    def pubblica(self, club: str, squadra_id, destinatario: str, tipo: str, titolo: str, dati: dict,
                 autore: str) -> str:
        """Pubblica un materiale per tutta la squadra (destinatario "squadra") o per un giocatore (il suo id)."""
        ident = "m" + secrets.token_hex(8)
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO condivisi VALUES (:i, :c, :s, :d, :t, :n, :x, :a, :q)"),
                      {"i": ident, "c": club, "s": str(squadra_id), "d": str(destinatario), "t": tipo,
                       "n": (titolo or "").strip()[:120], "x": json.dumps(dati), "a": autore, "q": _now()})
        return ident

    def pubblicati(self, club: str, squadra_id, destinatari: list[str] | None = None) -> list[dict]:
        """I materiali pubblicati, il più recente prima; destinatari: solo quelli per questi destinatari."""
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT * FROM condivisi WHERE club = :c AND squadra_id = :s "
                                  "ORDER BY creato_il DESC"), {"c": club, "s": str(squadra_id)}).mappings().all()
        out = []
        for r in rows:
            if destinatari is not None and r["destinatario"] not in destinatari:
                continue
            out.append({**dict(r), "dati": json.loads(r["dati"])})
        return out

    def togli_pubblicato(self, club: str, ident: str):
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM condivisi WHERE club = :c AND id = :i"), {"c": club, "i": ident})


# ------------------------------------------------------------------ accesso dimostrativo
# Quello che un utente in sola visualizzazione non può fare sull'archivio: ogni metodo che scrive i dati
# del club. Restano l'accesso (sessione, password, pagine aperte) e la guida già vista. Un metodo nuovo
# di Archivio va messo qui o in LETTURE: lo controlla tests/test_sola_lettura.py.
SCRITTURE = frozenset({
    "add_note", "delete_note", "watch", "unwatch", "set_goals", "save_play", "delete_play", "save_program",
    "delete_program", "save_exercise", "delete_exercise", "set_video_sync", "set_video_dati", "add_user",
    "set_active", "set_sola_lettura", "set_email_report", "segna_invii", "set_brand", "save_playbook",
    "delete_playbook", "send_plays", "mark_opened", "delete_received", "crea_condivisione",
    "revoca_condivisione", "pubblica", "togli_pubblicato"})
LETTURE = frozenset({
    "notes", "watchlist", "goals", "plays", "all_plays", "programs", "exercises", "video_sync", "video_dati",
    "video_dati_tutti", "guida_viste", "segna_guida", "azzera_guida", "users", "set_password", "email_report",
    "iscritti_email", "invii_fatti", "touch_login", "crea_sessione", "sessione", "chiudi_sessione",
    "registra_pagina", "statistiche_accessi", "pagine_aperte", "brand", "playbooks", "sent_today", "received",
    "condivisioni", "condivisione", "tocca_condivisione", "pubblicati", "sessione_viva", "registra_ritmo",
    "avvisi_ritmo"})


class SolaLettura:
    """L'archivio come lo vede un accesso dimostrativo: si legge tutto, non si scrive niente.

    Ogni scrittura (SCRITTURE) non fa nulla e chiama ``avviso`` (la piattaforma mostra che l'azione
    non è disponibile); il resto passa all'archivio vero."""

    def __init__(self, archivio, avviso=None):
        self._archivio = archivio
        self._avviso = avviso

    def _bloccata(self, *args, **kwargs):
        if self._avviso:
            self._avviso()
        return None

    def __getattr__(self, nome):
        if nome in SCRITTURE:
            return self._bloccata
        return getattr(self._archivio, nome)
