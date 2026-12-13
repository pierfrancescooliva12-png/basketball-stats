"""Schede della dashboard: Panoramica, Classifica, Squadre, Giocatori, Giocatore, Scouting,
Partite."""

import json
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import approfondimenti as X
from basket import config, lingua
from basket import scouting
from basket import views as V
from basket.glossario import G

from .stato import App, cache_ctx, partite_df, report
from .ui import (ACQUA, ARANCIO, BLU, COURT_SVG, GRIGIO, NEUTRO, SUPERFICIE, TESTO, badge,
                 documento, esc, frase, it, kpis, leader_cards, note_html, num, pills, plot, posizioni_nazionali, section,
                 short, show, tip)


def _prossima(testo: str) -> str:
    """«prossima: 12ª giornata, 13/12/2026 18:00: Casa - Ospite», in inglese «next: round 12, …»."""
    if lingua.inglese():
        return "next: " + esc(re.sub(r"^(\d+)ª giornata,", r"round \1,", testo))
    return "prossima: " + esc(testo)


def render_panoramica(a: App):
    bs_c = a.bs_c
    players = a.players
    profile = a.profile
    sq = a.sq
    rel = bs_c[bs_c["affidabile"]]
    sum_cols = (["minuti", "punti", "punti_subiti"] + A.COUNT_STATS[1:]
                + [c for c in rel.columns if c.startswith("opp_")])
    lg = A.team_ratings(rel[sum_cols].sum().to_frame().T).iloc[0]
    casa = bs_c[bs_c["casa"] == 1]
    best = profile.sort_values("net_rtg", ascending=False).iloc[0]
    kpis([
        ("Punti a partita", f"{bs_c['punti'].mean():.1f}", "media per squadra"),
        ("Pace", f"{lg['pace']:.1f}", "possessi per 40'"),
        ("Offensive rating", f"{lg['ortg']:.1f}", "punti per 100 possessi"),
        ("% da 3", f"{lg['t3_pct']:.1f}", f"{lg['t3a'] / len(rel):.1f} tentativi a squadra"),
        ("Vittorie in casa", f"{100 * casa['vinta'].mean():.0f}%",
         f"{int(casa['vinta'].sum())} su {len(casa)}"),
        ("Miglior Net Rtg", f"{best['net_rtg']:+.1f}", best["squadra"]),
    ])

    section("Leader", "giocatori con almeno metà delle partite e 10' di media")
    q = A.qualified(players)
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

    section("Mappa del campionato", "ORtg vs DRtg · in alto a destra le squadre migliori")
    pr = profile.dropna(subset=["ortg", "drtg"])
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


def classifica(a: App) -> pd.DataFrame:
    bs_c = a.bs_c
    cl = A.standings(bs_c).merge(
        a.profile[["squadra_id", "pyth_pct", "fortuna", "record_pp", "sos"]], on="squadra_id")
    forma = (bs_c.sort_values(["data", "partita_id"]).groupby("squadra_id")["vinta"]
             .apply(lambda s: " ".join(lingua.t("V") if v else lingua.t("P") for v in s.tail(5))))
    cl["forma"] = cl["squadra_id"].map(forma)
    return cl


def render_classifica(a: App):
    cl = classifica(a)
    cols = {"pos": "Pos", "squadra": "Squadra", "punti_classifica": "Pt", "vinte": "V",
            "perse_partite": "P", "forma": "Ultime 5", "diff": "Diff", "net_rtg": "Net Rtg",
            "pyth_pct": "V% attesa", "fortuna": "Vittorie vs attese", "record_pp": "Punto a punto",
            "sos": "Calendario", "punti": "PF", "punti_subiti": "PS", "ortg": "ORtg",
            "drtg": "DRtg", "partite": "PG"}
    show(V.select(cl, cols), height=36 * (len(cl) + 1) + 4,
         progress={"V% attesa": (0, 100)})


