"""La pagina «La mia squadra» a riquadri: testata con il PDF, filtri, cinque numeri chiave e i riquadri
scelti dallo staff (dashboard/riquadri.py). Riusa i riquadri dello scouting che valgono per ogni squadra e
aggiunge quelli della propria: aree da migliorare, obiettivi, report post-partita."""

import json
from dataclasses import replace

import streamlit as st

from basket import lingua
from basket import spaccato as S

from . import analisi, miglioramento_ui, nuove, schede
from . import riquadri as RQ
from . import scouting_ui as SC
from . import spaccato_ui as SU
from .riquadri import Riquadro
from .stato import App, report
from .ui import COURT_SVG, documento, esc, note_html

PAGINA = "mia"
MIGL = "Dove migliorare"


def _testata(a: App, cx: SC.Cx):
    r, sid = cx.r, cx.sq
    from basket.report_pdf import slug

    from . import lavagna_ui
    from . import personalizza_ui as PU
    giochi = lavagna_ui.giochi(a, sid)
    obiettivi = json.dumps(a.archivio.goals(a.club), sort_keys=True)
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    with sx:
        st.markdown(
            f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">La mia squadra · {esc(r.campionato)}</div>'
            f'<div class="title">{esc(r.squadra)}</div><div class="meta">Record {esc(r.record)}'
            + (f' · {r.posizione}° posto' if r.posizione else "")
            + (f' · {schede._prossima(r.prossima)}' if r.prossima else "") + '</div></div>',
            unsafe_allow_html=True)
    with dx:
        with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
            documento(f"pdf_mia_{sid}", "Prepara il PDF completo", "⬇ Scarica il PDF completo",
                      lambda: nuove._pdf_mia(a.ctx, a.mtime, a.stagione, sid, obiettivi, json.dumps(giochi),
                                             nuove.situazioni_mia_json(a, sid), PU.json_salvate(a, "mia", sid)),
                      f"mia_squadra_{slug(r.squadra)}.pdf", "application/pdf", primario=True,
                      aiuto="Tutta la squadra in un documento: sintesi, aree da migliorare, quintetti migliori e "
                            "peggiori, obiettivi, andamento, giocatori, rotazioni, avvisi, le situazioni segnalate "
                            "sul video e i giochi della lavagna.")
            RQ.personalizza(a, PAGINA, CATALOGO, cx)
    with st.expander("PDF su misura: sezioni e testi"):
        PU.editor(a, "mia", sid,
                  lambda pj: nuove._pdf_mia_sez(a.ctx, a.mtime, a.stagione, sid, obiettivi, json.dumps(giochi),
                                                nuove.situazioni_mia_json(a, sid), pj, lg=lingua.attiva()),
                  f"mia_squadra_{slug(r.squadra)}.pdf", "il PDF della squadra")


def _ultime_stagione(cx: SC.Cx):
    from . import ultime_ui
    ultime_ui.squadra(cx.a, cx.sq, propria=True)


def _nel_campionato(cx: SC.Cx):
    from . import quadranti_ui
    quadranti_ui.render(cx.a, cx.sq)


def _situazioni(cx: SC.Cx):
    from . import situazioni_ui
    situazioni_ui.render(cx.a, cx.sq)


def _quintetti_estremi(cx: SC.Cx):
    miglioramento_ui.render_quintetti(cx.a.ctx, cx.sq, noi=True)


# riquadri dello scouting che valgono per qualunque squadra (non la preparazione della partita)
_DA_SCOUTING = ("rotazione", "dove", "momenti", "forza_deboli", "ff_grafico", "quarti", "altri_numeri", "nazionale",
                "ultime5", "casa_trasferta", "profilo", "coppa", "tutti_giocatori", "ruolo", "andamento", "figurine",
                "on_off", "tiro_giocatori", "falli", "fisico", "quintetti_campione", "quintetti", "rotazioni",
                "taglie", "finali", "punto_a_punto", "chi_serve_chi", "analisi_gioco", "origini", "mappa_tiro",
                "azioni", "azioni_coppa", "momenti_stagione", "break")
_scouting = {r.chiave: r for r in SC.CATALOGO}

