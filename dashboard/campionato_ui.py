"""Le pagine del campionato a riquadri (dashboard/riquadri.py): Classifica, Squadre a confronto, Giocatori.

Qui i filtri della pagina valgono per tutte le squadre: ognuna è vista sul proprio campione (le sue ultime N,
in casa o in trasferta, vinte o perse) e classifica, medie e leader si ricalcolano su quello (stato.app_lega).
Restano su tutta la stagione, e lo dicono, i riquadri che confrontano periodi fissi o usano la cronaca."""

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import spaccato as S
from basket import views as V

from . import riquadri as RQ
from . import schede
from .riquadri import Riquadro
from .stato import App, app_lega
from .ui import (
    ACQUA,
    ARANCIO,
    BLU,
    GRIGIO,
    NEUTRO,
    SUPERFICIE,
    TESTO,
    kpis,
    leader_cards,
    note_html,
    plot,
    short,
    show,
    titolo_pagina,
)

SQ, GI = "Squadre", "Giocatori"
AIUTO = ("I filtri scelgono le partite di ogni squadra (le sue ultime, in casa o in trasferta, vittorie o "
         "sconfitte): classifica, medie e leader si ricalcolano su quelle. Restano su tutta la stagione solo i "
         "riquadri che lo dichiarano.")


@dataclass
class Cx:
    """Il contesto dei riquadri: la piattaforma (``a``, sul campione dei filtri quando ce ne sono) e quella
    di tutta la stagione (``s``)."""
    a: App
    s: App
    n: S.Campione

    @property
    def esperto(self) -> bool:
        return self.a.esperto


def _esperto(cx: Cx) -> bool:
    return cx.esperto


def _una(a: App, df: pd.DataFrame) -> pd.DataFrame:
    """Con una squadra scelta nei filtri in alto, solo la sua riga."""
    return df if a.sq is None else df[df["squadra_id"] == a.sq]


# ------------------------------------------------------------------ numeri e riquadri del campionato

def _numeri(cx: Cx):
    a = cx.a
    bs_c, profile = a.bs_c, a.profile
    rel = bs_c[bs_c["affidabile"]]
    if rel.empty or profile.empty:
        return
    sum_cols = (["minuti", "punti", "punti_subiti"] + A.COUNT_STATS[1:]
                + [c for c in rel.columns if c.startswith("opp_")])
    lg = A.team_ratings(rel[sum_cols].sum().to_frame().T).iloc[0]
    casa = bs_c[bs_c["casa"] == 1]
    best = profile.sort_values("net_rtg", ascending=False).iloc[0]
    with st.container(key="rq_numeri_c"):
        kpis([
            ("Punti a partita", f"{bs_c['punti'].mean():.1f}", "media per squadra"),
            ("Pace", f"{lg['pace']:.1f}", "possessi per 40'"),
            ("Offensive rating", f"{lg['ortg']:.1f}", "punti per 100 possessi"),
            ("% da 3", f"{lg['t3_pct']:.1f}", f"{lg['t3a'] / len(rel):.1f} tentativi a squadra"),
            ("Vittorie in casa", f"{100 * casa['vinta'].mean():.0f}%" if len(casa) else "–",
             f"{int(casa['vinta'].sum())} su {len(casa)}" if len(casa) else "nessuna partita in casa"),
            ("Miglior Net Rtg", f"{best['net_rtg']:+.1f}", best["squadra"]),
        ])


def _classifica(cx: Cx):
    cl = schede.classifica(cx.a)
    cols = {"pos": "Pos", "squadra": "Squadra", "punti_classifica": "Pt", "vinte": "V",
            "perse_partite": "P", "forma": "Ultime 5", "diff": "Diff", "net_rtg": "Net Rtg",
            "pyth_pct": "V% attesa", "fortuna": "Vittorie vs attese", "record_pp": "Punto a punto",
            "sos": "Calendario", "punti": "PF", "punti_subiti": "PS", "ortg": "ORtg",
            "drtg": "DRtg", "partite": "PG"}
    show(V.select(cl, cols), height=36 * (len(cl) + 1) + 4, progress={"V% attesa": (0, 100)})


