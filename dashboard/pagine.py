"""Pagine della dashboard e loro organizzazione in aree (navigazione in alto).

Ogni pagina è calcolata solo quando è aperta. Le pagine che lavorano su una squadra o un
giocatore non partono mai vuote: propongono la prossima avversaria della squadra del club
o una scelta rapida.
"""

import pandas as pd
import streamlit as st

from basket import approfondimenti as X
from basket import config, lingua

from . import analisi, chiavi_ui, lavagna_ui, nuove, personalizza_ui, previsioni_ui, schede
from .stato import App
from .ui import (badge_pos, brand_hero, documento, esc, it, kpis, note_html, num, pills, quadrante, section,
                 short, titolo_pagina)

APP: App | None = None
PAGINE: dict = {}

# pagine della propria squadra: con una squadra del club valgono solo per quella
MIE = {"mia-squadra", "sviluppo", "allenamento", "live", "lavagna", "avvisi", "anteprima", "mercato"}
# pagine sull'avversaria: entrandoci si aprono sulla prossima avversaria
AVVERSARIA = {"scouting", "lavagna-avversaria"}
# previsioni (anteprima con le probabilità, pronostici e proiezione): solo per l'amministratore
SOLO_ADMIN = {"anteprima", "proiezione"}
# lega a conference (NCAA) aperta per intero, «Tutte»: le pagine che restano su tutta la lega (dai
# tabellini). Le altre lavorano sulla cronaca: scelta una squadra, si aprono sulla sua conference
NAZIONALI = {"", "home", "chiedi", "guida", "giocatori", "mercato", "classifica", "squadre", "partite",
             "amministrazione"}
# pagine su un campionato intero con le previsioni: con «Tutte» passano a una conference
SOLO_CONFERENCE = {"anteprima", "proiezione"}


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


def pulsante(col, etichetta: str, pagina: str, primary: bool = False, **stato):
    """Pulsante che imposta i filtri e apre un'altra pagina."""
    if col.button(etichetta, type="primary" if primary else "secondary", width="stretch",
                  on_click=imposta, kwargs=stato, key=f"vai_{pagina}_{etichetta}"):
        st.switch_page(PAGINE[pagina])


# ------------------------------------------------------------------ Home

def home():
    _home()
    if APP.utente.get("demo"):
        from . import accesso_ui
        accesso_ui.primo_accesso()


