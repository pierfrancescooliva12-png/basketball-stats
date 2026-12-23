"""ASSIST: piattaforma di scouting per Serie A2 e Serie B Nazionale.

Ottimizzata per iPad: navigazione in alto per aree (Home, Avversaria, Giocatori, La mia
squadra, Campionato), filtri compatti sempre visibili, pagine calcolate solo quando aperte,
pulsanti "?" con la spiegazione delle statistiche, link condivisibili (la pagina e i filtri
sono nell'indirizzo). Accesso per club configurabile nei secrets di Streamlit.
"""

import streamlit as st

from basket import accesso, config, genere, lingua, regolamento, scouting
from dashboard import agenti_ia, lingua_ui, pagine
from dashboard.stato import (App, archivio, archivio_url, brand_club, contesto, indice, secrets,
                             stagioni_disponibili, tema_club)
from dashboard.ui import esc, inject_css, tip, topbar
# i componenti (guida, lavagna, video) si registrano sul server quando si importa il loro modulo: subito,
# non alla prima apertura della loro pagina. Durante una pubblicazione una pagina già aperta può chiederli
# al server nuovo, che prima di questa registrazione risponde «non trovato»
from dashboard import guida, lavagna_ui, telestrator_ui, video_ui  # noqa: F401, I001

st.set_page_config(page_title=config.BRAND, page_icon=str(config.LOGO_DIR / "assist-mark-128.png"),
                   layout="wide",
                   initial_sidebar_state="collapsed")
inject_css()
lingua_ui.installa()                     # testi in inglese per i club dei campionati esteri
agenti_ia.blocca()                       # niente programmi di intelligenza artificiale o browser automatici

if not config.DB_PATH.exists():
    st.error("Database non trovato (data/lnp.sqlite). Esegui prima il workflow di aggiornamento.")
    st.stop()

# ------------------------------------------------------------------ accesso

arch = archivio(archivio_url())
# link dato dallo staff a un giocatore o alla squadra: si apre la sua pagina e basta, senza nome utente
# (dashboard/area_ui.py); un codice sbagliato o scaduto non porta da nessuna parte
if st.query_params.get("area"):
    from dashboard import area_ui
    area_ui.esegui(arch, st.query_params["area"])
    st.stop()
try:
    utenti_db = arch.users()
except Exception:                         # database non raggiungibile: restano i Secrets
    utenti_db = {}
utenti = accesso.unisci(secrets().get("utenti") or {}, utenti_db)
if utenti:
    from dashboard import accesso_ui
    if "utente" not in st.session_state:
        ricordato = accesso_ui.utente_ricordato(utenti, arch)   # pagina ricaricata: niente password
        if ricordato:
            st.session_state["utente"] = ricordato
        else:
            accesso_ui.login(utenti, arch)  # si ferma qui finché l'accesso non riesce
    utente = dict(st.session_state["utente"])
    # utente del database disattivato nel frattempo: fuori
    if utente.get("fonte") == "database" and utente["username"] not in utenti:
        st.session_state.clear()
        st.rerun()
    accesso_ui.controlla_sessione(utente, arch)        # sessione unica: entrato da un altro dispositivo, esce
    accesso_ui.pausa_ritmo(utente)                     # limite di ritmo: utenza in pausa
    # accesso dimostrativo: vale quello che c'è scritto ora per l'utente, non quello del momento del login
    # (l'amministratore lo accende e lo spegne dalla pagina Amministrazione)
    utente["sola_lettura"] = accesso.sola_lettura({**utenti.get(utente["username"], {}), "ruolo": utente.get("ruolo")})
    st.session_state["utente"]["sola_lettura"] = utente["sola_lettura"]
    if utente.get("cambio"):
        accesso_ui.cambio_obbligatorio(utente, arch)   # primo accesso: nuova password
    accesso_ui.scrivi_cookie()                         # dopo il login: il browser ricorda l'accesso
    accesso_ui.email_primo_accesso(utente, arch)       # una volta: i report nella propria email