def _leader(cx: Cx):
    q = A.qualified(cx.a.players)
    if q.empty:
        note_html("Nessun giocatore con abbastanza partite e minuti in questo campione.")
        return
    tiri = q[q["fga_pg"] >= 6]
    leader_cards([
        ("Punti", q.nlargest(5, "punti_pg"), "punti_pg", ".1f"),
        ("Rimbalzi", q.nlargest(5, "rimb_tot_pg"), "rimb_tot_pg", ".1f"),
        ("Assist", q.nlargest(5, "assist_pg"), "assist_pg", ".1f"),
        ("Game Score", q.nlargest(5, "game_score_pg"), "game_score_pg", ".1f"),
        ("True shooting % (≥ 6 tiri)", tiri.nlargest(5, "ts_pct"), "ts_pct", ".1f"),
        ("Usage %", q.nlargest(5, "usg_pct"), "usg_pct", ".1f"),
        ("Recuperi", q.nlargest(5, "recuperate_pg"), "recuperate_pg", ".1f"),
        ("Stoppate", q.nlargest(5, "stoppate_pg"), "stoppate_pg", ".1f"),
        ("Valutazione", q.nlargest(5, "valutazione_pg"), "valutazione_pg", ".1f"),
    ])


def _mappa(cx: Cx):
    a = cx.a
    sq = a.sq
    pr = a.profile.dropna(subset=["ortg", "drtg"])
    if pr.empty:
        return
    hi = (pr["squadra_id"] == sq) if sq is not None else pd.Series(True, index=pr.index)
    top = (set(pr.nlargest(3, "net_rtg")["squadra_id"])
           | set(pr.nsmallest(3, "net_rtg")["squadra_id"]))
    label = [short(n) if (s == sq or (sq is None and s in top)) else ""
             for n, s in zip(pr["squadra"], pr["squadra_id"])]
    fig = go.Figure(go.Scatter(
        x=pr["ortg"], y=pr["drtg"], mode="markers+text", text=label,
        textposition="top center", textfont=dict(color=TESTO, size=12),
        marker=dict(size=[16 if h else 12 for h in hi], color=[BLU if h else GRIGIO for h in hi],
                    line=dict(width=2, color=SUPERFICIE)),
        customdata=pr[["squadra", "net_rtg", "vinte", "perse_partite"]].values,
        hovertemplate="<b>%{customdata[0]}</b><br>ORtg %{x:.1f} · DRtg %{y:.1f}"
                      "<br>Net %{customdata[1]:+.1f} · %{customdata[2]}-%{customdata[3]}"
                      "<extra></extra>"))
    fig.add_vline(x=pr["ortg"].mean(), line=dict(dash="dot", color=GRIGIO, width=1))
    fig.add_hline(y=pr["drtg"].mean(), line=dict(dash="dot", color=GRIGIO, width=1))
    for x, y, t, xa, ya in [(1, 1, "attacco ▲ · difesa ▲", "right", "top"),
                            (0, 1, "attacco ▼ · difesa ▲", "left", "top"),
                            (1, 0, "attacco ▲ · difesa ▼", "right", "bottom"),
                            (0, 0, "attacco ▼ · difesa ▼", "left", "bottom")]:
        fig.add_annotation(xref="paper", yref="paper", x=x, y=y, text=t, showarrow=False,
                           xanchor=xa, yanchor=ya, font=dict(size=11, color="#6b7489"))
    fig.update_yaxes(autorange="reversed", title="DRtg (subiti / 100 poss.)")
    fig.update_xaxes(title="ORtg (fatti / 100 poss.)")
    plot(fig, 460)


# ------------------------------------------------------------------ riquadri delle squadre

_COLORI_SQ = {"Net rating": True, "Net Rtg": True, "Offensive rating": True, "ORtg": True,
              "Defensive rating": False, "DRtg": False}


def _tabella(a: App, src: pd.DataFrame, mapping: dict):
    show(V.select(_una(a, src).sort_values("net_rtg", ascending=False), mapping)
         .drop(columns="Campionato", errors="ignore"), colori=_COLORI_SQ)


