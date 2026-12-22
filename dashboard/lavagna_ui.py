"""Lavagna: disegno dei giochi (propri e delle avversarie) dentro la dashboard.

La lavagna è una pagina HTML a sé (dashboard/lavagna/lavagna.html) usata come componente
Streamlit: riceve i giochi salvati del club e restituisce le azioni dello staff (salva,
elimina). I giochi sono salvati nell'archivio del club e disegnati fase per fase nei PDF.
"""

import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from basket import lingua
from basket import playbook as PB
from basket.report_pdf import build_giochi, slug

from . import video_ui
from .lavagna.catalogo import SCHEMI
from .stato import App
from .ui import note_html, section

BASE = Path(__file__).resolve().parent / "lavagna"
CARTELLA = BASE / "componente"


def pagina_componente() -> str:
    """index.html del componente: la lavagna in modalità Streamlit."""
    corpo = (BASE / "lavagna.html").read_text()
    traduttore = (BASE.parent / "traduttore_dom.js").read_text()
    return ('<!doctype html><html lang="it" class="in-app"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<script>window.LAVAGNA_MODALITA = "streamlit"; window.LAVAGNA_THREE = "three.min.js";'
            '</script><script id="assist-traduttore">\n' + traduttore + '</script></head><body>'
            + corpo + "</body></html>\n")


def _prepara():
    f = CARTELLA / "index.html"
    testo = pagina_componente()
    try:
        CARTELLA.mkdir(exist_ok=True)
        if not f.exists() or f.read_text() != testo:
            f.write_text(testo)
    except OSError:
        pass


_prepara()
_lavagna = components.declare_component("lavagna_assist", path=str(CARTELLA))


@st.cache_data(show_spinner=False, max_entries=2)
def _pdf_archivio(lg: str = "it") -> bytes:
    lingua.imposta(lg)
    return build_giochi(SCHEMI, "Archivio schemi ASSIST")


def giochi(a: App, riferimento) -> list[dict]:
    return a.archivio.plays(a.club, riferimento)


def in_lingua(lista: list[dict]) -> list[dict]:
    """Giochi con nome, categoria, descrizione e note delle fasi nella lingua attiva: si traducono
    solo i testi dell'archivio ASSIST (quelli scritti dallo staff restano com'è)."""
    if not lingua.inglese():
        return lista
    out = []
    for g in lista:
        g = {**g, **{k: lingua.esatto(g[k]) for k in ("nome", "categoria", "descrizione") if g.get(k)}}
        if isinstance(g.get("fasi"), list):
            g["fasi"] = [{**f, "nota": lingua.esatto(f["nota"])} if isinstance(f, dict) and f.get("nota") else f
                         for f in g["fasi"]]
        out.append(g)
    return out


def render(a: App, riferimento: int, contesto: str, titolo: str, nome_squadra: str):
    """Lavagna con i giochi della squadra riferimento ("nostro" o "avversaria")."""
    # bozza del gioco dal video (riconoscimento automatico): per ora solo per l'amministratore,
    # i risultati non sono ancora affidabili. Il video sincronizzato a mano resta per tutti.
    if a.utente.get("ruolo") == "admin" and not a.utente.get("demo"):
        video_ui.render(a, riferimento, contesto, nome_squadra)
    valore = _lavagna(giochi=in_lingua(giochi(a, riferimento)), contesto=contesto, titolo=lingua.t(titolo),
                      schemi=in_lingua(SCHEMI), traduzioni=lingua.voci_componenti(), tema="light", apri=st.session_state.get(f"lavagna_apri_{contesto}_{riferimento}"),
                      key=f"lavagna_{contesto}_{riferimento}",
                      default=None)
    chiave = f"lavagna_ultima_{contesto}_{riferimento}"
    if isinstance(valore, dict) and valore.get("t") != st.session_state.get(chiave):
        st.session_state[chiave] = valore.get("t")
        if valore.get("azione") == "salva" and valore.get("gioco"):
            a.archivio.save_play(a.club, riferimento, valore["gioco"], a.autore)
        elif valore.get("azione") == "elimina" and valore.get("id"):
            a.archivio.delete_play(a.club, valore["id"])
        st.rerun()        # la lavagna riceve subito l'elenco aggiornato
    salvati = giochi(a, riferimento)
    if not a.archivio.permanente:
        note_html("Archivio di prova: i giochi restano finché l'app non viene riavviata. Con "
                  "l'archivio permanente del club restano salvati e condivisi con lo staff.")
    if salvati:
        st.download_button(f"⬇ PDF dei giochi ({len(salvati)})",
                           lambda: build_giochi(salvati, nome_squadra),
                           file_name=f"giochi_{slug(nome_squadra)}.pdf", mime="application/pdf",
                           key=f"pdf_giochi_{contesto}_{riferimento}")
    return salvati


