"""Stato condiviso della dashboard: dati in cache, filtri, utente, archivio note."""

import functools
from dataclasses import dataclass, field

import pandas as pd
import streamlit as st

from basket import config, db, mercato
from basket.contesto import Contesto
from basket.note import Archivio, normalizza_url


def secrets() -> dict:
    try:
        return dict(st.secrets)
    except Exception:  # noqa: BLE001  (nessun file secrets: modalità demo)
        return {}


def brand_club(squadra_id: int) -> dict:
    """Correzioni al brand del club: Secrets ([brand.<id squadra>]) e, sopra, quelle salvate
    dall'Amministrazione nel database."""
    b = secrets().get("brand") or {}
    out = dict(b.get(str(squadra_id)) or b.get(squadra_id) or {})
    try:
        out.update(archivio(archivio_url()).brand(squadra_id))
    except Exception:
        pass
    return out


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=80)
def _tema(squadra_id: int, nome: str, correzioni_json: str, logo_ok: bool):
    import json
    from basket import brand
    return brand.tema(squadra_id, nome, json.loads(correzioni_json))


def tema_club(squadra_id: int, nome: str, correzioni_json: str):
    """Tema del club (logo scaricato una volta, colori dal logo o dai Secrets). Se il logo
    non era arrivato (sito lento) il tema si ricalcola appena arriva, senza aspettare ore."""
    import json
    from basket import brand
    url = json.loads(correzioni_json).get("logo_url")
    try:
        logo_ok = brand.logo(squadra_id, url) is not None
    except Exception:
        logo_ok = False
    return _tema(squadra_id, nome, correzioni_json, logo_ok)


def tema_squadra(squadra_id: int, nome: str):
    """Colori e logo di una squadra qualsiasi (con le correzioni salvate); None se non disponibili."""
    import json
    try:
        return tema_club(int(squadra_id), nome, json.dumps(brand_club(int(squadra_id)), sort_keys=True))
    except Exception:
        return None


@st.cache_resource
def _miniature() -> dict:
    return {}


def loghi_piccoli(squadre: tuple) -> dict:
    """Loghi in miniatura per le tabelle, scaricati in parallelo. Si ricordano solo quelli
    trovati: i mancanti si riprovano (il download stesso aspetta qualche minuto tra un
    tentativo e l'altro se il sito non risponde)."""
    from concurrent.futures import ThreadPoolExecutor
    from basket import brand
    memo = _miniature()
    mancanti = [s for s in squadre if s not in memo]
    if mancanti:
        url = {}
        for sid in mancanti:
            try:
                url[sid] = brand_club(int(sid)).get("logo_url")
            except Exception:
                url[sid] = None

        def uno(sid):
            try:
                return sid, brand.miniatura(brand.logo(sid, url.get(sid)))
            except Exception:
                return sid, None
        with ThreadPoolExecutor(max_workers=8 if len(mancanti) <= 40 else 24) as ex:
            for sid, uri in ex.map(uno, mancanti):
                if uri:
                    memo[sid] = uri
    return {s: memo.get(s) for s in squadre}


@st.cache_resource(max_entries=2)
def indice(db_mtime: float, stagione: str) -> pd.DataFrame:
    """Le squadre della stagione con il loro campionato (squadra_id, squadra, campionato_id), senza
    caricare le analisi: serve a scegliere il campionato e quindi il gruppo da aprire."""
    conn = db.connect(config.DB_PATH, readonly=True)
    # le squadre ospiti (avversarie fuori conference della NCAA) restano nel loro campionato
    return pd.read_sql_query(
        "SELECT DISTINCT b.squadra_id, COALESCE(s.nome, CAST(b.squadra_id AS TEXT)) AS squadra, "
        "p.campionato_id FROM box_squadra b JOIN partite p USING (partita_id) "
        "LEFT JOIN squadre s ON s.squadra_id = b.squadra_id WHERE p.stagione = ?"
        + (" AND NOT " + db.OSPITE_SQL if db.ha_iscritte(conn) else ""), conn, params=(stagione,))


def cache_ctx(**opzioni):
    """``st.cache_data`` per le funzioni che prendono il contesto come primo argomento (``_ctx``, che non
    entra nella chiave): la chiave tiene conto anche del gruppo di campionati del contesto. La stessa
    squadra può essere vista in gruppi diversi (la sua conference, quella di chi la studia, un'altra
    competizione), con medie e posizioni diverse."""
    def decora(f):
        @functools.wraps(f)
        def interna(_ctx, *args, gruppo=None, **kwargs):
            return f(_ctx, *args, **kwargs)
        memo = st.cache_data(**opzioni)(interna)

        @functools.wraps(f)
        def esterna(ctx, *args, **kwargs):
            gruppo, variante = getattr(ctx, "famiglia", None), getattr(ctx, "variante", None)
            # una vista filtrata (contesto_campione) ha risultati suoi: non si mescola con la stagione intera
            return memo(ctx, *args, gruppo=f"{gruppo}|{variante}" if variante else gruppo, **kwargs)
        esterna.clear = memo.clear
        return esterna
    return decora


