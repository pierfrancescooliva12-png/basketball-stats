"""La Home a riquadri (dashboard/riquadri.py): la settimana dello staff.

In alto restano fissi la testata, la domanda ad ASSIST e i pulsanti della settimana (scouting e report della
prossima avversaria, post-partita). Sotto, i riquadri: prossima partita, ultima partita, la propria squadra,
dove spicca la prossima avversaria, avvisi. Da «Aggiungi un riquadro» si portano in Home i riquadri della
propria squadra, dell'avversaria e del campionato. Qui non ci sono filtri sulle partite."""

import pandas as pd
import streamlit as st

from basket import config
from basket import approfondimenti as X
from basket import lingua
from basket import nazionale as NZ
from basket import spaccato as S

from . import campionato_ui as CA
from . import riquadri as RQ
from . import schede
from . import scouting_ui as SC
from . import spaccato_ui as SU
from .riquadri import Riquadro
from .stato import App, report
from .ui import (
    badge_conf,
    badge_pos,
    brand_hero,
    documento,
    esc,
    it,
    note_html,
    num,
    pills,
    quadrante,
    short,
)

PAGINA = "home"
SETT, MIA, AVV, CAMP = "La settimana", "La tua squadra", "La prossima avversaria", "Campionato"


class Cx:
    """Quello che la Home passa ai suoi riquadri: la squadra del club, la prossima partita e l'ultima."""

    def __init__(self, a: App, mia: int | None):
        from basket import report_extra as R

        from . import pagine as P
        self.a, self.s, self.mia, self.n = a, a, mia, S.Campione()
        self.pr = a.profile.set_index("squadra_id")
        self.ng = a.ctx.next_game(mia) if mia is not None else None
        self.avv = P.prossima_avversaria(a) if mia is not None else None
        self.ultima = R.ultima_partita(a.ctx, mia) if mia is not None else None
        self._sc: dict = {}
        self._avvisi = None

    @property
    def esperto(self) -> bool:
        return self.a.esperto

    def sc(self, sq: int) -> SC.Cx:
        """Il contesto dei riquadri dello scouting per una squadra (la propria o l'avversaria)."""
        if sq not in self._sc:
            a = self.a
            r = report(a.mtime, a.stagione, sq, a.ctx.famiglia if a.ctx.aggiunta else None)
            self._sc[sq] = SC.Cx(a, sq, r, a.profile[a.profile["squadra_id"] == sq].iloc[0], S.Campione())
        return self._sc[sq]

    @property
    def avvisi(self) -> pd.DataFrame:
        if self._avvisi is None:
            self._avvisi = self.a.ctx.alerts_di(self.mia, self.avv)
        return self._avvisi


# ------------------------------------------------------------------ i riquadri della settimana

def _card(h: str, t: str, m: str, righe: list[tuple[str, str]], extra: str = "", classe: str = "card") -> str:
    row = "".join(f"<div><small>{esc(k)}</small><span class='big' style='font-size:1.5rem'>"
                  f"{esc(it(v))}</span></div>" for k, v in righe)
    return (f'<div class="{classe}"><div class="h">{esc(h)}</div><div class="t">{t}</div>'
            f'<div class="m">{m}</div>{extra}' + (f'<div class="row">{row}</div>' if righe else "")
            + "</div>")


def _carta(h: str, t: str, m: str, righe: list[tuple[str, str]], extra: str = ""):
    st.markdown(_card(h, t, m, righe, extra, classe="card rq-card"), unsafe_allow_html=True)


def _locandina(cx: Cx):
    from . import locandina
    ng = cx.ng
    locandina.render(cx.a, ng["casa_id"], ng["ospite_id"], "Prossima partita", locandina.info_partita(ng))


