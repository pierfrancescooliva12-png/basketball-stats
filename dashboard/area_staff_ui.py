"""La mia squadra · Area squadra: lo staff crea i link per i giocatori e pubblica i materiali
(basket/condivisioni.py). La pagina che vedono i giocatori è dashboard/area_ui.py.

- Link: uno per giocatore (la sua pagina personale) e uno per tutta la squadra. Nell'archivio resta solo
  l'impronta del codice: il link si vede quando lo si crea; per ridarlo se ne crea uno nuovo.
- Materiali: note, video (un indirizzo e i momenti da guardare, anche presi dal Video tagging), documenti,
  lo scouting di un'avversaria, il report di una partita, un playbook della lavagna; per tutta la squadra o
  per alcuni giocatori.
"""

import pandas as pd
import streamlit as st

from basket import condivisioni as CD
from basket import config, lingua
from basket import figurine as FG

from . import area_ui
from .stato import App
from .ui import esc, it, note_html, section, show

SQ = "__squadra__"
SPIEGA = ("Chi ha il link entra senza nome utente e vede solo la sua pagina: niente altro della piattaforma. "
          "Il link di un giocatore mostra il suo report individuale, la scheda di sviluppo e i materiali "
          "pubblicati per lui e per la squadra; il link della squadra solo i materiali per tutti. "
          f"Un link vale {CD.GIORNI} giorni; crearne uno nuovo fa smettere di funzionare il precedente. "
          "Per i minorenni il link va dato ai genitori, tramite la società.")


def _rosa(a: App, sid: int) -> pd.DataFrame:
    p = a.ctx.players
    p = p[p["squadra_id"] == sid].sort_values("minuti", ascending=False)
    return p.drop_duplicates("giocatore_id")[["giocatore_id", "giocatore"]]


def _nome_squadra(a: App, sid: int) -> str:
    return a.ctx.nomi_squadre.get(sid, str(sid))


def _nuovo_link(a: App, sid: int, gid: str | None, nome: str | None, opzioni: dict) -> dict:
    codice = a.archivio.crea_condivisione(a.club, "giocatore" if gid else "squadra", sid, gid, nome, a.stagione,
                                         a.autore, opzioni=opzioni)
    link = CD.indirizzo(config.APP_URL, codice)
    return {"nome": FG.maiuscole(nome) if nome else "Tutta la squadra", "link": link,
            "messaggio": CD.messaggio(nome, link, _nome_squadra(a, sid), inglese=lingua.inglese())}


def _mostra_nuovi(nuovi: list[dict]):
    """I link appena creati, con il messaggio pronto da copiare (il pulsante di copia è nel riquadro)."""
    for n in nuovi:
        st.markdown(f"**{esc(lingua.t(n['nome']))}**")
        st.code(n["messaggio"], language=None, wrap_lines=True)


def _attivi(a: App, sid: int) -> dict:
    """{giocatore_id o SQ: link attivo}"""
    try:
        return {(c["giocatore_id"] or SQ): c for c in a.archivio.condivisioni(a.club, sid)}
    except Exception:  # noqa: BLE001
        return {}


# ------------------------------------------------------------------ link

@st.dialog("Pagina personale del giocatore")
def dialogo_link(a: App, sid: int, gid: str, nome: str):
    """Dalla scheda di sviluppo: il link per questo giocatore."""
    c = _attivi(a, sid).get(gid)
    st.markdown(f"**{esc(FG.maiuscole(nome))}**")
    if c:
        aperto = (f"aperto {c['aperture']} volte · ultima apertura {it(str(c['ultima_apertura'])[:10])}"
                  if c["aperture"] else "non ancora aperto")
        note_html(f"Link attivo fino al {it(str(c['scade_il'])[:10])} · {aperto}")
        note_html("Creando un link nuovo il precedente smette di funzionare.")
    else:
        note_html("Il giocatore apre il link dal telefono, senza nome utente, e vede solo la sua pagina: il report "
                  "individuale, la scheda di sviluppo e i materiali che lo staff pubblica per lui e per la squadra.")
    k = f"_dlg_link_{gid}"
    if st.button("Crea il link" if not c else "Crea un link nuovo", type="primary", key=f"dlg_crea_{gid}"):
        st.session_state[k] = _nuovo_link(a, sid, gid, nome, {"report": True, "scheda": True})
    if st.session_state.get(k):
        _mostra_nuovi([st.session_state[k]])
        note_html("Copia il messaggio e mandalo al giocatore. Il link si vede solo adesso: se si perde, se ne "
                  "crea uno nuovo. Materiali e altri link nella pagina «Area squadra».")


