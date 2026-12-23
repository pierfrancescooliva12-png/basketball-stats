"""Pagine della dashboard e loro organizzazione in aree (navigazione in alto).

Ogni pagina è calcolata solo quando è aperta. Le pagine che lavorano su una squadra o un
giocatore non partono mai vuote: propongono la prossima avversaria della squadra del club
o una scelta rapida.
"""

import pandas as pd
import streamlit as st

from . import lavagna_ui, nuove, previsioni_ui
from .stato import App
from .ui import (
    note_html,
    riservata,
    section,
    short,
    sola_lettura,
    titolo_pagina,
)

APP: App | None = None
PAGINE: dict = {}

# pagine della propria squadra: con una squadra del club valgono solo per quella
MIE = {"mia-squadra", "sviluppo", "allenamento", "live", "lavagna", "area-squadra", "avvisi", "anteprima",
       "mercato"}
# pagine sull'avversaria: entrandoci si aprono sulla prossima avversaria
AVVERSARIA = {"scouting", "lavagna-avversaria"}
# previsioni (anteprima con le probabilità, pronostici e proiezione): solo per l'amministratore
SOLO_ADMIN = {"anteprima", "proiezione"}
# lega a conference (NCAA) aperta per intero, «Tutte»: le pagine che restano su tutta la lega (dai
# tabellini). Le altre lavorano sulla cronaca: scelta una squadra, si aprono sulla sua conference
NAZIONALI = {"", "home", "chiedi", "guida", "giocatori", "mercato", "confronto", "classifica", "squadre", "partite",
             "amministrazione"}
# pagine su un campionato intero con le previsioni: con «Tutte» passano a una conference
SOLO_CONFERENCE = {"anteprima", "proiezione"}


# accesso dimostrativo (solo visualizzazione): gli strumenti di lavoro non si aprono. Al loro posto c'è
# che cosa fanno, in una frase: chi prova la piattaforma sa che esistono, senza vederne il funzionamento
RISERVATE = {
    "assistente": ("Chiedi ad ASSIST", "Le domande sui dati del campionato in parole vostre, con la risposta in "
                                       "numeri, grafici e report."),
    "guida": ("Guida", "La guida completa della piattaforma, pagina per pagina."),
    "lavagna": ("Lavagna dei giochi", "I vostri giochi disegnati, salvati nel playbook del club e inseriti nei "
                                      "report."),
    "lavagna_avv": ("Lavagna dell'avversaria", "I giochi dell'avversaria disegnati dallo staff, dentro lo "
                                               "scouting."),
    "allenamento": ("Programmi di allenamento", "Le sedute di allenamento costruite sui numeri della squadra e "
                                                "dei singoli giocatori."),
    "area": ("Area squadra", "I link personali per i giocatori e i materiali che lo staff condivide con la "
                             "squadra."),
    "video": ("Video tagging", "Il video della partita con le segnalazioni dello staff e le statistiche delle "
                               "situazioni di gioco."),
}


def admin_vero(utente: dict | None) -> bool:
    """Amministratore della piattaforma (non la demo, che ha il ruolo admin ma non i suoi permessi)."""
    u = utente or {}
    return u.get("ruolo") == "admin" and not u.get("demo")


def disponibile(chiave: str) -> bool:
    """La pagina c'è nel menu di chi sta usando la piattaforma."""
    return chiave not in SOLO_ADMIN or admin_vero(APP.utente if APP else None)


def data_it(d) -> str:
    try:
        return pd.Timestamp(str(d)[:10]).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return str(d)[:10]


# ------------------------------------------------------------------ scelte rapide

