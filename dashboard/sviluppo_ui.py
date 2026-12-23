"""La mia squadra · sviluppo dei giocatori, a riquadri (dashboard/riquadri.py): cosa fanno bene, cosa fanno
male e le aree di miglioramento con l'obiettivo, con le foto del sito e il report in PDF. I filtri in alto
(ultime partite, casa o trasferta, vittorie o sconfitte) ricalcolano i giocatori sulle partite scelte, per
vedere se stanno migliorando proprio dove ci si lavora; il confronto resta con il ruolo su tutto il campionato."""

from dataclasses import replace

import pandas as pd
import streamlit as st

from basket import figurine as FG
from basket import lingua
from basket import spaccato as S
from basket import sviluppo as SV
from basket.report_pdf import build_sviluppo, slug

from . import miglioramento_ui, profilo_ui
from . import riquadri as RQ
from . import scouting_ui as SC
from . import spaccato_ui as SU
from .riquadri import Riquadro
from .stato import App, cache_ctx, report, storico
from .ui import COURT_SVG, documento, esc, kpis, note_html, show, sola_lettura

PAGINA = "sviluppo"
SV_G = "Sviluppo"
GR_G = "Il giocatore in grafici"
K_GIOCATORE = "sviluppo_giocatore"       # il giocatore in primo piano: la scheda e i grafici parlano di lui
SPIEGA = ("Ogni giocatore è confrontato con i giocatori di rotazione del campionato dello stesso ruolo "
          "(esterni, ali, lunghi). Un'area di miglioramento è una voce in cui è tra i più bassi del ruolo; "
          "l'obiettivo è il valore normale del ruolo e, quando si può stimare, quanti punti a partita vale "
          "raggiungerlo. Rimbalzi, assist, recuperi e falli sono a partita con i minuti del giocatore; "
          "un'azione è un tiro, una coppia di liberi o una palla persa; i punti per tiro sono i punti "
          "segnati per ogni tiro tentato, liberi compresi. Con poche partite giocate i valori vanno confermati.")


@cache_ctx(show_spinner="Analizzo i giocatori…", max_entries=8)
def _schede_calc(_ctx, mtime: float, stagione: str, sid: int, lg: str = "it") -> list[dict]:
    lingua.imposta(lg)
    return SV.squadra(_ctx, sid)


def _schede(_ctx, mtime: float, stagione: str, sid: int) -> list[dict]:
    """Schede di sviluppo; le foto che mancavano (sito lento) si riprovano."""
    from basket import scheda_giocatori as SG
    return SG.completa_foto(_schede_calc(_ctx, mtime, stagione, sid, lg=lingua.attiva()))


@cache_ctx(show_spinner="Preparo il PDF…", max_entries=8)
def _pdf(_ctx, mtime: float, stagione: str, sid: int, lg: str = "it") -> bytes:
    lingua.imposta(lg)
    return build_sviluppo(_ctx, sid)


@cache_ctx(show_spinner=False, ttl=6 * 3600, max_entries=80)
def _pdf_giocatore(_ctx, mtime: float, stagione: str, sid: int, gid: str, lg: str = "it") -> bytes:
    lingua.imposta(lg)
    from basket import report_giocatore as RG
    g = next((x for x in _schede(_ctx, mtime, stagione, sid) if x["giocatore_id"] == gid), None)
    return RG.build(_ctx, sid, gid, storico(mtime), g=g)


def _report(a: App, sid: int):
    """Funzione per le figurine: giocatore → (funzione che crea il PDF, nome del file).

    Il PDF si crea solo al clic (Streamlit chiama la funzione e scarica il file) e resta in cache
    6 ore. Prima si preparavano tutti i report della rosa all'apertura della pagina: decine di
    secondi di calcolo sul server, che con più utenti collegati poteva andare in crisi."""
    from basket import report_giocatore as RG
    nomi = a.ctx.nomi_giocatori
    ctx, mtime, stagione = a.ctx, a.mtime, a.stagione

    def per(gid):
        return (lambda: _pdf_giocatore(ctx, mtime, stagione, sid, gid, lg=lingua.attiva())), RG.nome_file(nomi.get(gid, gid))
    return per