def _link(a: App, sid: int, rosa: pd.DataFrame):
    section("Link", "la pagina personale di ogni giocatore e la pagina della squadra", key="area_link")
    attivi = _attivi(a, sid)
    nomi = dict(zip(rosa["giocatore_id"], rosa["giocatore"]))

    def riga(chi: str, c: dict | None) -> dict:
        return {"Per": chi, "Link attivo fino al": it(str(c["scade_il"])[:10]) if c else "–",
                "Aperture": c["aperture"] if c else 0,
                "Ultima apertura": it(str(c["ultima_apertura"])[:10]) if c and c["ultima_apertura"] else "–"}
    righe = [riga(lingua.t("Tutta la squadra"), attivi.get(SQ))]
    righe += [riga(FG.maiuscole(n), attivi.get(g)) for g, n in nomi.items()]
    show(pd.DataFrame(righe), height=min(420, 44 + 35 * len(righe)), voci=[])
    scelti = st.multiselect("Per chi", [SQ, *nomi], key="area_chi", placeholder="Scegli la squadra o i giocatori",
                            format_func=lambda x: lingua.t("Tutta la squadra") if x == SQ else FG.maiuscole(nomi[x]))
    c1, c2, c3 = st.columns([1.3, 1.3, 2])
    rep = c3.checkbox("Report individuale nella pagina del giocatore", True, key="area_opz_report")
    sch = c3.checkbox("Scheda di sviluppo (cosa fa bene, cosa migliorare)", True, key="area_opz_scheda")
    if c1.button("Crea i link", type="primary", disabled=not scelti, width="stretch", key="area_crea"):
        opz = {"report": rep, "scheda": sch}
        st.session_state["area_nuovi"] = [_nuovo_link(a, sid, None if x == SQ else x, nomi.get(x), opz)
                                          for x in scelti]
        st.rerun()
    con_link = [x for x in scelti if x in attivi]
    if c2.button("Revoca i link", disabled=not con_link, width="stretch", key="area_revoca",
                 help="Il link smette subito di funzionare."):
        for x in con_link:
            a.archivio.revoca_condivisione(a.club, attivi[x]["impronta"])
        st.session_state.pop("area_nuovi", None)
        st.rerun()
    nuovi = st.session_state.get("area_nuovi")
    if nuovi:
        st.success("Link creati: copia ogni messaggio e mandalo all'interessato. I link si vedono solo adesso: "
                   "se uno si perde, se ne crea uno nuovo.")
        _mostra_nuovi(nuovi)
    note_html(SPIEGA)


# ------------------------------------------------------------------ pubblica

def _partite(a: App, sid: int) -> pd.DataFrame:
    from .telestrator_ui import _partite as partite
    return partite(a, sid)


def _momenti_dal_tagging(a: App, sid: int, cerca: str):
    """Riempie i momenti con le segnalazioni del Video tagging di una partita."""
    from basket import situazioni as SI

    from .telestrator_ui import _etichetta
    try:
        memorie = {p: m for p, m in SI.memorie_club(a.archivio, a.club).items() if (m or {}).get("segnalazioni")}
    except Exception:  # noqa: BLE001
        memorie = {}
    if not memorie:
        return
    pg = _partite(a, sid)
    etich = {r["partita_id"]: _etichetta(r) for _, r in pg.iterrows() if r["partita_id"] in memorie}
    if not etich:
        return
    c1, c2, c3 = st.columns([2.4, 1.4, 1], vertical_alignment="bottom")
    pid = c1.selectbox("Momenti dal Video tagging", list(etich), format_func=etich.get, key="area_tag_partita",
                       help="Le segnalazioni fatte sul video di questa partita diventano i momenti da guardare. "
                            "Gli orari valgono per lo stesso video usato nel tagging.")
    chi = c2.text_input("Solo le azioni di", cerca, key="area_tag_chi",
                        help="Il nome come è scritto nelle segnalazioni. Vuoto = tutte.")
    if c3.button("Inserisci", key="area_tag_metti", width="stretch"):
        sit = SI.situazioni({pid: memorie[pid]}, a.ctx.ev, sid, tutte=True)
        momenti = CD.momenti_dai_tag(sit, chi)
        if momenti:
            st.session_state["area_momenti"] = CD.scrivi_momenti(momenti)
            st.rerun()
        else:
            st.warning("Nessuna segnalazione trovata con questo nome.")