CATALOGO: list[Riquadro] = [
    # vista essenziale
    Riquadro("sintesi", "In 30 secondi", SC.riquadro_sintesi, 4, SC.SQ, True, True),
    Riquadro("four_factors", "Four Factors", SC.riquadro_four_factors, 2, SC.SQ, True, True),
    Riquadro("aree", "Aree da migliorare", lambda cx: miglioramento_ui.aree(cx.a, cx.sq), 4, MIGL, base=True),
    Riquadro("ultime", "Ultime partite", SC.riquadro_ultime, 2, SC.SQ, True, True),
    Riquadro("obiettivi_ff", "Obiettivi Four Factors", lambda cx: nuove.obiettivi_four_factors(cx.a, cx.sq), 6,
             SC.SQ, base=True, stagione=True),
    Riquadro("giocatori", "Giocatori chiave", SC.riquadro_giocatori, 6, SC.GI, True, True),
    # la propria squadra
    Riquadro("andamento_rating", "Andamento", lambda cx: nuove.andamento_rating(cx.a, cx.sq), 6, SC.SQ, stagione=True),
    Riquadro("post_partita", "Report post-partita", lambda cx: analisi.ultima_partita(cx.a), 6, SC.SQ, stagione=True),
    Riquadro("ultime_stagione", "Le ultime partite rispetto alla stagione", _ultime_stagione, 6, SC.SQ, stagione=True),
    Riquadro("nel_campionato", "La squadra nel campionato", _nel_campionato, 6, SC.SQ),
    Riquadro("forti_deboli_avv", "Contro le forti e contro le deboli", lambda cx: nuove.forti_deboli(cx.a, cx.sq), 6,
             SC.SQ),
    Riquadro("situazioni", "Situazioni segnalate sul video", _situazioni, 6, SC.SQ, stagione=True),
    # dove migliorare
    Riquadro("priorita", "Priorità di lavoro", lambda cx: miglioramento_ui.priorita(cx.a, cx.sq), 6, MIGL),
    Riquadro("regalati", "Falli, palle perse, rimbalzi offensivi concessi",
             lambda cx: miglioramento_ui.regalati(cx.a, cx.sq), 3, MIGL),
    Riquadro("terreno", "Quando perdete terreno", lambda cx: miglioramento_ui.terreno(cx.a, cx.sq), 3, MIGL,
             serve=SC._cron),
    Riquadro("dettagli", "Dettagli individuali", lambda cx: miglioramento_ui.dettagli(cx.a, cx.sq), 6, MIGL),
    Riquadro("quintetti_estremi", "Quintetti migliori e peggiori", _quintetti_estremi, 6, MIGL, serve=SC._cron),
    Riquadro("quando_perdete", "Cosa cambia quando perdete", lambda cx: miglioramento_ui.quando_perdete(cx.a, cx.sq),
             6, MIGL),
    Riquadro("fasi_tiro", "Il tiro nelle fasi dell'azione",
             lambda cx: analisi.sezione_fasi_tiro(cx.a, cx.sq, propria=True), 6, SC.GIOCO, serve=SC._cron),
    *[replace(_scouting[k], base=False) for k in _DA_SCOUTING],
]


def render(a: App):
    sid = a.mia_squadra
    if sid is None:
        st.info("Scegli la tua squadra nella Home, oppure una squadra nel filtro in alto "
                "(con gli accessi per club è impostata automaticamente).")
        return
    r = report(a.mtime, a.stagione, sid, a.ctx.famiglia if a.ctx.aggiunta else None)
    pf = a.profile[a.profile["squadra_id"] == sid].iloc[0]
    mie = a.ctx.bs[a.ctx.bs["squadra_id"] == sid]
    testata = st.container()
    n = RQ.filtri(PAGINA, conta=lambda c: len(S.partite_campione(mie, c)), aiuto=SU.SPIEGA)
    cx = SC.Cx(a, sid, r, pf, n)
    with testata:
        _testata(a, cx)
    vuoto = cx.partite.empty
    if vuoto:
        note_html("Nessuna partita con questi filtri: allargali o azzerali per vedere i numeri.")
    else:
        SC._numeri(cx)
    RQ.griglia(a, PAGINA, CATALOGO, cx, n, vuoto=vuoto, filtrato=lambda: SC.cx_filtrato(a, sid, n))