def scegli_squadra(a: App, motivo: str):
    """Griglia di pulsanti per scegliere la squadra (al posto di una pagina vuota)."""
    note_html(motivo)
    # in ordine alfabetico del nome mostrato (la città), non del nome con lo sponsor
    teams = sorted(a.profile.itertuples(), key=lambda r: short(r.squadra).lower())
    if len(teams) > 60:         # tutta una lega (NCAA): troppe per una griglia, si sceglie dal filtro
        note_html("Scegli la squadra dal filtro in alto: puoi scrivere parte del nome.")
        return
    cols = st.container(key="scegli_squadra").columns(4)
    for i, r in enumerate(teams):
        cols[i % 4].button(short(r.squadra), key=f"pick_{r.squadra_id}", width="stretch",
                           help=r.squadra, on_click=imposta, kwargs={"f_sq": r.squadra_id, "_naviga": False})


def scegli_giocatore(a: App):
    pool = a.players if a.sq is None else a.players[a.players["squadra_id"] == a.sq]
    pool = pool.sort_values("minuti", ascending=False)
    opts = {(r.giocatore_id, r.squadra_id): f"{r.giocatore} · {r.squadra}"
            for r in pool.itertuples()}
    note_html("Scegli un giocatore: puoi scrivere parte del nome.")
    def scelto():
        k = st.session_state.get("pick_g")
        if k is not None:
            st.session_state["f_sq"], st.session_state["f_g"] = k[1], k
            st.session_state["pick_g"] = None
    st.selectbox("Giocatore", [None] + list(opts), key="pick_g", on_change=scelto,
                 format_func=lambda k: "Cerca…" if k is None else opts[k],
                 label_visibility="collapsed")


def prossima_avversaria(a: App) -> int | None:
    mia = a.utente.get("squadra_id")
    if mia is None:
        return None
    ng = a.ctx.next_game(mia)
    if not ng:
        return None
    avv = ng["ospite_id"] if ng["casa_id"] == mia else ng["casa_id"]
    return avv if avv in set(a.profile["squadra_id"]) else None


def imposta(_naviga: bool = True, **stato):
    """Callback dei pulsanti: imposta i filtri prima che la pagina venga ridisegnata.

    ``_naviga``: il pulsante apre poi un'altra pagina (False: resta sulla stessa)."""
    for k, v in stato.items():
        st.session_state[k] = v
    st.session_state["_scelta"] = True      # scelta esplicita: non sostituirla con la prossima avversaria
    # il pulsante riesegue prima la pagina in cui si trova (che consuma «_scelta») e solo dopo apre
    # quella nuova: «_vai» resta fino all'ingresso nella nuova pagina
    if _naviga:
        st.session_state["_vai"] = True


def pulsante(col, etichetta: str, pagina: str, primary: bool = False, chiave: str = "", **stato):
    """Pulsante che imposta i filtri e apre un'altra pagina. ``chiave``: distingue due pulsanti uguali
    nella stessa pagina (lo stesso riquadro per due squadre)."""
    if col.button(etichetta, type="primary" if primary else "secondary", width="stretch",
                  on_click=imposta, kwargs=stato, key=f"vai_{pagina}_{etichetta}{chiave}"):
        st.switch_page(PAGINE[pagina])


# ------------------------------------------------------------------ Home

def home():
    from . import home_ui
    home_ui.render(APP)
    if APP.utente.get("demo"):
        from . import accesso_ui
        accesso_ui.primo_accesso()


# ------------------------------------------------------------------ pagine delle aree

def p_scouting():
    a = APP
    if a.sq is None:
        titolo_pagina("Scouting", "report completo su una squadra")
        scegli_squadra(a, "Scegli la squadra da analizzare.")
        return
    from . import scouting_ui
    scouting_ui.render(a)


def p_anteprima():
    titolo_pagina("Anteprima", "probabilità, perché, scenari e chiavi della partita")
    nuove.render_anteprima(APP)