def render_nostri(a: App):
    st.download_button(f"⬇ Archivio degli schemi pronti in PDF ({len(SCHEMI)})",
                       lambda: _pdf_archivio(lg=lingua.attiva()),
                       file_name="archivio_schemi_assist.pdf", mime="application/pdf",
                       key="pdf_archivio_schemi")
    sid = a.mia_squadra
    if sid is None:
        st.info("Scegli la tua squadra nella Home per disegnare i vostri giochi.")
        return
    nome = a.profile.set_index("squadra_id").loc[sid, "squadra"]
    note_html("Disegna i vostri giochi: scegli lo strumento, trascina il dito dal giocatore "
              "lungo il percorso, poi \"+ Fase successiva\". Salvati, finiscono nel PDF dei giochi "
              "con tutte le fasi.")
    render(a, sid, "nostro", f"Giochi di {nome}", nome)
    render_condivisione(a, sid, "nostro")


def render_avversaria(a: App, sid: int):
    nome = a.profile.set_index("squadra_id").loc[sid, "squadra"]
    section("Giochi dell'avversaria", "disegnati dallo staff sulla lavagna; finiscono nel PDF "
            "di scouting, fase per fase", key="lavagna")
    n = len(giochi(a, sid))
    with st.expander(f"Apri la lavagna · {n} giochi salvati di {nome}" if n else
                     f"Apri la lavagna per disegnare i giochi di {nome}", expanded=False):
        render(a, sid, "avversaria", f"Giochi di {nome}", nome)


def giochi_json(a: App, sid) -> str:
    """Giochi dell'avversaria per il PDF di scouting (stringa, per la cache del PDF)."""
    try:
        return json.dumps(giochi(a, sid))
    except Exception:
        return "[]"


# ------------------------------------------------------------------ playbook e condivisione
INVII_AL_GIORNO = 30


def _apri(a: App, riferimento, contesto: str, gioco_id: str):
    """Apre il gioco sulla lavagna qui sopra al prossimo giro della pagina."""
    st.session_state[f"lavagna_apri_{contesto}_{riferimento}"] = gioco_id


def _etichetta(a: App, g: dict, riferimento) -> str:
    nome = g.get("nome") or "Senza nome"
    rif = str(g.get("_riferimento", ""))
    if rif == str(riferimento):
        return nome
    if rif.isdigit() and a.profile is not None:
        nomi = dict(zip(a.profile["squadra_id"].astype(str), a.profile["squadra"]))
        if rif in nomi:
            return f"{nome} · {nomi[rif]}"
    return f"{nome} · avversaria"


def _pdf(giochi: list[dict], titolo: str) -> bytes:
    return build_giochi(giochi, titolo, eyebrow="Playbook", modificabile=True)


def _importa(a: App, riferimento, contesto: str, pac: dict, provenienza: str) -> list[str]:
    """Salva le copie dei giochi ricevuti tra i giochi del club (e il playbook, se è un
    playbook) e apre il primo sulla lavagna."""
    copie = PB.copie(pac["giochi"], provenienza)
    for g in copie:
        a.archivio.save_play(a.club, riferimento, g, a.autore)
    ids = [g["id"] for g in copie]
    if pac.get("tipo") == "playbook" and len(ids) > 1:
        a.archivio.save_playbook(a.club, {"id": PB.nuovo_id("p"), "nome": pac["nome"], "giochi": ids},
                                 a.autore)
    _apri(a, riferimento, contesto, ids[0])
    return ids


