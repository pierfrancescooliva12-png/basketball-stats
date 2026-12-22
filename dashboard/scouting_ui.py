"""La pagina Scouting a riquadri: testata con i report, filtri, cinque numeri chiave e i riquadri scelti
dallo staff (dashboard/riquadri.py). La vista essenziale sta in una schermata; tutte le altre analisi
dello scouting si aggiungono come riquadri e restano in pagina."""

import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import approfondimenti as X
from basket import config, lingua, scouting
from basket import pbp as P
from basket import nazionale as NZ
from basket import spaccato as S
from basket.glossario import G
from basket.nomi import nome_breve

from . import analisi, nuove, schede
from . import riquadri as RQ
from . import spaccato_ui as SU
from .riquadri import Riquadro
from .stato import App, cache_ctx, report
from .ui import (
    ARANCIO,
    BLU,
    COURT_SVG,
    GRIGIO,
    TESTO,
    badge_conf,
    documento,
    esc,
    figura_rotazione,
    it,
    kpis,
    note_html,
    num,
    pills,
    plot,
    posizioni_nazionali,
    section,
    short,
    show,
)

PAGINA = "scouting"


class Cx:
    """Quello che la pagina passa ai suoi riquadri: squadra, report, campione dei filtri e spaccato."""

    def __init__(self, a: App, sq: int, r, pf, n: S.Campione):
        self.a, self.sq, self.r, self.pf, self.n = a, sq, r, pf, n
        self.nome = short(r.squadra)
        self.base = SU.base(a.ctx, a.mtime, a.stagione, sq, n)
        self._d = None
        self._cronaca = None

    @property
    def d(self) -> dict:
        """Lo spaccato completo (anche la parte dalla cronaca): calcolato solo se un riquadro lo chiede."""
        if self._d is None:
            self._d = SU.dati(self.a.ctx, self.a.mtime, self.a.stagione, self.sq, self.n)
        return self._d

    @property
    def cronaca(self) -> bool:
        if self._cronaca is None:
            cov = self.a.ctx.copertura
            row = cov[cov["campionato_id"] == self.a.camp]
            self._cronaca = bool(not row.empty and row["con_cronaca"].iloc[0])
        return self._cronaca

    @property
    def partite(self) -> pd.DataFrame:
        """Le partite della squadra nel campione, dalla più recente."""
        bs = self.a.ctx.bs
        mie = bs[bs["squadra_id"] == self.sq]
        pids = S.partite_campione(mie, self.n)["partita_id"]
        return mie[mie["partita_id"].isin(set(pids))].sort_values(["data", "partita_id"], ascending=False)


def cx_filtrato(a: App, sq: int, n) -> Cx:
    """Il contesto dei riquadri con la squadra ricalcolata sulle sole partite dei filtri (le altre squadre
    restano con tutta la stagione): serve ai riquadri che non gestiscono i filtri da sé."""
    from .stato import app_campione, report_del_contesto
    a2 = app_campione(a, sq, n)
    pf = a2.profile[a2.profile["squadra_id"] == sq].iloc[0]
    return Cx(a2, sq, report_del_contesto(a2.ctx, sq), pf, S.Campione())


# ------------------------------------------------------------------ testata e numeri chiave