else:
    utente = {"username": "demo", "club": None, "ruolo": "admin", "demo": True}

# club di B Interregionale: scouting da Excel, lavagne e video, senza i dati di A2 e B Nazionale
if utente.get("ruolo") == "interregionale":
    from dashboard import interregionale
    interregionale.esegui(utente, arch)
    st.stop()

# ------------------------------------------------------------------ filtri (dall'indirizzo)

lingua_ui.scegli(utente)
# l'area Amministrazione e le Previsioni ci sono solo per gli admin veri (non in modalità demo)
nav = st.navigation(pagine.mappa(admin=pagine.admin_vero(utente),
                                 club=bool(utente.get("club")) and not utente.get("demo")),
                    position="top")
qp = st.query_params
mtime = config.DB_PATH.stat().st_mtime
stagioni = stagioni_disponibili()
# i club vedono solo la stagione in corso: ogni stagione in più carica in memoria un'altra copia
# completa delle analisi (circa 240 MB per una stagione intera) e sul server da 512 MB bastava
# un cambio di stagione per esaurire la memoria. Le stagioni passate restano per l'amministratore.
if utente.get("club") and not utente.get("demo"):
    stagioni = stagioni[:1]
if st.session_state.get("f_stag") not in stagioni:
    st.session_state.pop("f_stag", None)
if "f_stag" not in st.session_state and qp.get("stagione") in stagioni:
    st.session_state["f_stag"] = qp["stagione"]

barra = st.container()
# contenitore con chiave: su telefono i filtri stanno su due colonne (dashboard/ui.py)
# (una lega a conference, come la NCAA, ha accanto al campionato la scelta della conference)
_lega_prima = config.lega(st.session_state.get("f_camp") or "")
if _lega_prima:
    f0, f1, fc, f2, f3, f4 = st.container(key="filtri").columns([0.95, 1.2, 1.0, 1.5, 1.7, 0.9],
                                                                vertical_alignment="bottom")
else:
    f0, f1, f2, f3, f4 = st.container(key="filtri").columns([1, 1.25, 1.6, 1.8, 0.9], vertical_alignment="bottom")
    fc = f1
stagione = f0.selectbox("Stagione", stagioni, format_func=config.STAGIONI.get, key="f_stag")
# le squadre della stagione con il loro campionato (senza caricare le analisi): le analisi si
# aprono dopo, solo per il gruppo di campionati di quello scelto (config.FAMIGLIE)
ind = indice(mtime, stagione)
if ind.empty:
    st.warning("Nessuna partita nel database per la stagione scelta.")
    st.stop()

# Squadra del club dell'utente
if utente.get("club") and "squadra_id" not in utente:
    from basket import db as _db
    trovate = scouting.find_team(_db.connect(config.DB_PATH, readonly=True), utente["club"])
    utente["squadra_id"] = trovate[0][0] if len(trovate) == 1 else None
# demo e amministratore senza club: la squadra si sceglie nella Home
if (utente.get("demo") or not utente.get("club")) and st.session_state.get("mia_demo") is not None:
    utente["squadra_id"] = st.session_state["mia_demo"]

camp_disp = [c for c in config.CAMPIONATI if c in set(ind["campionato_id"])]
# leghe a conference (NCAA): c'è anche la lega intera, tutte le conference insieme (config.LEGHE)
camp_disp += [k for k in config.LEGHE if any(config.lega(c) == k for c in camp_disp)]
mia_id = utente.get("squadra_id")
mia_camp = (ind.loc[ind["squadra_id"] == mia_id, "campionato_id"].iloc[0]
            if mia_id in set(ind["squadra_id"]) else None)