# un gruppo di campionati per volta (config.FAMIGLIE): con tutte le leghe insieme la memoria
# del server non basterebbe. Ne restano aperti al massimo tre (ad esempio LNP, Serie A e femminile)
@st.cache_resource(show_spinner="Preparo le analisi…", max_entries=3)
def contesto(db_mtime: float, stagione: str, famiglia: str | None = None) -> Contesto:
    from basket import precalcolo
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), stagione, famiglia)
    if not precalcolo.carica(ctx):      # analisi preparate all'avvio (render_start.sh)
        _ = ctx.players, ctx.profile    # calcolo iniziale
    return ctx


def ctx_con_cronaca(ctx: Contesto, db_mtime: float, stagione: str, squadra_id: int, mia: int | None = None) -> Contesto:
    """Il contesto con cui preparare un report. Con la lega NCAA aperta per intero («Tutte») ci sono solo i
    tabellini: il report si fa nella conference di ``mia`` (con l'avversaria aggiunta se è di un'altra) o,
    senza ``mia``, in quella della squadra, dove c'è la cronaca. Negli altri casi è ``ctx``."""
    if not ctx.senza_cronaca:
        return ctx
    conf = dict(ctx.conn.execute("SELECT squadra_id, campionato_id FROM main.iscritte WHERE stagione = ?",
                                 (stagione,)).fetchall())
    sua, nostra = conf.get(int(squadra_id)), conf.get(int(mia)) if mia is not None else None
    if sua is None:
        return ctx
    fam = (config.famiglia(sua) if nostra in (None, sua) else config.famiglia_con(nostra, int(squadra_id)))
    return contesto(db_mtime, stagione, fam)


def partita_nel(ctx: Contesto, partita_id: str) -> str:
    """La stessa partita nel contesto: tra due conference è in archivio due volte, con lo stesso numero in
    fondo all'identificativo (stagione_campionato_numero)."""
    ids = ctx.bs_tutte["partita_id"]
    if (ids == partita_id).any():
        return partita_id
    uguali = ids[ids.str.rsplit("_", n=1).str[-1] == str(partita_id).rsplit("_", 1)[-1]]
    return partita_id if uguali.empty else uguali.iloc[0]


@st.cache_resource(show_spinner="Carico l'archivio delle stagioni…", max_entries=1)
def storico(db_mtime: float) -> pd.DataFrame:
    from basket import precalcolo
    pronto = precalcolo.storico()       # preparato all'avvio (render_start.sh)
    if pronto is not None:
        return pronto
    return mercato.season_lines(db.connect(config.DB_PATH, readonly=True))


@st.cache_resource
def archivio(url: str) -> Archivio:
    return Archivio(url)


def archivio_url() -> str:
    s = secrets()
    try:
        return normalizza_url(s["database"]["url"])
    except (KeyError, TypeError):
        return f"sqlite:///{config.ROOT / 'data' / 'note_locali.sqlite'}"


# i filtri delle pagine a riquadri (ultime N, casa o trasferta, vinte o perse): la squadra della pagina
# sulle sole partite scelte, le altre squadre con tutta la stagione. Una vista alla volta per non pesare
# sulla memoria: cambiare filtro ricalcola
@st.cache_resource(show_spinner="Ricalcolo le analisi sulle partite scelte…", max_entries=2)
def contesto_campione(db_mtime: float, stagione: str, famiglia: str | None, squadra_id: int,
                      campione: tuple) -> Contesto:
    from basket import spaccato as S
    base = contesto(db_mtime, stagione, famiglia)
    mie = base.bs[base.bs["squadra_id"] == squadra_id]
    tieni = set(S.partite_campione(mie, S.Campione(*campione))["partita_id"])
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), stagione, famiglia,
                   senza_partite=set(mie["partita_id"]) - tieni,
                   variante=f"{squadra_id}:" + ":".join(str(x) for x in campione))
    _ = ctx.players, ctx.profile
    return ctx


def app_campione(a: "App", squadra_id: int, campione) -> "App":
    """La stessa piattaforma con la squadra vista sulle sole partite dei filtri (``a`` se non ce ne sono)."""
    import dataclasses

    from basket import spaccato as S
    if S.tutte(campione):
        return a
    c = contesto_campione(a.mtime, a.stagione, a.ctx.famiglia, int(squadra_id), tuple(S.campione(campione)))
    return dataclasses.replace(
        a, ctx=c, players=c.players[c.players["campionato_id"] == a.camp],
        profile=c.profile[c.profile["campionato_id"] == a.camp],
        bs_c=c.bs[c.bs["campionato_id"] == a.camp], bg_c=c.bg[c.bg["campionato_id"] == a.camp])


