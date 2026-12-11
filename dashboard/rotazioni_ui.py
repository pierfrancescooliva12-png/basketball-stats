"""Rotazioni e andamento sulla piattaforma: il vantaggio minuto per minuto con sotto chi era in campo
(una partita) oppure il vantaggio medio della stagione."""

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from basket import lingua
from basket import rotazioni_partita as RP
from basket.grafici_pdf import dati_andamento

from .ui import ARANCIO, BLU, GRIGIO, TESTO, note_html, plot

AVV_COLORE = "#b9b4a7"


def _quarti(fig, fine: int, righe: int):
    t = 10
    while t < fine / 60:
        for r in range(1, righe + 1):
            fig.add_vline(x=t, line=dict(color=GRIGIO, width=1), row=r, col=1)
        t += 10 if t < 40 else 5


def _linea_vantaggio(fig, x, y, testo_hover):
    pos = [max(v, 0) for v in y]
    neg = [min(v, 0) for v in y]
    fig.add_scatter(x=x, y=pos, mode="lines", line=dict(width=0, shape="hv"), fill="tozeroy",
                    fillcolor="rgba(42,120,214,0.18)", hoverinfo="skip", showlegend=False, row=1, col=1)
    fig.add_scatter(x=x, y=neg, mode="lines", line=dict(width=0, shape="hv"), fill="tozeroy",
                    fillcolor="rgba(217,89,38,0.18)", hoverinfo="skip", showlegend=False, row=1, col=1)
    fig.add_scatter(x=x, y=y, mode="lines", line=dict(color=TESTO, width=2, shape="hv"), name="Vantaggio",
                    text=testo_hover, hovertemplate="%{text}<extra></extra>", showlegend=False, row=1, col=1)
    fig.add_hline(y=0, line=dict(color=TESTO, width=1), row=1, col=1)


def figura_partita(ctx, sid: int, avv: int, pid: str, nome: str, avversario: str):
    """(figura, altezza) oppure (None, 0) se mancano cronaca o quintetti."""
    punti, periodi = dati_andamento(ctx, sid, pid)
    noi, loro = RP.turni(ctx, sid, pid), RP.turni(ctx, avv, pid)
    if len(punti) < 5 or not noi:
        return None, 0
    fine = 2400 + 300 * max(0, periodi - 4)
    x = [0.0] + [t / 60 for t, _ in punti] + [fine / 60]
    y = [0] + [m for _, m in punti] + [punti[-1][1]]
    hover = [f"{int(t)}'{int(round((t % 1) * 60)):02d}\": "
             + (f"avanti {nome} di {m}" if m > 0 else f"avanti {avversario} di {-m}" if m < 0 else "parità")
             for t, m in zip(x, y, strict=True)]
    blocchi = [(nome, noi, RP.segmenti_squadra(ctx, sid, pid))]
    if loro:
        blocchi.append((avversario, loro, RP.segmenti_squadra(ctx, avv, pid)))
    etichette = []
    n_righe = sum(len(b[1]) + 1 for b in blocchi)
    alto_righe = 26 * n_righe + 40
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04,
                        row_heights=[220 / (220 + alto_righe), alto_righe / (220 + alto_righe)])
    _linea_vantaggio(fig, x, y, hover)
    bx, bb, by, bt, bc, bl = [], [], [], [], [], []

    def segno(v):
        return f"{v:+d}" if v else "0"

    def aggiungi(et, segmenti, chi):
        for a, b, pm in segmenti:
            bx.append((b - a) / 60)
            bb.append(a / 60)
            by.append(et)
            bc.append(BLU if pm > 0 else ARANCIO if pm < 0 else AVV_COLORE)
            bl.append(segno(pm) if (b - a) >= 75 else "")
            bt.append(f"{chi}<br>dal {a / 60:.1f}' al {b / 60:.1f}': più/meno {segno(pm)}".replace(".", ","))
    for titolo, gioc, squadra in blocchi:
        for g in gioc:
            et = (f"{g['giocatore']} · {g['minuti']:.0f}' · On {segno(g['piu_meno'])} · "
                  f"Net {segno(g['net'])}")
            etichette.append(et)
            aggiungi(et, g["segmenti"], f"{g['giocatore']} ({titolo})")
        et = f"<b>{titolo} · {lingua.t('quintetti')} · {segno(sum(p for _, _, p in squadra))}</b>"
        etichette.append(et)
        aggiungi(et, squadra, f"{titolo}, stesso quintetto")
    fig.add_bar(x=bx, base=bb, y=by, orientation="h", marker=dict(color=bc, cornerradius=4), text=bl,
                textposition="inside", insidetextanchor="middle", textangle=0, constraintext="none",
                textfont=dict(color="white", size=11),
                customdata=bt, hovertemplate="%{customdata}<extra></extra>", showlegend=False, row=2, col=1)
    _quarti(fig, fine, 2)
    tick = list(range(0, fine // 60 + 1, 5))
    fig.update_xaxes(range=[0, fine / 60], tickvals=tick, ticktext=[f"{t}'" for t in tick], showgrid=False, row=2, col=1)
    fig.update_xaxes(showgrid=False, row=1, col=1)
    fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(etichette)), showgrid=False, row=2, col=1)
    fig.update_yaxes(title="Vantaggio", zeroline=False, row=1, col=1)
    fig.update_layout(bargap=0.3, barmode="overlay", margin=dict(l=10, r=10, t=10, b=10))
    return fig, 220 + alto_righe