def _lista(voci, segno, colore, vuoto):
    if not voci:
        return f'<div style="opacity:.65;font-size:.85rem">{esc(vuoto)}</div>'
    return "".join(f'<div style="margin:2px 0 4px;font-size:.88rem"><b style="color:{colore}">{segno}</b> '
                   f'{esc(v)}</div>' for v in voci)


def _aree(aree):
    if not aree:
        return '<div style="opacity:.65;font-size:.85rem">Nessuna voce sotto il livello del ruolo.</div>'
    out = []
    for a in aree:
        quota = (a["da"] / a["a"] if a["a"] else 0) if a["alto"] else (a["a"] / a["da"] if a["da"] else 0)
        quota = max(4, min(100, round(100 * quota)))
        punti = f" · circa {a['punti_pg']:.1f} punti a partita".replace(".", ",") \
            if pd.notna(a["punti_pg"]) and a["punti_pg"] >= 0.3 else ""
        out.append(f'<div style="margin:2px 0 8px;font-size:.88rem"><b>{esc(a["voce"])}</b><br>'
                   f'<span style="opacity:.8">{esc(a["valore"])} → obiettivo <b>{esc(a["obiettivo"])}</b>'
                   f'{esc(punti)}</span><div style="height:6px;border-radius:3px;background:#e3e8f0;'
                   f'margin-top:3px"><div style="width:{quota}%;height:6px;border-radius:3px;'
                   f'background:#d95926"></div></div></div>')
    return "".join(out)


def _foto(g):
    if g.get("foto"):
        try:
            st.image(g["foto"], width=110)
            return
        except Exception:
            pass
    ini = "".join(x[0] for x in g["nome"].split()[:2]).upper()
    st.markdown(f'<div style="width:110px;height:136px;border-radius:10px;background:#0b1220;color:#5f7397;'
                f'display:flex;align-items:center;justify-content:center;font-size:2rem;font-weight:700">'
                f'{esc(ini)}</div>', unsafe_allow_html=True)


def _giocatori(cx) -> list[dict]:
    """Le schede di sviluppo della squadra sul contesto del riquadro (filtrato o stagione intera)."""
    return _schede(cx.a.ctx, cx.a.mtime, cx.a.stagione, cx.sq)


def _ha_giocatori(cx) -> bool:
    return bool(_giocatori(cx))


def _scheda(cx, g: dict, dove: str):
    """La scheda di un giocatore: foto, numeri, andamento, cosa fa bene e male, aree di miglioramento.
    Il PDF individuale è sempre sulla stagione intera (è il report da consegnare al giocatore)."""
    with st.container(border=True):
        c0, c1 = st.columns([1, 6])
        with c0:
            _foto(g)
            crea, file = _report(cx.stagione, cx.sq)(g["giocatore_id"])
            st.download_button("⬇ PDF", crea, file_name=file, mime="application/pdf", on_click="ignore",
                               key=f"svdl_{dove}_{g['giocatore_id']}",
                               help="Report individuale da inoltrare al giocatore (tutta la stagione)")
            a = cx.stagione
            if not a.utente.get("demo") and not sola_lettura() and st.button(
                    "🔗 Link", key=f"svlk_{dove}_{g['giocatore_id']}",
                    help="La pagina personale del giocatore: il suo report e i materiali dello staff, "
                         "senza il resto della piattaforma"):
                from . import area_staff_ui
                area_staff_ui.dialogo_link(a, cx.sq, g["giocatore_id"], g["nome"])
        with c1:
            meta = [x for x in (f"#{g['maglia']}" if g.get("maglia") else None, g.get("ruolo"),
                                f"{g['altezza']} cm" if g.get("altezza") else None,
                                f"{g['eta']} anni" if g.get("eta") else None, f"{g['partite']} partite") if x]
            numeri = " · ".join(f"<b>{v}</b> {k.lower()}" for k, v in g["numeri"])
            an = g.get("andamento")
            trend = ""
            if an:
                (pu, pm) = an["punti"]
                trend = (f"<br>Ultime {an['ultime']} partite: {pu:.1f} punti (stagione {pm:.1f}) · "
                         f"<b>{an['tendenza']}</b>").replace(".", ",")
            st.markdown(f'<div style="font-size:1.25rem;font-weight:700">{esc(FG.maiuscole(g["nome"]))}</div>'
                        f'<div style="opacity:.7;font-size:.85rem">{esc(" · ".join(map(str, meta)))}</div>'
                        f'<div style="margin-top:6px">{numeri}</div>'
                        f'<div style="opacity:.7;font-size:.85rem">{esc(g["tiro"])}{trend}</div>',
                        unsafe_allow_html=True)
        b1, b2, b3 = st.columns(3)
        b1.markdown('<div style="font-weight:700;color:#2a78d6;margin-bottom:4px">COSA FA BENE</div>'
                    + _lista(g["forza"], "+", "#2a78d6", "—"), unsafe_allow_html=True)
        b2.markdown('<div style="font-weight:700;color:#d95926;margin-bottom:4px">COSA FA MALE</div>'
                    + _lista(g["deboli"], "−", "#d95926", "Nessun difetto evidente rispetto al campionato."),
                    unsafe_allow_html=True)
        b3.markdown('<div style="font-weight:700;margin-bottom:4px">AREE DI MIGLIORAMENTO</div>'
                    + _aree(g["aree"]), unsafe_allow_html=True)