def _testata(a: App, cx: Cx):
    r, sq = cx.r, cx.sq
    mia = a.utente.get("squadra_id") or st.session_state.get(f"ch_mia_{sq}")
    from basket.report_pdf import slug

    from . import lavagna_ui
    from . import personalizza_ui as PU
    from .nuove import (
        _pdf,
        _pdf_sez,
        _pdf_sintesi,
        _pdf_sintesi_sez,
        note_json,
        situazioni_json,
    )
    from .pagine import prossima_avversaria
    prossima = mia is not None and prossima_avversaria(a) == sq
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    with sx:
        st.markdown(
            f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">'
            f'{"Scouting · prossima avversaria" if prossima else "Scouting"} · {esc(r.campionato)}</div>'
            f'<div class="title">{esc(r.squadra)}</div><div class="meta">Record {esc(r.record)}'
            + (f' · {r.posizione}° posto' if r.posizione else "")
            + (f' · {schede._prossima(r.prossima)}' if r.prossima else "")
            + schede._contro_di_voi(a, sq) + '</div></div>', unsafe_allow_html=True)
    with dx:
        with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
            documento(f"scout_pdf_{sq}_{mia}", "Prepara il report PDF", "⬇ Scarica il report PDF",
                      lambda: _pdf(a.ctx, a.mtime, a.stagione, sq, mia, lavagna_ui.giochi_json(a, sq),
                                   note_json(a, sq), situazioni_json(a, sq), PU.json_salvate(a, "prepartita", sq)),
                      f"scouting_{slug(r.squadra)}.pdf", "application/pdf", primario=True,
                      aiuto="Il report completo per la riunione tecnica")
            RQ.personalizza(a, PAGINA, CATALOGO, cx)
    if a.ctx.aggiunta and a.ctx.aggiunta[0] == sq:
        # avversaria fuori conference (NCAA): tutta la sua stagione
        note_html("Avversaria di un'altra conference: le posizioni sono nella sua conference ("
                  f"{config.conferenza(a.ctx.aggiunta[1])}) e in tutta la lega; grafici e analisi dalla cronaca la "
                  f"confrontano con le squadre della {config.conferenza(a.camp)}.")
    with st.expander("Sintesi in 2 pagine e report su misura"):
        documento(f"scout_sint_{sq}_{mia}", "Prepara la sintesi in 2 pagine (PDF)", "⬇ Scarica la sintesi in 2 pagine",
                  lambda: _pdf_sintesi(a.ctx, a.mtime, a.stagione, sq, mia, PU.json_salvate(a, "sintesi", sq)),
                  f"scouting_sintesi_{slug(r.squadra)}.pdf", "application/pdf")
        PU.editor(a, "prepartita", sq,
                  lambda pj: _pdf_sez(a.ctx, a.mtime, a.stagione, sq, mia, lavagna_ui.giochi_json(a, sq),
                                      note_json(a, sq), situazioni_json(a, sq), pj),
                  f"scouting_{slug(r.squadra)}.pdf", "il report per la riunione tecnica")
        PU.editor(a, "sintesi", sq, lambda pj: _pdf_sintesi_sez(a.ctx, a.mtime, a.stagione, sq, mia, pj),
                  f"scouting_sintesi_{slug(r.squadra)}.pdf", "la sintesi in 2 pagine")


def _numeri(cx: Cx):
    """I cinque numeri chiave sul campione, con la posizione tra le squadre del campionato."""
    t = cx.base["riepilogo"].set_index("squadra_id")
    me = t.loc[cx.sq]

    def pos(col, alto=True):
        p, tot_n = S._posizione(t[col], cx.sq, alto)
        return badge_conf((p, tot_n), cx.base["naz"], col) if p else ""
    with st.container(key="rq_numeri"):
        kpis([("Record", f"{int(me['vinte'])}-{int(me['perse_partite'])}", S.etichetta(cx.n)),
              ("Net rating", num(me["net_rtg"], signed=True), pos("net_rtg")),
              ("Offensive rating", num(me["ortg"]), pos("ortg")),
              ("Defensive rating", num(me["drtg"]), pos("drtg", False)),
              ("Pace", num(me["pace"]), pos("pace") or "possessi per 40'")])


# ------------------------------------------------------------------ riquadri della vista essenziale

def _striscia(a: App, sq: int) -> str:
    """La serie aperta: «3 vittorie di fila», «6 sconfitte di fila» (vuoto con una sola partita)."""
    v = list(a.ctx.bs[a.ctx.bs["squadra_id"] == sq].sort_values(["data", "partita_id"])["vinta"].astype(bool))
    if not v:
        return ""
    k = 1
    while k < len(v) and v[-k - 1] == v[-1]:
        k += 1
    if k < 2:
        return ""
    return f"{k} vittorie di fila" if v[-1] else f"{k} sconfitte di fila"


def _vp(vinta) -> str:
    """V/P (in inglese W/L) di una partita."""
    if lingua.inglese():
        return "W" if vinta else "L"
    return "V" if vinta else "P"


def _riga30(tag: str, testo: str, cls: str = "") -> str:
    return (f'<div class="riga"><span class="tag {cls}">{esc(tag)}</span>'
            f'<span class="x">{esc(it(testo))}</span></div>')


