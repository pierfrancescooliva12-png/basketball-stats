"""Pagine a riquadri: i filtri in alto, i numeri chiave e sotto i riquadri scelti dallo staff.

Una pagina dichiara il suo catalogo di riquadri (``Riquadro``): quelli «base» compongono la vista
essenziale, gli altri si aggiungono da «Aggiungi un riquadro» o da «Personalizza la pagina». Le scelte
(quali riquadri e in che ordine) restano salvate per ogni utente. I filtri (ultime partite, casa o
trasferta, vittorie o sconfitte) valgono per tutta la pagina: i riquadri che li gestiscono da sé
(``filtri``) ricevono il contesto della pagina, gli altri quello ricalcolato sulle partite scelte
(``filtrato``); restano sulla stagione, e lo dicono, solo quelli legati a calendario, note e obiettivi
(``stagione``).

Si calcola solo ciò che è in pagina: un riquadro non scelto non costa niente."""

from collections.abc import Callable
from dataclasses import dataclass

import streamlit as st

from basket import genere
from basket import spaccato as S

from .stato import App
from .ui import TIPS, esc, tip

COLONNE = 6          # la griglia: 2 = un terzo, 3 = metà, 4 = due terzi, 6 = tutta la riga


@dataclass(frozen=True)
class Riquadro:
    chiave: str
    titolo: str
    disegna: Callable                 # disegna(cx): cx è il contesto che la pagina passa ai suoi riquadri
    larghezza: int = COLONNE
    gruppo: str = "Squadra"
    filtri: bool = False              # segue i filtri della pagina
    base: bool = False                # nella vista essenziale
    nota: str = ""                    # sottotitolo (solo se il riquadro non disegna da sé il titolo)
    titolo_proprio: bool = True       # la funzione disegna da sé il titolo (ui.section)
    serve: Callable | None = None     # serve(cx) -> bool: il riquadro ha dati per questa pagina
    stagione: bool = False            # resta su tutta la stagione anche con i filtri (calendario, note, obiettivi…)


def tip_testo(testo: str) -> str:
    """Il «?» con una spiegazione libera (stesso aspetto di quelli del glossario)."""
    if not testo:
        return ""
    return (f'<details class="tip"><summary>?</summary><div class="bubble"><div class="bk">Come funziona</div>'
            f'<div>{esc(genere.t(testo))}</div></div></details>')


# ------------------------------------------------------------------ filtri

ULTIME = {"Tutte": None, "Ultime 10": 10, "Ultime 5": 5, "Ultime 3": 3}
LUOGO = {"Casa e trasferta": None, "In casa": "casa", "In trasferta": "trasferta"}
ESITO = {"Vinte e perse": None, "Vittorie": "vinte", "Sconfitte": "perse"}


def _scelta(etichetta: str, opzioni: dict, chiave: str):
    if st.session_state.get(chiave) not in opzioni:        # anche dopo un clic che deseleziona
        st.session_state[chiave] = next(iter(opzioni))
    v = st.segmented_control(etichetta, list(opzioni), key=chiave, label_visibility="collapsed")
    return opzioni.get(v)


def _azzera(pagina: str):
    for k in ("ultime", "luogo", "esito"):
        st.session_state.pop(f"rq_f_{pagina}_{k}", None)


def filtri(pagina: str, conta: Callable | None = None, aiuto: str = "") -> S.Campione:
    """La barra dei filtri della pagina. ``conta(campione)`` dice quante partite restano."""
    with st.container(key="rq_filtri", horizontal=True, vertical_alignment="center"):
        st.markdown(f'<div class="rq-fl"><span>Filtri</span>{tip_testo(aiuto)}</div>', unsafe_allow_html=True)
        c = S.Campione(_scelta("Partite", ULTIME, f"rq_f_{pagina}_ultime"),
                       _scelta("Campo", LUOGO, f"rq_f_{pagina}_luogo"),
                       _scelta("Risultato", ESITO, f"rq_f_{pagina}_esito"))
        if conta is not None:
            n = conta(c)
            st.markdown(f'<span class="rq-conta">{n} {"partita" if n == 1 else "partite"}</span>',
                        unsafe_allow_html=True)
        if not S.tutte(c):
            st.button("Azzera i filtri", key=f"rq_f_{pagina}_azzera", type="tertiary", on_click=_azzera,
                      args=(pagina,))
    return c


# ------------------------------------------------------------------ scelte salvate

def _k_sel(pagina: str) -> str:
    return f"rq_sel_{pagina}"


