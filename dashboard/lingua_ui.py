"""La piattaforma in inglese per i club dei campionati esteri.

Le pagine restano scritte in italiano: quando l'inglese è attivo (basket.lingua) i testi passano dal
catalogo di traduzione nel momento in cui arrivano a Streamlit. Si agganciano qui, una volta sola:
- i testi (markdown, caption, avvisi, intestazioni) e le etichette e gli aiuti dei controlli;
- le opzioni dei controlli: si traduce solo ciò che si vede, il valore scelto resta quello italiano;
- i titoli delle pagine nella navigazione.
Tabelle e grafici si traducono in dashboard/ui.py (show, plot)."""

import contextvars
import functools
import html
import re

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from basket import genere, regolamento
from basket import lingua as L

_FATTO = False
# testi: primo argomento (body) e aiuto
_TESTI = ("markdown", "caption", "info", "warning", "success", "error", "toast", "subheader", "header",
          "title", "write")
# controlli: etichetta (primo argomento), aiuto, segnaposto
_CONTROLLI = ("button", "download_button", "link_button", "form_submit_button", "checkbox", "toggle",
              "text_input", "text_area", "number_input", "slider", "select_slider", "date_input", "time_input",
              "file_uploader", "expander", "popover", "metric", "color_picker", "chat_input", "page_link")
# controlli con opzioni
_OPZIONI = ("selectbox", "multiselect", "radio", "pills", "segmented_control", "select_slider")
_HTML_PROTETTO = re.compile(r"(?is)(<(svg|style|script)\b.*?</\2>)")


def _t(x):
    return genere.t(x) if isinstance(x, str) else x


_TAG = re.compile(r"(<[^>]+>)")
# attributi con testo che si legge (suggerimenti al passaggio, lettori di schermo, segnaposto)
_ATTRIBUTI = re.compile(r'(\s(?:title|aria-label|placeholder|alt|data-tip)=")([^"]+)(")')


def _attributi(tag: str) -> str:
    if "=" not in tag:
        return tag
    return _ATTRIBUTI.sub(lambda m: m.group(1) + html.escape(L.traduci(html.unescape(m.group(2)))) + m.group(3),
                          tag)


def _testo_html(x: str) -> str:
    """HTML senza blocchi protetti: si traduce il testo tra i tag (con le entità sciolte) e i testi
    degli attributi che si leggono (title, aria-label, placeholder, alt)."""
    out = []
    for p in _TAG.split(x):
        if not p:
            out.append(p)
        elif p.startswith("<") and p.endswith(">"):
            out.append(_attributi(p))
        elif "&" in p:
            out.append(html.escape(L.traduci(html.unescape(p)), quote=False))
        else:
            out.append(L.traduci(p))
    return "".join(out)


def _html(x):
    """Un testo con HTML: si traduce tutto tranne SVG, stili e script."""
    if not isinstance(x, str):
        return x
    if "<" not in x:
        return _testo_html(x) if "&" in x else L.traduci(x)
    parti = _HTML_PROTETTO.split(x)
    out, salta = [], 0
    for i, p in enumerate(parti):
        if salta:
            salta -= 1
            continue
        if i % 3 == 1:                       # blocco protetto (e il nome del tag, subito dopo)
            out.append(p)
            salta = 1
        else:
            out.append(_testo_html(p))
    return "".join(out)


def _avvolgi_testo(f):
    @functools.wraps(f)
    def g(*a, **k):
        if L.inglese():
            a = list(a)
            i = 1 if a and isinstance(a[0], DeltaGenerator) else 0
            if len(a) > i:
                a[i] = _html(a[i])
            if "body" in k:
                k["body"] = _html(k["body"])
            if "help" in k:
                k["help"] = _t(k["help"])
        return f(*a, **k)
    return g


# ciò che la pagina decide per i testi: lingua, nomi propri, femminile, regole del campionato
_STATO = (L._LINGUA, L._NOMI, genere._ATTIVO, regolamento._ATTIVE)


def al_clic(crea):
    """Il file di un pulsante di download creato solo al clic, con la lingua della pagina.

    Streamlit chiama la funzione più tardi e fuori dalla pagina, dove lingua, femminile e regole
    tornano ai valori di partenza: senza questo il PDF chiesto da una pagina in inglese usciva in
    italiano. I valori si leggono ora e si rimettono solo durante la creazione del file."""
    stato = [(v, v.get()) for v in _STATO]

    def nella_pagina():
        for v, x in stato:
            v.set(x)
        return crea()

    @functools.wraps(crea)
    def avvolto():
        return contextvars.copy_context().run(nella_pagina)
    return avvolto