pagina = nav.url_path
entrata = st.session_state.get("_pagina") != pagina
st.session_state["_pagina"] = pagina
esplicita = st.session_state.pop("_scelta", False)
if entrata:     # arrivati da un pulsante (pagine.imposta): la squadra scelta lì resta quella scelta
    esplicita = st.session_state.pop("_vai", False) or esplicita
# utente di un club: il campionato è sempre quello della sua squadra; per demo e admin che
# seguono una squadra la Home si riapre comunque sul campionato di quella squadra
club_fisso = bool(utente.get("club")) and not utente.get("demo") and mia_camp is not None
# lo stesso club in campionato e in coppa: si può passare dall'una all'altra competizione
mie_camp = {mia_camp: mia_id} if mia_camp is not None else {}
if mia_camp is not None:
    from basket import competizioni
    _pc = ind.drop_duplicates("squadra_id").set_index("squadra_id")["campionato_id"]
    for _sid in competizioni.collegate(ind.drop_duplicates("squadra_id"), mia_id):
        mie_camp.setdefault(_pc[_sid], _sid)
mia_lega = config.lega(mia_camp) if mia_camp is not None else None
if club_fisso:
    # una lega a conference (NCAA): il club può aprire anche le altre conference della sua lega
    camp_disp = [c for c in camp_disp if c in mie_camp or (mia_lega and config.lega(c) == mia_lega)]
if (club_fisso and (st.session_state.get("f_camp") not in camp_disp
                    or (pagina in pagine.MIE and st.session_state.get("f_camp") not in mie_camp))) or \
        (mia_camp is not None and pagina in ("", "home") and entrata) or \
        (mia_lega and pagina in pagine.AVVERSARIA and entrata and not esplicita
         and config.lega(st.session_state.get("f_camp")) == mia_lega):
    # anche lo scouting si riapre sulla conference della propria squadra (e sulla prossima avversaria)
    st.session_state["f_camp"] = mia_camp
if st.session_state.get("f_camp") in config.LEGHE and pagina in pagine.SOLO_CONFERENCE:
    # pagine che lavorano su un campionato intero con le previsioni: una conference alla volta
    _conf = [c for c in camp_disp if config.lega(c) == st.session_state["f_camp"] and c not in config.LEGHE]
    _ric = st.session_state.get(f"f_conf_{st.session_state['f_camp']}")
    st.session_state["f_camp"] = mia_camp if mia_camp in _conf else _ric if _ric in _conf else _conf[0]
if st.session_state.get("f_camp") not in camp_disp:
    camp_default = camp_disp[0]
    if qp.get("campionato") in camp_disp and not club_fisso:
        camp_default = qp["campionato"]
    elif utente.get("squadra_id") in set(ind["squadra_id"]):
        camp_default = ind.loc[ind["squadra_id"] == utente["squadra_id"], "campionato_id"].iloc[0]
    if config.lega(camp_default) in camp_disp and utente.get("squadra_id") not in set(ind["squadra_id"]):
        camp_default = config.lega(camp_default)        # senza una squadra: la lega intera
    st.session_state["f_camp"] = camp_default
# Campionato: le leghe a conference (NCAA MBB, NCAA WBB) sono una voce sola, la conference si sceglie
# accanto. «f_camp» resta il campionato vero (la conference); i due menu lo leggono e lo cambiano.
if config.lega(st.session_state["f_camp"]) != _lega_prima:
    st.rerun()                                  # le colonne dei filtri seguono la lega scelta


def _voce(c: str) -> str:
    return config.lega(c) or c


def _cambia_voce(disponibili: list, mio):
    v = st.session_state["f_voce"]
    if v in config.LEGHE:
        conf = [c for c in disponibili if config.lega(c) == v]
        ricordata = st.session_state.get(f"f_conf_{v}")
        st.session_state["f_camp"] = (mio if mio in conf else ricordata if ricordata in conf
                                      else v if v in conf else conf[0])      # di base tutta la lega
    else:
        st.session_state["f_camp"] = v
    st.session_state["_scelta"] = True


