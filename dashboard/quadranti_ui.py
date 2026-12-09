"""La squadra nel campionato su due voci a scelta: grafico a quadranti con i loghi delle squadre,
le mediane del campionato e la descrizione di ogni quadrante."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .stato import App, loghi_piccoli
from .ui import BLU, GRIGIO, TESTO, TESTO_2, note_html, plot, section, short

# colonna: (nome, nome breve per i quadranti, più alto è meglio (None: né meglio né peggio), decimali, suffisso)
VOCI = {
    "ortg": ("Offensive rating (punti segnati ogni 100 possessi)", "attacco", True, 1, ""),
    "drtg": ("Defensive rating (punti subiti ogni 100 possessi)", "difesa", False, 1, ""),
    "net_rtg": ("Net rating", "net rating", True, 1, ""),
    "pace": ("Ritmo (possessi per 40')", "ritmo", None, 1, ""),
    "punti_pg": ("Punti segnati a partita", "punti segnati", True, 1, ""),
    "punti_subiti_pg": ("Punti subiti a partita", "punti subiti", False, 1, ""),
    "efg_pct": ("Tiro effettivo % (eFG%)", "tiro", True, 1, "%"),
    "opp_efg_pct": ("Tiro effettivo % concesso", "tiro concesso", False, 1, "%"),
    "ts_pct": ("True shooting %", "true shooting", True, 1, "%"),
    "t3_pct": ("Tiro da 3 %", "% da 3", True, 1, "%"),
    "quota_3": ("Quota di tiri da 3 (sul totale dei tiri)", "quota di tiri da 3", None, 1, "%"),
    "tov_pct": ("Palle perse ogni 100 possessi (TOV%)", "palle perse", False, 1, "%"),
    "opp_tov_pct": ("Palle perse fatte commettere (Opp. TOV%)", "palle perse forzate", True, 1, "%"),
    "orb_pct": ("Rimbalzi offensivi % (OREB%)", "rimbalzi in attacco", True, 1, "%"),
    "drb_pct": ("Rimbalzi difensivi % (DREB%)", "rimbalzi in difesa", True, 1, "%"),
    "ft_rate": ("Liberi guadagnati (FT rate)", "liberi guadagnati", True, 2, ""),
    "opp_ft_rate": ("Liberi concessi (Opp. FT rate)", "liberi concessi", False, 2, ""),
    "ast_ratio": ("Assist ratio", "assist", True, 1, ""),
    "punti_da_perse_pg": ("Punti dalle palle perse avversarie a partita", "punti da palle perse", True, 1, ""),
    "punti_seconda_occasione_pg": ("Punti da seconda occasione a partita", "seconda occasione", True, 1, ""),
    "punti_contropiede_pg": ("Punti in contropiede a partita", "contropiede", True, 1, ""),
    "quota_punti_panchina": ("Quota di punti della panchina", "panchina", None, 1, "%"),
}

# preimpostati: (titolo, voce sull'asse orizzontale, voce sull'asse verticale)
PRESET = [
    ("Attacco e difesa", "ortg", "drtg"),
    ("Tiro: i propri e quelli concessi", "efg_pct", "opp_efg_pct"),
    ("Palle perse: forzate e commesse", "opp_tov_pct", "tov_pct"),
    ("Rimbalzi: in attacco e in difesa", "orb_pct", "drb_pct"),
    ("Liberi: guadagnati e concessi", "ft_rate", "opp_ft_rate"),
    ("Tiro da 3: quanti e con che %", "quota_3", "t3_pct"),
    ("Ritmo ed efficienza", "pace", "net_rtg"),
]
PERSONALIZZATO = "Scegli tu le due voci"


def dati(profile: pd.DataFrame, camp: str) -> pd.DataFrame:
    p = profile[profile["campionato_id"] == camp].copy()
    tiri = p["t2a"] + p["t3a"]
    p["quota_3"] = (100 * p["t3a"] / tiri).where(tiri > 0)
    return p


def _lato(voce: str, alto: bool) -> str:
    """Come descrivere una squadra sopra (alto=True) o sotto la mediana, per i quadranti."""
    _, breve, meglio, _, _ = VOCI[voce]
    if meglio is None:
        return f"{breve} {'alto' if alto else 'basso'}"
    return f"{breve}: {'meglio' if alto == meglio else 'peggio'} della mediana"


def figura(p: pd.DataFrame, sid: int, vx: str, vy: str, loghi: dict):
    d = p.dropna(subset=[vx, vy])
    if len(d) < 3:
        return None
    nx, _, mx_, dx_, sx_ = VOCI[vx]
    ny, _, my_, dy_, sy_ = VOCI[vy]
    x, y = d[vx].astype(float), d[vy].astype(float)
    medx, medy = float(x.median()), float(y.median())
    spx, spy = float(x.max() - x.min()) or 1.0, float(y.max() - y.min()) or 1.0
    rx = [x.min() - 0.12 * spx, x.max() + 0.12 * spx]
    ry = [y.min() - 0.12 * spy, y.max() + 0.12 * spy]
    inv_x, inv_y = mx_ is False, my_ is False               # in alto e a destra sempre «meglio»
    fig = go.Figure()
    mia = d["squadra_id"] == sid
    fig.add_scatter(x=x[~mia], y=y[~mia], mode="markers", marker=dict(size=12, color=GRIGIO, opacity=0.35),
                    customdata=d.loc[~mia, "squadra"], showlegend=False,
                    hovertemplate=f"%{{customdata}}<br>{nx}: %{{x:.{dx_}f}}{sx_}<br>{ny}: %{{y:.{dy_}f}}{sy_}<extra></extra>")
    fig.add_scatter(x=x[mia], y=y[mia], mode="markers", marker=dict(size=34, color="rgba(42,120,214,0.15)",
                                                                   line=dict(color=BLU, width=2.5)),
                    customdata=d.loc[mia, "squadra"], showlegend=False,
                    hovertemplate=f"%{{customdata}}<br>{nx}: %{{x:.{dx_}f}}{sx_}<br>{ny}: %{{y:.{dy_}f}}{sy_}<extra></extra>")
    lx, ly = 0.075 * (rx[1] - rx[0]), 0.11 * (ry[1] - ry[0])
    for r in d.itertuples():
        uri = loghi.get(r.squadra_id)
        vx_r, vy_r = getattr(r, vx), getattr(r, vy)
        if uri:
            fig.add_layout_image(source=uri, x=vx_r, y=vy_r, xref="x", yref="y", sizex=lx, sizey=ly,
                                 xanchor="center", yanchor="middle", layer="above")
        else:
            fig.add_annotation(x=vx_r, y=vy_r, text=short(r.squadra), showarrow=False,
                               yshift=24 if r.squadra_id == sid else 13,
                               font=dict(size=10, color=BLU if r.squadra_id == sid else TESTO_2))
    fig.add_vline(x=medx, line=dict(color=GRIGIO, width=1.5, dash="dash"), annotation_text="mediana",
                  annotation_position="top", annotation_font=dict(size=10, color=GRIGIO))
    fig.add_hline(y=medy, line=dict(color=GRIGIO, width=1.5, dash="dash"), annotation_text="mediana",
                  annotation_position="right", annotation_font=dict(size=10, color=GRIGIO))
    # descrizione dei quadranti, negli angoli
    angoli = [((True, True), "right", "top"), ((False, True), "left", "top"),
              ((False, False), "left", "bottom"), ((True, False), "right", "bottom")]
    for (ax, ay), xa, ya in angoli:
        # con l'asse invertito, «a destra» vuol dire valori più bassi
        alto_x = ax != inv_x
        alto_y = ay != inv_y
        px = rx[1] if (xa == "right") != inv_x else rx[0]
        py = ry[1] if (ya == "top") != inv_y else ry[0]
        fig.add_annotation(x=px, y=py, text=f"{_lato(vx, alto_x)}<br>{_lato(vy, alto_y)}", showarrow=False,
                           xanchor=xa, yanchor=ya, align=xa, font=dict(size=10.5, color=GRIGIO))
    fig.update_xaxes(title=nx + (" · asse invertito" if inv_x else ""), range=rx[::-1] if inv_x else rx,
                     showgrid=False, zeroline=False, ticksuffix=sx_)
    fig.update_yaxes(title=ny + (" · asse invertito" if inv_y else ""), range=ry[::-1] if inv_y else ry,
                     showgrid=False, zeroline=False, ticksuffix=sy_)
    fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), font=dict(color=TESTO))
    return fig


def render(a: App, sid: int):
    pr = a.profile
    if pr is None or pr.empty or sid not in set(pr["squadra_id"]):
        return
    camp = pr.loc[pr["squadra_id"] == sid, "campionato_id"].iloc[0]
    p = dati(pr, camp)
    if len(p) < 4:
        return
    section("La squadra nel campionato", "due voci a confronto con tutte le squadre", key="quadranti")
    titoli = [t for t, _, _ in PRESET] + [PERSONALIZZATO]
    c1, c2, c3 = st.columns([2, 2, 2])
    scelta = c1.selectbox("Confronto", titoli, key=f"quad_preset_{sid}")
    if scelta == PERSONALIZZATO:
        voci = list(VOCI)
        vx = c2.selectbox("Asse orizzontale", voci, index=voci.index("ortg"), format_func=lambda v: VOCI[v][0],
                          key=f"quad_x_{sid}")
        vy = c3.selectbox("Asse verticale", [v for v in voci if v != vx], format_func=lambda v: VOCI[v][0],
                          key=f"quad_y_{sid}")
    else:
        _, vx, vy = next(x for x in PRESET if x[0] == scelta)
    fig = figura(p, sid, vx, vy, loghi_piccoli(tuple(int(s) for s in p["squadra_id"])))
    if fig is None:
        note_html("Dati insufficienti per questo confronto.")
        return
    plot(fig, 560)
    me = p.set_index("squadra_id").loc[sid]
    n = len(p)

    def pos(v):
        meglio = VOCI[v][2]
        r = p[v].rank(ascending=meglio is False, method="min")[p["squadra_id"] == sid].iloc[0]
        return f"{int(r)}ª su {n}" if meglio is not None else f"{int(p[v].rank(ascending=False, method='min')[p['squadra_id'] == sid].iloc[0])}ª per valore su {n}"
    fx = f"{me[vx]:.{VOCI[vx][3]}f}{VOCI[vx][4]}".replace(".", ",")
    fy = f"{me[vy]:.{VOCI[vy][3]}f}{VOCI[vy][4]}".replace(".", ",")
    note_html(f"{short(me['squadra'])} (cerchiata in blu): {VOCI[vx][0]} {fx}, {pos(vx)}; {VOCI[vy][0]} {fy}, "
              f"{pos(vy)}. Le linee tratteggiate sono le mediane del campionato. Le voci in cui un valore più "
              "basso è meglio hanno l'asse invertito: in alto e a destra c'è sempre il «meglio». Stagione "
              "intera, tutte le partite.")