# ------------------------------------------------------------------ riquadri

def _priorita(cx):
    RQ.titolo("Priorità di lavoro", "la prima area di miglioramento di ogni giocatore")
    righe = []
    for g in _giocatori(cx):
        x = g["aree"][0] if g["aree"] else None
        righe.append({"Giocatore": g["nome"], "Min": g["numeri"][0][1],
                      "Priorità": x["voce"] if x else "–",
                      "Ora → obiettivo": f"{x['valore']} → {x['obiettivo']}" if x else "–",
                      "Punti in gioco": f"{x['punti_pg']:.1f}".replace(".", ",")
                      if x and pd.notna(x["punti_pg"]) else "–",
                      "Altre aree": len(g["aree"]) - 1 if x else 0})
    show(pd.DataFrame(righe), voci=[])
    note_html(SPIEGA)


def _in_primo_piano(cx) -> dict | None:
    """La scheda del giocatore scelto in cima alla pagina, sul contesto del riquadro (None se con i filtri
    scelti non ha giocato abbastanza)."""
    giocatori = _giocatori(cx)
    scelta = st.session_state.get(K_GIOCATORE)
    return next((x for x in giocatori if x["nome"] == scelta), None)


def _scelta_giocatore(giocatori: list[dict]):
    """Il selettore in cima alla pagina: la scheda e tutti i grafici del giocatore seguono questa scelta."""
    nomi = [g["nome"] for g in giocatori]
    if st.session_state.get(K_GIOCATORE) not in nomi:
        st.session_state[K_GIOCATORE] = nomi[0]
    with st.container(key="sv_giocatore"):
        st.selectbox("Giocatore in primo piano", nomi, key=K_GIOCATORE, format_func=FG.maiuscole,
                     help="La scheda e i grafici del giocatore, qui sotto, seguono questa scelta.")


def _un_giocatore(cx):
    RQ.titolo("Scheda del giocatore", "cosa fa bene, cosa fa male, dove migliorare")
    g = _in_primo_piano(cx)
    if g is None:
        note_html("Con questi filtri il giocatore in primo piano non ha abbastanza minuti: scegline un altro in cima "
                  "alla pagina o allarga i filtri.")
        return
    _scheda(cx, g, "uno")


def _grafico(disegna):
    """Un riquadro di basket.profilo per il giocatore in primo piano, sul contesto del riquadro."""
    def riquadro(cx):
        g = _in_primo_piano(cx)
        if g is None:
            note_html("Con questi filtri il giocatore in primo piano non ha abbastanza minuti: scegline un altro in "
                      "cima alla pagina o allarga i filtri.")
            return
        disegna(cx.a.ctx, cx.sq, g["giocatore_id"], FG.maiuscole(g["nome"]))
    return riquadro


def _tutte(cx):
    RQ.titolo("Tutte le schede", "tutta la rotazione, dal giocatore con più minuti")
    for g in _giocatori(cx):
        _scheda(cx, g, "tutte")


