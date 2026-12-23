"""ASSIST offline nella piattaforma: il codice di attivazione dell'utente e il suo rinnovo.

Ogni volta che un utente con l'utenza attiva apre la piattaforma, una pagina invisibile di assistscouting.com
riceve il codice nuovo (30 giorni): lo strumento offline sullo stesso dispositivo resta attivo senza che l'utente
faccia nulla. Se l'utenza viene disattivata il codice non si rinnova e lo strumento si blocca alla scadenza.
"""

from datetime import date, timedelta

import streamlit as st

from basket import attivazione as AT
from basket import config

from .stato import App
from .ui import note_html, sola_lettura

URL = f"https://{config.SITO}/tagging/"
CSS = "<style>.st-key-rinnova_offline {display: none;}</style>"


def _codice(a: App) -> str | None:
    u = a.utente
    if u.get("demo") or sola_lettura() or not a.archivio.permanente:
        return None
    if "_codice_offline" not in st.session_state:
        try:
            st.session_state["_codice_offline"] = AT.codice(a.archivio, u.get("username", ""), u.get("club"))
        except Exception:                      # l'attivazione non deve mai bloccare la piattaforma
            st.session_state["_codice_offline"] = None
    return st.session_state["_codice_offline"]


def rinnova(a: App):
    """Una volta per sessione: il codice nuovo arriva allo strumento offline di questo dispositivo."""
    if st.session_state.get("_offline_rinnovato"):
        return
    c = _codice(a)
    if not c:
        return
    st.session_state["_offline_rinnovato"] = True
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="rinnova_offline"):
        st.iframe(f'<iframe src="{URL}rinnova.html#{c}" title="ASSIST offline" '
                  'style="width:1px;height:1px;border:0"></iframe>', height=1)


def sezione(a: App):
    """Nel Video tagging: il link per aprire (e attivare) ASSIST offline."""
    c = _codice(a)
    with st.expander("ASSIST offline: taggare senza rete", expanded=False):
        note_html("ASSIST offline si apre nel browser e funziona anche senza rete (in palestra, in trasferta): stesse "
                  "categorie, tasti rapidi, zona del tiro ed esportazione per Sportscode, Nacsport ed Excel. A fine "
                  "lavoro il «Pacchetto per ASSIST» si carica qui sopra e i tag entrano nelle statistiche delle "
                  "situazioni. Si può installare come app: nel browser, «Installa» o «Aggiungi a schermata Home». "
                  "Tutti i passi sono in «📘 Come si usa», qui sotto, e nella pagina Guida.")
        if not c:
            note_html("Attivazione non ancora disponibile per questa utenza.")
            return
        scade = (date.today() + timedelta(days=AT.GIORNI)).strftime("%d/%m/%Y")
        st.link_button(f"Apri ASSIST offline · attivo fino al {scade}", f"{URL}#attiva={c}", type="primary")
        note_html(f"L'attivazione dura {AT.GIORNI} giorni e si rinnova da sola ogni volta che aprite la piattaforma "
                  "da questo dispositivo.")