def mostra_partita(ctx, sid: int, avv: int, pid: str, nome: str, avversario: str):
    fig, h = figura_partita(ctx, sid, avv, pid, nome, avversario)
    if fig is None:
        note_html("Per questa partita mancano la cronaca o i quintetti verificati.")
        return
    note_html(f"Sopra lo zero avanti {nome}, sotto avanti {avversario}. Ogni barra è un turno in campo con il suo "
              "più/meno: blu positivo, arancio negativo, grigio pari. Accanto al nome minuti, più/meno con il "
              "giocatore in campo (On) e differenza con la squadra senza di lui (Net). La riga in grassetto divide "
              "la partita per quintetto." + RP.nota_scarto(ctx, pid))
    plot(fig, h)


def figura_media(ctx, sid: int, nome: str):
    """(figura, partite): il vantaggio medio a fine minuto e la quota di partite in cui la squadra è avanti."""
    v, n = RP.vantaggio_medio(ctx, sid)
    if v.empty:
        return None, 0
    fig = go.Figure()
    y = v["vantaggio"].tolist()
    fig.add_scatter(x=v["minuto"], y=[max(a, 0) for a in y], mode="lines", line=dict(width=0), fill="tozeroy",
                    fillcolor="rgba(42,120,214,0.18)", hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=v["minuto"], y=[min(a, 0) for a in y], mode="lines", line=dict(width=0), fill="tozeroy",
                    fillcolor="rgba(217,89,38,0.18)", hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=v["minuto"], y=y, mode="lines+markers", line=dict(color=TESTO, width=2),
                    marker=dict(size=5, color=[BLU if a >= 0 else ARANCIO for a in y]),
                    customdata=v["avanti"], showlegend=False,
                    hovertemplate="minuto %{x}: vantaggio medio %{y:+.1f}<br>avanti nel %{customdata:.0f}% "
                                  "delle partite<extra></extra>")
    fig.add_hline(y=0, line=dict(color=TESTO, width=1))
    for q in (10, 20, 30):
        fig.add_vline(x=q, line=dict(color=GRIGIO, width=1))
    fig.update_xaxes(tickvals=list(range(0, 41, 5)), ticktext=[f"{t}'" for t in range(0, 41, 5)], showgrid=False)
    fig.update_yaxes(title=f"Vantaggio medio {nome}", zeroline=False)
    return fig, n