def _cambia_conferenza():
    st.session_state["f_camp"] = st.session_state["f_conf"]
    st.session_state[f"f_conf_{config.lega(st.session_state['f_conf'])}"] = st.session_state["f_conf"]
    st.session_state["_scelta"] = True


voci = list(dict.fromkeys(_voce(c) for c in camp_disp))
st.session_state["f_voce"] = _voce(st.session_state["f_camp"])
f1.selectbox("Campionato", voci, format_func=lambda v: config.LEGHE.get(v) or config.CAMPIONATI[v],
             key="f_voce", disabled=club_fisso and len(voci) < 2, on_change=_cambia_voce,
             args=(camp_disp, mia_camp),
             help=("Le competizioni della tua squadra: ogni report è confrontato con la media della sua lega."
                   if club_fisso and len(voci) > 1 else
                   "Il campionato della tua squadra." if club_fisso else None))
camp = st.session_state["f_camp"]
if config.lega(camp):
    conferenze = sorted((c for c in camp_disp if config.lega(c) == config.lega(camp)),
                        key=lambda c: (c not in config.LEGHE, config.conferenza(c)))
    st.session_state["f_conf"] = camp
    fc.selectbox("Conference", conferenze, format_func=config.conferenza, key="f_conf",
                 on_change=_cambia_conferenza,
                 help=("«Tutte»: classifiche e graduatorie su tutta la lega, dai tabellini. Con una conference: "
                       "classifiche, medie e graduatorie di quella conference, con le analisi sulla cronaca. "
                       + ("Di base è quella della tua squadra." if club_fisso else "")).strip())
nazionale = camp in config.LEGHE                # la lega intera: solo tabellini (Contesto.senza_cronaca)
if camp in mie_camp and mie_camp[camp] != mia_id:      # la squadra del club nell'altra competizione
    mia_id = mie_camp[camp]
    utente = {**utente, "squadra_id": mia_id}
genere.imposta(camp in config.FEMMINILI)        # testi al femminile per i campionati LBF
regolamento.imposta(camp)                        # cronometro di tiro e tempi del campionato (NCAA maschile)


def _apri(famiglia: str):
    """Il contesto del gruppo con le tabelle del campionato scelto."""
    c = contesto(mtime, stagione, famiglia)
    pl = c.players[c.players["campionato_id"] == camp]
    pr = c.profile[c.profile["campionato_id"] == camp]
    if lingua.inglese():                        # nomi di squadre e giocatori: restano com'è
        lingua.imposta_nomi(lingua.nomi_del_contesto(c, pr["squadra_id"]))
    ordinate = pr.sort_values("squadra")
    return c, c.bs, pl, pr, dict(zip(ordinate["squadra_id"], ordinate["squadra"]))


ctx, bs, players, profile, sq_names = _apri(config.famiglia(camp))
opzioni_sq = [None] + list(sq_names)
if "f_sq" not in st.session_state and qp.get("squadra"):
    try:
        st.session_state["f_sq"] = int(qp["squadra"])
    except ValueError:
        pass
if st.session_state.get("f_sq") not in opzioni_sq:
    st.session_state["f_sq"] = None
# esperienza della squadra del club (o di quella scelta nella Home da demo/admin):
# - pagine della propria squadra: sempre e solo quella, filtro bloccato
# - scouting e lavagna dell'avversaria: la propria squadra è fissa, il filtro diventa
#   "Avversaria" (senza la propria squadra) e si apre sulla prossima avversaria
mia_ok = mia_id in sq_names
fuori: dict = {}          # avversarie fuori conference (NCAA) che si possono scegliere nello scouting
solo_mia = mia_ok and pagina in pagine.MIE
su_avversaria = mia_ok and pagina in pagine.AVVERSARIA
etichetta_sq, aiuto_sq = "Squadra", None
if solo_mia:
    st.session_state["f_sq"] = mia_id
    aiuto_sq = "Questa pagina riguarda la tua squadra."
