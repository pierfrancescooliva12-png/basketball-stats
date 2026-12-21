"""Il giocatore in grafici (basket.profilo), per i riquadri della pagina Sviluppo e della Scheda giocatore:
dove si distingue dal ruolo, come segna, partita per partita, costanza e uso dei palloni, vittorie e sconfitte,
casa e trasferta, il confronto con i pari ruolo e i giocatori più simili.

Stesse regole dei report: blu sopra il riferimento, arancione sotto, grigio in mezzo; il riferimento è scritto."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import figurine as FG
from basket import lingua
from basket import profilo as P

from . import riquadri as RQ
from .ui import ARANCIO, BLU, GRIGIO, TESTO, esc, note_html, plot, show

NEUTRO, PUNTO = "#b9b5a8", "#d6d3ca"
BLU_CHIARO, ARANCIO_CHIARO = "#cfe0f5", "#f6d5c8"
ALTO, BASSO = 70, 30


def _it(v, d=1, suf="") -> str:
    return P._it(v, d, suf)


def _colore(pct) -> str:
    return NEUTRO if pct is None else (BLU if pct >= ALTO else (ARANCIO if pct <= BASSO else NEUTRO))


def _ruolo(gruppo, n) -> str:
    return f"{n} {P.nome_gruppo(gruppo)} del campionato"


def _manca(titolo: str, nome: str):
    RQ.titolo(titolo, nome)
    note_html("Non ci sono ancora abbastanza partite o tiri per questo giocatore.")


def _numeri(voci: list[tuple]):
    """Tre numeri in riga (etichetta, valore, riferimento, differenza, soglia): il valore si colora quando
    la differenza dal riferimento supera la soglia."""
    pezzi = []
    for etichetta, valore, rif, diff, soglia in voci:
        col = TESTO if diff is None or pd.isna(diff) or abs(diff) < soglia else (BLU if diff > 0 else ARANCIO)
        pezzi.append(f'<div style="flex:1;min-width:0"><div style="font-size:.7rem;letter-spacing:.04em;'
                     f'text-transform:uppercase;opacity:.65">{esc(etichetta)}</div>'
                     f'<div style="font-family:Georgia,serif;font-size:1.7rem;line-height:1.15;color:{col}">'
                     f'{esc(valore)}</div><div style="font-size:.78rem;opacity:.7">{esc(rif)}</div></div>')
    st.markdown(f'<div style="display:flex;gap:14px;margin:2px 0 8px">{"".join(pezzi)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ dove si distingue

def distingue(ctx, sid: int, gid: str, nome: str):
    d = P.distingue(ctx, sid, gid)
    if not d:
        return _manca("Dove si distingue dal ruolo", nome)
    RQ.titolo("Dove si distingue dal ruolo", f"{nome} · rispetto a {_ruolo(d['gruppo'], d['n'])}")
    righe = d["righe"][::-1]
    fig = go.Figure(go.Bar(
        y=[r["voce"] for r in righe], x=[r["pct"] - 50 for r in righe], orientation="h",
        marker={"color": [_colore(r["pct"]) for r in righe], "cornerradius": 4},
        text=[f"<b>{r['testo']}</b> · {r['testo_mediana']}" for r in righe], textposition="outside",
        textfont={"color": TESTO, "size": 12}, cliponaxis=False,
        customdata=[[r["testo"], r["testo_mediana"], round(r["pct"])] for r in righe],
        hovertemplate="%{y}: %{customdata[0]} (ruolo %{customdata[1]})<br>meglio del %{customdata[2]}% del ruolo"
                      "<extra></extra>"))
    fig.add_vline(x=0, line={"color": TESTO, "width": 1})
    fig.update_xaxes(range=[-62, 78], showgrid=False, zeroline=False, tickvals=[-50, 0, 50],
                     ticktext=["ultimo del ruolo", "valore tipico", "primo del ruolo"])
    fig.update_yaxes(showgrid=False)
    plot(fig, 70 + 34 * len(righe), bargap=0.42, margin={"l": 10, "r": 10, "t": 10, "b": 30}, key=f"pf_dis_{gid}")
    note_html("La barra parte dal valore tipico del ruolo (mediana): a destra è sopra, a sinistra è sotto. Accanto, "
              "il suo valore e quello del ruolo. Blu: tra il 30% migliore del ruolo. Arancione: tra il 30% più basso.")


# ------------------------------------------------------------------ come segna

def come_segna(ctx, sid: int, gid: str, nome: str):
    d = P.come_segna(ctx, sid, gid)
    if not d:
        return _manca("Come segna", nome)
    rif = "campionato" if d["zone"] else "ruolo"
    RQ.titolo("Come segna", f"{nome} · da dove arrivano i punti e che tiri prende")
    lib = d["liberi"]
    _numeri([("Punti per tiro", _it(d["pps"], 2), f"ruolo {_it(d['pps_rif'], 2)}", d["pps"] - d["pps_rif"], 0.05),
             ("Tiri da 3 sul totale", _it(d["quota3"], 0, "%"), f"ruolo {_it(d['quota3_rif'], 0, '%')}", None, 0),
             ("Liberi ogni 100 tiri", _it(lib["ogni100"], 0),
              f"ruolo {_it(lib['ogni100_rif'], 0)}" + (f" · {_it(lib['pct'], 0)}% ai liberi" if lib["tentati"] else ""),
              lib["ogni100"] - lib["ogni100_rif"], 6)])
    fig = go.Figure()
    chi = ["Ruolo", nome.split()[-1] if nome.split() else nome]
    for chiave, etichetta, colore in (("da2", "punti da 2", BLU), ("da3", "punti da 3", "#7fa9e3"),
                                      ("liberi", "punti liberi", NEUTRO)):
        v = [d["dna"]["ruolo"].get(chiave) or 0, d["dna"]["io"].get(chiave) or 0]
        fig.add_bar(y=chi, x=v, orientation="h", name=etichetta, marker={"color": colore},
                    text=[f"{_it(x, 0)}%" if x >= 7 else "" for x in v], textposition="inside", insidetextanchor="middle",
                    hovertemplate="%{y}: %{x:.0f}% dei " + etichetta + "<extra></extra>")
    fig.update_xaxes(range=[0, 100], showgrid=False, showticklabels=False)
    fig.update_yaxes(showgrid=False)
    plot(fig, 170, barmode="stack", bargap=0.35, margin={"l": 10, "r": 10, "t": 30, "b": 5},
         legend={"orientation": "h", "y": 1.25, "x": 0, "traceorder": "normal"}, key=f"pf_dna_{gid}")
    if d["dieta"]:
        righe = d["dieta"][::-1]

        def col(r):
            diff = r["ppt"] - r["ppt_rif"] if pd.notna(r["ppt"]) and pd.notna(r["ppt_rif"]) else None
            return NEUTRO if diff is None or abs(diff) < 0.08 or r["tiri"] < 8 else (BLU if diff > 0 else ARANCIO)
        fig = go.Figure(go.Bar(
            y=[r["zona"] for r in righe], x=[r["quota"] for r in righe], orientation="h",
            marker={"color": [col(r) for r in righe], "cornerradius": 4}, name="quota dei suoi tiri",
            text=[f"{_it(r['quota'], 0)}%" for r in righe], textposition="inside", insidetextanchor="end",
            customdata=[[r["tiri"], _it(r["quota_rif"], 0)] for r in righe],
            hovertemplate="%{y}: %{x:.0f}% dei suoi tiri (%{customdata[0]} tiri) · " + rif
                          + " %{customdata[1]}%<extra></extra>"))
        fig.add_scatter(y=[r["zona"] for r in righe], x=[r["quota_rif"] for r in righe], mode="markers",
                        marker={"symbol": "line-ns", "size": 18, "line": {"color": TESTO, "width": 2}},
                        name=f"quota del {rif}", hoverinfo="skip")
        massimo = max(max(r["quota"], r["quota_rif"]) for r in righe)
        fig.add_scatter(y=[r["zona"] for r in righe], x=[massimo * 1.1] * len(righe), mode="text",
                        text=[f"<b>{_it(r['ppt'], 2)}</b> punti per tiro · {rif} {_it(r['ppt_rif'], 2)}" for r in righe],
                        textposition="middle right", textfont={"color": TESTO, "size": 12}, hoverinfo="skip")
        fig.update_xaxes(range=[0, massimo * 2.3], showgrid=False, showticklabels=False)
        fig.update_yaxes(showgrid=False)
        plot(fig, 60 + 38 * len(righe), bargap=0.5, showlegend=False, margin={"l": 10, "r": 10, "t": 5, "b": 5},
             key=f"pf_dieta_{gid}")
        note_html(f"Dieta di tiro: la barra è la quota dei suoi tiri, la tacca nera la quota del {rif}. Il numero è "
                  f"quanti punti rende ogni tiro. Blu: rende più del {rif}. Arancione: rende meno.")


# ------------------------------------------------------------------ partita per partita

STAT = {"valutazione": "Valutazione", "punti": "Punti", "minuti": "Minuti"}


def partita_per_partita(ctx, sid: int, gid: str, nome: str):
    log = P.partite(ctx, sid, gid)
    if len(log) < 3:
        return _manca("Partita per partita", nome)
    RQ.titolo("Partita per partita", f"{nome} · ogni partita rispetto alla sua media")
    stat = st.radio("Statistica", list(STAT), horizontal=True, label_visibility="collapsed", format_func=STAT.get,
                    key="pf_stat")
    y = log[stat].astype(float)
    media = float(y.mean())
    x = [f"G{int(g)}" if pd.notna(g) else str(i + 1) for i, g in enumerate(log["giornata"])]
    if len(set(x)) < len(x):
        x = [str(i + 1) for i in range(len(x))]
    colori = [BLU if v >= media else ARANCIO for v in y]
    dati = [[r.avversario, "casa" if r.casa else "trasferta", r.risultato, int(r.punti), int(r.rimb_tot), int(r.assist),
             int(r.valutazione)] for r in log.itertuples()]
    fig = go.Figure()
    fig.add_bar(x=x, y=y - media, base=media, width=0.07, marker={"color": colori}, hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=x, y=y, mode="markers", showlegend=False, customdata=dati,
                    marker={"size": 13, "color": [c if v else "#ffffff" for c, v in zip(colori, log["vinta"].fillna(False))],
                            "line": {"color": colori, "width": 2.5}},
                    hovertemplate="%{x} · %{customdata[0]} (%{customdata[1]}) · %{customdata[2]}<br>%{customdata[3]} punti, "
                                  "%{customdata[4]} rimbalzi, %{customdata[5]} assist · valutazione %{customdata[6]}"
                                  "<extra></extra>")
    fig.add_scatter(x=x, y=y.rolling(P.MEDIA_MOBILE, min_periods=3).mean(), mode="lines",
                    name=f"Media delle ultime {P.MEDIA_MOBILE}", line={"color": TESTO, "width": 2}, hoverinfo="skip")
    fig.add_hline(y=media, line={"color": GRIGIO, "dash": "dash", "width": 1},
                  annotation_text=f"media {_it(media)}", annotation_position="top right")
    fig.update_yaxes(showgrid=False, zeroline=False)
    fig.update_xaxes(showgrid=False)
    plot(fig, 340, margin={"l": 10, "r": 10, "t": 30, "b": 10}, legend={"orientation": "h", "y": 1.12, "x": 0},
         key=f"pf_log_{gid}")
    testo = P.lettura_andamento(log) if stat == "valutazione" else ""
    note_html((testo + " " if testo else "") + "Blu: sopra la sua media. Arancione: sotto. Punto pieno: vittoria. Punto "
              "vuoto: sconfitta. La linea scura è la media delle ultime partite.")


def costanza(ctx, sid: int, gid: str, nome: str):
    log = P.partite(ctx, sid, gid)
    c = P.costanza(ctx, sid, gid, log)
    if not c:
        return _manca("Costanza e uso dei palloni", nome)
    RQ.titolo("Costanza e uso dei palloni", f"{nome} · quanto è regolare e come rende quando chiude più azioni")
    sx, dx = st.columns(2)
    with sx:
        pile: dict[int, int] = {}
        ys = []
        for p in c["punti"]:
            k = int(round(p))
            ys.append(pile.get(k, 0))
            pile[k] = ys[-1] + 1
        fig = go.Figure()
        fig.add_shape(type="rect", x0=c["basso"], x1=c["alto"], y0=-0.6, y1=max(ys) + 0.8, fillcolor=BLU_CHIARO,
                      line={"width": 0}, layer="below")
        fig.add_shape(type="line", x0=c["mediana"], x1=c["mediana"], y0=-0.6, y1=max(ys) + 0.8,
                      line={"color": ARANCIO, "width": 3})
        fig.add_scatter(x=c["punti"], y=ys, mode="markers", showlegend=False,
                        customdata=[[r.avversario, r.risultato] for r in log.itertuples()],
                        marker={"size": 13, "color": [TESTO if v else "#ffffff" for v in c["vinte"]],
                                "line": {"color": TESTO, "width": 2}},
                        hovertemplate="%{x:.0f} punti · %{customdata[0]} · %{customdata[1]}<extra></extra>")
        fig.update_yaxes(visible=False, range=[-0.8, max(3, max(ys) + 1)])
        fig.update_xaxes(showgrid=False, rangemode="tozero", title="punti in una partita")
        plot(fig, 220, margin={"l": 10, "r": 10, "t": 10, "b": 40}, key=f"pf_cos_{gid}")
        extra = f" In doppia cifra in {c['doppia_cifra']} partite su {c['n']}."
        if c["pct"] is not None:
            extra += f" Più regolare del {int(round(c['pct']))}% dei pari ruolo."
        note_html(c["frase"] + extra + " Fascia azzurra: dove cade la metà centrale delle partite. Linea arancione: la "
                  "partita tipica. Punto pieno: vittoria.")
    with dx:
        u = P.uso_e_resa(log)
        d = log.dropna(subset=["usg", "ts"])
        if u is None or d.empty:
            note_html("Servono almeno 6 partite con abbastanza tiri per dire come rende quando chiude più azioni.")
            return
        fig = go.Figure()
        fig.add_scatter(x=d["usg"], y=d["ts"], mode="markers", showlegend=False,
                        customdata=[[r.avversario, r.risultato, int(r.punti)] for r in d.itertuples()],
                        marker={"size": 13, "color": [BLU if v else "#ffffff" for v in d["vinta"].fillna(False)],
                                "line": {"color": BLU, "width": 2}},
                        hovertemplate="%{customdata[0]} · %{customdata[1]}<br>%{customdata[2]} punti · azioni chiuse "
                                      "%{x:.0f}% · resa al tiro %{y:.0f}%<extra></extra>")
        fig.add_vline(x=u["soglia"], line={"color": GRIGIO, "dash": "dash", "width": 1})
        fig.add_hline(y=u["media_ts"], line={"color": GRIGIO, "dash": "dash", "width": 1})
        fig.update_xaxes(showgrid=False, title="azioni della squadra che chiude (USG%)")
        fig.update_yaxes(showgrid=False, title="resa al tiro (TS%)")
        plot(fig, 220, margin={"l": 10, "r": 10, "t": 10, "b": 40}, key=f"pf_uso_{gid}")
        note_html(u["frase"] + f" Quando chiude più azioni ({u['tante']['n']} partite): resa al tiro "
                  f"{_it(u['tante']['ts'], 0)}%. Quando ne chiude meno ({u['poche']['n']} partite): resa al tiro "
                  f"{_it(u['poche']['ts'], 0)}%. Ogni punto è una partita (pieno: vittoria). Le linee sono le sue medie.")


def vittorie_casa(ctx, sid: int, gid: str, nome: str):
    sp = P.splits(P.partite(ctx, sid, gid))
    if not sp:
        return _manca("Vittorie e sconfitte, casa e trasferta", nome)
    RQ.titolo("Vittorie e sconfitte, casa e trasferta", f"{nome} · le sue medie nelle une e nelle altre")
    for col, s in zip(st.columns(len(sp)), sp, strict=True):
        with col:
            st.markdown(f"**{esc(s['titolo'])}**")
            show(pd.DataFrame({"Voce": [r["voce"] for r in s["righe"]],
                               f"{s['a']} ({s['na']})": [r["testo_a"] for r in s["righe"]],
                               f"{s['b']} ({s['nb']})": [r["testo_b"] for r in s["righe"]]}), voci=[])
            note_html(s["frase"])


# ------------------------------------------------------------------ tra i pari ruolo

def _dispersione(d: dict, x: str, y: str, asse_x: str, asse_y: str, angoli, nome: str, chiave: str, inverso=False):
    p = d["punti"].dropna(subset=[x, y])
    fig = go.Figure()
    for sel, colore, size, etichetta in (((~p["io"]) & (~p["simile"]), PUNTO, 8, "pari ruolo"),
                                         (p["simile"], "#6f6d66", 10, "i più simili")):
        q = p[sel]
        fig.add_scatter(x=q[x], y=q[y], mode="markers", name=etichetta, marker={"size": size, "color": colore},
                        customdata=[[FG.maiuscole(r.giocatore), r.squadra] for r in q.itertuples()],
                        hovertemplate="%{customdata[0]} · %{customdata[1]}<br>" + asse_x + " %{x:.0f} · " + asse_y
                                      + " %{y:.0f}<extra></extra>")
    io = p[p["io"]]
    fig.add_scatter(x=io[x], y=io[y], mode="markers+text", name=nome, text=[nome.split()[-1] if nome.split() else ""],
                    textposition="top center", textfont={"color": TESTO, "size": 13},
                    marker={"size": 16, "color": ARANCIO, "line": {"color": "#ffffff", "width": 2}},
                    hovertemplate=nome + "<br>" + asse_x + " %{x:.0f} · " + asse_y + " %{y:.0f}<extra></extra>")
    fig.add_vline(x=d["mediane"][x], line={"color": GRIGIO, "dash": "dash", "width": 1})
    fig.add_hline(y=d["mediane"][y], line={"color": GRIGIO, "dash": "dash", "width": 1})
    for (ax, ay, anc), testo in zip(((0.02, 0.99, "left"), (0.98, 0.99, "right"), (0.02, 0.01, "left"),
                                     (0.98, 0.01, "right")), angoli, strict=True):
        fig.add_annotation(xref="paper", yref="paper", x=ax, y=ay, text=testo, showarrow=False, xanchor=anc,
                           yanchor="top" if ay > 0.5 else "bottom", font={"size": 11, "color": "#6f6d66"})
    fig.update_xaxes(showgrid=False, title=asse_x, zeroline=False)
    fig.update_yaxes(showgrid=False, title=asse_y, zeroline=False, autorange="reversed" if inverso else True)
    plot(fig, 380, showlegend=False, margin={"l": 10, "r": 16, "t": 10, "b": 60}, key=chiave)


def tra_i_pari(ctx, sid: int, gid: str, nome: str):
    d = P.tra_i_pari(ctx, sid, gid)
    if not d:
        return _manca("Tra i pari ruolo", nome)
    RQ.titolo("Tra i pari ruolo", f"{nome} · tra {_ruolo(d['gruppo'], d['n'])}")
    sx, dx = st.columns(2)
    with sx:
        _dispersione(d, "usg_pct", "ts_pct", "Azioni chiuse (USG%)", "Resa al tiro (TS%)",
                     ("poche azioni, alta resa", "tante azioni, alta resa", "poche azioni, bassa resa",
                      "tante azioni, bassa resa"), nome, f"pf_pari1_{gid}")
    with dx:
        _dispersione(d, "ast_pct", "tov_pct", "Canestri dei compagni assistiti (AST%)", "Palle perse % (in alto = meno)",
                     ("crea poco, perde poco", "crea tanto, perde poco", "crea poco, perde tanto",
                      "crea tanto, perde tanto"), nome, f"pf_pari2_{gid}", inverso=True)
    note_html("Ogni punto è un giocatore del suo ruolo (il nome compare passando sopra). In arancione lui, in scuro i più "
              "simili. Le linee tratteggiate sono le mediane del ruolo.")
    if len(d["simili"]) > 1:
        t = lingua.t
        testa = "".join(f'<th style="text-align:right;padding:4px 8px;font-weight:600;opacity:.7">{esc(t(v))}</th>'
                        for v in ["Simile"] + d["voci"])
        righe = []
        for s in d["simili"]:
            celle = [f'<td style="text-align:right;padding:4px 8px">'
                     f'{"–" if s["somiglianza"] is None else str(int(s["somiglianza"])) + "%"}</td>']
            for c in s["celle"]:
                fondo = BLU_CHIARO if c["pct"] is not None and c["pct"] >= ALTO else (
                    ARANCIO_CHIARO if c["pct"] is not None and c["pct"] <= BASSO else "transparent")
                celle.append(f'<td style="text-align:right;padding:4px 8px;background:{fondo};color:#141413">'
                             f'{esc(c["testo"])}</td>')
            peso = "700" if s["io"] else "400"
            righe.append(f'<tr style="border-top:1px solid #e3e0d4;font-weight:{peso}"><td style="padding:4px 8px 4px 0">'
                         f'{esc(FG.maiuscole(s["giocatore"]))}</td><td style="padding:4px 8px;opacity:.75">'
                         f'{esc(s["squadra"])}</td>{"".join(celle)}</tr>')
        st.markdown(f'<div style="font-weight:700;margin:6px 0 2px">{esc(t("I giocatori del campionato più simili"))}</div>'
                    '<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:.85rem">'
                    f'<tr><th style="text-align:left;padding:4px 8px 4px 0;font-weight:600;opacity:.7">{esc(t("Giocatore"))}'
                    f'</th><th style="text-align:left;padding:4px 8px;font-weight:600;opacity:.7">{esc(t("Squadra"))}</th>'
                    f'{testa}</tr>{"".join(righe)}</table></div>', unsafe_allow_html=True)
        note_html("I pari ruolo di altre squadre con lo stile più vicino: quanto tirano, da dove, quanto creano, rimbalzi e "
                  "difesa (Simile 100% = stesso stile). Celle blu: tra il 30% migliore del ruolo. Celle arancioni: tra il "
                  "30% più basso. PT/40: punti per 40 minuti. PERSE%: palle perse ogni 100 azioni chiuse.")


def tutte_le_statistiche(ctx, sid: int, gid: str, nome: str):
    """Tutte le statistiche per categoria: sigla e descrizione, valore, percentile tra i pari ruolo.
    Compaiono solo le voci che i dati del campionato permettono di calcolare."""
    from basket import statistiche as STAT
    sch = STAT.scheda(ctx, sid, gid)
    if not sch or not sch["sezioni"]:
        return _manca("Tutte le statistiche", nome)
    RQ.titolo("Tutte le statistiche", f"{nome} · valore e percentile rispetto a {_ruolo(sch['gruppo'], sch['n'])}")
    t = lingua.t
    carte = []
    for z in sch["sezioni"]:
        righe = []
        for r in z["righe"]:
            if r["pct"] is None:
                chip = ""
            elif r["verso"] == 0:
                chip = f'<span class="st-p st-n">{round(r["pct"])}</span>'
            else:
                cl = "st-a" if r["pct"] >= ALTO else ("st-b" if r["pct"] <= BASSO else "")
                chip = f'<span class="st-p {cl}">{round(r["pct"])}</span>'
            nome_v = esc(t(r["nome"]))
            righe.append(f'<tr title="{nome_v}"><td class="st-s"><b>{esc(r["sigla"])}</b><span>{nome_v}</span></td>'
                         f'<td class="st-v">{esc(r["testo"])}</td><td class="st-c">{chip}</td></tr>')
        carte.append(f'<div class="st-carta"><div class="st-t"><span>{esc(t(z["titolo"]))}</span><i>PERC</i></div>'
                     f'<table>{"".join(righe)}</table></div>')
    st.markdown(_CSS_STAT + f'<div class="st-griglia">{"".join(carte)}</div>', unsafe_allow_html=True)
    note_html("PERC: percentile tra i pari ruolo del campionato. Più alto è meglio: per palle perse, falli e voci "
              "concesse agli avversari il percentile è già girato. Blu: tra il 30% migliore. Arancione: tra il 30% più "
              "basso. In grigio le voci che descrivono il modo di giocare, senza giudizio. Le voci «TM» e «OPP» sono della "
              "squadra con lui in campo, dalla cronaca. Compaiono solo le statistiche che i dati del campionato "
              "permettono di calcolare.")


_CSS_STAT = f"""<style>
.st-griglia{{column-width:300px;column-gap:26px;margin:4px 0 6px}}
.st-carta{{break-inside:avoid;margin:0 0 16px}}
.st-t{{display:flex;justify-content:space-between;align-items:baseline;font-weight:600;font-size:.92rem;
  border-bottom:1.5px solid {TESTO};padding-bottom:3px}}