def _home():
    a = APP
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
                     on_change=lambda: st.session_state.update(
                         mia_demo=st.session_state["w_mia"]),
                     format_func=lambda s: "Scegli…" if s is None else nomi[s],
                     placeholder="Scegli la tua squadra…")
    if mia is None:
        note_html("Scegli la tua squadra per vedere la prossima avversaria, l'ultima partita e "
                  "gli avvisi della settimana.")
        _home_campionato(a)
        return

    pr = a.profile.set_index("squadra_id")
    me = pr.loc[mia]
    cl = schede.classifica(a)
    pos = cl.set_index("squadra_id")["pos"].get(mia)
    forma = (a.bs_c[a.bs_c["squadra_id"] == mia].sort_values(["data", "partita_id"])["vinta"]
             .tail(5).map({True: "V", False: "P", 1: "V", 0: "P"}).tolist())
    if lingua.inglese():                              # V/P -> W/L
        forma = ["W" if f == "V" else "L" for f in forma]
    ng = a.ctx.next_game(mia)
    avv = prossima_avversaria(a)
    from basket import report_extra as R
    ultima = R.ultima_partita(a.ctx, mia)

    from . import locandina
    cards = []
    # prossima partita
    if ng:
        in_casa = ng["casa_id"] == mia
        nome_avv = ng["ospite"] if in_casa else ng["casa"]
        pv = ng.get("previsione")
        prob = (pv["prob_casa"] if in_casa else 1 - pv["prob_casa"]) if pv else None
        fis = analisi.fisico_prossima(a, ng)
        righe = [("Punteggio atteso", f"{pv['punti_casa']:.0f}-{pv['punti_ospite']:.0f}"
                  if pv else "–")]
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
        cards.append(_card("Prossima partita", f"vs {esc(nome_avv)}",
                           f"{locandina.giornata(ng['giornata'])} · {data_it(ng['data'])} "
                           f"{esc(ng['ora'] or '')} · {'in casa' if in_casa else 'in trasferta'}"
                           + chiave, righe,
                           quadrante(prob, "Probabilità di vittoria", short(a.ctx.nomi_squadre.get(mia, "Voi")),
                                     short(nome_avv), colore="var(--accent)", fondo="var(--line-2)")
                           if prob is not None else ""))
    else:
        cards.append(_card("Prossima partita", "Calendario concluso", "", []))
    # ultima partita
    if ultima:
        try:
            r = R.riepilogo_partita(a.ctx, mia, ultima, a.archivio.goals(a.club))
            riga = r["riga"]
            cards.append(_card("Ultima partita",
                               f"{('W' if r['vinta'] else 'L') if lingua.inglese() else ('V' if r['vinta'] else 'P')} "
                               f"{int(riga['punti'])}-{int(riga['punti_subiti'])} vs {esc(r['avversario'])}",
                               esc(it(" ".join(lingua.t(f) for f in r["frasi"][:2]))), []))
        except ValueError:
            pass
    # la mia squadra
    righe = [("Record", f"{int(me['vinte'])}-{int(me['perse_partite'])}"),
             ("Classifica", f"{int(pos)}°" if pd.notna(pos) else "–"),
             ("Net rating", num(me["net_rtg"], 1, signed=True)),
             ("Forma", " ".join(forma) or "–")]
    cards.append(_card("La tua squadra", esc(me["squadra"]),
                       "Net rating " + badge_pos(X.posizione(pr["net_rtg"], mia)), righe))
    if ng:
        locandina.render(a, ng["casa_id"], ng["ospite_id"], "Prossima partita",
                         locandina.info_partita(ng))
    st.markdown(f'<div class="cards tre">{"".join(cards)}</div>', unsafe_allow_html=True)

    anteprima = disponibile("anteprima")
    c = st.columns(4 if anteprima else 3)
    if avv is not None:
        pulsante(c[0], "Scouting dell'avversaria", "scouting", primary=True, f_sq=avv)
        if anteprima:
            pulsante(c[1], "Anteprima della partita", "anteprima", f_sq=mia)
        with c[-2]:
            documento(f"home_pdf_{avv}_{mia}", "Prepara il PDF avversaria", "⬇ PDF avversaria",
                      lambda: nuove._pdf(a.ctx, a.mtime, a.stagione, avv, mia, lavagna_ui.giochi_json(a, avv),
                                         nuove.note_json(a, avv), nuove.situazioni_json(a, avv),
                                         personalizza_ui.json_salvate(a, "prepartita", avv)),
                      f"scouting_{analisi.slug(pr.loc[avv, 'squadra'])}.pdf", "application/pdf", largo=True)
    if ultima:
        with c[-1]:
            documento(f"home_post_{mia}_{ultima}", "Prepara il PDF post-partita", "⬇ PDF post-partita",
                      lambda: analisi.pdf_post_partita(a, mia, ultima),
                      f"post_partita_{analisi.slug(me['squadra'])}.pdf", "application/pdf", largo=True)

    if avv is not None:
        from . import spaccato_ui
        spaccato_ui.dove_breve(a, avv, f"La prossima avversaria · {short(pr.loc[avv, 'squadra'])}")
    al = a.ctx.alerts
    if al is not None and not al.empty:
        mine = al[al["squadra_id"].isin([mia, avv])]
        if not mine.empty:
            section("Avvisi della settimana", "tua squadra e prossima avversaria")
            pills([f"{r.squadra} · {r.giocatore + ': ' if isinstance(r.giocatore, str) else ''}"
                   f"{r.testo}" for r in mine.head(8).itertuples()], "pos", "")
    c = st.columns(4)
    pulsante(c[0], "Vai a La mia squadra →", "mia")
    pulsante(c[1], "Lavagna dei giochi →", "lavagna")
    if avv is not None:
        pulsante(c[2], "Lavagna dell'avversaria →", "lavagna_avv", f_sq=avv)
    pulsante(c[3], "Programma di allenamento →", "allenamento")


def _card(h: str, t: str, m: str, righe: list[tuple[str, str]], extra: str = "") -> str:
    row = "".join(f"<div><small>{esc(k)}</small><span class='big' style='font-size:1.5rem'>"
                  f"{esc(it(v))}</span></div>" for k, v in righe)
    return (f'<div class="card"><div class="h">{esc(h)}</div><div class="t">{t}</div>'
            f'<div class="m">{m}</div>{extra}' + (f'<div class="row">{row}</div>' if righe else "")
            + "</div>")