def _campi(a: App, sid: int, tipo: str, dest: list[str], nomi: dict) -> tuple[str, dict] | None:
    """I campi del materiale: (titolo proposto, dati) pronti da salvare, o None se manca qualcosa."""
    if tipo == "nota":
        testo = st.text_area("Testo", key="area_testo", height=120, max_chars=4000)
        return ("", {"testo": testo.strip()}) if testo.strip() else None
    if tipo in ("video", "link"):
        url = st.text_input("Indirizzo del video" if tipo == "video" else "Indirizzo del documento", key="area_url",
                            placeholder="https://…",
                            help="Il video resta dove lo tenete (YouTube non in elenco, Google Drive, Vimeo…): "
                                 "sulla piattaforma si salva solo l'indirizzo. Chi apre deve avere il permesso "
                                 "di vederlo." if tipo == "video" else
                                 "Un documento su Google Drive, Dropbox o simili: si salva solo l'indirizzo.")
        testo = st.text_area("Nota per chi guarda", key="area_testo", height=80, max_chars=2000)
        dati = {"url": CD.url_valido(url), "testo": testo.strip()}
        if tipo == "video":
            uno = nomi.get(dest[0]) if len(dest) == 1 and dest[0] != SQ else None
            _momenti_dal_tagging(a, sid, CD.cognome_per_tag(uno) if uno else "")
            righe = st.text_area("Momenti da guardare (uno per riga: minuto e nota)", key="area_momenti", height=130,
                                 placeholder="12:05 Uscita dai blocchi: guarda i piedi\n31:40 Close-out in ritardo",
                                 help="Ogni momento apre il video in quel punto (YouTube, Google Drive, Vimeo).")
            dati["momenti"] = CD.leggi_momenti(righe)
        if url.strip() and not dati["url"]:
            st.warning("L'indirizzo non sembra valido: deve iniziare con https://")
        return ("", dati) if dati["url"] else None
    if tipo == "scouting":
        pr = a.profile[a.profile["squadra_id"] != sid].sort_values("squadra")
        if pr.empty:
            return None
        ids = pr["squadra_id"].tolist()
        ng = a.ctx.next_game(sid)
        prossima = (ng["ospite_id"] if ng["casa_id"] == sid else ng["casa_id"]) if ng else None
        avv = st.selectbox("Avversaria", ids, index=ids.index(prossima) if prossima in ids else 0, key="area_avv",
                           format_func=dict(zip(pr["squadra_id"], pr["squadra"])).get)
        formato = st.radio("Formato", ["sintesi", "completo"], horizontal=True, key="area_formato",
                           format_func={"sintesi": "Sintesi", "completo": "Report completo"}.get,
                           help="Il report standard della piattaforma, senza le note e i giochi aggiunti dallo staff.")
        nome = _nome_squadra(a, avv)
        return f"Scouting · {nome}", {"squadra_id": int(avv), "nome": nome, "formato": formato}
    if tipo == "post":
        from .telestrator_ui import _etichetta
        pg = _partite(a, sid)
        pg = pg[pg["punti_casa"].notna()]
        if pg.empty:
            note_html("Nessuna partita giocata.")
            return None
        etich = {r["partita_id"]: _etichetta(r) for _, r in pg.iterrows()}
        pid = st.selectbox("Partita", list(etich), format_func=etich.get, key="area_partita")
        formato = st.radio("Formato", ["sintesi", "completo"], horizontal=True, key="area_formato",
                           format_func={"sintesi": "Sintesi", "completo": "Report completo"}.get)
        r = pg[pg["partita_id"] == pid].iloc[0]
        nome = f"{r['casa']} – {r['ospite']} {int(r['punti_casa'])}-{int(r['punti_ospite'])}"
        return nome, {"partita_id": str(pid), "nome": nome, "formato": formato}
    if tipo == "giochi":
        from basket import playbook as PB
        tutti = {g["id"]: g for g in a.archivio.all_plays(a.club)}
        pbs = {p["id"]: p for p in a.archivio.playbooks(a.club)}
        if not tutti:
            note_html("Nessun gioco salvato sulla lavagna.")
            return None
        if pbs:
            scelta = st.selectbox("Playbook", [None, *pbs], key="area_playbook",
                                  format_func=lambda i: "Scelgo i giochi" if i is None else pbs[i]["nome"])
        else:
            scelta = None
        if scelta:
            giochi = PB.ordina(pbs[scelta], tutti)
            titolo = pbs[scelta]["nome"]
        else:
            ids = st.multiselect("Giochi", list(tutti), key="area_giochi",
                                 format_func=lambda i: tutti[i].get("nome") or "Senza nome")
            giochi, titolo = [tutti[i] for i in ids], ""
        giochi = [{k: v for k, v in g.items() if not k.startswith("_")} for g in giochi]
        return (titolo, {"giochi": giochi}) if giochi else None
    return None


_CAMPI = ("area_titolo", "area_testo", "area_url", "area_momenti", "area_giochi")