def _prossima(cx: Cx):
    from . import analisi, locandina
    from . import pagine as P
    a, mia, ng = cx.a, cx.mia, cx.ng
    if not ng:
        _carta("Prossima partita", "Calendario concluso", "", [])
        return
    in_casa = ng["casa_id"] == mia
    nome_avv = ng["ospite"] if in_casa else ng["casa"]
    pv = ng.get("previsione")
    prob = (pv["prob_casa"] if in_casa else 1 - pv["prob_casa"]) if pv else None
    fis = analisi.fisico_prossima(a, ng)
    righe = [("Punteggio atteso", f"{pv['punti_casa']:.0f}-{pv['punti_ospite']:.0f}" if pv else "–")]
    if fis.get(mia, {}).get("giorni_riposo") is not None:
        g = fis[mia]["giorni_riposo"]
        righe.append(("Riposo", "1 giorno" if g == 1 else f"{g} giorni"))
    if not in_casa and fis.get(mia, {}).get("km"):
        righe.append(("Trasferta", f"{num(fis[mia]['km'], 0)} km"))
    chiave = ""
    if pv:
        from basket import previsioni as F
        try:
            sp = F.spiega(a.ctx.forze(ng["campionato_id"]), ng["casa_id"], ng["ospite_id"],
                          a.ctx.hca(ng["campionato_id"]))
            top = sp.iloc[0]
            v = top["probabilita"] if in_casa else -top["probabilita"]
            chiave = (f"<br>Fattore che pesa di più: <b>{esc(top['fattore'].lower())}</b> "
                      f"({num(v, 0, signed=True)}% per voi)")
        except KeyError:
            pass
    _carta("Prossima partita", f"vs {esc(nome_avv)}",
           f"{locandina.giornata(ng['giornata'])} · {P.data_it(ng['data'])} "
           f"{esc(ng['ora'] or '')} · {'in casa' if in_casa else 'in trasferta'}" + chiave, righe,
           quadrante(prob, "Probabilità di vittoria", short(a.ctx.nomi_squadre.get(mia, "Voi")),
                     short(nome_avv), colore="var(--accent)", fondo="var(--line-2)") if prob is not None else "")


def _ultima(cx: Cx):
    from basket import report_extra as R
    a = cx.a
    try:
        r = R.riepilogo_partita(a.ctx, cx.mia, cx.ultima, a.archivio.goals(a.club))
    except ValueError:
        _carta("Ultima partita", "–", "", [])
        return
    riga = r["riga"]
    _carta("Ultima partita",
           f"{('W' if r['vinta'] else 'L') if lingua.inglese() else ('V' if r['vinta'] else 'P')} "
           f"{int(riga['punti'])}-{int(riga['punti_subiti'])} vs {esc(r['avversario'])}",
           esc(it(" ".join(lingua.t(f) for f in r["frasi"][:2]))), [])


def _squadra(cx: Cx):
    a, mia = cx.a, cx.mia
    me = cx.pr.loc[mia]
    pos = schede.classifica(a).set_index("squadra_id")["pos"].get(mia)
    forma = (a.bs_c[a.bs_c["squadra_id"] == mia].sort_values(["data", "partita_id"])["vinta"]
             .tail(5).map({True: "V", False: "P"}).tolist())
    if lingua.inglese():                              # V/P -> W/L
        forma = ["W" if f == "V" else "L" for f in forma]
    righe = [("Record", f"{int(me['vinte'])}-{int(me['perse_partite'])}"),
             ("Classifica", f"{int(pos)}°" if pd.notna(pos) else "–"),
             ("Net rating", num(me["net_rtg"], 1, signed=True)),
             ("Forma", " ".join(forma) or "–")]
    naz = NZ.ranghi_ctx(a.ctx, mia)                   # NCAA: anche la posizione su tutta la lega
    _carta("La tua squadra", esc(me["squadra"]),
           "Net rating " + (badge_conf(X.posizione(cx.pr["net_rtg"], mia), {**naz, "conference": config.conferenza(a.camp)},
                                       "net_rtg") if naz else badge_pos(X.posizione(cx.pr["net_rtg"], mia))), righe)


def _avversaria(cx: Cx):
    a = cx.a
    titolo = f"La prossima avversaria · {short(cx.pr.loc[cx.avv, 'squadra'])}"
    if not SU.dati(a.ctx, a.mtime, a.stagione, cx.avv, None)["dove"]:
        RQ.titolo(titolo)
        note_html("Nessuna voce tra le prime o le ultime tre del campionato: lo spaccato completo è nello Scouting.")
        return
    SU.dove_breve(a, cx.avv, titolo)


def _avvisi(cx: Cx):
    pills([f"{r.squadra} · {r.giocatore + ': ' if isinstance(r.giocatore, str) else ''}"
           f"{r.testo}" for r in cx.avvisi.head(8).itertuples()], "pos", "")