def _home_campionato(a: App):
    section("Il campionato in breve")
    cl = schede.classifica(a)
    top = cl.head(4)
    cards = []
    for r in top.itertuples():
        cards.append(_card(f"{r.pos}° posto", esc(r.squadra), "",
                           [("Record", f"{int(r.vinte)}-{int(r.perse_partite)}"),
                            ("Net rating", num(r.net_rtg, 1, signed=True))]))
    st.markdown(f'<div class="cards">{"".join(cards)}</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ pagine delle aree

def p_scouting():
    a = APP
    if a.sq is None:
        titolo_pagina("Scouting", "report completo su una squadra")
        scegli_squadra(a, "Scegli la squadra da analizzare.")
        return
    schede.render_scouting(a)
    nuove.scouting_extra(a)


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
    titolo_pagina("Squadre a confronto", "tutte le squadre del campionato, voce per voce")
    schede.render_squadre(APP)


def p_giocatori():
    titolo_pagina("Giocatori", "medie, avanzate, ruolo, andamento")
    schede.render_giocatori(APP)
    from . import leverage_ui
    leverage_ui.classifica(APP)


def p_giocatore():
    a = APP
    if a.gsel is None:
        titolo_pagina("Scheda giocatore")
        scegli_giocatore(a)
        return
    schede.render_giocatore(a)
    nuove.giocatore_extra(a)


def p_mercato():
    titolo_pagina("Mercato", "fabbisogni, ricerca, dalla B all'A2, giocatori simili")
    nuove.render_mercato(APP)


def p_mia():
    a = APP
    nuove.render_mia_squadra(a)
    analisi.ultima_partita(a)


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


def p_video():
    titolo_pagina("Lavagna sul video", "la cronaca e le vostre segnalazioni sul video della partita, che resta sul dispositivo")
    from . import telestrator_ui
    telestrator_ui.render(APP)


def p_avvisi():
    titolo_pagina("Avvisi", "cosa è cambiato dopo l'ultima giornata")
    nuove.render_avvisi(APP)


def p_classifica():
    """La classifica e, sotto, il campionato in numeri (prima era la pagina Panoramica)."""
    titolo_pagina("Classifica", "con forma, vittorie attese e forza del calendario")
    schede.render_classifica(APP)
    section("Il campionato in numeri", "medie, leader e mappa delle squadre", key=None)
    schede.render_panoramica(APP)


def p_partite():
    titolo_pagina("Partite", "box score, statistiche avanzate, andamento")
    a = APP
    nuove.partita_extra(a, schede.render_partite(a))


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
        fn()
        from . import guida
        guida.tour(APP, chiave)
    pagina.__name__ = fn.__name__      # st.Page riconosce la pagina dal nome della funzione
    return pagina


def mappa(admin: bool = False, club: bool = False) -> dict:
    def P(fn, titolo, url, chiave, default=False, icona=None):
        pg = st.Page(_con_guida(fn, chiave), title=titolo, url_path=url, default=default, icon=icona)
        PAGINE[chiave] = pg
        return pg
    pagine = {
        "": [P(home, "Home", "home", "home", default=True, icona=":material/home:"),
             P(p_assistente, "Chiedi ad ASSIST", "chiedi", "assistente", icona=":material/chat:"),
             P(p_guida, "Guida", "guida", "guida", icona=":material/help:")],
        "Avversaria": [P(p_scouting, "Scouting", "scouting", "scouting"),
                       P(p_lavagna_avv, "Lavagna dell'avversaria", "lavagna-avversaria",
                         "lavagna_avv")],
        "Giocatori": [P(p_giocatori, "Elenco giocatori", "giocatori", "giocatori"),
                      P(p_giocatore, "Scheda giocatore", "giocatore", "giocatore"),
                      P(p_mercato, "Mercato", "mercato", "mercato")],
        "La mia squadra": [P(p_mia, "La mia squadra", "mia-squadra", "mia"),
                           P(p_sviluppo, "Sviluppo dei giocatori", "sviluppo", "sviluppo"),
                           P(p_allenamento, "Programmi di allenamento", "allenamento", "allenamento"),
                           P(p_live, "Live · partita in diretta", "live", "live"),
                           P(p_lavagna, "Lavagna dei giochi", "lavagna", "lavagna"),
                           P(p_video, "Lavagna sul video", "video", "video"),
                           P(p_avvisi, "Avvisi", "avvisi", "avvisi")],
        "Campionato": [P(p_classifica, "Classifica", "classifica", "classifica"),
                       P(p_squadre, "Squadre a confronto", "squadre", "squadre"),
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