def _pubblica(a: App, sid: int, rosa: pd.DataFrame):
    section("Pubblica un materiale", "per tutta la squadra o per alcuni giocatori", key="area_pubblica")
    if st.session_state.pop("_area_svuota", False):          # dopo una pubblicazione: campi puliti
        for k in _CAMPI:                                     # (un valore vuoto: togliere la chiave non basta,
            if k in st.session_state:                        # il browser terrebbe il testo di prima)
                st.session_state[k] = [] if k == "area_giochi" else ""
    fatto = st.session_state.pop("_area_fatto", None)
    if fatto:
        st.success(fatto)
    nomi = dict(zip(rosa["giocatore_id"], rosa["giocatore"]))
    c1, c2 = st.columns([1, 1.6])
    tipo = c1.selectbox("Cosa", list(CD.TIPI), format_func=lambda t: lingua.t(CD.NOMI_TIPO[t]), key="area_tipo")
    dest = c2.multiselect("Per chi", [SQ, *nomi], default=[SQ], key="area_dest",
                          format_func=lambda x: lingua.t("Tutta la squadra") if x == SQ else FG.maiuscole(nomi[x]))
    titolo = st.text_input("Titolo", key="area_titolo", max_chars=120,
                           placeholder="Per esempio: Difesa sul pick and roll, 3 clip")
    pronto = _campi(a, sid, tipo, dest, nomi)
    if st.button("Pubblica", type="primary", disabled=pronto is None or not dest, key="area_pubblica_btn"):
        proposto, dati = pronto
        t = titolo.strip() or proposto or lingua.t(CD.NOMI_TIPO[tipo])
        per = [CD.TUTTI] if SQ in dest else dest           # con «tutta la squadra» i singoli sono già compresi
        for d in per:
            a.archivio.pubblica(a.club, sid, d, tipo, t, dati, a.autore)
        st.session_state["_area_svuota"] = True
        st.session_state["_area_fatto"] = "Pubblicato."
        st.rerun()


def _pubblicati(a: App, sid: int, rosa: pd.DataFrame):
    section("Pubblicati", "quello che i giocatori trovano nella loro pagina", key="area_pubblicati")
    nomi = dict(zip(rosa["giocatore_id"], rosa["giocatore"]))
    voci = a.archivio.pubblicati(a.club, sid)
    if not voci:
        note_html("Ancora nessun materiale pubblicato.")
        return
    for m in voci:
        per = (lingua.t("Tutta la squadra") if m["destinatario"] == CD.TUTTI
               else FG.maiuscole(nomi.get(m["destinatario"], m["destinatario"])))
        c1, c2 = st.columns([6, 1], vertical_alignment="center")
        c1.markdown(f'<span class="ar-tipo">{esc(lingua.t(CD.NOMI_TIPO.get(m["tipo"], m["tipo"])))}</span>'
                    f'<b>{esc(m.get("titolo") or "")}</b> · {esc(per)} · '
                    f'<span style="opacity:.65">{esc(it(str(m["creato_il"])[:10]))}</span>', unsafe_allow_html=True)
        if c2.button("Togli", key=f"area_togli_{m['id']}", width="stretch"):
            a.archivio.togli_pubblicato(a.club, m["id"])
            st.rerun()


def _anteprima(a: App, sid: int, rosa: pd.DataFrame):
    section("Anteprima", "la pagina come la vede chi apre il link", key="area_anteprima")
    nomi = dict(zip(rosa["giocatore_id"], rosa["giocatore"]))
    chi = st.selectbox("Pagina di", [None, SQ, *nomi], key="area_ante_chi",
                       format_func=lambda x: "—" if x is None else lingua.t("Tutta la squadra") if x == SQ
                       else FG.maiuscole(nomi[x]))
    if chi is None:
        return
    attivo = _attivi(a, sid).get(chi) or {}
    cond = {"club": a.club, "tipo": "squadra" if chi == SQ else "giocatore", "squadra_id": sid,
            "giocatore_id": None if chi == SQ else chi, "nome": nomi.get(chi), "stagione": a.stagione,
            "opzioni": attivo.get("opzioni") or {"report": True, "scheda": True}, "scade_il": attivo.get("scade_il", "")}
    with st.container(border=True):
        area_ui.disegna(a.archivio, cond, anteprima=True)


def render(a: App):
    sid = a.mia_squadra
    if sid is None:
        st.info("Scegli la tua squadra nella Home, oppure una squadra nel filtro in alto "
                "(con gli accessi per club è impostata automaticamente).")
        return
    if a.utente.get("demo"):
        note_html("Nella demo i link per i giocatori e i materiali non sono attivi: servono l'utenza e "
                  "l'archivio del club. " + SPIEGA)
        return
    st.markdown(area_ui.CSS, unsafe_allow_html=True)
    rosa = _rosa(a, sid)
    _link(a, sid, rosa)
    _pubblica(a, sid, rosa)
    _pubblicati(a, sid, rosa)
    _anteprima(a, sid, rosa)