def app_lega(a: "App", campione) -> "App":
    """La piattaforma con ogni squadra del campionato vista sul proprio campione (le sue ultime N, in casa o
    in trasferta, vinte o perse): per le pagine del campionato, dove i filtri valgono per tutte. Le voci che
    arrivano dalla cronaca di tutta la stagione (punto a punto, +/-, parziali) restano vuote."""
    import dataclasses

    from basket import analysis as A
    from basket import spaccato as S
    if S.tutte(campione):
        return a
    n = S.campione(campione)
    memo = a.ctx.__dict__.setdefault("_lega_campione", {})
    k = (a.camp, tuple(n))
    if k not in memo:
        bs = S.bs_campione(a.bs_c, n)
        bg = S.bg_campione(a.bg_c, a.bs_c, n)
        q = a.ctx.quarters
        if q is not None and not q.empty:
            q = q.merge(bs[["squadra_id", "partita_id"]], on=["squadra_id", "partita_id"])
        if bs.empty:
            players, profile = a.players.iloc[0:0], a.profile.iloc[0:0]
        else:
            players, profile = A.player_summary(bg, bs), A.team_profile(bs, bg, q)
            players = players.reindex(columns=list(players.columns)
                                      + [c for c in a.players.columns if c not in players.columns])
            profile = profile.reindex(columns=list(profile.columns)
                                      + [c for c in a.profile.columns if c not in profile.columns])
        while len(memo) >= 3:                      # poche viste alla volta
            memo.pop(next(iter(memo)))
        memo[k] = (bs, bg, players, profile)
    bs, bg, players, profile = memo[k]
    return dataclasses.replace(a, bs_c=bs, bg_c=bg, players=players, profile=profile)


def report_del_contesto(ctx: Contesto, squadra_id: int):
    """Il report di scouting calcolato sulle partite che il contesto vede (per le viste filtrate)."""
    from basket import scouting
    cache = ctx.__dict__.setdefault("_report", {})
    if squadra_id not in cache:
        cache[squadra_id] = scouting.build_report(ctx.conn, squadra_id, ctx.stagione)
    return cache[squadra_id]


def stagioni_disponibili() -> list[str]:
    conn = db.connect(config.DB_PATH, readonly=True)
    have = {r[0] for r in conn.execute("SELECT DISTINCT stagione FROM partite")}
    return [s for s in config.STAGIONI if s in have] or [config.STAGIONE]


@dataclass
class App:
    ctx: Contesto
    mtime: float
    stagione: str
    camp: str
    sq: int | None
    gsel: tuple | None
    utente: dict
    archivio: Archivio
    players: pd.DataFrame = field(default=None)
    profile: pd.DataFrame = field(default=None)
    bs_c: pd.DataFrame = field(default=None)
    bg_c: pd.DataFrame = field(default=None)
    esperto: bool = False
    tema: object = None           # brand del club (basket.brand.Tema), se c'è

    @property
    def club(self) -> str:
        if self.utente.get("demo"):
            return "demo"
        # l'amministratore senza club ha note e liste proprie
        return self.utente.get("club") or f"admin:{self.utente.get('username')}"

    @property
    def autore(self) -> str:
        return self.utente.get("username", "demo")

    @property
    def mia_squadra(self) -> int | None:
        """Squadra del club dell'utente (se riconosciuta), altrimenti quella del filtro."""
        mid = self.utente.get("squadra_id")
        return mid if mid in set(self.profile["squadra_id"]) else self.sq


@st.cache_resource(max_entries=12)
def report(db_mtime: float, stagione: str, squadra_id: int, famiglia: str | None = None):
    """``famiglia``: il gruppo con un'avversaria fuori conference aggiunta (config.famiglia_con), per
    leggere la squadra come la vede quel gruppo; None = nel suo campionato."""
    from basket import scouting
    conn = db.connect(config.DB_PATH, readonly=True)
    if famiglia and "+" in famiglia:
        camps = config.campionati_famiglia(famiglia)
        db.limita(conn, camps)
        db.aggiungi_squadra(conn, camps[0], int(famiglia.split("+")[1]))
    return scouting.build_report(conn, squadra_id, stagione)


@st.cache_data(max_entries=2)
def partite_df(db_mtime: float, stagione: str, lega: str | None = None) -> pd.DataFrame:
    """Le partite della stagione con i nomi delle squadre. ``lega``: una lega a conference per intero
    (config.LEGHE), ogni partita una volta con il codice della lega come campionato."""
    conn = db.connect(config.DB_PATH, readonly=True)
    if lega:
        db.lega_intera(conn, lega, config.conferenze(lega))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(calendario)")}
    stream = "c.stream_url" if "stream_url" in cols else "NULL AS stream_url"
    return pd.read_sql_query(
        f"""SELECT p.*, sc.nome AS casa, so.nome AS ospite, {stream}
            FROM partite p
            JOIN squadre sc ON sc.squadra_id = p.squadra_casa_id
            JOIN squadre so ON so.squadra_id = p.squadra_ospite_id
            LEFT JOIN calendario c USING (partita_id)
            WHERE p.stagione = ?""", conn, params=(stagione,))