def p_proiezione():
    """Pronostici della giornata, proiezione della classifica e affidabilità in una pagina
    (prima erano tre). Gli utenti dei club vedono solo la proiezione."""
    a = APP
    club = bool(a.utente.get("club")) and not a.utente.get("demo")
    if club:
        titolo_pagina("Proiezione della classifica", "dove può arrivare ogni squadra")
        previsioni_ui.render_proiezione(a)
        return
    titolo_pagina("Pronostici e classifica", "le partite della giornata e dove può arrivare ogni squadra")
    section("Pronostici della giornata", "probabilità, margine e punti attesi di ogni partita in programma",
            key=None)
    from . import pronostici_ui
    pronostici_ui.render(a)
    section("Proiezione della classifica", "dove può arrivare ogni squadra", key=None)
    previsioni_ui.render_proiezione(a)
    section("Affidabilità delle previsioni", "quanto ci hanno preso finora", key=None)
    if st.toggle("Mostra la validazione su 3 stagioni e il registro delle previsioni", key="mostra_affidabilita"):
        previsioni_ui.render_affidabilita(a)


def p_lavagna_avv():
    a = APP
    titolo_pagina("Lavagna dell'avversaria",
                  "i suoi giochi, fase per fase: finiscono anche nel PDF di scouting")
    sid = a.sq if a.sq is not None else prossima_avversaria(a)
    if sid is None:
        scegli_squadra(a, "Scegli l'avversaria di cui disegnare i giochi.")
        return
    nome = a.profile.set_index("squadra_id").loc[sid, "squadra"]
    note_html(f"Giochi di {nome}. Per un'altra squadra cambia il filtro Squadra in alto.")
    lavagna_ui.render(a, sid, "avversaria", f"Giochi di {nome}", nome)


def p_squadre():
    from . import campionato_ui
    campionato_ui.render(APP, "squadre")


def p_giocatori():
    from . import campionato_ui
    campionato_ui.render(APP, "giocatori")


def p_giocatore():
    a = APP
    if a.gsel is None:
        titolo_pagina("Scheda giocatore")
        scegli_giocatore(a)
        return
    from . import giocatore_ui
    giocatore_ui.render(a)


def p_mercato():
    from . import mercato_ui
    mercato_ui.render_mercato(APP)


def p_confronto():
    from . import mercato_ui
    mercato_ui.render_confronto(APP)


def p_mia():
    from . import mia_ui
    mia_ui.render(APP)


def p_sviluppo():
    titolo_pagina("Sviluppo dei giocatori", "cosa fanno bene, cosa fanno male, dove migliorare")
    from . import sviluppo_ui
    sviluppo_ui.render(APP)


def p_allenamento():
    titolo_pagina("Programmi di allenamento", "sedute, esercizi e quintetti da lavorare, pronti da stampare")
    from . import allenamento_ui
    allenamento_ui.render(APP)


def p_live():
    titolo_pagina("Live", "la partita in diretta, con i suggerimenti per lo staff")
    from . import live_ui
    live_ui.render(APP)


def p_lavagna():
    titolo_pagina("Lavagna", "i vostri giochi, fase per fase")
    lavagna_ui.render_nostri(APP)


def p_area():
    titolo_pagina("Area squadra", "i link per i giocatori e i materiali che lo staff condivide con la squadra")
    from . import area_staff_ui
    area_staff_ui.render(APP)


def p_video():
    titolo_pagina("Video tagging", "la cronaca e le vostre segnalazioni sul video della partita, che resta sul dispositivo")
    from . import telestrator_ui
    telestrator_ui.render(APP)


def p_avvisi():
    titolo_pagina("Avvisi", "cosa è cambiato dopo l'ultima giornata")
    nuove.render_avvisi(APP)


def p_classifica():
    """La classifica e il campionato in numeri: leader e mappa delle squadre."""
    from . import campionato_ui
    campionato_ui.render(APP, "campionato")


def p_partite():
    titolo_pagina("Partite", "box score, statistiche avanzate, andamento")
    from . import partita_ui
    partita_ui.render(APP)


def p_admin():
    titolo_pagina("Amministrazione", "utenti e accessi dei club")
    from . import admin_ui
    admin_ui.render(APP)