def render_condivisione(a: App, riferimento, contesto: str = "nostro"):
    """Playbook del club, invio dei giochi ad altri allenatori e giochi ricevuti."""
    section("Playbook e condivisione", "raccogli i giochi salvati in playbook, scaricali in PDF e "
            "mandali ad altri allenatori", key="playbook")
    if a.club == "demo":
        note_html("Nella demo i playbook e l'invio ad altri allenatori non sono attivi: servono "
                  "l'utenza e l'archivio del club.")
        return
    tutti = a.archivio.all_plays(a.club)
    per_id = {g["id"]: g for g in tutti}
    ricevuti = a.archivio.received(a.club)
    nuovi = sum(1 for r in ricevuti if not r["aperti"])
    messaggio = st.session_state.pop("playbook_msg", None)
    if messaggio:
        st.success(messaggio)
    t1, t2, t3 = st.tabs(["Playbook", "Invia a un allenatore",
                          f"Ricevuti · {nuovi} nuovi" if nuovi else "Ricevuti"])
    with t1:
        _tab_playbook(a, riferimento, per_id)
    with t2:
        _tab_invia(a, riferimento, per_id)
    with t3:
        _tab_ricevuti(a, riferimento, contesto, ricevuti, per_id)


def _tab_playbook(a: App, riferimento, per_id: dict):
    playbooks = a.archivio.playbooks(a.club)
    if not per_id:
        note_html("Salva almeno un gioco sulla lavagna: poi lo inserisci in uno o più playbook.")
        return
    pb_per_id = {p["id"]: p for p in playbooks}
    prossima = st.session_state.pop("playbook_prossima", None)
    if prossima is not None or st.session_state.get("playbook_scelta") not in ["__nuovo__", *pb_per_id]:
        st.session_state["playbook_scelta"] = (prossima if prossima in pb_per_id else
                                               next(iter(pb_per_id), "__nuovo__"))
    scelta = st.selectbox("Playbook", ["__nuovo__"] + list(pb_per_id),
                          format_func=lambda i: "+ Nuovo playbook" if i == "__nuovo__" else
                          f"{pb_per_id[i].get('nome') or 'Senza nome'} · "
                          f"{len(PB.ordina(pb_per_id[i], per_id))} giochi",
                          key="playbook_scelta")
    pb = pb_per_id.get(scelta) or {"id": "", "nome": "", "giochi": []}
    with st.form(f"playbook_form_{pb['id'] or 'nuovo'}"):
        nome = st.text_input("Nome del playbook", pb.get("nome", ""),
                             placeholder="es. Attacco a metà campo, Rimesse, Fine partita")
        scelti = st.multiselect("Giochi, nell'ordine del playbook", list(per_id),
                                default=[i for i in pb.get("giochi", []) if i in per_id],
                                format_func=lambda i: _etichetta(a, per_id[i], riferimento),
                                help="L'ordine è quello in cui li scegli: per spostare un gioco, toglilo e "
                                     "rimettilo. Se modifichi un gioco sulla lavagna, il playbook mostra la "
                                     "versione nuova.")
        if st.form_submit_button("Salva playbook", type="primary"):
            if not nome.strip():
                st.error("Dai un nome al playbook.")
            elif not scelti:
                st.error("Scegli almeno un gioco.")
            else:
                pb = {**pb, "id": pb["id"] or PB.nuovo_id("p"), "nome": nome.strip()[:PB.MAX_NOME],
                      "giochi": scelti}
                a.archivio.save_playbook(a.club, pb, a.autore)
                st.session_state["playbook_prossima"] = pb["id"]
                st.session_state["playbook_msg"] = f"Playbook «{pb['nome']}» salvato."
                st.rerun()
    if scelta == "__nuovo__":
        return
    giochi_pb = PB.ordina(pb, per_id)
    c1, c2 = st.columns(2)
    if giochi_pb:
        c1.download_button(f"⬇ PDF del playbook ({len(giochi_pb)} giochi)",
                           lambda: _pdf(giochi_pb, pb["nome"]),
                           file_name=f"playbook_{slug(pb['nome'])}.pdf", mime="application/pdf",
                           key=f"pdf_playbook_{pb['id']}", width="stretch")
    chiave = f"playbook_elimina_{pb['id']}"
    if not st.session_state.get(chiave):
        if c2.button("Elimina playbook", key=f"btn_{chiave}", width="stretch"):
            st.session_state[chiave] = True
            st.rerun()
    else:
        c2.warning(f"Eliminare «{pb['nome']}»? I giochi restano sulla lavagna.")
        s1, s2 = c2.columns(2)
        if s1.button("Sì, elimina", key=f"si_{chiave}", type="primary"):
            a.archivio.delete_playbook(a.club, pb["id"])
            st.session_state.pop(chiave, None)
            st.session_state["playbook_prossima"] = ""
            st.session_state["playbook_msg"] = "Playbook eliminato."
            st.rerun()
        if s2.button("Annulla", key=f"no_{chiave}"):
            st.session_state.pop(chiave, None)
            st.rerun()
    note_html("Il PDF si legge come un normale PDF e porta con sé anche i disegni: chi usa ASSIST lo "
              "carica in «Ricevuti» e ritrova i giochi da modificare.")