elif su_avversaria:
    ng = ctx.next_game(mia_id)
    avv = (ng["ospite_id"] if ng["casa_id"] == mia_id else ng["casa_id"]) if ng else None
    # lega a conference (NCAA): anche le avversarie di calendario delle altre conference. Scelta una di
    # loro, il gruppo si riapre con quella squadra aggiunta alla conference (tutta la sua stagione)
    if config.lega(camp):
        _altre = ind[ind["campionato_id"].map(config.lega) == config.lega(camp)].drop_duplicates("squadra_id")
        _altre = _altre[~_altre["squadra_id"].isin(sq_names)].set_index("squadra_id")
        for _casa, _osp in ctx.conn.execute(
                "SELECT squadra_casa_id, squadra_ospite_id FROM calendario WHERE stagione = ? AND campionato_id = ? "
                "AND (squadra_casa_id = ? OR squadra_ospite_id = ?) ORDER BY data, ora",
                (stagione, camp, int(mia_id), int(mia_id))):
            _s = _osp if _casa == mia_id else _casa
            if _s in _altre.index and _s not in fuori:
                fuori[_s] = f"{_altre.loc[_s, 'squadra']} · {config.conferenza(_altre.loc[_s, 'campionato_id'])}"
    avv = avv if avv in sq_names or avv in fuori else None
    opzioni_sq = ([] if avv is not None else [None]) + [s for s in sq_names if s != mia_id] + list(fuori)
    if st.session_state.get("f_sq") not in opzioni_sq or (entrata and not esplicita):
        st.session_state["f_sq"] = avv if avv is not None else opzioni_sq[0]
    etichetta_sq = "Avversaria"
    aiuto_sq = (f"La tua squadra ({sq_names[mia_id]}) è fissa: qui scegli solo l'avversaria. "
                "Di base è la prossima.")
sq = f2.selectbox(etichetta_sq, opzioni_sq, key="f_sq", disabled=solo_mia, help=aiuto_sq,
                  format_func=lambda s: "Tutte" if s is None else
                  (fuori.get(s) or sq_names[s]) + (" · prossima" if su_avversaria and s == avv else ""))
if sq in fuori:
    ctx, bs, players, profile, sq_names = _apri(config.famiglia_con(camp, sq))
pool = (players if sq is None else players[players["squadra_id"] == sq]).sort_values("giocatore")
g_names = {(r.giocatore_id, r.squadra_id): f"{r.giocatore} ({r.squadra})"
           for r in pool.itertuples()}
opzioni_g = [None] + list(g_names)
if "f_g" not in st.session_state and qp.get("giocatore"):
    trovati = [k for k in g_names if k[0] == qp["giocatore"]]
    if trovati:
        st.session_state["f_g"] = trovati[0]
if st.session_state.get("f_g") not in opzioni_g:
    st.session_state["f_g"] = None
gsel = f3.selectbox("Giocatore", opzioni_g, key="f_g",
                    format_func=lambda g: "Tutti" if g is None else g_names[g])
# lega intera (NCAA): le pagine su una squadra o un giocatore usano la cronaca, che c'è solo per
# conference. Scelta la squadra, il gruppo si riapre sulla sua conference; per il club che studia
# un'avversaria, sulla propria conference con l'avversaria aggiunta (come per le avversarie di calendario)
if nazionale and pagina not in pagine.NAZIONALI:
    _sq = sq if sq is not None else (gsel[1] if gsel is not None else None)
    _conf = ind[ind["campionato_id"].map(config.lega) == camp].drop_duplicates("squadra_id").set_index(
        "squadra_id")["campionato_id"]
    if _sq is not None and _sq in _conf.index:
        if su_avversaria and mia_camp is not None and config.lega(mia_camp) == camp:
            _fam = (config.famiglia(mia_camp) if _conf[_sq] == mia_camp
                    else config.famiglia_con(mia_camp, _sq))
            camp = mia_camp
        else:
            camp, _fam = _conf[_sq], config.famiglia(_conf[_sq])
        ctx, bs, players, profile, sq_names = _apri(_fam)
        mia_ok = mia_id in sq_names