def p_guida():
    from . import guida
    guida.pagina(APP)


def p_assistente():
    from . import assistente_ui
    assistente_ui.pagina(APP)


def _con_guida(fn, chiave):
    """La pagina e, in coda, la sua demo guidata (che illumina le parti quando sono disegnate)."""
    def pagina():
        if sola_lettura():
            if chiave in RISERVATE:
                titolo, descrizione = RISERVATE[chiave]
                titolo_pagina(titolo)
                riservata(descrizione)
                return
            fn()                           # la pagina si vede, senza la demo guidata che la spiega
            return
        fn()
        from . import guida
        guida.tour(APP, chiave)
    pagina.__name__ = fn.__name__      # st.Page riconosce la pagina dal nome della funzione
    return pagina


def mappa(admin: bool = False, club: bool = False) -> dict:
    def P(fn, titolo, url, chiave, default=False, icona=None, nascosta=False):
        pg = st.Page(_con_guida(fn, chiave), title=titolo, url_path=url, default=default, icon=icona,
                     visibility="hidden" if nascosta else "visible")
        PAGINE[chiave] = pg
        return pg
    pagine = {
        "": [P(home, "Home", "home", "home", default=True, icona=":material/home:"),
             P(p_assistente, "Chiedi ad ASSIST", "chiedi", "assistente", icona=":material/chat:"),
             P(p_guida, "Guida", "guida", "guida", icona=":material/help:")],
        "Avversaria": [P(p_scouting, "Scouting", "scouting", "scouting"),
                       P(p_lavagna_avv, "Lavagna dell'avversaria", "lavagna-avversaria",
                         "lavagna_avv")],
        # la scheda di un giocatore si apre dai nomi (elenco, scouting, mercato): non è nel menu
        "Mercato": [P(p_mercato, "Mercato", "mercato", "mercato"),
                    P(p_confronto, "Confronto giocatori", "confronto", "confronto"),
                    P(p_giocatore, "Scheda giocatore", "giocatore", "giocatore", nascosta=True)],
        "La mia squadra": [P(p_mia, "La mia squadra", "mia-squadra", "mia"),
                           P(p_sviluppo, "Sviluppo dei giocatori", "sviluppo", "sviluppo"),
                           P(p_allenamento, "Programmi di allenamento", "allenamento", "allenamento"),
                           P(p_live, "Live · partita in diretta", "live", "live"),
                           P(p_lavagna, "Lavagna dei giochi", "lavagna", "lavagna"),
                           P(p_area, "Area squadra", "area-squadra", "area"),
                           P(p_avvisi, "Avvisi", "avvisi", "avvisi")],
        # il video della partita con i tag dello staff: un'area a sé, non una pagina della squadra
        "Video tagging": [P(p_video, "Video tagging", "video", "video")],
        "Campionato": [P(p_classifica, "Classifica", "classifica", "classifica"),
                       P(p_squadre, "Squadre a confronto", "squadre", "squadre"),
                       P(p_giocatori, "Giocatori", "giocatori", "giocatori"),
                       P(p_partite, "Partite", "partite", "partite")],
    }
    if admin:
        # le previsioni restano solo all'amministratore: per gli altri le pagine non esistono (nemmeno da URL)
        previsioni = [P(p_anteprima, "Anteprima e scenari", "anteprima", "anteprima"),
                      P(p_proiezione, "Proiezione della classifica" if club else "Pronostici e classifica",
                        "proiezione", "proiezione")]
        pagine = {**{k: v for k, v in pagine.items() if k in ("", "Avversaria")}, "Previsioni": previsioni,
                  **{k: v for k, v in pagine.items() if k not in ("", "Avversaria")}}
        pagine["Admin"] = [P(p_admin, "Amministrazione", "amministrazione", "admin",
                             icona=":material/admin_panel_settings:")]
    return pagine