def riquadro_sintesi(cx: Cx):
    """«In 30 secondi»: forma, punti di forza e deboli, ritmo e chi segna, sul campione dei filtri."""
    b = cx.base
    RQ.titolo("In 30 secondi", S.etichetta(cx.n))
    righe = []
    p = cx.partite
    if not p.empty:
        esiti = " ".join(_vp(v) for v in p["vinta"].head(5))
        serie = _striscia(cx.a, cx.sq)
        righe.append(_riga30("Forma", esiti + (f" · {serie}" if serie else "")))
    for f in b["forza"][:2]:
        righe.append(_riga30("Punto di forza", f, "pos"))
    for f in b["deboli"][:2]:
        righe.append(_riga30("Punto debole", f, "neg"))
    g = b["giocatori"]
    if not g.empty:
        top = g.sort_values("Punti", ascending=False).head(3)
        righe.append(_riga30("Chi segna", " · ".join(f"{short_g(n)} {num(v)}" for n, v in
                                                     zip(top["Giocatore"], top["Punti"])) + " · punti a partita"))
    t = b["riepilogo"].set_index("squadra_id")
    if cx.sq in t.index and "t3_rate" in t:
        p3, n3 = S._posizione(t["t3_rate"], cx.sq, True)
        if p3:
            naz3 = NZ.testo(b["naz"], "t3_rate")
            righe.append(_riga30("Tiro da 3", f"{num(t.loc[cx.sq, 't3_rate'], 0)}% dei tiri sono da 3 "
                                              f"({p3}° su {n3} per volume) · " + (f"{naz3} · " if naz3 else "")
                                              + f"{num(t.loc[cx.sq, 't3_pct'])}% di realizzazione"))
    if not righe:
        note_html("Servono qualche partita in più.")
        return
    st.markdown(f'<div class="rq-30">{"".join(righe)}</div>', unsafe_allow_html=True)


def short_g(nome: str) -> str:
    """Cognome (o l'ultima parola del nome) per le righe strette."""
    parti = str(nome).split()
    if not parti:
        return str(nome)
    ultimo = parti[-1]
    return ultimo.capitalize() if ultimo.islower() else ultimo


FF = [("In attacco", ["eFG%", "TOV%", "OREB%", "FT rate"]),
      ("In difesa", ["Opp. eFG%", "Opp. TOV%", "DREB%", "Opp. FT rate"])]


def riquadro_four_factors(cx: Cx):
    """I Four Factors in attacco e in difesa: valore, media del campionato e posizione."""
    prof = cx.base["profilo"] if not cx.base["profilo"].empty else cx.r.profilo
    RQ.titolo("Four Factors", S.etichetta(cx.n), "four_factors")
    testi = scouting.profilo_leggibile(prof).set_index("Metrica")
    naz = cx.base["naz"] if not cx.base["profilo"].empty else None
    out = []
    if naz:                                          # leghe a conference: due posizioni per voce
        out.append('<div class="rq-ff h"><span></span><span></span><span></span>'
                   f'<span class="p">{esc(naz["conference"])}</span><span class="p">{esc(naz["nome"].split()[0])}</span></div>')

    def classe(p, su):
        return "pos" if p <= math.ceil(su / 3) else ("neg" if p > su - math.ceil(su / 3) else "")
    for titolo_blocco, voci in FF:
        out.append(f'<div class="rq-ff-h">{esc(titolo_blocco)}</div>')
        for v in voci:
            if v not in testi.index:
                continue
            pos, tot = (int(x) for x in str(testi.loc[v, "Posizione"]).split("/"))
            cls = classe(pos, tot)
            z = naz["metriche"].get(v) if naz else None
            pieno = 100 * (tot - pos + 1) / tot
            out.append(
                f'<div class="rq-ff" title="{esc(it("media del campionato " + str(testi.loc[v, "Media campionato"])))}">'
                f'<span class="n">{esc(v)}</span><span class="b"><i class="{cls}" style="width:{pieno:.0f}%"></i></span>'
                f'<span class="v">{esc(it(testi.loc[v, "Squadra"]))}</span>'
                f'<span class="p {cls}">{pos}°</span>'
                + (f'<span class="p {classe(z, naz["squadre"]) if z else ""}">{f"{z}°" if z else "–"}</span>' if naz else "")
                + '</div>')
    st.markdown(f'<div class="rq-ffs{" due" if naz else ""}">{"".join(out)}</div>', unsafe_allow_html=True)
    st.markdown('<div class="rq-nota">' + (
        f"Posizione nella conference ({esc(naz['conference'])}, {naz['squadre_conf']} squadre) e in tutta la "
        f"{esc(naz['nome'])} ({naz['squadre']}). " if naz else "")
        + 'Barra piena = 1° posto nel campionato. Tra parentesi il numero a partita.</div>', unsafe_allow_html=True)


