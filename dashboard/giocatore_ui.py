"""La «Scheda giocatore» a riquadri: testata con il report PDF, filtri sulle sue partite, i numeri principali
e i riquadri scelti dallo staff (dashboard/riquadri.py)."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import approfondimenti as X
from basket import mercato
from basket import spaccato as S
from basket import views as V

from . import analisi, nuove, profilo_ui, schede
from . import riquadri as RQ
from .riquadri import Riquadro
from .stato import App, storico
from .ui import (
    ARANCIO,
    BLU,
    COURT_SVG,
    GRIGIO,
    SUPERFICIE,
    TESTO,
    badge,
    esc,
    frase,
    kpis,
    note_html,
    num,
    plot,
    section,
    show,
)

PAGINA = "giocatore"
NUM, AND, TIRO, STORIA = "Numeri", "Andamento", "Tiro e situazioni", "Carriera e note"
GRAF = "Il giocatore in grafici"


def _nel_campione(a: App, gsq: int, log: pd.DataFrame, n) -> pd.DataFrame:
    """Le partite giocate dentro il campione dei filtri (il campione si conta sulle partite della squadra)."""
    if S.tutte(n):
        return log
    bs = a.ctx.bs
    pids = set(S.partite_campione(bs[bs["squadra_id"] == gsq], n)["partita_id"])
    return log[log["partita_id"].isin(pids)]


class Cx:
    """Quello che la pagina passa ai suoi riquadri: giocatore, le sue partite e il campione dei filtri."""

    def __init__(self, a: App, gid, gsq: int, me, log: pd.DataFrame, n: S.Campione):
        self.a, self.gid, self.gsq, self.me, self.log, self.n = a, gid, gsq, me, log, n
        self.partite = _nel_campione(a, gsq, log, n)
        self._storico = None
        self._cronaca = None

    @property
    def storico(self) -> pd.DataFrame:
        if self._storico is None:
            self._storico = storico(self.a.mtime)
        return self._storico

    @property
    def cronaca(self) -> bool:
        if self._cronaca is None:
            cov = self.a.ctx.copertura
            row = cov[cov["campionato_id"] == self.a.camp]
            self._cronaca = bool(not row.empty and row["con_cronaca"].iloc[0])
        return self._cronaca


# ------------------------------------------------------------------ testata e numeri principali

def _testata(a: App, cx: Cx):
    me = cx.me
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    with sx:
        st.markdown(
            f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">{esc(me["squadra"])}</div>'
            f'<div class="title">{esc(me["giocatore"])}</div><div class="meta">{int(me["partite"])} partite · '
            f'{int(me["quintetti"])} in quintetto · {num(me["minuti_pg"])} minuti di media · '
            + (f'di solito tra {me["punti_basso"]:.0f} e {me["punti_alto"]:.0f} punti (8 partite su 10)'
               if me["partite"] >= 5 else f'{num(me["punti_pg"])} punti di media') + '</div></div>',
            unsafe_allow_html=True)
    with dx:
        with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
            st.download_button("⬇ Report individuale (PDF)",
                               lambda: analisi.pdf_giocatore(a, cx.gid, cx.gsq, cx.storico),
                               file_name=f"giocatore_{analisi.slug(me['giocatore'])}.pdf",
                               mime="application/pdf", type="primary", key=f"pdf_g_{cx.gid}_{cx.gsq}",
                               help="Profilo, ultime partite, carriera e spazio per gli obiettivi di "
                                    "crescita concordati con lo staff.")
            RQ.personalizza(a, PAGINA, CATALOGO, cx)
    frase("In una frase", X.frase_giocatore(a.players, cx.gid, cx.gsq))
    if me["partite"] < 3 or me["minuti"] < 60:
        st.markdown('<div class="note">' + badge("⚠ pochi dati", "warn") +
                    ' con meno di 3 partite o 60 minuti i numeri possono cambiare molto.'
                    '</div>', unsafe_allow_html=True)


def _f1(v, suffix=""):
    return "–" if pd.isna(v) else f"{v:.1f}{suffix}"


def _numeri(cx: Cx):
    """I numeri principali: della stagione, oppure ricalcolati sulle partite dei filtri."""
    me = cx.me
    with st.container(key="rq_numeri_g"):
        if S.tutte(cx.n):
            kpis([
                ("Punti a partita", _f1(me["punti_pg"]), f"{_f1(me['punti_p40'])} per 40'"),
                ("Rimbalzi a partita", _f1(me["rimb_tot_pg"]),
                 f"{_f1(me['rimb_tot_p40'])} per 40' · REB% {_f1(me['trb_pct'])}"),
                ("Assist a partita", _f1(me["assist_pg"]),
                 f"{_f1(me['assist_p40'])} per 40' · {num(me['ast_to'], 2)} per palla persa"),
                ("True shooting", _f1(me["ts_pct"], "%"), f"eFG% {_f1(me['efg_pct'])}"),
                ("Usage", _f1(me["usg_pct"], "%"), f"TOV% {_f1(me['tov_pct'])}"),
                ("Game Score", _f1(me["game_score_pg"]), f"valutazione {_f1(me['valutazione_pg'])}"),
            ])
            return
        p = cx.partite
        tot = p[["minuti", "punti", "rimb_tot", "assist", "perse", "t2m", "t2a", "t3m", "t3a", "tla"]].sum()
        fga = tot["t2a"] + tot["t3a"]
        m40 = 40 / tot["minuti"] if tot["minuti"] else float("nan")
        ts = 100 * tot["punti"] / (2 * (fga + 0.44 * tot["tla"])) if fga + tot["tla"] else float("nan")
        efg = 100 * (tot["t2m"] + 1.5 * tot["t3m"]) / fga if fga else float("nan")
        kpis([
            ("Punti a partita", _f1(p["punti"].mean()), f"{_f1(tot['punti'] * m40)} per 40'"),
            ("Rimbalzi a partita", _f1(p["rimb_tot"].mean()), f"{_f1(tot['rimb_tot'] * m40)} per 40'"),
            ("Assist a partita", _f1(p["assist"].mean()),
             f"{_f1(tot['assist'] * m40)} per 40'" + (f" · {num(tot['assist'] / tot['perse'], 2)} per palla persa"
                                                      if tot["perse"] else "")),
            ("True shooting", _f1(ts, "%"), f"eFG% {_f1(efg)}"),
            ("Minuti a partita", _f1(p["minuti"].mean()), f"{int(p['quintetto'].sum())} in quintetto"),
            ("Game Score", _f1(p["game_score"].mean()), f"valutazione {_f1(p['valutazione'].mean())}"),
        ])
        st.markdown(f'<div class="rq-nota">Numeri ricalcolati · {esc(S.etichetta(cx.n))} · {len(p)} giocate</div>',
                    unsafe_allow_html=True)


# ------------------------------------------------------------------ riquadri

def riquadro_profilo(cx: Cx):
    section("Profilo", "percentile nel campionato (min. 10')")
    pc = A.percentiles(cx.a.players, cx.gid, cx.gsq).iloc[::-1]
    fig = go.Figure(go.Bar(
        y=pc["Metrica"], x=pc["Percentile"], orientation="h",
        marker={"color": [BLU if v >= 50 else ARANCIO for v in pc["Percentile"]], "cornerradius": 4},
        text=[f"{v}" for v in pc["Percentile"]], textposition="outside",
        textfont={"color": TESTO, "size": 12}, customdata=pc["Valore"],
        hovertemplate="%{y}: %{x}° percentile<br>valore %{customdata:.1f}<extra></extra>"))
    fig.add_vline(x=50, line={"color": GRIGIO, "dash": "dot", "width": 1})
    fig.update_xaxes(range=[0, 112], showgrid=False, showticklabels=False)
    fig.update_yaxes(showgrid=False)
    plot(fig, 440, bargap=0.35)


STAT = {"punti": "Punti", "game_score": "GmSc", "valutazione": "Val", "rimb_tot": "Rimb", "assist": "Ass",
        "minuti": "Min"}


def riquadro_andamento(cx: Cx):
    section("Andamento", f"partita per partita e media mobile su 5 · {S.etichetta(cx.n)}")
    log = cx.partite
    stat = st.radio("Statistica", list(STAT), horizontal=True, label_visibility="collapsed",
                    format_func=STAT.get, key="g_andamento_stat")
    x = [f"G{g}" for g in log["giornata"]]
    fig = go.Figure()
    fig.add_bar(x=x, y=log[stat], name="Partita", marker={"color": BLU, "cornerradius": 4},
                customdata=log[["avversario"]].values,
                hovertemplate="%{x} vs %{customdata[0]}<br>%{y:.1f}<extra></extra>")
    fig.add_scatter(x=x, y=log[stat].rolling(5, min_periods=1).mean(),
                    name="Media mobile 5", mode="lines+markers",
                    line={"color": ARANCIO, "width": 2},
                    marker={"size": 8, "line": {"color": SUPERFICIE, "width": 2}},
                    hovertemplate="Media ult. 5: %{y:.1f}<extra></extra>")
    plot(fig, 390, bargap=0.4 if len(log) > 3 else 0.7)


def riquadro_scheda(cx: Cx):
    """Anagrafica, presenze, impatto e finali punto a punto."""
    a, me, gid, gsq = cx.a, cx.me, cx.gid, cx.gsq
    hist = cx.storico
    mine = hist[hist["giocatore_id"] == gid] if not hist.empty else hist
    cur = mine[mine["stagione"] == a.stagione].head(1)
    bio = cur.iloc[0] if not cur.empty else None
    items = []
    if bio is not None:
        eta = bio.get("eta")                         # una data di nascita sbagliata alla fonte dà età assurde
        items += [("Età", num(eta, 0) if pd.notna(eta) and 12 <= eta <= 60 else "–",
                   esc(bio.get("nazionalita") or "–")),
                  ("Altezza", f"{int(bio['altezza_cm'])} cm" if pd.notna(bio.get("altezza_cm"))
                   else "–", f"{int(bio['peso_kg'])} kg" if pd.notna(bio.get("peso_kg")) else ""),
                  ("Ruolo stimato", bio.get("ruolo") or "–", "da altezza e statistiche")]
    pres = analisi.presenze_giocatore(a, gid, gsq)
    if pres:
        items.append(pres)
    if "plus_minus" in me and pd.notna(me.get("plus_minus")):
        items += [("+/-", num(me["plus_minus"], 0, signed=True),
                   f"{num(me['plus_minus_40'], signed=True)} per 40'"),
                  ("On-Off", num(me["on_off"], signed=True),
                   f"Net on {num(me['net_on'], signed=True)}")]
    cp = a.ctx.clutch_players
    if cp is not None and not cp.empty:
        c = cp[(cp["giocatore_id"] == gid) & (cp["squadra_id"] == gsq)]
        if not c.empty:
            c = c.iloc[0]
            items.append(("Clutch", f"{int(c['punti'])} pt",
                          f"{int(c['fgm'])}/{int(c['fga'])} al tiro · quota {num(c['quota_tiri'], 0)}%"))
    section("Scheda", "anagrafica, presenze, impatto, finali")
    if items:
        kpis(items)
    else:
        note_html("Anagrafica non disponibile per questo giocatore.")


def riquadro_game_log(cx: Cx):
    section("Game log", S.etichetta(cx.n))
    cols = {"giornata": "G.", "data": "Data", "avversario": "Avversario", "casa": "Casa",
            "quintetto": "Q", "minuti": "Min", "punti": "Pt", "t2m": "2PM", "t2a": "2PA",
            "t3m": "3PM", "t3a": "3PA", "tlm": "TLM", "tla": "TLA", "rimb_off": "RO",
            "rimb_dif": "RD", "rimb_tot": "RT", "assist": "Ass", "perse": "Perse",
            "recuperate": "Rec", "stoppate": "Stop", "falli_commessi": "F",
            "valutazione": "Val", "game_score": "GmSc", "ts_pct": "TS%"}
    gl = cx.partite[list(cols)].rename(columns=cols).iloc[::-1]
    gl["Casa"] = gl["Casa"].map({1: "C", 0: "T"})
    gl["Q"] = gl["Q"].map({1: "★", 0: ""})
    show(gl)


def _casa_trasferta(cx: Cx):
    bg = cx.a.bg_c
    section("Casa / trasferta")
    show(V.casa_trasferta_giocatori(bg[(bg["giocatore_id"] == cx.gid) & (bg["squadra_id"] == cx.gsq)], cx.a.ctx.bs)
         .drop(columns=["Campionato", "Giocatore", "Squadra"]))


def _ultime(cx: Cx):
    from . import ultime_ui
    ultime_ui.giocatore(cx.a, cx.gid, cx.gsq)


def _tiri(cx: Cx):
    from . import tiri_ui
    tiri_ui.render_giocatore(cx.a, cx.gid, cx.gsq)


def _carriera(cx: Cx):
    hist = cx.storico
    mine = hist[hist["giocatore_id"] == cx.gid] if not hist.empty else hist
    section("Carriera in archivio", "stagioni presenti nel database")
    if len(mine) < 2:
        note_html("In archivio c'è solo questa stagione.")
        return
    show(mine.sort_values("stagione", ascending=False)[
        ["stagione_label", "squadra", "categoria", "partite", "minuti_pg", "punti_pg",
         "rimb_tot_pg", "assist_pg", "ts_pct", "usg_pct", "game_score_p40"]].rename(columns={
             "stagione_label": "Stagione", "squadra": "Squadra", "categoria": "Cat.",
             "partite": "PG", "minuti_pg": "Min", "punti_pg": "Punti", "rimb_tot_pg": "RT",
             "assist_pg": "Ass", "ts_pct": "TS%", "usg_pct": "USG%",
             "game_score_p40": "Game Score"}))


def _simili(cx: Cx):
    hist = cx.storico
    section("Giocatori simili", "tutte le stagioni e categorie in archivio")
    sim = mercato.similar(hist, cx.gid, cx.a.stagione, n=8) if not hist.empty else pd.DataFrame()
    if sim.empty:
        note_html("Nessun giocatore simile in archivio.")
        return
    show(sim[["giocatore", "squadra", "categoria", "stagione_label", "eta", "ruolo",
              "somiglianza", "minuti_pg", "punti_pg", "ts_pct", "usg_pct"]].rename(
        columns={"giocatore": "Giocatore", "squadra": "Squadra", "categoria": "Cat.",
                 "stagione_label": "Stagione", "eta": "Età", "ruolo": "Ruolo",
                 "somiglianza": "Somiglianza", "minuti_pg": "Min", "punti_pg": "Punti",
                 "ts_pct": "TS%", "usg_pct": "USG%"}),
        progress={"Somiglianza": (0, 100)})


def _note(cx: Cx):
    a = cx.a
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    lista = c1.text_input("Aggiungi a una lista di osservati", "Mercato", key="lista_g")
    if c2.button("☆ Aggiungi", width="stretch"):
        a.archivio.watch(a.club, lista or "Mercato", cx.gid, cx.me["giocatore"], a.autore)
        st.toast(f"{cx.me['giocatore']} aggiunto a «{lista}»")
    nuove._notes_box(a, "giocatore", cx.gid, "Note sul giocatore")


def _cron(cx: Cx) -> bool:
    return cx.cronaca


def _grafico(disegna):
    """Un riquadro di basket.profilo per il giocatore della pagina (stagione intera)."""
    from basket import figurine as FG
    return lambda cx: disegna(cx.a.ctx, cx.gsq, cx.gid, FG.maiuscole(str(cx.me["giocatore"])))


CATALOGO: list[Riquadro] = [
    # vista essenziale
    Riquadro("profilo", "Profilo", riquadro_profilo, 3, NUM, base=True),
    Riquadro("andamento", "Andamento", riquadro_andamento, 3, AND, True, True),
    Riquadro("scheda", "Scheda", riquadro_scheda, 6, NUM, base=True),
    Riquadro("game_log", "Game log", riquadro_game_log, 6, AND, True, True),
    # numeri
    Riquadro("avanzate", "Statistiche avanzate", lambda cx: nuove.avanzate_giocatore(cx.a, cx.gsq, cx.gid), 6, NUM),
    Riquadro("curva", "Dove si colloca nel campionato", lambda cx: schede._curva_giocatore(cx.a, cx.me, cx.log), 6,
             NUM),
    Riquadro("casa_trasferta", "Casa / trasferta", _casa_trasferta, 6, NUM, stagione=True),
    # il giocatore in grafici (basket.profilo): contro il ruolo e contro i pari ruolo
    Riquadro("pf_distingue", "Dove si distingue dal ruolo", _grafico(profilo_ui.distingue), 3, GRAF, stagione=True),
    Riquadro("pf_segna", "Come segna", _grafico(profilo_ui.come_segna), 3, GRAF, stagione=True),
    Riquadro("pf_pari", "Tra i pari ruolo", _grafico(profilo_ui.tra_i_pari), 6, GRAF, stagione=True),
    Riquadro("pf_costanza", "Costanza e uso dei palloni", _grafico(profilo_ui.costanza), 6, GRAF, stagione=True),
    Riquadro("pf_split", "Vittorie e sconfitte, casa e trasferta", _grafico(profilo_ui.vittorie_casa), 6, GRAF,
             stagione=True),
    Riquadro("pf_stat", "Tutte le statistiche", _grafico(profilo_ui.tutte_le_statistiche), 6, GRAF, stagione=True),
    # andamento
    Riquadro("ultime", "Le ultime partite rispetto alla stagione", _ultime, 6, AND, stagione=True),
    # tiro e situazioni di gioco
    Riquadro("tiro", "Mappa e tipi di tiro", lambda cx: analisi.sezione_tiro_giocatore(cx.a, cx.gid, cx.gsq), 6, TIRO,
             serve=_cron),
    Riquadro("tiri", "I tiri del giocatore", _tiri, 6, TIRO, serve=_cron),
    Riquadro("situazione", "Rendimento per situazione",
             lambda cx: nuove.rendimento_situazione(cx.a, cx.gsq, cx.gid), 6, TIRO, serve=_cron),
    # carriera, simili, note
    Riquadro("carriera", "Carriera in archivio", _carriera, 6, STORIA, stagione=True),
    Riquadro("simili", "Giocatori simili", _simili, 6, STORIA, stagione=True),
    Riquadro("note", "Lista di osservati e note", _note, 6, STORIA, stagione=True),
]


def _cx_filtrato(a: App, gid, gsq: int, n) -> Cx:
    """Il giocatore ricalcolato sulle sole partite dei filtri (della sua squadra): per i riquadri che non
    gestiscono i filtri da sé. Gli altri giocatori del campionato restano con tutta la stagione."""
    from .stato import app_campione
    a2 = app_campione(a, gsq, n)
    me = a2.players[(a2.players["giocatore_id"] == gid) & (a2.players["squadra_id"] == gsq)].iloc[0]
    log = A.player_game_log(a2.bg_c[a2.bg_c["squadra_id"] == gsq], gid)
    log["game_score"] = A.game_score(log)
    return Cx(a2, gid, gsq, me, log, S.Campione())


def render(a: App):
    gid, gsq = a.gsel
    righe = a.players[(a.players["giocatore_id"] == gid) & (a.players["squadra_id"] == gsq)]
    if righe.empty:
        st.info("Seleziona un giocatore nel filtro in alto.")
        return
    me = righe.iloc[0]
    log = A.player_game_log(a.bg_c[a.bg_c["squadra_id"] == gsq], gid)
    log["game_score"] = A.game_score(log)
    testata = st.container()
    n = RQ.filtri(PAGINA, conta=lambda c: len(_nel_campione(a, gsq, log, c)),
                  aiuto="I filtri scelgono le partite della squadra (ultime, casa o trasferta, vittorie o sconfitte): "
                        "numeri principali, andamento e game log si ricalcolano sulle partite giocate dal giocatore "
                        "tra quelle. Negli altri riquadri il giocatore è ricalcolato sulle partite scelte e confrontato con "
                        "la stagione intera degli altri; restano su tutta la stagione solo quelli che lo dichiarano.")
    cx = Cx(a, gid, gsq, me, log, n)
    with testata:
        _testata(a, cx)
    vuoto = cx.partite.empty
    if vuoto:
        note_html("Nessuna partita giocata con questi filtri: allargali o azzerali per vedere i numeri.")
    else:
        _numeri(cx)
    RQ.griglia(a, PAGINA, CATALOGO, cx, n, vuoto=vuoto, filtrato=lambda: _cx_filtrato(a, gid, gsq, n))