def render_squadre(a: App):
    bs_c = a.bs_c
    profile = a.profile
    sq = a.sq
    viste = ["Avanzate", "Profilo", "Quarti", "Medie", "A partita e per 40'", "Casa/Trasferta",
             "Ultime 5"] if a.esperto else ["Essenziale", "Quarti", "Casa/Trasferta", "Ultime 5"]
    vista = st.radio("Vista", viste, horizontal=True, key="vista_sq")
    sel = profile if sq is None else profile[profile["squadra_id"] == sq]
    if vista == "Profilo":
        show(V.select(sel.sort_values("net_rtg", ascending=False), V.TEAM_PROFILO)
             .drop(columns=["Campionato", "Diff Q1", "Diff Q2", "Diff Q3", "Diff Q4"],
                   errors="ignore"),
             progress={"% punti panchina": (0, 60), "% punti top 2": (0, 70)})
        section("Da dove arrivano i punti", "quota dei punti da 2, da 3 e dai liberi")
        d = profile.sort_values("quota_punti_3")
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
    elif vista == "Quarti":
        section("Differenza punti per quarto",
                "media a partita · blu = quarto vinto, arancio = quarto perso")
        d = profile.sort_values("net_rtg", ascending=False)
        qcols = [c for c in ["diff_q1", "diff_q2", "diff_q3", "diff_q4"] if c in d.columns]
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
    elif vista == "Casa/Trasferta":
        show(V.casa_trasferta_squadre(bs_c if sq is None else bs_c[bs_c["squadra_id"] == sq])
             .drop(columns="Campionato"))
    else:
        src = A.team_last_n(bs_c, 5) if vista == "Ultime 5" else sel
        if sq is not None:
            src = src[src["squadra_id"] == sq]
        mapping = {"Medie": V.TEAM_MEDIE, "A partita e per 40'": V.TEAM_P40}.get(vista, V.TEAM_AVANZATE)
        if not a.esperto:
            mapping = V.TEAM_ESSENZIALE
        show(V.select(src.sort_values("net_rtg", ascending=False), mapping)
             .drop(columns="Campionato", errors="ignore"),
             colori={"Net rating": True, "Net Rtg": True, "Offensive rating": True,
                     "ORtg": True, "Defensive rating": False, "DRtg": False})


COLORI_GIOCATORI = {"Punti": True, "Rimbalzi": True, "Assist": True, "Palle perse": False,
                    "Ass/Perse": True, "Assist per palla persa": True,
                    "% da 3": True, "Valutazione": True, "Tiro (TS%)": True, "Game Score": True,
                    "TS%": True, "Val": True}


def pochi_dati(df: pd.DataFrame, minuti: float = 60) -> pd.Series:
    """Segnala i campioni troppo piccoli rispetto agli altri: meno della metà delle partite
    giocate dai più presenti, o meno di 60 minuti in totale."""
    soglia = max(1, df["partite"].max() / 2) if not df.empty else 1
    return ((df["partite"] < soglia) | (df["minuti"] < minuti)).map(
        {True: "⚠ pochi dati", False: ""})


def avviso_inizio_stagione(a: App):
    g = int(a.bs_c["giornata"].max()) if not a.bs_c.empty else 0
    if g < 5:
        st.markdown(f'<div class="note">{badge("Inizio stagione", "warn")} con {g} giornate '
                    'giocate medie e percentuali cambiano molto da una partita all\'altra: '
                    'per il mercato confronta anche la stagione precedente.</div>',
                    unsafe_allow_html=True)


