"""Contesto di analisi di una stagione: carica i dati una volta e calcola su richiesta
tutte le analisi (box score, cronaca, previsioni, avvisi). Usato da dashboard e report PDF."""

import logging
from functools import cached_property

import pandas as pd

from . import analysis as A
from . import approfondimenti as X
from . import avvisi, config, db
from . import leverage as L
from . import pbp as P
from . import previsioni as F


class Contesto:
    def __init__(self, conn, stagione: str = config.STAGIONE, famiglia: str | None = None,
                 senza_partite=(), variante: str | None = None):
        """famiglia: solo i campionati di quel gruppo (config.FAMIGLIE); None = tutti. Con un
        gruppo la connessione va dedicata a questo contesto (vede solo quelle partite).
        senza_partite: partite che il contesto non vede (i filtri della piattaforma: una squadra sulle
        sole partite scelte); variante: il nome di questa vista, per tenerla distinta nelle cache."""
        self.conn = conn
        self.stagione = stagione
        self.famiglia = famiglia
        self.variante = variante
        self.aggiunta = None        # (squadra, suo campionato) aggiunta al gruppo: config.famiglia_con
        # la lega intera (tutte le conference NCAA insieme): solo i tabellini, senza cronaca. Con le
        # cronache di tutte le partite la memoria del server non basterebbe
        self.senza_cronaca = famiglia in config.LEGHE
        if self.senza_cronaca:
            db.lega_intera(conn, famiglia, config.conferenze(famiglia))
        elif famiglia is not None:
            camps = config.campionati_famiglia(famiglia)
            db.limita(conn, camps)
            altri = ()
            if "+" in famiglia and len(camps) == 1 and camps[0] in config.CON_OSPITI:
                sid = int(famiglia.split("+")[1])
                suo = db.aggiungi_squadra(conn, camps[0], sid)
                if suo is not None:
                    self.aggiunta, altri = (sid, suo), (suo,)
            self._cronache_a_richiesta(altri)
        else:
            # senza gruppo: tutti i campionati tranne le conference NCAA, che si aprono solo con il
            # loro gruppo (del_gruppo). «previsioni» resta la tabella vera: il registro delle
            # previsioni si scrive con questa connessione
            db.senza_campionati_con_ospiti(conn, senza=("previsioni",))
        if senza_partite:
            db.senza_partite(conn, senza_partite)

    def _cronache_a_richiesta(self, altri: tuple = ()) -> None:
        """Le cronache che la piattaforma non scarica all'avvio (config.CRONACHE_A_RICHIESTA) si
        prendono dallo spazio dati la prima volta che si apre il gruppo (``altri``: il campionato
        della squadra aggiunta)."""
        camps = (set(config.campionati_famiglia(self.famiglia)) | set(altri)) & set(config.CRONACHE_A_RICHIESTA)
        if not camps:
            return
        try:
            from . import dati_remoti
            dati_remoti.assicura_cronache(camps, self.stagione)
        except Exception as exc:  # noqa: BLE001  (spazio non raggiungibile: restano i tabellini)
            logging.getLogger(__name__).warning("Cronache a richiesta non scaricate: %s", type(exc).__name__)

    # ---------------------------------------------------------------- box score
    @cached_property
    def bs(self) -> pd.DataFrame:
        return A.load_box_squadra(self.conn, self.stagione)

    @cached_property
    def bs_confronto(self) -> pd.DataFrame:
        """I tabellini con cui si calcolano medie e posizioni di una squadra: ``bs``; nelle leghe a conference
        (NCAA) quelli di tutta la lega, ogni squadra con la sua conference (nazionale.tabellini)."""
        from . import nazionale
        t = nazionale.tabellini(self.conn, self.bs, self.stagione, self.aggiunta)
        return self.bs if t is None else t

    @cached_property
    def bg(self) -> pd.DataFrame:
        return A.load_box_giocatore(self.conn, self.stagione)

    @cached_property
    def ospiti(self) -> set:
        """Le squadre «ospiti» del gruppo: giocano partite di un campionato a cui non sono iscritte
        (le avversarie fuori conference della NCAA). Non hanno righe in ``bs`` e ``bg``."""
        return {q for _, _, q in db.ospiti(self.conn, self.stagione)}

    @cached_property
    def bs_tutte(self) -> pd.DataFrame:
        """Come ``bs`` ma con le righe delle squadre ospiti: i tabellini di una singola partita."""
        return A.load_box_squadra(self.conn, self.stagione, ospiti=True) if self.ospiti else self.bs

    @cached_property
    def bg_tutti(self) -> pd.DataFrame:
        """Come ``bg`` ma con i giocatori delle squadre ospiti: i tabellini di una singola partita."""
        return A.load_box_giocatore(self.conn, self.stagione, ospiti=True) if self.ospiti else self.bg

    @cached_property
    def quarters(self) -> pd.DataFrame:
        return A.load_quarters(self.conn, self.stagione)

    @cached_property
    def players(self) -> pd.DataFrame:
        p = A.player_summary(self.bg, self.bs)
        oo = self.on_off
        if not oo.empty:
            p = p.merge(oo[["squadra_id", "giocatore_id", "plus_minus", "plus_minus_40",
                            "net_on", "net_off", "on_off", "minuti_campo"]],
                        on=["squadra_id", "giocatore_id"], how="left")
        return p

    @cached_property
    def profile(self) -> pd.DataFrame:
        prof = A.team_profile(self.bs, self.bg, self.quarters)
        for extra in (self.origins, self.runs_, self.clutch_teams, self.bonus, self.timeouts_):
            if extra is not None and not extra.empty:
                cols = [c for c in extra.columns if c not in prof.columns or c == "squadra_id"]
                prof = prof.merge(extra[cols], on="squadra_id", how="left")
        return prof

    @cached_property
    def nomi_giocatori(self) -> dict:
        """Nome di ogni giocatore; se il tabellino lo ha lasciato vuoto, «N. <maglia>»."""
        nomi = dict(self.conn.execute("SELECT giocatore_id, nome FROM giocatori").fetchall())
        vuoti = [g for g, n in nomi.items() if not str(n or "").strip()]
        if vuoti:
            maglie = dict(self.conn.execute(
                "SELECT giocatore_id, numero FROM box_giocatore WHERE giocatore_id IN (%s) "
                "AND numero IS NOT NULL ORDER BY partita_id" % ",".join("?" * len(vuoti)), vuoti).fetchall())
            for g in vuoti:
                nomi[g] = f"N. {maglie[g]}" if maglie.get(g) else str(g)
        return nomi

    @cached_property
    def nomi_squadre(self) -> dict:
        return dict(self.conn.execute("SELECT squadra_id, nome FROM squadre").fetchall())

    # ---------------------------------------------------------------- cronaca
    @cached_property
    def ev(self) -> pd.DataFrame:
        if self.senza_cronaca:
            return pd.DataFrame()
        return P.load_events(self.conn, self.stagione)

    @cached_property
    def stints(self) -> pd.DataFrame:
        if self.senza_cronaca:
            return P.load_stints(self.conn, self.stagione, base=config.CRONACA_DIR / "_nessuna")
        return P.load_stints(self.conn, self.stagione)

    def stints_partita(self, pid: str) -> pd.DataFrame:
        """I quintetti di una partita: quelli verificati o, se lo scarto sui minuti supera la tolleranza,
        quelli ricostruiti comunque (solo per i grafici e le tabelle di quella partita)."""
        return self._stints_partita(pid)[0]

    def scarto_quintetti(self, pid: str) -> float | None:
        """Lo scarto massimo sui minuti dei quintetti di una partita non verificata (None se verificata)."""
        return self._stints_partita(pid)[1]

    def _stints_partita(self, pid: str):
        cache = self.__dict__.setdefault("_cache_stints_partita", {})
        if pid not in cache:
            st = self.stints
            s = st[st["partita_id"] == pid] if st is not None and not st.empty else pd.DataFrame()
            cache[pid] = (s, None) if not s.empty else P.stints_partita(self.conn, pid)
        return cache[pid]

    @cached_property
    def copertura(self) -> pd.DataFrame:
        return P.coverage(self.conn, self.stagione)

    @cached_property
    def zone_ok(self) -> set:
        if not P._has_table(self.conn, "pbp_qualita"):
            return set()
        return {r[0] for r in self.conn.execute(
            "SELECT q.partita_id FROM pbp_qualita q JOIN partite p USING (partita_id) "
            "WHERE q.zone_affidabili = 1 AND p.stagione = ?", (self.stagione,))}

    def _ev(self, fn, *args):
        return fn(self.ev, *args) if not self.ev.empty else pd.DataFrame()

    def _iscritte(self, t):
        """Le tabelle per squadra della stagione senza le squadre ospiti (che hanno in archivio solo
        le partite giocate contro questo campionato): niente posto in graduatorie e medie. La cronaca
        (``ev``, ``stints``) e le tabelle partita per partita le tengono, per le viste della partita."""
        if not self.ospiti:
            return t
        if isinstance(t, dict):
            return {k: self._iscritte(v) for k, v in t.items()}
        if isinstance(t, pd.DataFrame) and "squadra_id" in t.columns:
            return t[~t["squadra_id"].isin(self.ospiti)].reset_index(drop=True)
        return t

    @cached_property
    def on_off(self) -> pd.DataFrame:
        return self._iscritte(P.on_off(self.stints)) if not self.stints.empty else pd.DataFrame()

    @cached_property
    def lineups(self) -> pd.DataFrame:
        lu = self._iscritte(P.lineups(self.stints)) if not self.stints.empty else pd.DataFrame()
        if not lu.empty:
            lu["giocatori"] = lu["quintetto"].map(lambda q: P.name_lineup(q, self.nomi_giocatori))
        return lu

    @cached_property
    def clutch_players(self) -> pd.DataFrame:
        c = self._iscritte(self._ev(P.clutch_players))
        if not c.empty:
            c["giocatore"] = c["giocatore_id"].map(self.nomi_giocatori)
        return c

    @cached_property
    def clutch_teams(self) -> pd.DataFrame:
        return P.clutch_teams(self.ev, self.bs) if not self.ev.empty else pd.DataFrame()

    @cached_property
    def assists(self) -> pd.DataFrame:
        a = self._iscritte(self._ev(P.assist_network))
        if not a.empty:
            a["da"] = a["assistente"].map(self.nomi_giocatori)
            a["a"] = a["realizzatore"].map(self.nomi_giocatori)
        return a

    @cached_property
    def origins(self) -> pd.DataFrame:
        return self._iscritte(self._ev(P.possession_origins))

    @cached_property
    def azioni(self) -> pd.DataFrame:
        """Le azioni ricostruite dalla cronaca, con l'evento che le apre (analisi_gioco.azioni)."""
        from . import analisi_gioco as AG
        return AG.azioni(self.ev) if not self.ev.empty else pd.DataFrame()

    @cached_property
    def runs_(self) -> pd.DataFrame:
        return self._iscritte(self._ev(P.runs))

    @cached_property
    def fouls(self) -> pd.DataFrame:
        f = self._iscritte(self._ev(P.fouls))
        if not f.empty:
            f["giocatore"] = f["giocatore_id"].map(self.nomi_giocatori)
        return f

    @cached_property
    def bonus(self) -> pd.DataFrame:
        b = self._ev(P.team_fouls_bonus)
        # dove si gioca in due tempi (NCAA maschile) il bonus vale per tempo: lì non si calcola
        return b[~b["campionato_id"].isin(config.A_TEMPI)] if not b.empty else b

    @cached_property
    def timeouts_(self) -> pd.DataFrame:
        return self._iscritte(self._ev(P.timeouts))

    @cached_property
    def shots(self) -> pd.DataFrame:
        s = self._iscritte(self._ev(P.shot_profile, self.zone_ok))
        if not s.empty:
            s["giocatore"] = s["giocatore_id"].map(self.nomi_giocatori)
        return s

    # ---------------------------------------------------------------- approfondimenti
    @cached_property
    def altezze(self) -> dict:
        if not P._has_table(self.conn, "giocatori_info"):
            return {}
        return {g: h for g, h in self.conn.execute(
            "SELECT giocatore_id, altezza_cm FROM giocatori_info WHERE altezza_cm > 150")}

    @cached_property
    def rotazioni(self) -> dict:
        return self._iscritte(X.rotazioni(self.stints))

    @cached_property
    def taglie(self) -> pd.DataFrame:
        return self._iscritte(X.taglia_quintetti(self.stints, self.altezze))

    @cached_property
    def momenti(self) -> pd.DataFrame:
        return X.momenti(self.ev, self.ospiti)

    @cached_property
    def origini_partita(self) -> pd.DataFrame:
        return self._ev(P.origins_by_game)

    @cached_property
    def fasi_tiro(self) -> dict:
        """Tiro per fase dell'azione (tre blocchi di 8 secondi e seconde occasioni): i tiri di ogni squadra
        («attacco»), quelli concessi («difesa») e il campionato («lega»); le stesse viste secondo per
        secondo («sec_*», solo per la piattaforma) e i singoli tiri («tiri», per l'on/off dei giocatori)."""
        if self.ev.empty:
            return {}
        t = P.tiri_per_fase(self.ev)
        return {"attacco": self._iscritte(P.tiro_fasi(t)), "difesa": self._iscritte(P.tiro_fasi(t, "avversario_id")),
                "lega": P.tiro_fasi_campionato(t), "sec_attacco": self._iscritte(P.tiro_secondi(t)),
                "sec_difesa": self._iscritte(P.tiro_secondi(t, "avversario_id")),
                "sec_lega": P.tiro_secondi(t, None), "tiri": t}

    @cached_property
    def origini_concesse(self) -> pd.DataFrame:
        return self._iscritte(X.origini_concesse(self.origini_partita, self.ev)) if not self.ev.empty \
            else pd.DataFrame()

    @cached_property
    def partite(self) -> pd.DataFrame:
        return pd.read_sql_query(
            "SELECT partita_id, campionato_id, giornata, data, squadra_casa_id, "
            "squadra_ospite_id, palazzetto FROM partite WHERE stagione = ?",
            self.conn, params=(self.stagione,))

    @cached_property
    def calendario_fisico(self) -> pd.DataFrame:
        return X.calendario_fisico(self.bs, self.partite)

    @cached_property
    def presenze(self) -> pd.DataFrame:
        return X.presenze(self.bg, self.bs)

    # ---------------------------------------------------------------- previsioni e avvisi
    @cached_property
    def alerts(self) -> pd.DataFrame:
        return avvisi.alerts(self.bs, self.bg) if not self.bs.empty else pd.DataFrame()

    def alerts_di(self, *squadre) -> pd.DataFrame:
        """Gli avvisi delle sole squadre indicate (None si salta)."""
        ids = [s for s in squadre if s is not None]
        return avvisi.alerts(self.bs, self.bg, ids) if ids and not self.bs.empty else pd.DataFrame()

    def forze(self, campionato_id: str) -> pd.DataFrame:
        """Forza delle squadre del campionato. Serve a previsioni, prossima avversaria e chiavi:
        si calcola una volta per stagione (il contesto vale per un solo stato del database)."""
        memo = self.__dict__.setdefault("_forze", {})
        if campionato_id not in memo:
            bs = self.bs[self.bs["campionato_id"] == campionato_id]
            memo[campionato_id] = F.strengths(bs, self._prior)
        return memo[campionato_id].copy()

    @cached_property
    def _prior(self) -> dict:
        return F.prior_from_previous(self.conn, self.stagione, self.bg)

    def hca(self, campionato_id: str) -> float:
        memo = self.__dict__.setdefault("_hca", {})
        if campionato_id not in memo:
            memo[campionato_id] = F.home_advantage(self.conn, campionato_id)
        return memo[campionato_id]

    def next_game(self, squadra_id: int) -> dict | None:
        """Prossima partita in calendario con la previsione (una volta per squadra)."""
        import copy
        memo = self.__dict__.setdefault("_prossime", {})
        if squadra_id not in memo:
            memo[squadra_id] = self._next_game(squadra_id)
        return copy.deepcopy(memo[squadra_id])

    def _next_game(self, squadra_id: int) -> dict | None:
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(calendario)")}
        stream = "c.stream_url" if "stream_url" in cols else "NULL"
        campo = "c.palazzetto" if "palazzetto" in cols else "NULL"
        r = self.conn.execute(
            f"""SELECT c.partita_id, c.giornata, c.data, c.ora, c.squadra_casa_id,
                      c.squadra_ospite_id, c.campionato_id, {stream}, {campo}
               FROM calendario c WHERE c.stagione = ? AND c.stato != 'finished'
                 AND (c.squadra_casa_id = ? OR c.squadra_ospite_id = ?)
               ORDER BY c.data IS NULL, c.data, c.ora LIMIT 1""",
            (self.stagione, squadra_id, squadra_id)).fetchone()
        if not r:
            return None
        keys = ["partita_id", "giornata", "data", "ora", "casa_id", "ospite_id",
                "campionato_id", "stream_url", "palazzetto"]
        g = dict(zip(keys, r))
        g["casa"] = self.nomi_squadre.get(g["casa_id"])
        g["ospite"] = self.nomi_squadre.get(g["ospite_id"])
        try:
            g["previsione"] = F.predict(self.forze(g["campionato_id"]), g["casa_id"],
                                        g["ospite_id"], self.hca(g["campionato_id"]))
        except KeyError:
            g["previsione"] = None
        return g

    # ---------------------------------------------------------------- leverage
    def _pronta(self, nome: str):
        """Analisi pesante preparata all'avvio della piattaforma (None: va calcolata)."""
        if not self.__dict__.get("_preparato"):
            return None
        from . import precalcolo
        return precalcolo.pigra(self, nome)

    def margine_atteso(self, partite: pd.DataFrame) -> dict:
        """Margine atteso della casa prima della partita (forze attuali e fattore campo)."""
        out = {}
        for camp, g in partite.groupby("campionato_id"):
            try:
                f, h = self.forze(camp), self.hca(camp)
            except Exception:
                continue
            for pid, casa, osp in g[["partita_id", "squadra_casa_id", "squadra_ospite_id"]].itertuples(index=False):
                try:
                    out[pid] = F.predict(f, casa, osp, h)["margine"]
                except KeyError:
                    pass
        return out

    @cached_property
    def leverage_eventi(self) -> pd.DataFrame:
        """Cronaca con lo swing di probabilità di ogni azione e la probabilità della casa."""
        pronta = self._pronta("leverage_eventi")
        if pronta is not None:
            return pronta
        if self.ev.empty:
            return pd.DataFrame()
        partite = self.ev.drop_duplicates("partita_id")[["partita_id", "campionato_id",
                                                           "squadra_casa_id", "squadra_ospite_id"]]
        return L.swing(self.ev, self.margine_atteso(partite))

    @cached_property
    def leverage(self) -> pd.DataFrame:
        """Merito di ogni azione per giocatore (somma zero tra le squadre)."""
        pronta = self._pronta("leverage")
        if pronta is not None:
            return pronta
        sw = self.leverage_eventi
        return L.crediti(sw, self.stints) if not sw.empty else pd.DataFrame(
            columns=["partita_id", "n", "giocatore_id", "squadra_id", "leverage", "categoria"])

    def simulation(self, campionato_id: str, n: int = 5000) -> pd.DataFrame:
        return F.simulate(self.conn, campionato_id, self.stagione, n=n)