def _avvolgi_download(f):
    @functools.wraps(f)
    def g(*a, **k):
        a = list(a)
        i = (1 if a and isinstance(a[0], DeltaGenerator) else 0) + 1      # etichetta, poi il file
        if len(a) > i and callable(a[i]):
            a[i] = al_clic(a[i])
        elif callable(k.get("data")):
            k["data"] = al_clic(k["data"])
        return f(*a, **k)
    return g


def _blocca_download(f):
    """Accesso dimostrativo: ogni pulsante di scaricamento della piattaforma resta spento e senza file."""
    @functools.wraps(f)
    def g(*a, **k):
        from . import ui
        if not ui.sola_lettura():
            return f(*a, **k)
        a = list(a)
        i = (1 if a and isinstance(a[0], DeltaGenerator) else 0) + 1      # etichetta, poi il file
        if len(a) > i:
            a[i] = b""
        else:
            k["data"] = b""
        k.pop("on_click", None)
        k.update(disabled=True, help=ui.DEMO_AIUTO)
        return f(*a, **k)
    return g


def _avvolgi_controllo(f, opzioni: bool):
    @functools.wraps(f)
    def g(*a, **k):
        if L.inglese():
            a = list(a)
            i = 1 if a and isinstance(a[0], DeltaGenerator) else 0
            if len(a) > i:
                a[i] = _t(a[i])
            for chiave in ("label", "help", "placeholder", "value_if_empty"):
                if chiave in k:
                    k[chiave] = _t(k[chiave])
            if opzioni:
                ff = k.get("format_func")
                k["format_func"] = (lambda v, ff=ff: _t(ff(v))) if ff else (lambda v: _t(str(v)))
        return f(*a, **k)
    return g


def _avvolgi_tabs(f):
    @functools.wraps(f)
    def g(*a, **k):
        if L.inglese():
            a = list(a)
            i = 1 if a and isinstance(a[0], DeltaGenerator) else 0
            if len(a) > i:
                a[i] = [_t(x) for x in a[i]]
        return f(*a, **k)
    return g


def installa() -> None:
    """Aggancia la traduzione ai metodi di Streamlit (una volta per processo)."""
    global _FATTO
    if _FATTO:
        return
    _FATTO = True
    for nome in _TESTI + _CONTROLLI + _OPZIONI + ("tabs",):
        metodo = getattr(DeltaGenerator, nome, None)
        if metodo is None:
            continue
        if nome == "tabs":
            nuovo = _avvolgi_tabs(metodo)
        elif nome in _TESTI:
            nuovo = _avvolgi_testo(metodo)
        else:
            nuovo = _avvolgi_controllo(metodo, nome in _OPZIONI)
            if nome == "download_button":
                nuovo = _blocca_download(_avvolgi_download(nuovo))
        setattr(DeltaGenerator, nome, nuovo)
        # st.markdown & co. sono metodi già legati al contenitore principale: si rilegano
        legato = getattr(st, nome, None)
        if getattr(legato, "__self__", None) is not None:
            setattr(st, nome, nuovo.__get__(legato.__self__))
    pagina = st.Page

    class Pagina(pagina):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)

        @property
        def title(self):
            return _t(self._title) if L.inglese() else self._title

        @title.setter
        def title(self, v):
            self._title = v
    st.Page = Pagina
    navigazione = st.navigation

    @functools.wraps(navigazione)
    def nav(pagine, *a, **k):
        if L.inglese() and isinstance(pagine, dict):
            pagine = {_t(sezione): v for sezione, v in pagine.items()}
        return navigazione(pagine, *a, **k)
    st.navigation = nav


def scegli(utente: dict) -> str:
    """Lingua della sessione: quella scelta dall'utente, altrimenti quella del campionato del club
    (inglese per i campionati esteri). Amministratore e demo: italiano, finché non cambiano."""
    if st.query_params.get("lingua") in ("it", "en"):      # link con la lingua (?lingua=en)
        st.session_state["lingua"] = st.query_params["lingua"]
    lg = st.session_state.get("lingua") or utente.get("lingua")
    if lg not in ("it", "en"):
        lg = st.session_state.get("_lingua_club")
        if lg is None:
            lg = "it"
            if utente.get("club") and not utente.get("demo"):
                from basket import config, db, scouting
                try:
                    conn = db.connect(config.DB_PATH, readonly=True)
                    trovate = scouting.find_team(conn, utente["club"])
                    if len(trovate) == 1:
                        r = conn.execute("select campionato_id from squadre where squadra_id=?",
                                         (int(trovate[0][0]),)).fetchone()
                        lg = L.di_campionato(r[0] if r else None)
                except Exception:            # noqa: BLE001 (database non pronto: italiano)
                    lg = "it"
            st.session_state["_lingua_club"] = lg
    L.imposta(lg)
    return lg