def riquadro_giocatori(cx: Cx):
    a = cx.a
    RQ.titolo("Giocatori chiave", f"ordinati per minuti · {S.etichetta(cx.n)}")
    g = cx.base["giocatori"]
    if g.empty:
        note_html("Nessun dato per i giocatori.")
        return
    lega = a.players[(a.players["campionato_id"] == a.camp) & (a.players["minuti_pg"] >= 10)]
    show(g.head(9), progress={"Punti": (0, None)},
         colori={"Punti": True, "TS%": True, "Val": True, "USG%": True},
         rif={"Punti": lega["punti_pg"], "TS%": lega["ts_pct"], "Val": lega["valutazione_pg"],
              "USG%": lega["usg_pct"]})
    from .pagine import pulsante
    pulsante(st, "Tutti i giocatori della squadra", "giocatori", chiave=f"_{cx.sq}", f_sq=cx.sq)


def riquadro_ultime(cx: Cx):
    """Le partite del campione, dalla più recente: esito, avversaria e punteggio."""
    p = cx.partite
    serie = _striscia(cx.a, cx.sq)
    RQ.titolo("Ultime partite", serie or S.etichetta(cx.n))
    if p.empty:
        note_html("Nessuna partita.")
        return
    righe = []
    for x in p.head(6).itertuples():
        data = pd.Timestamp(str(x.data)[:10]).strftime("%d/%m")
        esito = _vp(x.vinta)
        dove = "vs" if x.casa else "@"
        righe.append(f'<div class="riga"><span class="d">{data}</span>'
                     f'<span class="e {"pos" if x.vinta else "neg"}">{esito}</span>'
                     f'<span class="a">{dove} {esc(nome_breve(str(x.avversario)))}</span>'
                     f'<span class="r">{int(x.punti)}-{int(x.punti_subiti)}</span></div>')
    st.markdown(f'<div class="rq-part">{"".join(righe)}</div>', unsafe_allow_html=True)
    st.markdown('<div class="rq-nota">vs = in casa · @ = in trasferta</div>', unsafe_allow_html=True)


@cache_ctx(show_spinner=False, max_entries=48)
def _rotazione(_ctx, mtime: float, stagione: str, sq: int, pids: tuple) -> dict:
    st_p = _ctx.stints
    if st_p is None or st_p.empty:
        return {}
    s = st_p[(st_p["squadra_id"] == sq) & st_p["partita_id"].isin(set(pids))]
    return X.rotazioni(s) if not s.empty else {}


