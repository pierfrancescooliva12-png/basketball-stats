"""La pagina Partite a riquadri: una partita alla volta.

In testa la partita scelta e i numeri chiave delle due squadre; sotto, i riquadri essenziali (andamento e
box score). Le altre analisi (momenti decisivi, mappa di tiro, quarto per quarto, punti attesi, quintetti,
rotazioni) si aggiungono da «Aggiungi un riquadro» e restano salvate per ogni utente. Qui non ci sono filtri
sul campione: la pagina riguarda una sola partita.
"""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import analysis as A
from basket import config

from . import riquadri as RQ
from .riquadri import Riquadro
from .stato import App, partite_df
from .ui import (
    COURT_SVG,
    GRIGIO,
    TESTO,
    esc,
    kpis,
    note_html,
    plot,
    section,
    short_coppia,
    show,
)

PAGINA = "partita"
BASE, ANALISI, TIRO, ROT = "Partita", "Analisi della partita", "Tiro", "Rotazioni"


class Cx:
    """Quello che la pagina passa ai suoi riquadri: la partita e le due squadre."""

    def __init__(self, a: App, pid: str, row):
        self.a, self.pid, self.row = a, pid, row
        self.casa_id, self.ospite_id = int(row["squadra_casa_id"]), int(row["squadra_ospite_id"])
        self.casa, self.ospite = row["casa"], row["ospite"]
        # le analisi «dal punto di vista di una squadra»: quella del club se gioca, altrimenti la squadra di casa
        mia = a.utente.get("squadra_id")
        self.sid, self.avv = (self.ospite_id, self.casa_id) if mia == self.ospite_id else (self.casa_id, self.ospite_id)
        self.nome, self.avversario = short_coppia(*((self.ospite, self.casa) if self.sid == self.ospite_id
                                                    else (self.casa, self.ospite)))
        self._ev = None

    @property
    def ev(self):
        """La cronaca della partita, un punto per ogni secondo (vuota se non c'è)."""
        if self._ev is None:
            ev = self.a.ctx.ev
            if ev is None or ev.empty or self.pid not in set(ev["partita_id"]):
                self._ev = False
            else:
                self._ev = ev[ev["partita_id"] == self.pid].groupby("secondi", as_index=False).last()
        return None if self._ev is False else self._ev


# ------------------------------------------------------------------ testata e numeri chiave

def _giorno(data) -> str:
    """La data come si scrive in Italia (in inglese la gira la traduzione)."""
    try:
        return pd.Timestamp(data).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return str(data or "")


def _scelta(a: App):
    """Il menu della partita e la riga scelta (None se non ce ne sono)."""
    camp = a.camp
    partite = partite_df(a.mtime, a.stagione, camp if camp in config.LEGHE else None)
    pc = partite[partite["campionato_id"] == camp].sort_values(["giornata", "data"], ascending=False)
    if a.sq is not None:
        pc = pc[(pc["squadra_casa_id"] == a.sq) | (pc["squadra_ospite_id"] == a.sq)]
    labels = {r.partita_id: f"G{r.giornata} · {_giorno(r.data)} · {r.casa} {r.punti_casa}-"
                            f"{r.punti_ospite} {r.ospite}" for r in pc.itertuples()}
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    pid = sx.selectbox("Partita", list(labels), format_func=labels.get)
    if not pid:
        return None, None, dx
    return pid, pc[pc["partita_id"] == pid].iloc[0], dx


def _testata(cx: Cx):
    row = cx.row
    parz = json.loads(row["parziali"] or "[]")
    quarti = " · ".join((f"Q{p['periodo']}" if p["periodo"] <= 4 else "OT")
                        + f" {p['casa']}-{p['ospite']}" for p in parz)
    st.markdown(
        f'<div class="hero rq-hero" style="padding:16px 20px">{COURT_SVG}<div class="eyebrow">'
        f'{row["giornata"]}ª giornata · {esc(_giorno(row["data"]))} · {esc(row["palazzetto"] or "")}'
        f'</div><div class="title" style="font-size:1.9rem">{esc(row["casa"])} '
        f'<span style="color:var(--accent)">{row["punti_casa"]}–{row["punti_ospite"]}</span> '
        f'{esc(row["ospite"])}</div><div class="meta">{esc(quarti)} · '
        f'<a href="{esc(row["url"])}" style="color:var(--text-2)">box score ufficiale</a>'
        '</div></div>', unsafe_allow_html=True)