def _figurine(cx):
    from . import figurine_ui
    from .stato import tema_squadra
    nome = cx.a.ctx.nomi_squadre.get(cx.sq, str(cx.sq))
    figurine_ui.render(cx.a, cx.sq, "La rosa in figurine", "clic su un giocatore: il suo report PDF da inoltrare",
                       cx.a.tema or tema_squadra(cx.sq, nome), pdf=_report(cx.a, cx.sq))


def _obiettivi(cx):
    from .schede import obiettivi_singoli
    obiettivi_singoli(cx.a, cx.sq, avversaria=False)


_DA_SCOUTING = ("ruolo", "andamento", "tutti_giocatori", "on_off", "tiro_giocatori", "falli", "mappa_tiro")
_scouting = {r.chiave: r for r in SC.CATALOGO}

CATALOGO: list[Riquadro] = [
    # vista essenziale
    Riquadro("priorita", "Priorità di lavoro", _priorita, 6, SV_G, base=True, serve=_ha_giocatori),
    Riquadro("giocatore", "Scheda del giocatore", _un_giocatore, 6, SV_G, base=True, serve=_ha_giocatori),
    Riquadro("pf_distingue", "Dove si distingue dal ruolo", _grafico(profilo_ui.distingue), 3, GR_G, base=True,
             serve=_ha_giocatori),
    Riquadro("pf_segna", "Come segna", _grafico(profilo_ui.come_segna), 3, GR_G, base=True, serve=_ha_giocatori),
    Riquadro("pf_partite", "Partita per partita", _grafico(profilo_ui.partita_per_partita), 6, GR_G, base=True,
             serve=_ha_giocatori),
    Riquadro("pf_pari", "Tra i pari ruolo", _grafico(profilo_ui.tra_i_pari), 6, GR_G, base=True, serve=_ha_giocatori),
    Riquadro("pf_stat", "Tutte le statistiche", _grafico(profilo_ui.tutte_le_statistiche), 6, GR_G, base=True,
             serve=_ha_giocatori),
    Riquadro("figurine_pdf", "La rosa in figurine", _figurine, 6, SV_G, base=True, stagione=True),
    # da aggiungere
    Riquadro("pf_costanza", "Costanza e uso dei palloni", _grafico(profilo_ui.costanza), 6, GR_G, serve=_ha_giocatori),
    Riquadro("pf_split", "Vittorie e sconfitte, casa e trasferta", _grafico(profilo_ui.vittorie_casa), 6, GR_G,
             serve=_ha_giocatori),
    Riquadro("pf_log", "Tutte le partite", _grafico(profilo_ui.tutte_le_partite), 6, GR_G, serve=_ha_giocatori),
    Riquadro("schede", "Tutte le schede", _tutte, 6, SV_G, serve=_ha_giocatori),
    Riquadro("obiettivi_singoli", "Le prestazioni che spostano il risultato", _obiettivi, 6, SV_G, stagione=True),
    Riquadro("dettagli", "Dettagli individuali", lambda cx: miglioramento_ui.dettagli(cx.a, cx.sq), 6, SV_G),
    *[replace(_scouting[k], base=False) for k in _DA_SCOUTING],
]


def _tendenza(ora: float, prima: float) -> str:
    """Stessa soglia di basket.sviluppo.andamento: almeno 2 punti e il 20% della media."""
    d = ora - prima
    return "in crescita" if d >= max(2, 0.2 * prima) else "in calo" if d <= -max(2, 0.2 * prima) else "stabile"