def render_giocatori(a: App):
    bs = a.ctx.bs
    bg_c = a.bg_c
    players = a.players
    sq = a.sq
    gsel = a.gsel
    pool = players if sq is None else players[players["squadra_id"] == sq]
    c1, c2 = st.columns([4, 1])
    viste = ["Medie", "Avanzate", "Ruolo", "A partita e per 40'", "Totali", "Ultime 5 vs stagione",
             "Ultime 3 vs stagione", "Casa/Trasferta"] if a.esperto else ["Medie", "Avanzate", "Ultime 5 vs stagione",
                                                                          "Ultime 3 vs stagione", "Casa/Trasferta"]
    vista = c1.radio("Vista", viste, horizontal=True, key="vista_gi")
    min_pg = c2.number_input("Min. partite", 0, 40, 1 if sq else 2)
    bg_f = bg_c if sq is None else bg_c[bg_c["squadra_id"] == sq]
    p = pool[pool["partite"] >= min_pg].sort_values("punti_pg", ascending=False)
    p = p.assign(dati=pochi_dati(p))
    from . import filtri_ui
    p, filtri = filtri_ui.render(p, "giocatori")
    extra = filtri_ui.colonne(filtri)
    ids = set(p["giocatore_id"])
    if vista == "Casa/Trasferta":
        t = V.casa_trasferta_giocatori(bg_f[bg_f["giocatore_id"].isin(ids)], bs)
        t = t[t["PG"] >= min_pg]
    elif vista.startswith("Ultime"):
        nn = 5 if "5" in vista else 3
        tr = A.player_trend(bg_f[bg_f["giocatore_id"].isin(ids)], bs, n=nn)
        tr = tr[tr["partite"] >= min_pg].sort_values("valutazione_pg_delta", ascending=False)
        t = V.select(tr.rename(columns=lambda c: c.replace(f"_ult{nn}", "_ult5")), V.TREND)
        t = t.rename(columns=lambda c: c.replace("ult.5", f"ult.{nn}"))
    else:
        if vista == "A partita e per 40'":
            p = p[p["minuti_pg"] >= 10]
            st.markdown('<div class="note">Il dato a partita (quello reale) e accanto la proiezione su 40 minuti '
                        '(«/40»), utile solo per confrontare giocatori con minutaggi diversi; solo giocatori con '
                        f'almeno 10\' di media.{tip("per40")}</div>', unsafe_allow_html=True)
        if a.esperto:
            mapping = {"Medie": V.PLAYER_MEDIE, "Totali": V.PLAYER_TOTALI,
                       "A partita e per 40'": V.PLAYER_P40, "Ruolo": V.PLAYER_RUOLO}.get(
                           vista, V.PLAYER_AVANZATE)
        else:
            mapping = V.PLAYER_ESSENZIALE if vista == "Medie" else V.PLAYER_AVANZATE_ESS
        mapping = {**{k: v for k, v in mapping.items() if k in ("campionato", "giocatore",
                                                                "squadra")},
                   "dati": "Dati", **mapping}
        # le statistiche filtrate si vedono sempre, subito dopo il nome
        nuove = {k: v for k, v in extra.items() if k not in mapping}
        if nuove:
            testa = {k: v for k, v in mapping.items() if k in ("campionato", "giocatore", "squadra", "dati")}
            mapping = {**testa, **nuove, **{k: v for k, v in mapping.items() if k not in testa}}
        t = V.select(p, mapping)
    if gsel is not None:
        nome = players.loc[players["giocatore_id"] == gsel[0], "giocatore"].iloc[0]
        t = t[t["Giocatore"] == nome]
    avviso_inizio_stagione(a)
    if not a.esperto:
        st.markdown('<div class="note">Vista essenziale: attiva <b>Esperto</b> in alto per tutte '
                    'le colonne e le viste.</div>', unsafe_allow_html=True)
    show(t.drop(columns="Campionato", errors="ignore"), height=620 if len(t) > 16 else None,
         progress={"USG%": (0, 40), "TS%": (0, 80)} if vista == "Avanzate" and a.esperto
         else None, colori=COLORI_GIOCATORI)


def _curva_giocatore(a: App, me, log):
    """La curva statistica: dove si colloca nel campionato, con l'intervallo che dice se la differenza è netta."""
    from basket import distribuzione as D
    section("Dove si colloca nel campionato", "la curva dei giocatori di rotazione (almeno 10' a partita) e il "
            "suo valore con l'intervallo di incertezza", key="curva_giocatore")
    c1, c2 = st.columns([3, 1])
    voce = c1.radio("Voce", list(D.VOCI), format_func=D.VOCI.get, horizontal=True, key="curva_voce",
                    label_visibility="collapsed")
    base = c2.radio("Base", ["A partita", "Per 40'"], horizontal=True, key="curva_base",
                    label_visibility="collapsed", disabled=voce == "minuti")
    r = D.posizione(a.players, log.assign(game_score=log.get("game_score")), me["giocatore_id"], me["squadra_id"],
                    me["campionato_id"], voce, per40=base == "Per 40'")
    if r is None:
        note_html("Dati non sufficienti per la curva.")
        return
    x, y = D.curva(r["lega"])
    fig = go.Figure()
    fig.add_scatter(x=x, y=y, mode="lines", line=dict(color=GRIGIO, width=2), fill="tozeroy",
                    fillcolor="rgba(154,163,181,0.18)", name="Giocatori del campionato", hoverinfo="skip")
    if pd.notna(r["basso"]):
        fig.add_vrect(x0=max(0, r["basso"]), x1=r["alto"], fillcolor="rgba(43,108,176,0.15)", line_width=0)
    fig.add_vline(x=r["mediana"], line=dict(color=TESTO, width=1, dash="dot"))
    fig.add_vline(x=r["valore"], line=dict(color=BLU, width=3))
    fig.add_annotation(x=r["valore"], y=max(y) if len(y) else 1, text=f"<b>{num(r['valore'])}</b>", showarrow=False,
                       xanchor="left", xshift=6, yshift=-4, font=dict(color=BLU))
    fig.add_annotation(x=r["mediana"], y=0, text=f"mediana {num(r['mediana'])}", showarrow=False, yshift=-14,
                       font=dict(color=TESTO, size=11))
    fig.update_yaxes(visible=False)
    fig.update_xaxes(showgrid=False, title_text=D.VOCI[voce] + (" per 40'" if base == "Per 40'" and voce != "minuti"
                                                              else " a partita"))
    plot(fig, 240, showlegend=False, margin=dict(l=10, r=10, t=30, b=50))
    note_html(D.frase(me["giocatore"], voce, r) + " Fascia azzurra: intervallo all'80% dalle sue partite; "
              "più partite gioca, più si stringe.")


