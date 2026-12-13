"""Schede della dashboard: Panoramica, Classifica, Squadre, Giocatori, Giocatore, Scouting,
Partite."""

import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import lingua
from basket import views as V

from .stato import App, cache_ctx
from .ui import (BLU, GRIGIO, TESTO, badge,
                 esc, it, note_html, num, plot, section,
                 show, tip)


def _prossima(testo: str) -> str:
    """«prossima: 12ª giornata, 13/12/2026 18:00: Casa - Ospite», in inglese «next: round 12, …»."""
    if lingua.inglese():
        return "next: " + esc(re.sub(r"^(\d+)ª giornata,", r"round \1,", testo))
    return "prossima: " + esc(testo)


def classifica(a: App) -> pd.DataFrame:
    bs_c = a.bs_c
    cl = A.standings(bs_c).merge(
        a.profile[["squadra_id", "pyth_pct", "fortuna", "record_pp", "sos"]], on="squadra_id")
    forma = (bs_c.sort_values(["data", "partita_id"]).groupby("squadra_id")["vinta"]
             .apply(lambda s: " ".join(lingua.t("V") if v else lingua.t("P") for v in s.tail(5))))
    cl["forma"] = cl["squadra_id"].map(forma)
    return cl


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