esperto = f4.toggle("Esperto", key="esperto",
                    help="Vista esperto: tutte le colonne e le metriche avanzate. "
                         "Spenta: solo le voci essenziali, con nomi per esteso.")

# filtri nell'indirizzo: la pagina si può condividire così com'è
nuovi = {"stagione": stagione, "campionato": camp}
if sq is not None:
    nuovi["squadra"] = str(sq)
if gsel is not None:
    nuovi["giocatore"] = gsel[0]
for k in ("squadra", "giocatore"):
    if k not in nuovi and k in qp:
        del qp[k]
for k, v in nuovi.items():
    if qp.get(k) != v:
        qp[k] = v

# brand del club: logo e colori della squadra (anche per demo e admin che la seguono)
tema = None
if mia_ok:
    import json
    try:
        tema = tema_club(int(mia_id), sq_names[mia_id], json.dumps(brand_club(mia_id), sort_keys=True))
    except Exception:                     # il brand non deve mai bloccare la piattaforma
        tema = None
if tema is not None:
    from basket import brand
    st.markdown(brand.css(tema), unsafe_allow_html=True)
# tabelle: colori del club, la propria squadra evidenziata e i loghi accanto ai nomi
_tt = {"sids": {v: k for k, v in sq_names.items()}, "mia_nome": sq_names.get(mia_id) if mia_ok else None}
if tema is not None:
    from basket import brand
    _tt.update(accent=tema.accento, navy=tema.fondo, navy2=brand.mescola(tema.fondo, "#ffffff", 0.82),
               mia=brand.mescola(tema.accento, "#ffffff", 0.12))
st.session_state["_tema_tabelle"] = _tt
# icona sulla schermata Home di iPhone e Android: il logo del club (o il marchio ASSIST)
from dashboard import icona_app
icona_app.imposta(tema)

# accesso dimostrativo: le pagine leggono l'archivio ma non ci scrivono (basket.note.SolaLettura)
solo_vista = accesso.sola_lettura(utente)
if solo_vista:
    from basket.note import SolaLettura
    from dashboard.ui import avviso_demo
    arch_pagine = SolaLettura(arch, avviso_demo)
else:
    arch_pagine = arch
a = App(ctx=ctx, mtime=mtime, stagione=stagione, camp=camp, sq=sq, gsel=gsel, utente=utente,
        archivio=arch_pagine, players=players, profile=profile,
        bs_c=bs[bs["campionato_id"] == camp], bg_c=ctx.bg[ctx.bg["campionato_id"] == camp],
        esperto=esperto, tema=tema)

agg = ctx.conn.execute("SELECT MAX(scaricata_il) FROM partite").fetchone()[0]
chi = (" · modalità demo" if utente.get("demo") else
       f" · {esc(utente['username'])} ({esc(utente['club'] or ('amministratore' if utente.get('ruolo') == 'admin' else 'tutte le squadre'))})")
if solo_vista:
    chi += " · accesso dimostrativo"