def _campionato_breve(cx: Cx):
    cl = schede.classifica(cx.a)
    cards = [_card(f"{r.pos}° posto", esc(r.squadra), "",
                   [("Record", f"{int(r.vinte)}-{int(r.perse_partite)}"),
                    ("Net rating", num(r.net_rtg, 1, signed=True))]) for r in cl.head(4).itertuples()]
    st.markdown(f'<div class="cards">{"".join(cards)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ riquadri presi dalle altre pagine

def _di(quale: str, disegna):
    """Un riquadro dello scouting in Home, per la propria squadra («mia») o per la prossima avversaria."""
    def f(cx: Cx):
        sq = cx.mia if quale == "mia" else cx.avv
        st.markdown(f'<div class="rq-fisso">{esc(short(cx.pr.loc[sq, "squadra"]))}</div>', unsafe_allow_html=True)
        disegna(cx.sc(sq))
    return f


def _ha_squadra(cx: Cx) -> bool:
    return cx.mia is not None


def _ha_prossima(cx: Cx) -> bool:
    return bool(cx.ng)


def _ha_ultima(cx: Cx) -> bool:
    return bool(cx.ultima)


def _ha_avversaria(cx: Cx) -> bool:
    return cx.avv is not None


def _ha_avvisi(cx: Cx) -> bool:
    return cx.mia is not None and not cx.avvisi.empty


def _senza_squadra(cx: Cx) -> bool:
    return cx.mia is None


CATALOGO: list[Riquadro] = [
    Riquadro("locandina", "Locandina della prossima partita", _locandina, 6, SETT, base=True, serve=_ha_prossima),
    Riquadro("prossima", "Prossima partita", _prossima, 2, SETT, base=True, serve=_ha_squadra),
    Riquadro("ultima", "Ultima partita", _ultima, 2, SETT, base=True, serve=_ha_ultima),
    Riquadro("squadra", "La tua squadra", _squadra, 2, SETT, base=True, serve=_ha_squadra),
    Riquadro("avversaria", "Dove spicca la prossima avversaria", _avversaria, 6, SETT, base=True,
             serve=_ha_avversaria),
    Riquadro("avvisi", "Avvisi della settimana", _avvisi, 6, SETT, base=True, serve=_ha_avvisi,
             titolo_proprio=False, nota="tua squadra e prossima avversaria"),
    Riquadro("campionato_breve", "Il campionato in breve", _campionato_breve, 6, CAMP, base=True,
             serve=_senza_squadra, titolo_proprio=False),

    Riquadro("mia_sintesi", "In 30 secondi · la tua squadra", _di("mia", SC.riquadro_sintesi), 4, MIA,
             serve=_ha_squadra),
    Riquadro("mia_ff", "Four Factors · la tua squadra", _di("mia", SC.riquadro_four_factors), 2, MIA,
             serve=_ha_squadra),
    Riquadro("mia_giocatori", "Giocatori chiave · la tua squadra", _di("mia", SC.riquadro_giocatori), 4, MIA,
             serve=_ha_squadra),
    Riquadro("mia_ultime", "Ultime partite · la tua squadra", _di("mia", SC.riquadro_ultime), 2, MIA,
             serve=_ha_squadra),
    Riquadro("avv_sintesi", "In 30 secondi · l'avversaria", _di("avv", SC.riquadro_sintesi), 4, AVV,
             serve=_ha_avversaria),
    Riquadro("avv_ff", "Four Factors · l'avversaria", _di("avv", SC.riquadro_four_factors), 2, AVV,
             serve=_ha_avversaria),
    Riquadro("avv_giocatori", "Giocatori chiave · l'avversaria", _di("avv", SC.riquadro_giocatori), 4, AVV,
             serve=_ha_avversaria),
    Riquadro("avv_ultime", "Ultime partite · l'avversaria", _di("avv", SC.riquadro_ultime), 2, AVV,
             serve=_ha_avversaria),

    Riquadro("classifica", "Classifica", CA._classifica, 6, CAMP, titolo_proprio=False,
             nota="forma, vittorie attese e forza del calendario"),
    Riquadro("leader", "Leader", CA._leader, 6, CAMP, titolo_proprio=False,
             nota="giocatori con almeno metà delle partite e 10' di media"),
    Riquadro("mappa", "Mappa del campionato", CA._mappa, 6, CAMP, titolo_proprio=False,
             nota="ORtg vs DRtg · in alto a destra le squadre migliori"),
]


# ------------------------------------------------------------------ la pagina

def _scelta_squadra(a: App):
    """Senza un club (demo o amministratore): la squadra da seguire."""
    teams = a.profile.sort_values("squadra")
    nomi = dict(zip(teams["squadra_id"], teams["squadra"]))
    opts = [None] + list(nomi)
    # la scelta resta valida in tutte le pagine (lo stato dei widget non visibili
    # viene cancellato, quindi la si copia in una chiave propria)
    if st.session_state.get("mia_demo") not in opts:
        st.session_state["mia_demo"] = None
    st.session_state["w_mia"] = st.session_state.get("mia_demo")
    etichetta = ("La tua squadra (modalità demo: con gli accessi per club è impostata "
                 "automaticamente)" if a.utente.get("demo") else "Squadra da seguire")
    st.selectbox(etichetta, opts, key="w_mia",
                 on_change=lambda: st.session_state.update(mia_demo=st.session_state["w_mia"]),
                 format_func=lambda s: "Scegli…" if s is None else nomi[s],
                 placeholder="Scegli la tua squadra…")


def _azioni(cx: Cx):
    """I pulsanti della settimana: scouting e PDF della prossima avversaria, PDF dell'ultima partita."""
    from . import analisi, lavagna_ui, nuove, personalizza_ui
    from . import pagine as P
    a, mia, avv, ultima = cx.a, cx.mia, cx.avv, cx.ultima
    anteprima = P.disponibile("anteprima")
    c = st.columns(4 if anteprima else 3)
    if avv is not None:
        P.pulsante(c[0], "Scouting dell'avversaria", "scouting", primary=True, f_sq=avv)
        if anteprima:
            P.pulsante(c[1], "Anteprima della partita", "anteprima", f_sq=mia)
        with c[-2]:
            documento(f"home_pdf_{avv}_{mia}", "Prepara il PDF avversaria", "⬇ PDF avversaria",
                      lambda: nuove._pdf(a.ctx, a.mtime, a.stagione, avv, mia, lavagna_ui.giochi_json(a, avv),
                                         nuove.note_json(a, avv), nuove.situazioni_json(a, avv),
                                         personalizza_ui.json_salvate(a, "prepartita", avv)),
                      f"scouting_{analisi.slug(cx.pr.loc[avv, 'squadra'])}.pdf", "application/pdf", largo=True)
    if ultima:
        with c[-1]:
            documento(f"home_post_{mia}_{ultima}", "Prepara il PDF post-partita", "⬇ PDF post-partita",
                      lambda: analisi.pdf_post_partita(a, mia, ultima),
                      f"post_partita_{analisi.slug(cx.pr.loc[mia, 'squadra'])}.pdf", "application/pdf", largo=True)


def _collegamenti(cx: Cx):
    from . import pagine as P
    c = st.columns(4)
    P.pulsante(c[0], "Vai a La mia squadra →", "mia")
    P.pulsante(c[1], "Lavagna dei giochi →", "lavagna")
    if cx.avv is not None:
        P.pulsante(c[2], "Lavagna dell'avversaria →", "lavagna_avv", f_sq=cx.avv)
    P.pulsante(c[3], "Programma di allenamento →", "allenamento")


def render(a: App):
    mia = a.utente.get("squadra_id")
    if mia not in set(a.profile["squadra_id"]):
        mia = None
    nome_mia = a.profile.set_index("squadra_id")["squadra"].get(mia) if mia is not None else None
    tema = a.tema if nome_mia else None
    brand_hero("La settimana dello staff" if tema or not nome_mia
               else f"{nome_mia} · la settimana dello staff",
               "Prossima avversaria, ultima partita, avvisi e report pronti da scaricare.", tema=tema)
    from . import assistente_ui
    assistente_ui.riquadro_home(a)
    if a.utente.get("demo") or not a.utente.get("club"):
        _scelta_squadra(a)
    cx = Cx(a, mia)
    if mia is None:
        note_html("Scegli la tua squadra per vedere la prossima avversaria, l'ultima partita e "
                  "gli avvisi della settimana.")
    else:
        _azioni(cx)
    with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
        RQ.personalizza(a, PAGINA, CATALOGO, cx)
    RQ.griglia(a, PAGINA, CATALOGO, cx)
    if mia is not None:
        _collegamenti(cx)