def open_readonly(stagione: str = config.STAGIONE) -> Contesto:
    return Contesto(db.connect(config.DB_PATH, readonly=True), stagione)


def del_gruppo(ctx: Contesto, squadra_id: int, aperti: dict | None = None) -> Contesto:
    """Il contesto in cui la squadra ha tutta la sua stagione: ``ctx``, oppure quello del gruppo del
    suo campionato quando è una conference NCAA (che il contesto generale non contiene e in cui le
    squadre delle altre conference sono solo ospiti). ``aperti``: i gruppi già aperti, da riusare."""
    r = ctx.conn.execute("SELECT campionato_id FROM squadre WHERE squadra_id = ?", (int(squadra_id),)).fetchone()
    camp = r[0] if r else None
    if camp not in config.CON_OSPITI or ctx.famiglia == config.famiglia(camp):
        return ctx
    fam = config.famiglia(camp)
    aperti = aperti if aperti is not None else {}
    if fam not in aperti:
        while len(aperti) >= 2:                      # memoria: al massimo due gruppi aperti
            aperti.pop(next(iter(aperti)))
        aperti[fam] = Contesto(db.connect(config.DB_PATH, readonly=True), ctx.stagione, fam)
    return aperti[fam]


def con_avversaria(ctx: Contesto, squadra_id: int, avversaria_id: int, aperti: dict | None = None) -> Contesto:
    """Il contesto in cui studiare un'avversaria della squadra: ``ctx`` se è iscritta allo stesso
    campionato; se è di un'altra conference (NCAA), il gruppo della squadra con l'avversaria aggiunta
    (tutta la sua stagione, confrontata con la conference di chi la studia). Un'avversaria senza un
    suo campionato in archivio resta ospite: si rende ``ctx``. ``aperti``: i gruppi già aperti."""
    if int(avversaria_id) in set(ctx.bs["squadra_id"]):
        return ctx
    r = ctx.conn.execute("SELECT campionato_id FROM main.iscritte WHERE squadra_id = ? AND stagione = ?",
                         (int(squadra_id), ctx.stagione)).fetchone() if db.ha_iscritte(ctx.conn) else None
    if r is None or r[0] not in config.CON_OSPITI:
        return ctx
    fam = config.famiglia_con(r[0], avversaria_id)
    aperti = aperti if aperti is not None else {}
    if fam not in aperti:
        while len(aperti) >= 2:                      # memoria: al massimo due gruppi aperti
            aperti.pop(next(iter(aperti)))
        aperti[fam] = Contesto(db.connect(config.DB_PATH, readonly=True), ctx.stagione, fam)
    return aperti[fam] if aperti[fam].aggiunta else ctx