n_incomplete = a.bs_c.loc[~a.bs_c["affidabile"], "partita_id"].nunique()
with barra:
    c1, c2 = st.columns([5, 2.2], vertical_alignment="center")
    with c1:
        meta = (f"{config.STAGIONI.get(stagione, stagione)} · {config.CAMPIONATI[camp]} · "
                f"{a.bs_c['partita_id'].nunique()} partite, fino alla "
                f"{int(a.bs_c['giornata'].max())}ª giornata · aggiornato "
                f"{esc(pagine.data_it(agg))}{chi}")
        if n_incomplete:
            meta += (f' · {n_incomplete} box score incompleti{tip("incompleto")}')
        topbar(meta)
        if solo_vista:
            from dashboard.ui import DEMO_BARRA, note_html
            note_html(DEMO_BARRA)
            # i pulsanti spenti (report, scaricamenti) si devono vedere spenti
            st.markdown("<style>.stButton button:disabled, .stDownloadButton button:disabled "
                        "{opacity: .4; cursor: not-allowed;} "
                        '[data-testid="stElementToolbar"] {display: none;}</style>', unsafe_allow_html=True)
        # solo per l'amministratore: partite giocate da più di 12 ore che non sono ancora nei dati
        # (l'aggiornamento automatico gira due volte al giorno: se compaiono, qualcosa si è fermato)
        if utente.get("ruolo") == "admin" and not utente.get("demo"):
            try:
                mancanti = ctx.conn.execute(
                    "SELECT COUNT(*) FROM calendario WHERE stagione = ? AND ora IS NOT NULL "
                    "AND datetime(data || ' ' || ora) < datetime('now', '-12 hours') "
                    "AND partita_id NOT IN (SELECT partita_id FROM partite)", (stagione,)).fetchone()[0]
            except Exception:                                  # noqa: BLE001 (database senza calendario)
                mancanti = 0
            if mancanti:
                st.warning(f"{mancanti} partite giocate da più di 12 ore non sono ancora nei dati: "
                           "l'aggiornamento automatico potrebbe essersi fermato (GitHub, Actions › "
                           "Aggiornamento dati). Se sono partite rinviate, ignora l'avviso.")
    # i pulsanti dell'utente su una riga sola, a destra (sul telefono vanno a capo insieme, non uno per riga)
    with c2, st.container(key="barra_azioni", horizontal=True, horizontal_alignment="right", gap="small"):
        altra = "it" if lingua.inglese() else "en"
        if st.button("Italiano" if altra == "it" else "English", key="cambia_lingua",
                     help="Lingua della piattaforma e dei report"):
            st.session_state["lingua"] = altra
            st.rerun()
        if not utente.get("demo"):
            if accesso_ui.riceve_report(utente) and st.button("Email", key="email_report",
                                                              help="Ricevi i report nella tua email"):
                accesso_ui.email_report(utente, arch)
            if utente.get("fonte") == "database" and st.button("Password", key="cambia_pw",
                                                               help="Cambia la tua password"):
                accesso_ui.cambia_password(utente, arch)
            if st.button("Esci", key="logout"):
                accesso_ui.esci(arch)

# ------------------------------------------------------------------ pagine

pagine.APP = a
# limite di ritmo: una vista per ogni pagina aperta su una squadra, un campionato o un giocatore diverso
if utenti:
    accesso_ui.conta_vista(utente, arch, (nav.url_path, stagione, camp, sq, str(gsel)))
# pagine aperte dagli utenti dei club (per l'Amministrazione): una riga quando si cambia pagina
if (utente.get("fonte") == "database" and not utente.get("demo") and utente.get("ruolo") != "admin"
        and arch is not None):
    if st.session_state.get("_pagina_registrata") != nav.title:
        st.session_state["_pagina_registrata"] = nav.title
        try:
            arch.registra_pagina(utente["username"], nav.title)
        except Exception:
            pass

nav.run()
from dashboard import offline_ui                     # noqa: E402
offline_ui.rinnova(a)

# memoria: dopo ogni pagina si restituisce al sistema quella liberata (al massimo ogni 20 secondi).
# Sul server da 512 MB evita che la memoria cresca fino al riavvio del servizio (errore 502).
import time as _time
if _time.monotonic() - st.session_state.get("_rilascio", 0) > 20:
    st.session_state["_rilascio"] = _time.monotonic()
    try:
        import ctypes
        import gc
        gc.collect()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:          # sistemi senza glibc (Mac, Windows): niente da fare
        pass