def riquadro_rotazione(cx: Cx):
    """La rotazione minuto per minuto: sulle partite dei filtri, sulle ultime 5 o su una partita."""
    a, sq = cx.a, cx.sq
    RQ.titolo("La rotazione · minuto per minuto", "in quante partite ogni giocatore è in campo in quel minuto",
              "rotazioni")
    st_p = a.ctx.stints
    con_q = set(st_p.loc[st_p["squadra_id"] == sq, "partita_id"]) if st_p is not None and not st_p.empty else set()
    bs = a.ctx.bs
    gare = bs[(bs["squadra_id"] == sq) & bs["partita_id"].isin(con_q)].sort_values(["data", "partita_id"],
                                                                                 ascending=False)
    if gare.empty:
        note_html("Rotazioni non disponibili: servono partite con i quintetti verificati nella cronaca.")
        return
    modi = ["Come i filtri", "Ultime 5", "Una partita"]
    k = f"rq_rot_{sq}"
    if st.session_state.get(k) not in modi:
        st.session_state[k] = modi[0]
    modo = st.segmented_control("Partite della rotazione", modi, key=k, label_visibility="collapsed")
    if modo == "Una partita":
        scelte = {r.partita_id: f"G{r.giornata} · {'V' if r.vinta else 'P'} {int(r.punti)}-{int(r.punti_subiti)} "
                                f"vs {short(r.avversario)}" for r in gare.itertuples()}
        pid = st.selectbox("Partita", list(scelte), format_func=scelte.get, key=f"rq_rot_p_{sq}")
        r = gare.set_index("partita_id").loc[pid]
        from . import rotazioni_ui as RU
        RU.mostra_partita(a.ctx, sq, int(r["avversario_id"]), pid, cx.nome, short(r["avversario"]))
        return
    if modo == "Ultime 5":
        pids = tuple(gare["partita_id"].head(5))
    else:
        pids = tuple(p for p in cx.partite["partita_id"] if p in con_q)
    rot = _rotazione(a.ctx, a.mtime, a.stagione, sq, tuple(sorted(pids))) if pids else {}
    if not rot or rot["griglia"].empty or rot["giocatori"].empty:
        note_html("Nessuna di queste partite ha i quintetti verificati nella cronaca.")
        return
    nomi = a.ctx.nomi_giocatori
    gi = rot["giocatori"].sort_values("secondi", ascending=False)
    gi = gi[gi["minuti_pg"] * gi["partite_giocate"] >= min(20, 4 * len(pids))]
    z = (rot["griglia"].pivot_table(index="giocatore_id", columns="minuto", values="quota", fill_value=0)
         .reindex(index=list(gi["giocatore_id"]), columns=range(40), fill_value=0))
    etich = [nomi.get(x, x) for x in z.index]
    plot(figura_rotazione(z.values, etich), max(280, 28 * len(etich) + 60), key=f"rq_rot_fig_{sq}")
    s = rot["squadre"].iloc[0]
    base = P.name_lineup(str(s["quintetto"]), nomi)
    st.markdown(
        f'<div class="rq-nota">{len(pids)} partite con i quintetti verificati · più il colore è acceso, più spesso '
        f'il giocatore è in campo in quel minuto · primo cambio al minuto {esc(num(s["minuto_primo_cambio"]))} · '
        f'{esc(num(s["giocatori_rotazione"]))} giocatori in rotazione · quintetto base ('
        f'{esc(num(s["quota_quintetto_base"], 0))}% delle partite) · {esc(base)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ gli altri riquadri (le analisi dello scouting)

def _forza_deboli(cx: Cx):
    c1, c2 = st.columns(2)
    with c1:
        section("Punti di forza", S.etichetta(cx.n))
        pills(cx.base["forza"], "pos", "Nessuno marcato (servono più partite)")
    with c2:
        section("Punti deboli", S.etichetta(cx.n))
        pills(cx.base["deboli"], "neg", "Nessuno marcato")


def _altri_numeri(cx: Cx):
    from basket import analysis as A
    pf = cx.pf
    section("Altri numeri della stagione", "punto a punto, vittorie attese, panchina e realizzatori", key=None)
    kpis([("Punto a punto", pf["record_pp"], f"partite con margine ≤ {A.CLOSE_MARGIN}"),
          ("Vittorie vs attese", num(pf["fortuna"], signed=True),
           f"attese (Pythagorean) {num(pf['vinte_attese'])}"),
          ("Punti panchina", f"{pf['quota_punti_panchina']:.0f}%", "sul totale di squadra"),
          ("Top 2 realizzatori", f"{pf['quota_top2']:.0f}%", "dei punti di squadra")])


def _grafico_ff(cx: Cx):
    section("Four Factors · grafico", f"squadra vs media campionato · {S.etichetta(cx.n)}", key="four_factors")
    prof = cx.base["profilo"] if not cx.base["profilo"].empty else cx.r.profilo
    ff = prof[prof["Metrica"].isin(["eFG%", "TOV%", "OREB%", "Opp. eFG%", "Opp. TOV%", "DREB%"])]
    testi = scouting.profilo_leggibile(ff)
    fig = go.Figure()
    fig.add_bar(y=ff["Metrica"], x=ff["Valore"], name=cx.nome, orientation="h",
                marker={"color": BLU, "cornerradius": 4}, customdata=testi["Squadra"],
                hovertemplate="%{y}: %{customdata}<extra></extra>")
    fig.add_bar(y=ff["Metrica"], x=ff["Media campionato"], name="Media", orientation="h",
                marker={"color": GRIGIO, "cornerradius": 4}, customdata=testi["Media campionato"],
                hovertemplate="%{y}: %{customdata}<extra>media</extra>")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    plot(fig, 360, barmode="group", bargap=0.3, bargroupgap=0.08)


def _quarti(cx: Cx):
    section("Quarto per quarto", f"punti medi fatti − subiti · {S.etichetta(cx.n)}")
    per = cx.base["periodi"]
    if per.empty:
        note_html("Punteggi per quarto non disponibili per queste partite.")
        return
    fig = go.Figure(go.Bar(
        x=per["Periodo"], y=per["Diff"],
        marker={"color": [BLU if v >= 0 else ARANCIO for v in per["Diff"]], "cornerradius": 4},
        text=[f"{v:+.1f}" for v in per["Diff"]], textposition="outside",
        textfont={"color": TESTO}, customdata=per[["Fatti", "Subiti"]].values,
        hovertemplate="%{x}: %{customdata[0]:.1f} fatti, %{customdata[1]:.1f} subiti<extra></extra>"))
    fig.add_hline(y=0, line={"color": GRIGIO, "width": 1})
    lim = max(3.0, float(per["Diff"].abs().max()) * 1.35) if len(per) else 3.0
    fig.update_yaxes(range=[-lim, lim])
    plot(fig, 360, bargap=0.45)


def _tutti_i_giocatori(cx: Cx):
    a = cx.a
    section("Tutti i giocatori", f"ordinati per minuti · {S.etichetta(cx.n)}", key=None)
    lega = a.players[(a.players["campionato_id"] == a.camp) & (a.players["minuti_pg"] >= 10)]
    show(cx.base["giocatori"], progress={"Punti": (0, None)},
         colori={"Punti": True, "TS%": True, "Val": True, "USG%": True},
         rif={"Punti": lega["punti_pg"], "TS%": lega["ts_pct"], "Val": lega["valutazione_pg"],
              "USG%": lega["usg_pct"]})


def _figurine(cx: Cx):
    from . import figurine_ui
    from .stato import tema_squadra
    figurine_ui.render(cx.a, cx.sq, "I giocatori in figurine", "rotazione per minuti · confronto con il ruolo",
                       tema_squadra(cx.sq, cx.r.squadra))


def _chiavi(cx: Cx):
    from . import chiavi_ui
    chiavi_ui.render(cx.a, cx.sq)


def _giochi(cx: Cx):
    from . import lavagna_ui
    lavagna_ui.render_avversaria(cx.a, cx.sq)


def _situazioni(cx: Cx):
    from . import situazioni_ui
    situazioni_ui.render(cx.a, cx.sq, nome=cx.r.squadra)


def _ultime_stagione(cx: Cx):
    from . import ultime_ui
    ultime_ui.squadra(cx.a, cx.sq)


def _ultime5(cx: Cx):
    section("Ultime 5 partite · tabellino", "risultato e numeri principali", key=None)
    show(cx.r.ultime)


def _casa_trasferta(cx: Cx):
    section("Casa / trasferta")
    show(cx.r.casa_trasferta)


def _profilo_completo(cx: Cx):
    r = cx.r
    section("Profilo completo", "posizione nel campionato per ogni metrica")
    show(scouting.profilo_leggibile(r.profilo),
         voci=[G[k] for k in ("ortg", "drtg", "net_rtg", "pace", "four_factors", "efg", "tov", "orb", "drb",
                              "ft_rate", "ast_ratio")])
    st.download_button("⬇ Scarica report (Markdown)", scouting.to_markdown(r),
                       file_name=f"scouting_{r.squadra}.md", mime="text/markdown")


def _cron(cx: Cx) -> bool:
    return cx.cronaca


def _nazionale(cx: Cx) -> bool:
    return bool(config.lega(cx.a.camp))


def _coppa(cx: Cx) -> bool:
    from basket import competizioni
    try:
        return bool(competizioni.collegate(cx.a.ctx.profile.drop_duplicates("squadra_id"), cx.sq))
    except Exception:  # noqa: BLE001
        return True


SQ, GI, QR, GIOCO, PREP = "Squadra", "Giocatori", "Quintetti e rotazioni", "Gioco (dalla cronaca)", "Preparazione"

CATALOGO: list[Riquadro] = [
    # vista essenziale
    Riquadro("sintesi", "In 30 secondi", riquadro_sintesi, 4, SQ, True, True, titolo_proprio=True),
    Riquadro("four_factors", "Four Factors", riquadro_four_factors, 2, SQ, True, True),
    Riquadro("giocatori", "Giocatori chiave", riquadro_giocatori, 4, GI, True, True),
    Riquadro("ultime", "Ultime partite", riquadro_ultime, 2, SQ, True, True),
    Riquadro("rotazione", "La rotazione · minuto per minuto", riquadro_rotazione, 6, QR, True, True, serve=_cron),
    # squadra
    Riquadro("dove", "Dove spiccano", lambda cx: SU.dove_spiccano(cx.d, cx.n), 6, SQ, True, serve=_cron),
    Riquadro("momenti", "Momenti della partita", lambda cx: SU.tabella_momenti(cx.d, cx.n), 6, SQ, True,
             serve=_cron),
    Riquadro("forza_deboli", "Punti di forza e punti deboli", _forza_deboli, 6, SQ, True),
    Riquadro("ff_grafico", "Four Factors · grafico", _grafico_ff, 3, SQ, True),
    Riquadro("quarti", "Quarto per quarto", _quarti, 3, SQ, True),
    Riquadro("ultime_stagione", "Le ultime partite rispetto alla stagione", _ultime_stagione, 6, SQ, stagione=True),
    Riquadro("altri_numeri", "Altri numeri della stagione", _altri_numeri, 6, SQ),
    Riquadro("nazionale", "Posizioni in tutta la lega", lambda cx: posizioni_nazionali(cx.a.ctx, cx.sq), 6, SQ,
             serve=_nazionale, stagione=True),
    Riquadro("ultime5", "Ultime 5 partite · tabellino", _ultime5, 3, SQ, stagione=True),
    Riquadro("casa_trasferta", "Casa / trasferta", _casa_trasferta, 3, SQ, stagione=True),
    Riquadro("profilo", "Profilo completo", _profilo_completo, 6, SQ),
    Riquadro("ruolo", "I giocatori a confronto con il loro ruolo", lambda cx: nuove.confronto_ruolo(cx.a, cx.sq), 6, GI),
    Riquadro("coppa", "Campionato e coppa", lambda cx: nuove.campionato_coppa(cx.a, cx.sq), 6, SQ, serve=_coppa, stagione=True),
    # preparazione della partita
    Riquadro("chiavi", "Chiavi della partita", _chiavi, 6, PREP, stagione=True),
    Riquadro("obiettivi", "Obiettivi sui singoli", lambda cx: schede.obiettivi_singoli(cx.a, cx.sq), 6, PREP, stagione=True),
    Riquadro("giochi", "Giochi dell'avversaria", _giochi, 6, PREP, stagione=True),
    Riquadro("situazioni", "Situazioni segnalate sul video", _situazioni, 6, PREP, stagione=True),
    Riquadro("note", "Note dello staff", lambda cx: nuove.note_staff(cx.a, cx.sq), 6, PREP, stagione=True),
    # giocatori
    Riquadro("tutti_giocatori", "Tutti i giocatori", _tutti_i_giocatori, 6, GI, True),
    Riquadro("andamento", "I giocatori: andamento, vittorie e sconfitte",
             lambda cx: SU.andamento_giocatori(cx.a, cx.sq), 6, GI),
    Riquadro("figurine", "I giocatori in figurine", _figurine, 6, GI, stagione=True),
    Riquadro("on_off", "+/- e On-Off", lambda cx: nuove.on_off(cx.a, cx.sq), 6, GI, serve=_cron),
    Riquadro("tiro_giocatori", "Profilo di tiro", lambda cx: nuove.profilo_tiro(cx.a, cx.sq), 3, GI, serve=_cron),
    Riquadro("falli", "Problemi di falli", lambda cx: nuove.problemi_falli(cx.a, cx.sq), 3, GI, serve=_cron),
    Riquadro("fisico", "Fisico e calendario", lambda cx: analisi.sezione_fisico(cx.a, cx.sq), 6, GI, serve=_cron, stagione=True),
    # quintetti e rotazioni
    Riquadro("quintetti_campione", "Quintetti sul campione", lambda cx: SU.tabella_quintetti(cx.d, cx.n), 6, QR, True,
             serve=_cron),
    Riquadro("quintetti", "Quintetti più usati", lambda cx: nuove.quintetti_usati(cx.a, cx.sq), 6, QR,
             serve=_cron),
    Riquadro("rotazioni", "Rotazioni e andamento",
             lambda cx: analisi.sezione_rotazioni(cx.a, cx.sq, cx.a.ctx.nomi_giocatori), 6, QR, serve=_cron),
    Riquadro("taglie", "Quintetti alti e bassi", lambda cx: analisi.sezione_taglie(cx.a, cx.sq), 6, QR, serve=_cron),
    # gioco, dalla cronaca
    Riquadro("finali", "Finali punto a punto", lambda cx: nuove.finali_punto_a_punto(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("punto_a_punto", "Punto a punto in tutta la partita", lambda cx: nuove.punto_a_punto(cx.a, cx.sq),
             6, GIOCO, serve=_cron),
    Riquadro("chi_serve_chi", "Chi serve chi", lambda cx: analisi.sezione_chi_serve_chi(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("analisi_gioco", "Analisi del gioco: ritmo, parziali, coppie",
             lambda cx: analisi.sezione_analisi_gioco(cx.a, cx.sq, cx.nome), 6, GIOCO, serve=_cron),
    Riquadro("origini", "Origine dei punti fatti e concessi", lambda cx: analisi.sezione_origini(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("fasi_tiro", "Il tiro nelle fasi dell'azione", lambda cx: analisi.sezione_fasi_tiro(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("mappa_tiro", "Mappa di tiro", lambda cx: analisi.sezione_mappa_tiro(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("azioni", "Le azioni nel dettaglio", lambda cx: analisi.sezione_azioni(cx.a, cx.sq), 6,
             GIOCO, serve=_cron),
    Riquadro("azioni_coppa", "I giocatori nel dettaglio",
             lambda cx: analisi.sezione_azioni_coppa(cx.a, cx.sq), 6, GIOCO, serve=_cron),
    Riquadro("momenti_stagione", "Momenti chiave della partita", lambda cx: analisi.sezione_momenti(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
    Riquadro("break", "Break, bonus e timeout", lambda cx: nuove.break_bonus_timeout(cx.a, cx.sq), 6, GIOCO,
             serve=_cron),
]
# i riquadri nuovi disegnano il titolo con RQ.titolo: per la griglia vale come «titolo proprio»


def render(a: App):
    sq = a.sq
    r = report(a.mtime, a.stagione, sq, a.ctx.famiglia if a.ctx.aggiunta else None)
    pf = a.profile[a.profile["squadra_id"] == sq].iloc[0]
    mie = a.ctx.bs[a.ctx.bs["squadra_id"] == sq]
    # la testata vuole il contesto (per «Personalizza la pagina») e il contesto vuole i filtri: i filtri si
    # leggono dallo stato prima di disegnarli, così la testata resta sopra
    testata = st.container()
    n = RQ.filtri(PAGINA, conta=lambda c: len(S.partite_campione(mie, c)), aiuto=SU.SPIEGA)
    cx = Cx(a, sq, r, pf, n)
    with testata:
        _testata(a, cx)
    vuoto = cx.partite.empty
    if vuoto:
        note_html("Nessuna partita con questi filtri: allargali o azzerali per vedere i numeri.")
    else:
        _numeri(cx)
    RQ.griglia(a, PAGINA, CATALOGO, cx, n, vuoto=vuoto, filtrato=lambda: cx_filtrato(a, sq, n))