def _numeri(cx, giocatori: list[dict], filtrato=None):
    """I numeri chiave della rosa sul campione dei filtri. Senza filtri «in crescita» e «in calo» guardano le
    ultime partite contro la stagione; con i filtri, i punti nelle partite scelte contro la stagione intera."""
    aree = sum(len(g["aree"]) for g in giocatori)
    punti = sum(g["aree"][0]["punti_pg"] for g in giocatori
                if g["aree"] and pd.notna(g["aree"][0]["punti_pg"]))
    if filtrato is None:
        tend = [(g.get("andamento") or {}).get("tendenza") for g in giocatori]
        ultime = next(((g.get("andamento") or {}).get("ultime") for g in giocatori if g.get("andamento")), 3)
        nota = f"ultime {ultime} partite"
    else:
        sq = cx.a.ctx.bg[cx.a.ctx.bg["squadra_id"] == cx.sq].groupby("giocatore_id")["punti"].mean()
        fl = filtrato.a.ctx.bg[filtrato.a.ctx.bg["squadra_id"] == cx.sq].groupby("giocatore_id")["punti"].mean()
        tend = [_tendenza(fl[g["giocatore_id"]], sq[g["giocatore_id"]]) for g in giocatori
                if g["giocatore_id"] in fl.index and g["giocatore_id"] in sq.index]
        nota = "rispetto alla stagione"
    with st.container(key="rq_numeri"):
        kpis([("Giocatori in rotazione", str(len(giocatori)), S.etichetta(cx.n)),
              ("Aree di miglioramento", str(aree), "sotto il livello del ruolo"),
              ("Punti in gioco", f"{punti:.1f}".replace(".", ","), "a partita, sulle priorità"),
              ("In crescita", str(tend.count("in crescita")), f"punti, {nota}"),
              ("In calo", str(tend.count("in calo")), f"punti, {nota}")])


def _testata(a: App, cx, nome: str):
    sx, dx = st.columns([3, 2], vertical_alignment="bottom")
    with sx:
        st.markdown(
            f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">Sviluppo dei giocatori · '
            f'{esc(cx.r.campionato)}</div><div class="title">{esc(nome)}</div><div class="meta">Ogni giocatore '
            f'confrontato con il suo ruolo nel campionato</div></div>', unsafe_allow_html=True)
    with dx:
        with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
            documento(f"pdf_sviluppo_{cx.sq}", "Prepara il report sviluppo dei giocatori (PDF)",
                      "⬇ Scarica il report sviluppo dei giocatori",
                      lambda: _pdf(a.ctx, a.mtime, a.stagione, cx.sq, lg=lingua.attiva()),
                      f"sviluppo_giocatori_{slug(nome)}.pdf", "application/pdf", primario=True,
                      aiuto="Tutta la rosa in un documento, sulla stagione intera: cosa fa bene, cosa fa male e "
                            "le aree di miglioramento di ogni giocatore.")
            RQ.personalizza(a, PAGINA, CATALOGO, cx)


def _cx_filtrato(a: App, sid: int, n):
    cx = SC.cx_filtrato(a, sid, n)
    cx.stagione = a
    return cx


def render(a: App):
    sid = a.mia_squadra
    if sid is None:
        st.info("Scegli la tua squadra nella Home, oppure una squadra nel filtro in alto "
                "(con gli accessi per club è impostata automaticamente).")
        return
    nome = a.ctx.nomi_squadre.get(sid, str(sid))
    if not _schede(a.ctx, a.mtime, a.stagione, sid):
        st.info("Nessun giocatore con almeno 5 minuti a partita.")
        return
    r = report(a.mtime, a.stagione, sid, a.ctx.famiglia if a.ctx.aggiunta else None)
    pf = a.profile[a.profile["squadra_id"] == sid].iloc[0]
    mie = a.ctx.bs[a.ctx.bs["squadra_id"] == sid]
    testata = st.container()
    n = RQ.filtri(PAGINA, conta=lambda c: len(S.partite_campione(mie, c)), aiuto=SU.SPIEGA)
    cx = SC.Cx(a, sid, r, pf, n)
    cx.stagione = a
    with testata:
        _testata(a, cx, nome)
    vuoto = cx.partite.empty
    memo = []

    def filtrato():
        if not memo:
            memo.append(_cx_filtrato(a, sid, n))
        return memo[0]
    if vuoto:
        note_html("Nessuna partita con questi filtri: allargali o azzerali per vedere i numeri.")
    else:
        if S.tutte(n):
            _numeri(cx, _giocatori(cx))
        else:
            _numeri(cx, _giocatori(filtrato()), filtrato())
    _scelta_giocatore(_giocatori(cx))
    RQ.griglia(a, PAGINA, CATALOGO, cx, n, vuoto=vuoto, filtrato=filtrato)