def render_giocatore(a: App):
    bs = a.ctx.bs
    bg_c = a.bg_c
    players = a.players
    gsel = a.gsel
    if gsel is None:
        st.info("Seleziona un giocatore nel filtro in alto.")
    else:
        gid, gsq = gsel
        me = players[(players["giocatore_id"] == gid) & (players["squadra_id"] == gsq)].iloc[0]
        log = A.player_game_log(bg_c[bg_c["squadra_id"] == gsq], gid)
        log["game_score"] = A.game_score(log)
        st.markdown(
            f'<div class="hero" style="padding:16px 20px">{COURT_SVG}<div class="eyebrow">'
            f'{esc(me["squadra"])}</div><div class="title" style="font-size:2rem">'
            f'{esc(me["giocatore"])}</div><div class="meta">{int(me["partite"])} partite · '
            f'{int(me["quintetti"])} in quintetto · {num(me["minuti_pg"])} minuti di media · '
            + (f'di solito tra {me["punti_basso"]:.0f} e {me["punti_alto"]:.0f} punti (8 partite su 10)'
               if me["partite"] >= 5 else f'{num(me["punti_pg"])} punti di media') + '</div></div>',
            unsafe_allow_html=True)

        frase("In una frase", X.frase_giocatore(players, gid, gsq))
        if me["partite"] < 3 or me["minuti"] < 60:
            st.markdown('<div class="note">' + badge("⚠ pochi dati", "warn") +
                        ' con meno di 3 partite o 60 minuti i numeri possono cambiare molto.'
                        '</div>', unsafe_allow_html=True)

        def f1_(v, suffix=""):
            return "–" if pd.isna(v) else f"{v:.1f}{suffix}"

        kpis([
            ("Punti a partita", f1_(me["punti_pg"]), f"{f1_(me['punti_p40'])} per 40'"),
            ("Rimbalzi a partita", f1_(me["rimb_tot_pg"]), f"{f1_(me['rimb_tot_p40'])} per 40' · REB% {f1_(me['trb_pct'])}"),
            ("Assist a partita", f1_(me["assist_pg"]), f"{f1_(me['assist_p40'])} per 40' · {num(me['ast_to'], 2)} per palla persa"),
            ("True shooting", f1_(me["ts_pct"], "%"), f"eFG% {f1_(me['efg_pct'])}"),
            ("Usage", f1_(me["usg_pct"], "%"), f"TOV% {f1_(me['tov_pct'])}"),
            ("Game Score", f1_(me["game_score_pg"]), f"valutazione {f1_(me['valutazione_pg'])}"),
        ])
        _curva_giocatore(a, me, log)
        from . import ultime_ui
        ultime_ui.giocatore(a, gid, gsq)
        from .nuove import scheda_giocatore
        scheda_giocatore(a)

        c1, c2 = st.columns(2)
        with c1:
            section("Profilo", "percentile nel campionato (min. 10')")
            pc = A.percentiles(players, gid, gsq).iloc[::-1]
            fig = go.Figure(go.Bar(
                y=pc["Metrica"], x=pc["Percentile"], orientation="h",
                marker=dict(color=[BLU if v >= 50 else ARANCIO for v in pc["Percentile"]],
                            cornerradius=4),
                text=[f"{v}" for v in pc["Percentile"]], textposition="outside",
                textfont=dict(color=TESTO, size=12), customdata=pc["Valore"],
                hovertemplate="%{y}: %{x}° percentile<br>valore %{customdata:.1f}<extra></extra>"))
            fig.add_vline(x=50, line=dict(color=GRIGIO, dash="dot", width=1))
            fig.update_xaxes(range=[0, 112], showgrid=False, showticklabels=False)
            fig.update_yaxes(showgrid=False)
            plot(fig, 440, bargap=0.35)
        with c2:
            section("Andamento", "partita per partita e media mobile su 5")
            stat = st.radio("Statistica", ["punti", "game_score", "valutazione", "rimb_tot",
                                           "assist", "minuti"], horizontal=True,
                            label_visibility="collapsed",
                            format_func=lambda s: {"punti": "Punti", "game_score": "GmSc",
                                                   "valutazione": "Val", "rimb_tot": "Rimb",
                                                   "assist": "Ass", "minuti": "Min"}[s])
            x = [f"G{g}" for g in log["giornata"]]
            fig = go.Figure()
            fig.add_bar(x=x, y=log[stat], name="Partita", marker=dict(color=BLU, cornerradius=4),
                        customdata=log[["avversario"]].values,
                        hovertemplate="%{x} vs %{customdata[0]}<br>%{y:.1f}<extra></extra>")
            fig.add_scatter(x=x, y=log[stat].rolling(5, min_periods=1).mean(),
                            name="Media mobile 5", mode="lines+markers",
                            line=dict(color=ARANCIO, width=2),
                            marker=dict(size=8, line=dict(color=SUPERFICIE, width=2)),
                            hovertemplate="Media ult. 5: %{y:.1f}<extra></extra>")
            plot(fig, 390, bargap=0.4 if len(log) > 3 else 0.7)

        from . import analisi
        analisi.sezione_tiro_giocatore(a, gid, gsq)
        section("Game log")
        cols = {"giornata": "G.", "data": "Data", "avversario": "Avversario", "casa": "Casa",
                "quintetto": "Q", "minuti": "Min", "punti": "Pt", "t2m": "2PM", "t2a": "2PA",
                "t3m": "3PM", "t3a": "3PA", "tlm": "TLM", "tla": "TLA", "rimb_off": "RO",
                "rimb_dif": "RD", "rimb_tot": "RT", "assist": "Ass", "perse": "Perse",
                "recuperate": "Rec", "stoppate": "Stop", "falli_commessi": "F",
                "valutazione": "Val", "game_score": "GmSc", "ts_pct": "TS%"}
        gl = log[list(cols)].rename(columns=cols).iloc[::-1]
        gl["Casa"] = gl["Casa"].map({1: "C", 0: "T"})
        gl["Q"] = gl["Q"].map({1: "★", 0: ""})
        show(gl)
        section("Casa / trasferta")
        show(V.casa_trasferta_giocatori(bg_c[(bg_c["giocatore_id"] == gid)
                                             & (bg_c["squadra_id"] == gsq)], bs)
             .drop(columns=["Campionato", "Giocatore", "Squadra"]))