def _numeri(cx: Cx):
    bs = cx.a.ctx.bs_tutte
    tr = A.team_ratings(bs[bs["partita_id"] == cx.pid].copy()).set_index("squadra_id")
    if not tr["affidabile"].all():
        st.warning("Box score ufficiale incompleto (tiri tentati, rimbalzi o perse non "
                   "registrati del tutto): partita esclusa da percentuali e metriche avanzate.")
        return
    h, o = tr.loc[cx.casa_id], tr.loc[cx.ospite_id]
    with st.container(key="rq_numeri_p"), st.container(key="rq_numeri"):
        kpis([
            ("Possessi", f"{h['possessi']:.0f}", "stima per squadra"),
            ("ORtg", f"{h['ortg']:.0f} / {o['ortg']:.0f}", "casa / ospite"),
            ("eFG%", f"{h['efg_pct']:.0f} / {o['efg_pct']:.0f}", "casa / ospite"),
            ("Palle perse", f"{h['tov_pct']:.0f}% / {o['tov_pct']:.0f}%",
             f"% delle azioni · {h['perse']:.0f} / {o['perse']:.0f} perse"),
            ("Rimb. offensivi", f"{h['orb_pct']:.0f}% / {o['orb_pct']:.0f}%",
             f"% presi · {h['rimb_off']:.0f} / {o['rimb_off']:.0f} rimbalzi"),
        ])


# ------------------------------------------------------------------ riquadri

def riquadro_andamento(cx: Cx):
    e = cx.ev
    section("Andamento della partita", "vantaggio della squadra di casa, minuto per minuto")
    margin = e["punti_casa"] - e["punti_ospite"]
    x = e["secondi"] / 60
    fig = go.Figure()
    fig.add_scatter(x=x, y=margin.where(margin >= 0, 0), mode="lines", line={"width": 0, "shape": "hv"},
                    fill="tozeroy", fillcolor="rgba(57,135,229,0.35)", hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=x, y=margin.where(margin <= 0, 0), mode="lines", line={"width": 0, "shape": "hv"},
                    fill="tozeroy", fillcolor="rgba(217,89,38,0.35)", hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=x, y=margin, mode="lines", line={"color": TESTO, "width": 1.5, "shape": "hv"},
                    customdata=e[["punti_casa", "punti_ospite"]].values, showlegend=False,
                    hovertemplate="%{x:.1f}' · %{customdata[0]}-%{customdata[1]}<extra></extra>")
    for q in range(1, int(e["periodo"].max())):
        fig.add_vline(x=10 * q if q <= 4 else 40 + 5 * (q - 4), line={"color": GRIGIO, "dash": "dot", "width": 1})
    fig.add_hline(y=0, line={"color": GRIGIO, "width": 1})
    fig.update_xaxes(title="minuto", showgrid=False)
    fig.update_yaxes(title="vantaggio casa")
    plot(fig, 340)


_COLONNE_BOX = {"numero": "#", "giocatore": "Giocatore", "quintetto": "Q", "minuti": "Min",
                "punti": "Pt", "t2m": "2PM", "t2a": "2PA", "t3m": "3PM", "t3a": "3PA",
                "tlm": "TLM", "tla": "TLA", "rimb_off": "RO", "rimb_dif": "RD",
                "rimb_tot": "RT", "assist": "Ass", "perse": "Perse", "recuperate": "Rec",
                "stoppate": "Stop", "falli_commessi": "F", "valutazione": "Val",
                "game_score": "GmSc"}


def _box(cx: Cx, team_id: int, nome: str, dove: str):
    section(nome, f"box score · {dove}")
    bg = cx.a.ctx.bg_tutti
    b = bg[(bg["partita_id"] == cx.pid) & (bg["squadra_id"] == team_id)].copy()
    b["game_score"] = A.game_score(b)
    b = b[list(_COLONNE_BOX)].rename(columns=_COLONNE_BOX)
    b["Q"] = b["Q"].map({1: "★", 0: ""})
    show(b)


def _momenti(cx: Cx):
    from . import leverage_ui
    leverage_ui.partita(cx.a, cx.pid, cx.casa, cx.ospite)


def _ha_momenti(cx: Cx) -> bool:
    sw = cx.a.ctx.leverage_eventi
    return cx.ev is not None and not sw.empty and cx.pid in set(sw["partita_id"])


def _mappa(cx: Cx):
    from . import tiri_ui
    tiri_ui.render_partita(cx.a, cx.pid)


def _ha_mappa(cx: Cx) -> bool:
    from . import tiri_ui
    if cx.ev is None:
        return False
    t = tiri_ui.tiri_stagione(cx.a)
    return not t.empty and cx.pid in set(t["partita_id"])


def _avanzata(nome_fn: str):
    """Un pezzo delle statistiche avanzate della partita (le stesse del report post-partita)."""
    def disegna(cx: Cx):
        from . import partita_avanzata_ui as PAU
        getattr(PAU, nome_fn)(cx.a, cx.sid, cx.avv, cx.pid, cx.nome, cx.avversario)
    return disegna


