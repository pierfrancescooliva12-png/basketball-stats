"""Post-partita sulla piattaforma: statistiche per quarto, punti reali e attesi, box score avanzato e
quintetti della partita."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import partita_avanzata as PA
from basket.grafici_pdf import dati_andamento

from .ui import BLU, GRIGIO, TESTO, note_html, plot, show

AVV_LINEA = "#8a8578"


def _quarti(a, sid, avv, pid, nome, avversario):
    q = PA.per_quarto(a.ctx, sid, pid)
    if q.empty:
        note_html("Cronaca non disponibile per questa partita.")
        return
    q = q.assign(Periodo=q["periodo"].map(lambda p: f"{p}° quarto" if p <= 4 else f"Supp. {p - 4}"),
                 Squadra=q["squadra_id"].map({sid: nome, avv: avversario}))
    show(q[["Periodo", "Squadra", "punti", "possessi", "ritmo", "ortg", "ts_pct", "orb_pct", "tov_pct", "ltov_pct",
            "ft_rate"]].rename(columns={"punti": "Punti", "possessi": "Possessi", "ritmo": "Ritmo",
                                        "ortg": "Off rtg", "ts_pct": "TS%", "orb_pct": "OREB%", "tov_pct": "TOV%",
                                        "ltov_pct": "Perse recuperate %", "ft_rate": "FT rate"}), voci=[])
    note_html("Ritmo: possessi riportati a 40 minuti. Perse recuperate %: palle perse rubate dagli avversari ogni "
              "100 possessi (perse «vive»). FT rate: liberi tentati per tiro dal campo. Dalla cronaca.")


def _attesi(a, sid, avv, pid, nome, avversario):
    t, s = PA.attesi(a.ctx, sid, pid)
    if t.empty:
        note_html("Cronaca non disponibile per questa partita.")
        return
    _, periodi = dati_andamento(a.ctx, sid, pid)
    fine = (2400 + 300 * max(0, periodi - 4)) / 60
    fig = go.Figure()
    fig.add_hrect(y0=0, y1=1e3, fillcolor="rgba(42,120,214,0.06)", line_width=0)
    fig.add_hrect(y0=-1e3, y1=0, fillcolor="rgba(217,89,38,0.06)", line_width=0)
    picco = 4.0
    for squadra, n, colore in ((sid, nome, BLU), (avv, avversario, AVV_LINEA)):
        x = s[s["squadra_id"] == squadra]
        d = (x["reali"] - x["attesi"]).tolist()
        picco = max([picco] + [abs(v) for v in d])
        xs = [0] + (x["secondi"] / 60).tolist() + [fine]
        ys = [0] + d + [d[-1] if d else 0]
        fig.add_scatter(x=xs, y=ys, mode="lines", name=f"{n}: punti reali − attesi",
                        line=dict(color=colore, width=2.5, shape="hv"),
                        hovertemplate=f"{n}: %{{y:+.1f}} punti sugli attesi al minuto %{{x:.1f}}<extra></extra>")
    fig.add_hline(y=0, line=dict(color=TESTO, width=1))
    for q in range(10, int(fine), 10):
        fig.add_vline(x=q, line=dict(color=GRIGIO, width=1))
    fig.update_xaxes(title="Minuto", showgrid=False, range=[0, fine])
    fig.update_yaxes(title="Punti sopra / sotto gli attesi", range=[-picco * 1.15, picco * 1.15], zeroline=False)
    fig.update_layout(legend=dict(orientation="h", y=1.12, font=dict(color=TESTO)))
    note_html("Sopra lo zero la squadra sta segnando più degli attesi (la media del campionato con le stesse "
              "occasioni), sotto meno. Dove la linea sale la squadra sta rendendo meglio della media.")
    plot(fig, 380)
    v = t.rename(columns={"situazione": "Situazione", "azioni": f"Azioni {nome}", "attesi": f"Attesi {nome}",
                          "reali": f"Reali {nome}", "diff": f"Diff. {nome}", "opp_azioni": f"Azioni {avversario}",
                          "opp_attesi": f"Attesi {avversario}", "opp_reali": f"Reali {avversario}",
                          "opp_diff": f"Diff. {avversario}"})
    show(v[[c for c in v.columns if c not in ("chiave", "ppp_lega", "opp_ppp_lega")]],
         colori={f"Diff. {nome}": True, f"Diff. {avversario}": True}, voci=[])
    note_html("Attesi: le azioni giocate in ogni situazione per i punti che le squadre del campionato segnano in "
              "media in quella situazione. Reali sopra gli attesi: resa migliore della media con le stesse "
              "occasioni.")


def _box(a, sid, pid):
    b = PA.box_avanzato(a.ctx, sid, pid)
    if b.empty:
        return
    show(b.drop(columns=["giocatore_id"]).rename(columns={
        "giocatore": "Giocatore", "minuti": "Min", "punti": "Punti", "poss_usati": "Possessi usati",
        "ppp": "Punti per possesso", "usg_pct": "USG%", "ts_pct": "TS%", "efg_pct": "eFG%", "tov_pct": "TOV%",
        "ast_pct": "AST%", "orb_pct": "OREB%", "drb_pct": "DREB%", "stl_pct": "Recuperi %",
        "blk_pct": "Stoppate %", "ortg_on": "Off rtg in campo", "drtg_on": "Def rtg in campo",
        "net_on": "Net in campo"}), colori={"Net in campo": True}, voci=[])


def _quintetti(a, sid, pid, nome):
    q, esclusi = PA.quintetti_analizzati(a.ctx, sid, pid)
    if q.empty:
        if esclusi:
            note_html(esclusi)
        return
    q = q.assign(punti=lambda d: d["punti_fatti"].astype(str) + "-" + d["punti_subiti"].astype(str),
                 da2=lambda d: d["t2m"].astype(str) + "/" + d["t2a"].astype(str),
                 da3=lambda d: d["t3m"].astype(str) + "/" + d["t3a"].astype(str),
                 liberi=lambda d: d["tlm"].astype(str) + "/" + d["tla"].astype(str))
    show(q[["giocatori", "minuti", "punti", "piu_meno", "da2", "da3", "liberi", "rimb_off", "rimb_dif", "assist", "perse",
            "recuperi", "stoppate", "possessi", "ortg", "drtg", "net", "efg_pct", "ts_pct", "tov_pct", "orb_pct",
            "drb_pct", "stop3"]].rename(columns={
        "giocatori": "Quintetto", "minuti": "Min", "punti": "Punti", "piu_meno": "+/-", "da2": "Da 2", "da3": "Da 3", "liberi": "Liberi",
        "rimb_off": "Rimb. off", "rimb_dif": "Rimb. dif", "assist": "Assist", "perse": "Perse", "recuperi": "Recuperi",
        "stoppate": "Stoppate", "possessi": "Possessi", "ortg": "Off rtg", "drtg": "Def rtg", "net": "Net",
        "efg_pct": "eFG%", "ts_pct": "TS%", "tov_pct": "TOV%", "orb_pct": "OREB%", "drb_pct": "DREB%",
        "stop3": "Stop ×3"}), colori={"+/-": True, "Net": True}, voci=[])
    note_html(f"I quintetti con almeno un minuto in campo. {esclusi + ' ' if esclusi else ''}Stop ×3: tre difese di fila senza subire punti (in tutta la partita "
              f"{nome} {PA.stop_totali(a.ctx, sid, pid)}). Con pochi possessi i valori oscillano molto.")


def _mappa(a, sid, avv, pid, nome, avversario):
    from basket import mappa_tiro as MT
    from basket.report_pdf import _fonts
    t = MT.partita(a.ctx, pid)
    _, lega = MT.stagione(a.ctx, sid)
    _fonts()
    c1, c2 = st.columns(2)
    for col, s, n in ((c1, sid, nome), (c2, avv, avversario)):
        ts = t[t["squadra_id"] == s]
        col.markdown(MT.svg(MT.campo(300, MT.per_fascia(ts, lega), punti=ts, min_tiri=1,
                                     titolo=f"{n} · {int(ts['segnato'].sum())}/{len(ts)}")), unsafe_allow_html=True)
        col.markdown(MT.svg(MT.legenda(300)), unsafe_allow_html=True)
    note_html(f"Ogni punto è un tiro dal campo: pieno se segnato, vuoto se sbagliato. {MT.NOTA_FASCE} Il colore "
              "confronta la % della partita con la media del campionato nella stessa fascia (blu meglio, arancio "
              "peggio, grigio senza tiri): con pochi tiri per fascia il colore oscilla molto.")


def _per_tipo(e, sid, avv, nome, avversario):
    from basket import azioni as AZ
    t = e[e["tipo"].isin(AZ.TIRI_CAMPO)]
    righe = []
    for k, tipo in AZ.TIPI_TIRO:
        x, y = t[(t["tipo_tiro"] == k) & (t["squadra_id"] == sid)], t[(t["tipo_tiro"] == k) & (t["squadra_id"] == avv)]
        if len(x) or len(y):
            righe.append({"Tipo di tiro": tipo, f"{nome} segnati": int(x["segnato"].sum()), f"{nome} tiri": len(x),
                          f"{nome} assistiti": int(x["assistito"].sum()),
                          f"{avversario} segnati": int(y["segnato"].sum()), f"{avversario} tiri": len(y),
                          f"{avversario} assistiti": int(y["assistito"].sum())})
    show(pd.DataFrame(righe), voci=[])
    p = e[e["tipo"] == "persa"]
    righe = []
    for k, tipo in AZ.TIPI_PERSA:
        x, y = p[(p["tipo_persa"] == k) & (p["squadra_id"] == sid)], p[(p["tipo_persa"] == k) & (p["squadra_id"] == avv)]
        if len(x) or len(y):
            righe.append({"Palla persa": tipo, f"{nome}": len(x), f"{nome} recuperate dagli avversari":
                          int(x["rubata_da"].notna().sum()), f"{avversario}": len(y),
                          f"{avversario} recuperate dagli avversari": int(y["rubata_da"].notna().sum())})
    if righe:
        show(pd.DataFrame(righe), voci=[])
    note_html("Tipo di tiro e di palla persa come li registra la cronaca. Assistiti: canestri arrivati da un assist.")


def render(a, sid: int, avv: int, pid: str, nome: str, avversario: str):
    from basket import azioni as AZ
    from basket import mappa_tiro as MT
    extra = []
    if len(MT.partita(a.ctx, pid)) >= 20:
        extra.append(("Mappa di tiro", lambda: _mappa(a, sid, avv, pid, nome, avversario)))
    e = AZ.partita(a.ctx, pid)
    if not e.empty:
        extra.append(("Tiri e perse per tipo", lambda: _per_tipo(e, sid, avv, nome, avversario)))
    schede = st.tabs(["Quarto per quarto", "Punti reali e attesi", "Box score avanzato", "Quintetti"]
                     + [t for t, _ in extra])
    t1, t2, t3, t4 = schede[:4]
    for scheda, (_, fn) in zip(schede[4:], extra):
        with scheda:
            fn()
    with t1:
        _quarti(a, sid, avv, pid, nome, avversario)
    with t2:
        _attesi(a, sid, avv, pid, nome, avversario)
    with t3:
        for s, n in ((sid, nome), (avv, avversario)):
            st.markdown(f"**{n}**")
            _box(a, s, pid)
    with t4:
        for s, n in ((sid, nome), (avv, avversario)):
            st.markdown(f"**{n}**")
            _quintetti(a, s, pid, n)