@cache_ctx(show_spinner="Valuto l'impatto dei giocatori…", max_entries=16)
def _obiettivi(_ctx, mtime: float, stagione: str, sid: int, avversaria: bool = True) -> list[dict]:
    from basket import impatto as I
    return I.obiettivi(_ctx, sid, n=5 if avversaria else 6, avversaria=avversaria)


def obiettivi_singoli(a: App, sid: int, avversaria: bool = True):
    """Le statistiche dei singoli che spostano il risultato (avversaria o propria squadra), solo dati."""
    from basket import impatto as I
    ob = _obiettivi(a.ctx, a.mtime, a.stagione, sid, avversaria)
    section("Obiettivi sui singoli" if avversaria else "Le prestazioni che spostano il risultato",
            "le statistiche che spostano il risultato della loro squadra" if avversaria else
            "i target oltre i quali la squadra rende meglio del previsto", key=None)
    if not ob:
        note_html("Nessun giocatore con dati sufficienti per un obiettivo.")
        return
    show(pd.DataFrame([{"Giocatore": o["giocatore"], "Statistica e target": o["obiettivo"], "Vale": I.testo_vale(o),
                        "I dati": o["perche"]} for o in ob]), voci=[])
    note_html("Margine: punti di differenza nel risultato. Dai dati delle sue partite (questa stagione e la precedente, "
              "anche con un'altra squadra) rispetto a quanto la sua squadra rende di solito; quando le partite non "
              "bastano si usa la stima generale del campionato (quanto vale in media un punto, una tripla, un assist, "
              "un rimbalzo o una palla persa).")