.st-t i{{font-style:normal;font-weight:500;font-size:.62rem;letter-spacing:.05em;opacity:.55}}
.st-carta table{{width:100%;border-collapse:collapse;table-layout:fixed}}
.st-carta td{{padding:3px 0;border-bottom:1px solid rgba(20,20,19,.08);font-size:.8rem;vertical-align:middle;
  border-left:0;border-right:0;border-top:0}}
.st-carta tr{{border:0;background:none}}
.st-s{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.st-s span{{margin-left:6px;font-size:.72rem;opacity:.62}}
.st-v{{width:64px;text-align:right;font-weight:600;font-variant-numeric:tabular-nums}}
.st-c{{width:42px;text-align:right}}
.st-p{{display:inline-block;min-width:26px;padding:1px 5px;border-radius:5px;text-align:center;font-size:.74rem;
  font-variant-numeric:tabular-nums;background:rgba(20,20,19,.06)}}
.st-p.st-a{{background:{BLU_CHIARO}}} .st-p.st-b{{background:{ARANCIO_CHIARO}}}
.st-p.st-n{{background:none;opacity:.55}}
</style>"""


def tutte_le_partite(ctx, sid: int, gid: str, nome: str):
    log = P.partite(ctx, sid, gid)
    if log.empty:
        return _manca("Tutte le partite", nome)
    RQ.titolo("Tutte le partite", f"{nome} · tabellino, risultato della squadra, resa al tiro e +/-")
    t = pd.DataFrame({
        "G.": [int(g) if pd.notna(g) else None for g in log["giornata"]],
        "Data": [pd.Timestamp(str(d)[:10]).strftime("%d/%m") if pd.notna(d) else "–" for d in log["data"]],
        "Avversario": log["avversario"], "": [P.sigla_campo(c) for c in log["casa"]], "Ris.": log["risultato"],
        "Min": log["minuti"].round(0), "Pt": log["punti"],
        "2P": [f"{int(a)}/{int(b)}" for a, b in zip(log["t2m"], log["t2a"], strict=True)],
        "3P": [f"{int(a)}/{int(b)}" for a, b in zip(log["t3m"], log["t3a"], strict=True)],
        "TL": [f"{int(a)}/{int(b)}" for a, b in zip(log["tlm"], log["tla"], strict=True)],
        "Rim": log["rimb_tot"], "Ass": log["assist"], "Perse": log["perse"], "Rec": log["recuperate"],
        "Sto": log["stoppate"], "Val": log["valutazione"], "TS%": log["ts"].round(0), "USG%": log["usg"].round(0)})
    if log["pm"].notna().any():
        t["+/-"] = log["pm"]
    if st.toggle("Tutte le colonne", key=f"pf_log_tutte_{sid}", help="Aggiunge le percentuali di tiro, le quote "
                 "individuali (assist, rimbalzi, recuperi, stoppate, palle perse) e il rendimento della squadra con "
                 "lui in campo, partita per partita. La tabella si scarica con il pulsante CSV."):
        azioni = log["tiri"] + log["perse"]
        def pct(c, d=0):
            return log[c].round(d)
        t = t.drop(columns=["TS%", "USG%"] + (["+/-"] if "+/-" in t else []))
        t["POSS"] = azioni.round(1)
        t["PPP"] = log["ppa"].round(2)
        t["USG%"] = log["usg"].round(0)
        t["FG%"], t["2P%"], t["3P%"], t["FT%"] = pct("fg_pct"), pct("t2_pct"), pct("t3_pct"), pct("tl_pct")
        t["eFG%"], t["TS%"] = pct("efg_pct"), log["ts"].round(0)
        t["FT RATIO"] = (100 * log["ft_rate"]).round(0)
        t["TOV%"], t["AST%"] = pct("tov_pct"), pct("ast_pct")
        t["ORB"], t["ORB%"], t["DRB"], t["DRB%"] = log["rimb_off"], pct("orb_pct", 1), log["rimb_dif"], pct("drb_pct", 1)
        t["ST%"], t["BLK%"] = pct("stl_pct", 1), pct("blk_pct", 1)
        if log["pm"].notna().any():
            t["+/-"] = log["pm"]
            t["OFF RTG ON"], t["DEF RTG ON"], t["NET RTG ON"] = (log["ortg_on"].round(0), log["drtg_on"].round(0),
                                                                 log["net_on"].round(0))
        t = t.dropna(axis=1, how="all")                 # una colonna senza dati non compare
    show(t.iloc[::-1].reset_index(drop=True), voci=[])
    note_html("Ris.: risultato della squadra (V vittoria, S sconfitta). TS%: resa al tiro, liberi compresi. USG%: azioni "
              "della squadra che chiude mentre è in campo. Il +/-: punti segnati meno punti subiti dalla squadra con lui "
              "in campo, dalla cronaca.")