def _due_squadre(nome_fn: str, con_nome: bool):
    def disegna(cx: Cx):
        from . import partita_avanzata_ui as PAU
        fn = getattr(PAU, nome_fn)
        for s, n in ((cx.sid, cx.nome), (cx.avv, cx.avversario)):
            st.markdown(f"**{esc(n)}**")
            if con_nome:
                fn(cx.a, s, cx.pid, n)
            else:
                fn(cx.a, s, cx.pid)
    return disegna


def _ha_fasce(cx: Cx) -> bool:
    from basket import mappa_tiro as MT
    return cx.ev is not None and len(MT.partita(cx.a.ctx, cx.pid)) >= 20


def _per_tipo(cx: Cx):
    from basket import azioni as AZ

    from . import partita_avanzata_ui as PAU
    e = AZ.partita(cx.a.ctx, cx.pid)
    if e.empty:
        note_html("Cronaca dettagliata non disponibile per questa partita.")
        return
    PAU._per_tipo(e, cx.sid, cx.avv, cx.nome, cx.avversario)


def _ha_tipi(cx: Cx) -> bool:
    from basket import azioni as AZ
    return cx.ev is not None and not AZ.partita(cx.a.ctx, cx.pid).empty


def _rotazione(casa: bool):
    def disegna(cx: Cx):
        from . import rotazioni_ui as RU
        sid, avv = (cx.casa_id, cx.ospite_id) if casa else (cx.ospite_id, cx.casa_id)
        nome, avversario = short_coppia(*((cx.casa, cx.ospite) if casa else (cx.ospite, cx.casa)))
        st.markdown(f"**{esc(nome)}**")
        RU.mostra_partita(cx.a.ctx, sid, avv, cx.pid, nome, avversario)
    return disegna


def _cron(cx: Cx) -> bool:
    return cx.ev is not None


CATALOGO: list[Riquadro] = [
    Riquadro("andamento", "Andamento della partita", riquadro_andamento, 6, BASE, base=True, serve=_cron),
    Riquadro("box_casa", "Box score · squadra di casa", lambda cx: _box(cx, cx.casa_id, cx.casa, "in casa"),
             6, BASE, base=True),
    Riquadro("box_ospite", "Box score · squadra ospite",
             lambda cx: _box(cx, cx.ospite_id, cx.ospite, "in trasferta"), 6, BASE, base=True),
    Riquadro("momenti", "Probabilità di vittoria e momenti decisivi", _momenti, 6, ANALISI, serve=_ha_momenti),
    Riquadro("quarti", "Quarto per quarto", _avanzata("_quarti"), 6, ANALISI, titolo_proprio=False,
             nota="possessi, ritmo, rating e Four Factors per periodo", serve=_cron),
    Riquadro("attesi", "Punti reali e attesi", _avanzata("_attesi"), 6, ANALISI, titolo_proprio=False,
             nota="quanto ha reso ogni situazione rispetto alla media del campionato", serve=_cron),
    Riquadro("box_avanzato", "Box score avanzato", _due_squadre("_box", False), 6, ANALISI, titolo_proprio=False,
             nota="possessi usati, USG%, TS% e rating della squadra quando gioca", serve=_cron),
    Riquadro("quintetti", "Quintetti della partita", _due_squadre("_quintetti", True), 6, ANALISI,
             titolo_proprio=False, nota="minuti, punti fatti e subiti, +/- di ogni quintetto", serve=_cron),
    Riquadro("mappa", "Mappa di tiro della partita", _mappa, 6, TIRO, serve=_ha_mappa),
    Riquadro("fasce", "Mappa di tiro a fasce", _avanzata("_mappa"), 6, TIRO, titolo_proprio=False,
             nota="le due squadre, fascia per fascia", serve=_ha_fasce),
    Riquadro("tipi", "Tiri e perse per tipo", _per_tipo, 6, TIRO, titolo_proprio=False,
             nota="tipo di tiro, assistiti, palle perse e falli", serve=_ha_tipi),
    Riquadro("rot_casa", "Rotazione · squadra di casa", _rotazione(True), 6, ROT, titolo_proprio=False,
             nota="chi giocava minuto per minuto e +/- di ogni turno", serve=_cron),
    Riquadro("rot_ospite", "Rotazione · squadra ospite", _rotazione(False), 6, ROT, titolo_proprio=False,
             nota="chi giocava minuto per minuto e +/- di ogni turno", serve=_cron),
]


def render(a: App):
    pid, row, dx = _scelta(a)
    if pid is None:
        note_html("Nessuna partita giocata con questi filtri.")
        return
    cx = Cx(a, pid, row)
    with dx, st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
        stream = row.get("stream_url")
        if config.LINK_LNP_PASS and isinstance(stream, str) and stream:
            st.link_button("▶ Guarda la partita su LNP Pass", stream)
        RQ.personalizza(a, PAGINA, CATALOGO, cx)
    _testata(cx)
    _numeri(cx)
    RQ.griglia(a, PAGINA, CATALOGO, cx)
