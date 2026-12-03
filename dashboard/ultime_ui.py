"""Le ultime 3 o 5 partite rispetto alla media della stagione: squadra (propria o avversaria) e giocatore."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import ultime as U
from basket.nomi import nome_breve

from .stato import App
from .ui import BLU, GRIGIO, SUPERFICIE, TESTO, esc, kpis, note_html, plot, section, show


def _scelta(chiave: str) -> int:
    return U.SCELTE[st.radio("Partite", list(U.SCELTE), horizontal=True, key=chiave, label_visibility="collapsed")]


def _tabella(t: pd.DataFrame, n: int):
    show(pd.DataFrame({"Voce": t["Voce"], f"Ultime {n}": t["testo_ultime"], "Stagione": t["testo_stagione"],
                       "Differenza": t["testo_diff"], "Rispetto alla media": t["verso"]}), voci=[])


def squadra(a: App, sid: int, propria: bool = False):
    """Sezione «Le ultime partite rispetto alla stagione» per una squadra."""
    section("Le ultime partite rispetto alla stagione", "come sta andando adesso rispetto alla media: numeri e "
            "partita per partita", key="ultime_squadra")
    n = _scelta(f"ultime_sq_{sid}")
    r = U.squadra(a.ctx.bs, sid, n)
    if r is None:
        note_html("Servono qualche partita in più per il confronto.")
        return
    stag = A.team_summary(a.ctx.bs[a.ctx.bs["squadra_id"] == sid]).iloc[0]
    t = r["tabella"].set_index("chiave")
    kpis([(f"Ultime {n}", f"{r['vinte']}-{n - r['vinte']}", f"stagione {r['vinte_stagione']}-{r['giocate'] - r['vinte_stagione']}"),
          ("Punti fatti", t.loc["punti_pg", "testo_ultime"], f"media {t.loc['punti_pg', 'testo_stagione']}"),
          ("Punti subiti", t.loc["punti_subiti_pg", "testo_ultime"], f"media {t.loc['punti_subiti_pg', 'testo_stagione']}"),
          ("Saldo ogni 100 possessi", t.loc["net_rtg", "testo_ultime"], f"media {t.loc['net_rtg', 'testo_stagione']}")])
    p = r["partite"]
    etich = [f"{'V' if v else 'P'} · {int(g)}ª<br>{esc(nome_breve(str(av)))}" for v, g, av in
             zip(p["vinta"], p["giornata"], p["avversario"])]
    fig = go.Figure()
    fig.add_bar(x=etich, y=p["punti"], name="Punti fatti", text=p["punti"], textposition="outside",
                marker=dict(color=[BLU if x else "#a9c7ee" for x in p["recente"]], cornerradius=3))
    fig.add_bar(x=etich, y=p["punti_subiti"], name="Punti subiti", text=p["punti_subiti"], textposition="outside",
                marker=dict(color=[GRIGIO if x else "#d6d2c4" for x in p["recente"]], cornerradius=3))
    for v, col in ((stag["punti_pg"], BLU), (stag["punti_subiti_pg"], GRIGIO)):
        fig.add_hline(y=v, line=dict(color=col, width=1, dash="dash"))
    fig.update_yaxes(showgrid=True, gridcolor=SUPERFICIE, range=[0, max(p["punti"].max(), p["punti_subiti"].max()) * 1.15])
    fig.update_xaxes(showgrid=False)
    plot(fig, 300, barmode="group", bargap=0.3, legend=dict(orientation="h", y=1.12, x=0))
    voci = U.principali(r["tabella"])
    if voci:
        st.markdown("<br>".join(f"• {esc(v)}." for v in voci), unsafe_allow_html=True)
    _tabella(r["tabella"], n)
    note_html(f"Colore pieno: le ultime {n} partite; linee tratteggiate: medie della stagione "
              f"({stag['punti_pg']:.1f} fatti, {stag['punti_subiti_pg']:.1f} subiti)".replace(".", ",") + ". «Simile»: differenza piccola, "
              "nelle normali oscillazioni.")


def giocatore(a: App, gid, sid: int):
    """Sezione «Le ultime partite rispetto alla stagione» per un giocatore."""
    section("Le ultime partite rispetto alla stagione", "le sue ultime partite giocate rispetto alla sua media",
            key="ultime_giocatore")
    n = _scelta(f"ultime_g_{gid}")
    r = U.giocatore(a.ctx.bg, a.ctx.bs, gid, sid, n)
    if r is None:
        note_html("Servono qualche partita in più per il confronto.")
        return
    t = r["tabella"]
    fig = go.Figure()
    for col, nome, colore in (("Stagione", "Media della stagione", "#c9c5b8"), ("Ultime", f"Ultime {n}", BLU)):
        sel = t[t["chiave"].isin(["punti_pg", "rimb_tot_pg", "assist_pg", "perse_pg", "game_score_pg"])]
        fig.add_bar(x=sel["Voce"], y=sel[col], name=nome, marker=dict(color=colore, cornerradius=3),
                    text=[x.replace(".", ",") for x in sel["testo_" + ("stagione" if col == "Stagione" else "ultime")]],
                    textposition="outside", textfont=dict(color=TESTO))
    fig.update_yaxes(showgrid=True, gridcolor=SUPERFICIE, range=[0, max(sel["Ultime"].max(), sel["Stagione"].max()) * 1.2])
    plot(fig, 260, barmode="group", bargap=0.35, legend=dict(orientation="h", y=1.15, x=0))
    voci = U.principali(t)
    if voci:
        st.markdown("<br>".join(f"• {esc(v)}." for v in voci), unsafe_allow_html=True)
    _tabella(t, n)