def _tab_invia(a: App, riferimento, per_id: dict):
    if not per_id:
        note_html("Salva almeno un gioco sulla lavagna per poterlo mandare.")
        return
    playbooks = [p for p in a.archivio.playbooks(a.club) if PB.ordina(p, per_id)]
    modi = (["Un playbook"] if playbooks else []) + ["Uno o più giochi"]
    modo = st.radio("Cosa mandi", modi, horizontal=True, key="invia_modo")
    if modo == "Un playbook":
        pb_per_id = {p["id"]: p for p in playbooks}
        pid = st.selectbox("Playbook da mandare", list(pb_per_id),
                           format_func=lambda i: pb_per_id[i]["nome"] or "Senza nome", key="invia_pb")
        giochi, nome, tipo = PB.ordina(pb_per_id[pid], per_id), pb_per_id[pid]["nome"], "playbook"
    else:
        ids = st.multiselect("Giochi da mandare", list(per_id), key="invia_giochi",
                             format_func=lambda i: _etichetta(a, per_id[i], riferimento))
        giochi = [per_id[i] for i in ids]
        nome = giochi[0].get("nome", "") if len(giochi) == 1 else f"{len(giochi)} giochi"
        tipo = "gioco" if len(giochi) == 1 else "playbook"
    if not giochi:
        return
    pac = PB.pulisci_pacchetto(PB.pacchetto(nome, PB.da_spedire(giochi), tipo))
    if not pac:
        st.error("Questi giochi non hanno fasi da mandare.")
        return
    with st.form("invia_form", clear_on_submit=True):
        dest = st.text_input("Utente ASSIST dell'allenatore",
                             placeholder="il nome utente con cui accede alla piattaforma",
                             help="I giochi arrivano nella casella «Ricevuti» del suo club: li apre sulla "
                                  "lavagna e li modifica. Gli arriva una copia: le modifiche che fate dopo "
                                  "non lo raggiungono, e le sue restano sue.")
        if st.form_submit_button("Invia", type="primary"):
            esito = _invia(a, dest, pac)
            (st.error if esito.startswith("!") else st.success)(esito.lstrip("!"))
    st.download_button("⬇ PDF modificabile da mandare via WhatsApp o email",
                       lambda: _pdf(giochi, nome), file_name=f"giochi_{slug(nome)}.pdf",
                       mime="application/pdf", key="pdf_invia")
    note_html("Chi non usa ASSIST lo legge come un normale PDF; chi lo usa lo carica in «Ricevuti» e "
              "riapre i giochi sulla lavagna.")


def _invia(a: App, destinatario: str, pac: dict) -> str:
    """Esito per lo staff ("!" davanti se non è partito)."""
    nome = (destinatario or "").strip().lower()
    if not nome:
        return "!Scrivi il nome utente dell'allenatore."
    if nome == a.autore:
        return "!È la vostra utenza: i giochi li avete già."
    utente = a.archivio.users().get(nome)
    if not utente:
        return "!Nessun utente ASSIST con questo nome: controlla come lo scrive lui all'accesso."
    club = utente.get("club") or f"admin:{nome}"
    if club == a.club:
        return "!È un'utenza del vostro club: vede già i vostri giochi e playbook."
    if a.archivio.sent_today(a.club) >= INVII_AL_GIORNO:
        return f"!Avete già fatto {INVII_AL_GIORNO} invii nelle ultime 24 ore: riprova domani."
    a.archivio.send_plays(club, nome, a.autore, a.utente.get("club") or "ASSIST", pac)
    n = len(pac["giochi"])
    return f"Inviato a {nome}: {pac['nome']} ({n} {'gioco' if n == 1 else 'giochi'})."