def _archivio_chiave(a: App, pagina: str) -> str:
    return f"riquadri:{pagina}:{a.autore}"


def _base(catalogo: list[Riquadro]) -> list[str]:
    return [r.chiave for r in catalogo if r.base]


def scelti(a: App, pagina: str, catalogo: list[Riquadro]) -> list[str]:
    """I riquadri in pagina, nell'ordine scelto (alla prima apertura: quelli salvati o la vista essenziale)."""
    k = _k_sel(pagina)
    valide = {r.chiave for r in catalogo}
    if k not in st.session_state:
        salvati = None
        try:
            salvati = a.archivio.video_dati(a.club, _archivio_chiave(a, pagina))
        except Exception:  # noqa: BLE001  (archivio non raggiungibile: vista essenziale)
            salvati = None
        elenco = [c for c in (salvati or {}).get("riquadri", []) if c in valide] if salvati else None
        st.session_state[k] = elenco if elenco is not None else _base(catalogo)
    return [c for c in st.session_state[k] if c in valide]


def _salva(a: App, pagina: str, elenco: list[str]):
    st.session_state[_k_sel(pagina)] = list(elenco)
    st.session_state.pop(f"rq_ms_{pagina}", None)          # l'elenco in «Personalizza» si riallinea
    try:
        a.archivio.set_video_dati(a.club, _archivio_chiave(a, pagina), {"riquadri": list(elenco)})
    except Exception as e:  # noqa: BLE001  (resta valida per la sessione)
        print(f"riquadri: scelte non salvate ({type(e).__name__}: {e})", flush=True)


def _togli(a: App, pagina: str, chiave: str):
    _salva(a, pagina, [c for c in st.session_state.get(_k_sel(pagina), []) if c != chiave])


def _aggiungi(a: App, pagina: str, widget: str):
    chiave = st.session_state.get(widget)
    st.session_state[widget] = None
    attuali = list(st.session_state.get(_k_sel(pagina), []))
    if chiave and chiave not in attuali:
        _salva(a, pagina, attuali + [chiave])


def _da_elenco(a: App, pagina: str):
    _salva(a, pagina, list(st.session_state.get(f"rq_ms_{pagina}") or []))
    st.session_state[f"rq_ms_{pagina}"] = list(st.session_state[_k_sel(pagina)])


def _disponibili(catalogo: list[Riquadro], cx) -> list[Riquadro]:
    out = []
    for r in catalogo:
        try:
            if r.serve is None or r.serve(cx):
                out.append(r)
        except Exception:  # noqa: BLE001  (un controllo che fallisce non toglie la pagina)
            out.append(r)
    return out


def personalizza(a: App, pagina: str, catalogo: list[Riquadro], cx):
    """Il menu «Personalizza la pagina»: quali riquadri e in che ordine."""
    disp = _disponibili(catalogo, cx)
    titoli = {r.chiave: f"{genere.t(r.gruppo)} · {genere.t(r.titolo)}" for r in disp}
    with st.popover("Personalizza la pagina", key=f"rq_pers_{pagina}"):
        k = f"rq_ms_{pagina}"
        if k not in st.session_state:
            st.session_state[k] = [c for c in scelti(a, pagina, catalogo) if c in titoli]
        st.multiselect("Riquadri della pagina, nell'ordine in cui compaiono", list(titoli),
                       format_func=titoli.get, key=k, on_change=_da_elenco, args=(a, pagina),
                       help="Togli un riquadro con la ✕, aggiungine uno dall'elenco: l'ultimo aggiunto va in "
                            "fondo. Per cambiare l'ordine togli e riaggiungi. Le scelte restano salvate.")
        c1, c2 = st.columns(2)
        c1.button("Vista essenziale", key=f"rq_ess_{pagina}", width="stretch", on_click=_salva,
                  args=(a, pagina, [c for c in _base(catalogo) if c in titoli]))
        c2.button("Tutti i riquadri", key=f"rq_tutti_{pagina}", width="stretch", on_click=_salva,
                  args=(a, pagina, [r.chiave for r in disp]))


# ------------------------------------------------------------------ griglia

def titolo(testo: str, nota: str = "", chiave: str | None = None):
    """Titolo di un riquadro (stesso segno dei titoli di sezione, così la guida lo trova)."""
    k = chiave or TIPS.get(testo)
    st.markdown(f'<div class="sec rq-t"><span class="t">{esc(genere.t(testo))}</span>{tip(k)}'
                f'<span class="d">{esc(genere.t(nota))}</span></div>', unsafe_allow_html=True)