def _voce_per_voce(cx: Cx):
    _tabella(cx.a, cx.a.profile, V.TEAM_AVANZATE if cx.esperto else V.TEAM_ESSENZIALE)


def _medie(cx: Cx):
    _tabella(cx.a, cx.a.profile, V.TEAM_MEDIE)


def _p40(cx: Cx):
    _tabella(cx.a, cx.a.profile, V.TEAM_P40)


def _profilo(cx: Cx):
    a = cx.a
    show(V.select(_una(a, a.profile).sort_values("net_rtg", ascending=False), V.TEAM_PROFILO)
         .drop(columns=["Campionato", "Diff Q1", "Diff Q2", "Diff Q3", "Diff Q4"], errors="ignore"),
         progress={"% punti panchina": (0, 60), "% punti top 2": (0, 70)})


def _punti(cx: Cx):
    d = cx.a.profile.dropna(subset=["quota_punti_3"]).sort_values("quota_punti_3")
    if d.empty:
        return
    fig = go.Figure()
    for col, name, color in [("quota_punti_2", "Da 2", BLU), ("quota_punti_3", "Da 3", ARANCIO),
                             ("quota_punti_tl", "Liberi", ACQUA)]:
        fig.add_bar(y=[short(n) for n in d["squadra"]], x=d[col], name=name, orientation="h",
                    marker=dict(color=color, line=dict(color=SUPERFICIE, width=2)),
                    customdata=d["squadra"],
                    hovertemplate="%{customdata}<br>" + name + ": %{x:.1f}%<extra></extra>")
    fig.update_xaxes(range=[0, 100], ticksuffix="%")
    fig.update_yaxes(showgrid=False)
    plot(fig, max(360, 26 * len(d) + 80), barmode="stack", bargap=0.25)