def _tab_ricevuti(a: App, riferimento, contesto: str, ricevuti: list[dict], per_id: dict):
    if not ricevuti:
        note_html("Qui arrivano i giochi e i playbook che altri allenatori vi mandano su ASSIST.")
    for r in ricevuti:
        pac = PB.pulisci_pacchetto(r["pacchetto"]) or {"nome": r["nome"], "giochi": []}
        n = len(pac.get("giochi", []))
        quando = ui_data(r["inviato_il"])
        stato = "" if r["aperti"] else " · **nuovo**"
        st.markdown(f"**{esc_md(r['nome'] or 'Giochi')}** · {n} {'gioco' if n == 1 else 'giochi'} · "
                    f"da {esc_md(r['mittente'] or '')} ({esc_md(r['mittente_club'] or '')}) · {quando}{stato}")
        c1, c2, c3 = st.columns(3)
        aperti = [i for i in (r["aperti"] or []) if i in per_id]
        if c1.button("Riapri sulla lavagna" if aperti else "Apri sulla lavagna", key=f"apri_{r['invio_id']}",
                     type="secondary" if aperti else "primary", width="stretch"):
            if aperti:
                _apri(a, riferimento, contesto, aperti[0])
            else:
                if not n:
                    st.error("Questo invio non contiene giochi leggibili.")
                    continue
                aperti = _importa(a, riferimento, contesto, pac,
                                  f"{r['mittente']} · {r['mittente_club']}")
                a.archivio.mark_opened(a.club, r["invio_id"], aperti)
            st.session_state["playbook_msg"] = (f"«{esc_md(r['nome'])}» è sulla lavagna qui sopra: "
                                                "modificalo e salvalo, è vostro.")
            st.rerun()
        c2.download_button("⬇ PDF", lambda pac=pac: _pdf(pac["giochi"], pac["nome"]), disabled=not n,
                           file_name=f"giochi_{slug(pac.get('nome') or 'ricevuti')}.pdf",
                           mime="application/pdf", key=f"pdf_{r['invio_id']}", width="stretch")
        if c3.button("Togli dai ricevuti", key=f"togli_{r['invio_id']}", width="stretch",
                     help="Toglie l'invio dalla casella; i giochi già aperti restano sulla lavagna."):
            a.archivio.delete_received(a.club, r["invio_id"])
            st.rerun()
    st.markdown("**Importa un PDF ricevuto**")
    f = st.file_uploader("PDF di giochi o playbook scaricato da ASSIST", type=["pdf", "json"],
                         key="importa_giochi", label_visibility="collapsed")
    if f is None:
        return
    pac = PB.leggi_file(f.getvalue())
    if not pac:
        st.error("Questo file non contiene giochi di ASSIST: serve il PDF scaricato dalla Lavagna "
                 "(playbook o «PDF modificabile»).")
        return
    n = len(pac["giochi"])
    st.markdown(f"**{esc_md(pac['nome'])}** · {n} {'gioco' if n == 1 else 'giochi'}")
    fatto = st.session_state.get("importa_fatto") == f.file_id
    if st.button("Aggiungi ai vostri giochi e apri sulla lavagna", type="primary", disabled=fatto,
                 key="importa_btn"):
        _importa(a, riferimento, contesto, pac, f"file {f.name[:60]}")
        st.session_state["importa_fatto"] = f.file_id
        st.session_state["playbook_msg"] = (f"«{esc_md(pac['nome'])}» aggiunto ai vostri giochi: è sulla lavagna "
                                            "qui sopra.")
        st.rerun()


def ui_data(iso: str) -> str:
    try:
        return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"
    except (TypeError, IndexError):
        return ""


def esc_md(t: str) -> str:
    """Testo scritto da altri dentro st.markdown: niente formattazione né link."""
    return "".join("\\" + c if c in "\\`*_{}[]()#+-.!|<>~" else c for c in str(t))