def _contro_di_voi(a: App, sq: int) -> str:
    """Per la squadra del club: la prossima partita contro questa avversaria, se c'è."""
    mia = a.utente.get("squadra_id")
    if mia is None or mia == sq:
        return ""
    r = a.ctx.conn.execute(
        """SELECT giornata, data, ora, squadra_casa_id FROM calendario
           WHERE stagione = ? AND stato != 'finished'
             AND ((squadra_casa_id = ? AND squadra_ospite_id = ?)
               OR (squadra_casa_id = ? AND squadra_ospite_id = ?))
           ORDER BY data IS NULL, data, ora LIMIT 1""", (a.stagione, mia, sq, sq, mia)).fetchone()
    if not r:
        return ""
    giornata, data, ora, casa = r
    dove = "in casa" if casa == mia else "in trasferta"
    return (f'<br><b>Contro di voi: {giornata}ª giornata, '
            f'{esc(it(data))} {esc(ora or "")} · {dove}</b>')


def render_scouting(a: App):
    profile = a.profile
    sq = a.sq
    mtime = a.mtime
    if sq is None:
        st.info("Seleziona una squadra nel filtro in alto per il report di scouting.")
    else:
        r = report(mtime, a.stagione, sq, a.ctx.famiglia if a.ctx.aggiunta else None)
        pf = profile[profile["squadra_id"] == sq].iloc[0]
        st.markdown(
            f'<div class="hero" style="padding:16px 20px">{COURT_SVG}<div class="eyebrow">'
            f'Report di scouting · {esc(r.campionato)}</div><div class="title" '
            f'style="font-size:2rem">{esc(r.squadra)}</div><div class="meta">Record '
            f'{esc(r.record)}' + (f' · {r.posizione}° posto' if r.posizione else "")
            + (f' · {_prossima(r.prossima)}' if r.prossima else "")
            + _contro_di_voi(a, sq) + '</div></div>',
            unsafe_allow_html=True)
        if a.ctx.aggiunta and a.ctx.aggiunta[0] == sq:
            # avversaria fuori conference (NCAA): tutta la sua stagione, confrontata con la conference del club
            from basket.nomi import nome_breve
            note_html(f"Avversaria di un'altra conference ({config.conferenza(a.ctx.aggiunta[1])}): medie e "
                      f"posizioni sono calcolate tra le squadre della {config.conferenza(a.camp)} più "
                      f"{nome_breve(r.squadra)}.")
        from . import lavagna_ui
        from .nuove import _pdf, note_json, situazioni_json
        from basket.report_pdf import slug
        mia = a.utente.get("squadra_id") or st.session_state.get(f"ch_mia_{sq}")
        from . import personalizza_ui as PU
        documento(f"scout_pdf_{sq}_{mia}", "Prepara il report PDF per la riunione tecnica",
                  "⬇ Scarica il report PDF per la riunione tecnica",
                  lambda: _pdf(a.ctx, a.mtime, a.stagione, sq, mia, lavagna_ui.giochi_json(a, sq), note_json(a, sq),
                               situazioni_json(a, sq), PU.json_salvate(a, "prepartita", sq)),
                  f"scouting_{slug(r.squadra)}.pdf", "application/pdf", primario=True)
        from .nuove import _pdf_sez, _pdf_sintesi, _pdf_sintesi_sez
        PU.editor(a, "prepartita", sq,
                  lambda pj: _pdf_sez(a.ctx, a.mtime, a.stagione, sq, mia, lavagna_ui.giochi_json(a, sq),
                                      note_json(a, sq), situazioni_json(a, sq), pj),
                  f"scouting_{slug(r.squadra)}.pdf", "il report per la riunione tecnica")
        documento(f"scout_sint_{sq}_{mia}", "Prepara la sintesi in 2 pagine (PDF)", "⬇ Scarica la sintesi in 2 pagine",
                  lambda: _pdf_sintesi(a.ctx, a.mtime, a.stagione, sq, mia, PU.json_salvate(a, "sintesi", sq)),
                  f"scouting_sintesi_{slug(r.squadra)}.pdf", "application/pdf")
        PU.editor(a, "sintesi", sq, lambda pj: _pdf_sintesi_sez(a.ctx, a.mtime, a.stagione, sq, mia, pj),
                  f"scouting_sintesi_{slug(r.squadra)}.pdf", "la sintesi in 2 pagine")
        from . import spaccato_ui as SU
        n = SU.campione(sq)
        d = SU.dati(a.ctx, a.mtime, a.stagione, sq, n)
        SU.kpi_squadra(d, sq, n, pf)
        if not n:
            posizioni_nazionali(a.ctx, sq)
        SU.dove_spiccano(d, n)
        SU.tabella_momenti(d, n)
        SU.tabella_quintetti(d, n)
        from . import ultime_ui
        ultime_ui.squadra(a, sq)
        col_f, col_d = st.columns(2)
        with col_f:
            section("Punti di forza", SU.etichetta(n))
            pills(d["forza"], "pos", "Nessuno marcato (servono più partite)")
        with col_d:
            section("Punti deboli", SU.etichetta(n))
            pills(d["deboli"], "neg", "Nessuno marcato")

        obiettivi_singoli(a, sq)

        from . import chiavi_ui
        chiavi_ui.render(a, sq)
        lavagna_ui.render_avversaria(a, sq)
        from . import situazioni_ui
        situazioni_ui.render(a, sq, nome=r.squadra)

        c1, c2 = st.columns(2)
        with c1:
            section("Four Factors", f"squadra vs media campionato · {SU.etichetta(n)}")
            prof = d["profilo"] if not d["profilo"].empty else r.profilo
            ff = prof[prof["Metrica"].isin([
                "eFG%", "TOV%", "OREB%",
                "Opp. eFG%", "Opp. TOV%", "DREB%"])]
            testi = scouting.profilo_leggibile(ff)
            fig = go.Figure()
            fig.add_bar(y=ff["Metrica"], x=ff["Valore"], name=short(r.squadra), orientation="h",
                        marker=dict(color=BLU, cornerradius=4), customdata=testi["Squadra"],
                        hovertemplate="%{y}: %{customdata}<extra></extra>")
            fig.add_bar(y=ff["Metrica"], x=ff["Media campionato"], name="Media", orientation="h",
                        marker=dict(color=GRIGIO, cornerradius=4), customdata=testi["Media campionato"],
                        hovertemplate="%{y}: %{customdata}<extra>media</extra>")
            fig.update_yaxes(autorange="reversed", showgrid=False)
            plot(fig, 400, barmode="group", bargap=0.3, bargroupgap=0.08)
        with c2:
            section("Quarto per quarto", f"punti medi fatti − subiti · {SU.etichetta(n)}")
            per = d["periodi"]
            fig = go.Figure(go.Bar(
                x=per["Periodo"], y=per["Diff"],
                marker=dict(color=[BLU if v >= 0 else ARANCIO for v in per["Diff"]],
                            cornerradius=4),
                text=[f"{v:+.1f}" for v in per["Diff"]], textposition="outside",
                textfont=dict(color=TESTO), customdata=per[["Fatti", "Subiti"]].values,
                hovertemplate="%{x}: %{customdata[0]:.1f} fatti, %{customdata[1]:.1f} subiti"
                              "<extra></extra>"))
            fig.add_hline(y=0, line=dict(color=GRIGIO, width=1))
            lim = max(3.0, float(per["Diff"].abs().max()) * 1.35) if len(per) else 3.0
            fig.update_yaxes(range=[-lim, lim])
            plot(fig, 400, bargap=0.45)

        section("Giocatori chiave", f"ordinati per minuti · {SU.etichetta(n)}")
        lega = a.players[(a.players["campionato_id"] == a.camp) & (a.players["minuti_pg"] >= 10)]
        show(d["giocatori"], progress={"Punti": (0, None)},
             colori={"Punti": True, "TS%": True, "Val": True, "USG%": True},
             rif={"Punti": lega["punti_pg"], "TS%": lega["ts_pct"], "Val": lega["valutazione_pg"],
                  "USG%": lega["usg_pct"]})
        SU.andamento_giocatori(a, sq)
        from . import figurine_ui
        from .stato import tema_squadra
        figurine_ui.render(a, sq, "I giocatori in figurine", "rotazione per minuti · confronto con il ruolo",
                           tema_squadra(sq, r.squadra))