def _quarti(cx: Cx):
    d = cx.a.profile.sort_values("net_rtg", ascending=False)
    qcols = [c for c in ["diff_q1", "diff_q2", "diff_q3", "diff_q4"] if c in d.columns]
    d = d.dropna(subset=qcols, how="all") if qcols else d.iloc[0:0]
    if d.empty:
        note_html("I punteggi per quarto non sono disponibili per queste partite.")
        return
    z = d[qcols].values
    lim = max(1.0, float(d[qcols].abs().max().max()))
    fig = go.Figure(go.Heatmap(
        z=z, x=[c[-2:].upper() for c in qcols], y=[short(n) for n in d["squadra"]],
        zmin=-lim, zmax=lim, colorscale=[[0, ARANCIO], [0.5, NEUTRO], [1, BLU]],
        text=[[f"{v:+.1f}" if pd.notna(v) else "" for v in row] for row in z],
        texttemplate="%{text}", textfont=dict(color=TESTO, size=12),
        xgap=2, ygap=2, showscale=False,
        customdata=[[n] * len(qcols) for n in d["squadra"]],
        hovertemplate="%{customdata} · %{x}: %{z:+.1f}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(side="top", showgrid=False)
    plot(fig, max(360, 26 * len(d) + 60))


def _casa_trasferta(cx: Cx):
    a = cx.s
    show(V.casa_trasferta_squadre(_una(a, a.bs_c)).drop(columns="Campionato"))


def _ultime5(cx: Cx):
    a = cx.s
    _tabella(a, A.team_last_n(a.bs_c, 5), V.TEAM_AVANZATE if a.esperto else V.TEAM_ESSENZIALE)


# ------------------------------------------------------------------ riquadri dei giocatori

def _elenco(cx: Cx):
    schede.render_giocatori(cx.a)


def _leverage(cx: Cx):
    from . import leverage_ui
    if cx.s.ctx.leverage.empty:
        note_html("Il Leverage si calcola dalla cronaca delle partite, che per questo campionato non c'è.")
        return
    leverage_ui.classifica(cx.s, titolo=False)


# ------------------------------------------------------------------ cataloghi

_CLASSIFICA = Riquadro("classifica", "Classifica", _classifica, 6, SQ, base=True, titolo_proprio=False,
                       nota="forma, vittorie attese e forza del calendario")
_LEADER = Riquadro("leader", "Leader", _leader, 6, GI, titolo_proprio=False,
                   nota="giocatori con almeno metà delle partite e 10' di media")
_MAPPA = Riquadro("mappa", "Mappa del campionato", _mappa, 6, SQ, titolo_proprio=False,
                  nota="ORtg vs DRtg · in alto a destra le squadre migliori")
_PUNTI = Riquadro("punti", "Da dove arrivano i punti", _punti, 3, SQ, titolo_proprio=False,
                  nota="quota dei punti da 2, da 3 e dai liberi")
_QUARTI = Riquadro("quarti", "Differenza punti per quarto", _quarti, 3, SQ, titolo_proprio=False,
                   nota="media a partita · blu = quarto vinto, arancio = quarto perso")
_CASA = Riquadro("casa_trasferta", "Casa / trasferta delle squadre", _casa_trasferta, 6, SQ, titolo_proprio=False,
                 nota="le stesse voci in casa e fuori", stagione=True)
_ULTIME5 = Riquadro("ultime5", "Le ultime 5 partite di ogni squadra", _ultime5, 6, SQ, titolo_proprio=False,
                    nota="da confrontare con la tabella della stagione", stagione=True)
_LEVERAGE = Riquadro("leverage", "Leverage", _leverage, 6, GI, titolo_proprio=False, stagione=True,
                     nota="chi sposta la probabilità di vittoria: tiri, liberi, rimbalzi, palle perse e difesa, "
                          "pesati per quanto contava il momento")

CATALOGHI: dict[str, list[Riquadro]] = {
    "campionato": [
        _CLASSIFICA,
        Riquadro("leader", "Leader", _leader, 6, GI, base=True, titolo_proprio=False, nota=_LEADER.nota),
        Riquadro("mappa", "Mappa del campionato", _mappa, 6, SQ, base=True, titolo_proprio=False, nota=_MAPPA.nota),
        _PUNTI, _QUARTI, _CASA, _ULTIME5,
    ],
    "squadre": [
        Riquadro("tabella", "Le squadre voce per voce", _voce_per_voce, 6, SQ, base=True, titolo_proprio=False,
                 nota="ordinate per Net rating"),
        _QUARTI, _PUNTI,
        Riquadro("profilo", "Profilo delle squadre", _profilo, 6, SQ, titolo_proprio=False, serve=_esperto,
                 nota="panchina, primi due realizzatori, parziali"),
        Riquadro("medie", "Medie a partita", _medie, 6, SQ, titolo_proprio=False, serve=_esperto),
        Riquadro("p40", "A partita e per 40'", _p40, 6, SQ, titolo_proprio=False, serve=_esperto),
        _MAPPA, _CASA, _ULTIME5,
    ],
    "giocatori": [
        Riquadro("elenco", "Tutti i giocatori", _elenco, 6, GI, base=True, titolo_proprio=False,
                 nota="scegli la vista, cerca un nome, filtra sulle statistiche"),
        _LEADER, _LEVERAGE,
    ],
}

TITOLI = {"campionato": ("Classifica", "con forma, vittorie attese e forza del calendario"),
          "squadre": ("Squadre a confronto", "tutte le squadre del campionato, voce per voce"),
          "giocatori": ("Giocatori", "medie, avanzate, ruolo, andamento")}


def render(a: App, pagina: str):
    catalogo = CATALOGHI[pagina]
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    with sx:
        titolo_pagina(*TITOLI[pagina])
    n = RQ.filtri(pagina, aiuto=AIUTO)
    cx = Cx(a, a, n)
    with dx, st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
        RQ.personalizza(a, pagina, catalogo, cx)
    af = app_lega(a, n)
    vuoto = af.bs_c.empty
    if vuoto:
        note_html("Nessuna partita con questi filtri: allargali o azzerali per vedere i numeri.")
    elif pagina == "campionato":
        _numeri(Cx(af, a, n))
    RQ.griglia(a, pagina, catalogo, cx, n, vuoto=vuoto, filtrato=lambda: Cx(af, a, n))