def impagina(riquadri: list[Riquadro]) -> list[list[Riquadro]]:
    """Le righe della griglia: i riquadri si affiancano finché ci stanno nelle 6 colonne."""
    righe, riga, somma = [], [], 0
    for r in riquadri:
        w = max(1, min(COLONNE, r.larghezza))
        if riga and somma + w > COLONNE:
            righe.append(riga)
            riga, somma = [], 0
        riga.append(r)
        somma += w
    if riga:
        righe.append(riga)
    return righe


def _carta(a: App, pagina: str, r: Riquadro, cx, attivi: bool, vuoto: bool = False, filtrato=None,
           campione=None):
    """``filtrato``: rende il contesto della pagina ricalcolato sulle partite dei filtri; i riquadri che non
    li gestiscono da sé (``filtri``) e non sono legati alla stagione (``stagione``) si disegnano con quello."""
    segue = attivi and not r.filtri and not r.stagione and filtrato is not None
    with st.container(border=True, key=f"rq_c_{r.chiave}"):
        st.button("✕", key=f"rq_x_{pagina}_{r.chiave}", type="tertiary", help="Togli il riquadro dalla pagina",
                  on_click=_togli, args=(a, pagina, r.chiave))
        if not r.titolo_proprio:
            titolo(r.titolo, r.nota)
        if vuoto and (r.filtri or segue):         # nessuna partita con i filtri scelti
            if r.titolo_proprio:
                titolo(r.titolo)
            st.markdown('<div class="note">Nessuna partita con questi filtri.</div>', unsafe_allow_html=True)
            return
        if segue:
            st.markdown(f'<div class="rq-segue">{esc(S.etichetta(campione).capitalize())}</div>',
                        unsafe_allow_html=True)
        elif attivi and not r.filtri:
            st.markdown('<div class="rq-fisso">Tutta la stagione · non segue i filtri</div>',
                        unsafe_allow_html=True)
        try:
            r.disegna(filtrato() if segue else cx)
        except Exception as e:  # noqa: BLE001  (un riquadro che fallisce non ferma la pagina)
            if r.titolo_proprio:
                titolo(r.titolo)
            st.markdown('<div class="note">Riquadro non disponibile con questi dati.</div>',
                        unsafe_allow_html=True)
            print(f"riquadro {pagina}/{r.chiave}: {type(e).__name__}: {e}", flush=True)


def griglia(a: App, pagina: str, catalogo: list[Riquadro], cx, campione=None, vuoto: bool = False,
            filtrato: Callable | None = None):
    """I riquadri scelti, in griglia, e in fondo «Aggiungi un riquadro». ``filtrato()``: il contesto della
    pagina ricalcolato sulle partite dei filtri (si chiede una volta sola, e solo se un riquadro lo usa)."""
    disp = {r.chiave: r for r in _disponibili(catalogo, cx)}
    in_pagina = [disp[c] for c in scelti(a, pagina, catalogo) if c in disp]
    attivi = campione is not None and not S.tutte(campione)
    if filtrato is not None:
        calcola, memo = filtrato, []

        def filtrato():
            if not memo:
                memo.append(calcola())
            return memo[0]
    with st.container(key="rq_griglia"):
        for riga in impagina(in_pagina):
            if len(riga) == 1:
                _carta(a, pagina, riga[0], cx, attivi, vuoto, filtrato, campione)
                continue
            for col, r in zip(st.columns([r.larghezza for r in riga]), riga):
                with col:
                    _carta(a, pagina, r, cx, attivi, vuoto, filtrato, campione)
        if not in_pagina:
            st.markdown('<div class="note">Nessun riquadro in pagina: aggiungine uno qui sotto o torna alla '
                        'vista essenziale da «Personalizza la pagina».</div>', unsafe_allow_html=True)
    fuori = [r for r in disp.values() if r not in in_pagina]
    if not fuori:
        return
    with st.container(key="rq_aggiungi"):
        st.markdown('<div class="sec rq-agg"><span class="t">Aggiungi un riquadro</span><span class="d">resta '
                    'in pagina anche ai prossimi accessi</span></div>', unsafe_allow_html=True)
        gruppi: dict[str, list[Riquadro]] = {}
        for r in fuori:
            gruppi.setdefault(r.gruppo, []).append(r)
        for g, voci in gruppi.items():
            nomi = {r.chiave: r.titolo for r in voci}
            w = f"rq_add_{pagina}_{g}"
            st.pills(g, list(nomi), format_func=nomi.get, key=w, on_change=_aggiungi, args=(a, pagina, w))