def scouting_coda(a: App):
    """Ultime partite, casa/trasferta e profilo completo: negli approfondimenti dello Scouting."""
    r = report(a.mtime, a.stagione, a.sq, a.ctx.famiglia if a.ctx.aggiunta else None)
    c1, c2 = st.columns(2)
    with c1:
        section("Ultime 5 partite")
        show(r.ultime)
    with c2:
        section("Casa / trasferta")
        show(r.casa_trasferta)
    section("Profilo completo", "posizione nel campionato per ogni metrica")
    show(scouting.profilo_leggibile(r.profilo), voci=[G[k] for k in ("ortg", "drtg", "net_rtg", "pace", "four_factors",
                                         "efg", "tov", "orb", "drb", "ft_rate", "ast_ratio")])
    st.download_button("⬇ Scarica report (Markdown)", scouting.to_markdown(r),
                       file_name=f"scouting_{r.squadra}.md", mime="text/markdown")


def render_partite(a: App):
    bs = a.ctx.bs_tutte                       # le due squadre di ogni partita, anche le ospiti
    bg = a.ctx.bg_tutti
    sq = a.sq
    camp = a.camp
    mtime = a.mtime
    partite = partite_df(mtime, a.stagione, camp if camp in config.LEGHE else None)
    pc = partite[partite["campionato_id"] == camp].sort_values(["giornata", "data"],
                                                                ascending=False)
    if sq is not None:
        pc = pc[(pc["squadra_casa_id"] == sq) | (pc["squadra_ospite_id"] == sq)]
    labels = {r.partita_id: f"G{r.giornata} · {r.data} · {r.casa} {r.punti_casa}-"
                            f"{r.punti_ospite} {r.ospite}" for r in pc.itertuples()}
    pid = st.selectbox("Partita", list(labels), format_func=labels.get)
    if pid:
        row = pc[pc["partita_id"] == pid].iloc[0]
        parz = json.loads(row["parziali"] or "[]")
        tr = A.team_ratings(bs[bs["partita_id"] == pid].copy()).set_index("squadra_id")
        quarti = " · ".join((f"Q{p['periodo']}" if p["periodo"] <= 4 else "OT")
                            + f" {p['casa']}-{p['ospite']}" for p in parz)
        st.markdown(
            f'<div class="hero" style="padding:16px 20px">{COURT_SVG}<div class="eyebrow">'
            f'{row["giornata"]}ª giornata · {esc(row["data"])} · {esc(row["palazzetto"] or "")}'
            f'</div><div class="title" style="font-size:1.9rem">{esc(row["casa"])} '
            f'<span style="color:var(--accent)">{row["punti_casa"]}–{row["punti_ospite"]}</span> '
            f'{esc(row["ospite"])}</div><div class="meta">{esc(quarti)} · '
            f'<a href="{esc(row["url"])}" style="color:var(--text-2)">box score ufficiale</a>'
            '</div></div>', unsafe_allow_html=True)
        if not tr["affidabile"].all():
            st.warning("Box score ufficiale incompleto (tiri tentati, rimbalzi o perse non "
                       "registrati del tutto): partita esclusa da percentuali e metriche avanzate.")
        else:
            h, o = tr.loc[row["squadra_casa_id"]], tr.loc[row["squadra_ospite_id"]]
            kpis([
                ("Possessi", f"{h['possessi']:.0f}", "stima per squadra"),
                ("ORtg", f"{h['ortg']:.0f} / {o['ortg']:.0f}", "casa / ospite"),
                ("eFG%", f"{h['efg_pct']:.0f} / {o['efg_pct']:.0f}", "casa / ospite"),
                ("Palle perse", f"{h['tov_pct']:.0f}% ({h['perse']:.0f}) / {o['tov_pct']:.0f}% ({o['perse']:.0f})",
                 "casa / ospite · % delle azioni (numero)"),
                ("Rimb. offensivi", f"{h['orb_pct']:.0f}% ({h['rimb_off']:.0f}) / "
                 f"{o['orb_pct']:.0f}% ({o['rimb_off']:.0f})", "casa / ospite · % presi (numero)"),
            ])
        cols = {"numero": "#", "giocatore": "Giocatore", "quintetto": "Q", "minuti": "Min",
                "punti": "Pt", "t2m": "2PM", "t2a": "2PA", "t3m": "3PM", "t3a": "3PA",
                "tlm": "TLM", "tla": "TLA", "rimb_off": "RO", "rimb_dif": "RD",
                "rimb_tot": "RT", "assist": "Ass", "perse": "Perse", "recuperate": "Rec",
                "stoppate": "Stop", "falli_commessi": "F", "valutazione": "Val",
                "game_score": "GmSc"}
        for team_id, name in ((row["squadra_casa_id"], row["casa"]),
                              (row["squadra_ospite_id"], row["ospite"])):
            section(name)
            b = bg[(bg["partita_id"] == pid) & (bg["squadra_id"] == team_id)].copy()
            b["game_score"] = A.game_score(b)
            b = b[list(cols)].rename(columns=cols)
            b["Q"] = b["Q"].map({1: "★", 0: ""})
            show(b)
    return pid
