"""Amministrazione (solo admin): utenti, accessi dei club e brand.

Con il database permanente collegato (Secrets: [database] url = "postgresql+psycopg2://...")
utenti e brand si gestiscono direttamente da qui: si crea l'utenza con una password
provvisoria (da cambiare al primo accesso), la si disattiva, si reimposta la password, si
salvano i colori del club. Senza database si prepara il blocco da incollare nei Secrets.
Gli utenti dei Secrets (l'amministratore) restano come accesso di riserva.
La password provvisoria si vede una volta sola e non viene salvata da nessuna parte."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from basket import accesso, brand, config

from .stato import App, brand_club, secrets, tema_club
from .ui import esc, note_html, section, show

PASSI_SECRETS = (("Apri dashboard.render.com › il servizio ASSIST › Environment › Secret Files › secrets.toml."
                  if config.SU_RENDER else "Apri share.streamlit.io › la tua app › Settings › Secrets."),
                 "Incolla il blocco in fondo, sotto gli utenti già presenti, e salva"
                 + (" (Render riavvia il servizio da solo)." if config.SU_RENDER else "."))
CONSEGNA = ("Comunica al club utente e password per un canale riservato (telefono o di persona, "
            "meglio non nella stessa email). Al primo accesso il sito chiede di sceglierne una nuova.")
SITO = config.APP_URL


def _sito() -> str:
    try:
        u = str(st.context.url or "")
        return u.split("?")[0].rstrip("/").rsplit("/", 1)[0] if u.count("/") > 2 else SITO
    except Exception:
        return SITO


def _tutte(a: App):
    """Le squadre di tutti i campionati della stagione (le analisi aperte sono solo di un gruppo)."""
    from dashboard.stato import indice
    return indice(a.mtime, a.stagione).drop_duplicates("squadra_id")


def _squadre(a: App) -> list[str]:
    nomi = _tutte(a)[["squadra", "campionato_id"]]
    nomi = nomi.assign(c=nomi["campionato_id"].map(config.CAMPIONATI))
    return [f"{r.squadra} · {r.c}" for r in nomi.sort_values(["c", "squadra"]).itertuples()]


def _password_mostrata(utente: str, password: str, blocco: str | None = None):
    c1, c2 = st.columns([1, 2])
    c1.markdown("**Utente**")
    c1.code(utente, language=None)
    c1.markdown("**Password provvisoria**")
    c1.code(password, language=None)
    if blocco:
        c2.markdown("**Blocco per i Secrets**")
        c2.code(blocco, language="toml", wrap_lines=True)
        st.markdown("".join(f"{i}. {p}\n" for i, p in enumerate(PASSI_SECRETS, 1)))
    st.markdown(CONSEGNA)
    note_html("La password compare solo qui: chiudendo la pagina non si recupera più "
              "(se serve, se ne genera una nuova).")


def _stato_database(a: App):
    if a.archivio.permanente:
        st.markdown('<div class="frase"><b>Database permanente collegato</b>Utenti, note, osservati, '
                    'obiettivi, giochi e brand restano salvati anche dopo i riavvii dell\'app.</div>',
                    unsafe_allow_html=True)
    else:
        st.warning("Database temporaneo: note, osservati e giochi si perdono a ogni riavvio dell'app "
                   "e gli utenti dei club si gestiscono incollando blocchi nei Secrets. Collega un "
                   "database PostgreSQL (per esempio Neon, gratuito) aggiungendo ai Secrets "
                   "[database] url = \"…la connection string di Neon, così com'è…\".")


# ------------------------------------------------------------------ utenti

ROMA = ZoneInfo("Europe/Rome")


def ora_italiana(iso) -> str:
    """Data e ora salvate in UTC ("2026-11-17T14:30:00+00:00") in ora italiana: "17/11/2026 15:30"."""
    if not iso:
        return "–"
    try:
        d = datetime.fromisoformat(str(iso))
    except ValueError:
        return str(iso)[:16].replace("T", " ")
    if d.tzinfo is None:
        d = d.replace(tzinfo=ZoneInfo("UTC"))
    return d.astimezone(ROMA).strftime("%d/%m/%Y %H:%M")


def _statistiche(a: App) -> dict:
    try:
        return a.archivio.statistiche_accessi()
    except Exception:
        return {}


def _utenti_attivi(a: App, da_secrets: dict, da_db: dict):
    section("Utenti", "chi può entrare nella piattaforma · orari in ora italiana")
    stat = _statistiche(a) if a.archivio.permanente else {}
    def tipo(d):
        return "solo visualizzazione" if accesso.sola_lettura(d) else "completo"
    righe = [{"Utente": u, "Club": d.get("club") or "– (tutte le squadre)", "Ruolo": d.get("ruolo", "staff"),
              "Accesso": tipo(d), "Dove": "Secrets (riserva)", "Creato da": "–", "Stato": "attivo", "Accessi": 0, "Primo accesso": "–",
              "Ultimo accesso": "–"}
             for u, d in sorted(da_secrets.items())]
    righe += [{"Utente": u, "Club": d.get("club") or "– (tutte le squadre)", "Ruolo": d.get("ruolo"),
               "Accesso": tipo(d), "Dove": "database", "Creato da": d.get("creato_da") or "–", "Stato": ("da attivare (password provvisoria)" if d["cambio_password"]
                                             else "attivo") if d["attivo"] else "disattivato",
               "Accessi": stat.get(u, {}).get("accessi", 0),
               "Primo accesso": ora_italiana(stat.get(u, {}).get("primo")),
               "Ultimo accesso": ora_italiana(d.get("ultimo_accesso"))}
              for u, d in sorted(da_db.items()) if u not in da_secrets]
    if righe:
        show(pd.DataFrame(righe), voci=[])
    else:
        note_html("Nessun utente: il sito è in modalità demo.")


def _attivita(a: App, da_db: dict):
    """Le pagine più aperte da ogni utente dei club: cosa interessa durante la prova."""
    if not a.archivio.permanente:
        return
    try:
        pg = a.archivio.pagine_aperte()
    except Exception:
        return
    section("Cosa guardano i club", "le pagine aperte da ogni utente, dalla più vista · orari in ora italiana")
    if pg.empty:
        note_html("Ancora nessuna pagina aperta dagli utenti dei club.")
        return
    righe = []
    for u, g in pg.groupby("utente", sort=False):
        g = g.sort_values("volte", ascending=False)
        righe.append({"Utente": u, "Club": (da_db.get(u) or {}).get("club") or "–",
                      "Pagine aperte": int(g["volte"].sum()), "Pagine diverse": len(g),
                      "Le più aperte": " · ".join(f"{r.pagina} ({r.volte})" for r in g.head(5).itertuples()),
                      "Ultima attività": ora_italiana(g["ultima"].max()), "_ord": str(g["ultima"].max())})
    righe.sort(key=lambda r: r.pop("_ord"), reverse=True)      # le date in UTC si ordinano come testo
    show(pd.DataFrame(righe), voci=[])
    scelto = st.selectbox("Dettaglio di un utente", [r["Utente"] for r in righe], index=None,
                          placeholder="Scegli un utente", key="attivita_utente")
    if scelto:
        d = pg[pg["utente"] == scelto].sort_values("volte", ascending=False)
        show(pd.DataFrame({"Pagina": d["pagina"], "Volte": d["volte"].astype(int),
                           "Ultima volta": d["ultima"].map(ora_italiana)}), voci=[])


TUTTE = "Tutte le squadre · accesso generico, senza club"


def _email_valida(testo: str):
    """L'indirizzo ripulito, None se il campo è vuoto, False (con l'errore a video) se non è valido."""
    from basket.invio_email import valida_email
    if not (testo or "").strip():
        return None
    indirizzo = valida_email(testo)
    if not indirizzo:
        st.error("Email: controlla l'indirizzo, non sembra valido.")
        return False
    return indirizzo


def _nuovo_accesso(a: App, esistenti: dict):
    section("Nuovo accesso per un club", "password provvisoria generata a caso")
    with st.form("nuovo_utente", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 1.2, 1])
        squadra = c1.selectbox("Squadra", [TUTTE] + list(_squadre(a)), index=None, placeholder="Scegli la squadra…",
                               help="«Tutte le squadre»: un accesso generico che vede tutta la piattaforma e "
                                    "sceglie la squadra da seguire nella Home, come l'amministratore ma senza "
                                    "questa pagina (con il ruolo staff).")
        nome = c2.text_input("Utente", placeholder="es. forli-staff")
        ruolo = c3.selectbox("Ruolo", ["staff", "admin"],
                             help="staff: vede la piattaforma con la sua squadra; admin: vede "
                                  "anche questa pagina.")
        email = st.text_input("Email (facoltativa)", placeholder="nome@club.it",
                              help="Se la scrivi, l'utente riceve da subito i report e il riepilogo settimanale; "
                                   "potrà cambiarla o toglierla dal pulsante «Email».")
        solo_vista = st.checkbox("Accesso dimostrativo (solo visualizzazione)",
                                 help="Guarda le pagine dei dati, ma non scarica i report, non salva niente e non "
                                      "apre gli strumenti (lavagne, video tagging, figurine, Chiedi ad ASSIST, "
                                      "guida). Si cambia in ogni momento da «Gestisci un utente».")
        crea = st.form_submit_button("Crea l'accesso" if a.archivio.permanente else "Prepara l'accesso",
                                     type="primary")
    if not crea:
        return
    errore = accesso.errore_nome(nome, esistenti, email=a.archivio.permanente)
    if squadra is None:
        st.error("Scegli la squadra del club.")
        return
    if errore:
        st.error(f"Utente: {errore}.")
        return
    indirizzo = _email_valida(email)
    if indirizzo is False:
        return
    club = None if squadra == TUTTE else squadra.rsplit(" · ", 1)[0]
    pw = accesso.genera_password()
    u = nome.strip().lower()
    if a.archivio.permanente:
        a.archivio.add_user(u, accesso.hash_password(pw), club, ruolo, a.autore,
                            sola_lettura=solo_vista and ruolo != "admin")
        if indirizzo:
            a.archivio.set_email_report(u, club, indirizzo, inserita_da=a.autore)
        st.success(f"Accesso creato per «{u}» ({club or 'tutte le squadre'}"
                   f"{', solo visualizzazione' if solo_vista and ruolo != 'admin' else ''}): può entrare subito"
                   + (f"; report e riepilogo settimanale a {indirizzo}." if indirizzo else "."))
        _password_mostrata(u, pw)
    else:
        st.success(f"Accesso preparato per «{u}».")
        _password_mostrata(u, pw, accesso.blocco_toml(u, pw, club, ruolo))


def _nuovo_interregionale(a: App, esistenti: dict):
    section("Nuovo accesso per un club di B Interregionale",
            "scouting delle avversarie da template Excel, lavagna dei giochi e video tagging; niente statistiche di "
            "A2 e B Nazionale")
    with st.form("nuovo_ir", clear_on_submit=True):
        c1, c2 = st.columns(2)
        club = c1.text_input("Club", placeholder="es. Basket Roma")
        nome = c2.text_input("Utente", placeholder="es. giorgio-donati")
        crea = st.form_submit_button("Crea l'accesso" if a.archivio.permanente else "Prepara l'accesso", type="primary")
    if not crea:
        return
    errore = accesso.errore_nome(nome, esistenti, email=a.archivio.permanente)
    club = (club or "").strip()[:60]
    if not club:
        st.error("Scrivi il nome del club.")
        return
    if errore:
        st.error(f"Utente: {errore}.")
        return
    pw, u = accesso.genera_password(), nome.strip().lower()
    if a.archivio.permanente:
        a.archivio.add_user(u, accesso.hash_password(pw), club, "interregionale", a.autore)
        st.success(f"Accesso creato per «{u}» ({club}, B Interregionale): può entrare subito.")
        _password_mostrata(u, pw)
    else:
        st.success(f"Accesso preparato per «{u}».")
        _password_mostrata(u, pw, accesso.blocco_toml(u, pw, club, "interregionale"))


def _gestisci(a: App, da_secrets: dict, da_db: dict):
    section("Gestisci un utente", "nuova password, disattivazione, accesso completo o dimostrativo")
    tutti = sorted(set(da_secrets) | set(da_db))
    if not tutti:
        note_html("Nessun utente da gestire.")
        return
    chi = st.selectbox("Utente", tutti, index=None, placeholder="Scegli l'utente…", key="gest_u")
    if chi is None:
        return
    if chi in da_secrets:
        d = da_secrets[chi]
        note_html("Utente dei Secrets (accesso di riserva): si modifica solo nei Secrets.")
        if st.button("Genera un nuovo blocco con una nuova password", key="pw_secrets"):
            pw = accesso.genera_password()
            st.success(f"Nuova password preparata per «{chi}»: sostituisci il suo blocco nei Secrets.")
            _password_mostrata(chi, pw, accesso.blocco_toml(chi, pw, d.get("club"), d.get("ruolo", "staff")))
        return
    d = da_db[chi]
    from basket import ritmo
    resto = ritmo.REGISTRO.pausa(chi)
    if resto:
        note_html(f"In pausa per il limite di ritmo: riprende tra {ritmo.durata(max(60, resto))}.")
        if st.button("Togli la pausa", key=f"ritmo_{chi}"):
            ritmo.REGISTRO.riprendi(chi)
            st.rerun()
    c1, c2 = st.columns(2)
    if c1.button("Nuova password provvisoria", key=f"pw_{chi}"):
        pw = accesso.genera_password()
        a.archivio.set_password(chi, accesso.hash_password(pw), cambio=True)
        st.success(f"Nuova password per «{chi}»: al prossimo accesso dovrà sceglierne una sua.")
        _password_mostrata(chi, pw)
    if d["attivo"]:
        if c2.button("Disattiva l'accesso", key=f"off_{chi}",
                     help="Non può più entrare; note e dati del club restano."):
            a.archivio.set_active(chi, False)
            st.rerun()
    elif c2.button("Riattiva l'accesso", key=f"on_{chi}"):
        a.archivio.set_active(chi, True)
        st.rerun()
    # accesso dimostrativo: vale per chi usa la piattaforma dei dati (non per l'amministratore, che deve
    # poter arrivare a questa pagina, né per la B Interregionale, che è fatta solo di strumenti)
    if d.get("ruolo") not in ("admin", "interregionale"):
        if d.get("sola_lettura"):
            note_html("Accesso dimostrativo: guarda le pagine dei dati, non scarica, non salva e non apre gli strumenti.")
            if st.button("Dai l'accesso completo", key=f"pieno_{chi}"):
                a.archivio.set_sola_lettura(chi, False)
                st.rerun()
        elif st.button("Passa all'accesso dimostrativo (solo visualizzazione)", key=f"demo_{chi}",
                       help="Guarda le pagine dei dati, ma non scarica i report, non salva niente e non apre gli "
                            "strumenti. Vale dal suo prossimo clic."):
            a.archivio.set_sola_lettura(chi, True)
            st.rerun()


def _ritmo(a: App):
    """Avvisi di ritmo: le utenze messe in pausa perché hanno aperto troppe pagine in poco tempo."""
    from basket import ritmo
    section("Avvisi di ritmo", "utenze messe in pausa per troppe pagine in poco tempo · ultimi 30 giorni")
    soglie = "; ".join(f"più di {n} pagine in {ritmo.durata(s)} (pausa di {ritmo.durata(p)})"
                       for s, n, p in ritmo.FINESTRE)
    note_html(f"Una pagina conta quando cambia la pagina, la squadra, il campionato o il giocatore. Soglie: {soglie}. "
              "Non vale per l'amministratore. La pausa si toglie da «Gestisci un utente».")
    try:
        avvisi = a.archivio.avvisi_ritmo() if a.archivio.permanente else []
    except Exception:
        avvisi = []
    if not avvisi:
        note_html("Nessun avviso.")
        return
    show(pd.DataFrame([{"Utente": r["utente"], "Quando": ora_italiana(r["quando"]), "Cosa": r["dettaglio"]}
                       for r in avvisi]), voci=[])


# ------------------------------------------------------------------ brand

def _brand(a: App):
    section("Brand dei club", "logo e colori della squadra sulla piattaforma e sull'accesso")
    nomi = dict(_tutte(a)[["squadra_id", "squadra"]].values.tolist())
    ordine = sorted(nomi, key=lambda s: nomi[s])
    mia = a.utente.get("squadra_id")
    sid = st.selectbox("Squadra", ordine, index=ordine.index(mia) if mia in ordine else None,
                       format_func=nomi.get, placeholder="Scegli la squadra…", key="brand_sq")
    if sid is None:
        return
    correzioni = brand_club(sid)
    t = tema_club(int(sid), nomi[sid], json.dumps(correzioni, sort_keys=True))
    link = f"{_sito()}/?club={brand.slug(nomi[sid])}"
    c1, c2 = st.columns([1, 2])
    with c1:
        if t.logo:
            st.markdown(f'<div style="background:{t.fondo};border-radius:12px;padding:18px;'
                        f'text-align:center"><img src="{t.logo}" style="max-height:110px;max-width:100%">'
                        '</div>', unsafe_allow_html=True)
        else:
            note_html("Logo non raggiungibile dal sito della Lega in questo momento: si riprova da "
                      "solo. Si può indicare un altro indirizzo per il logo qui sotto.")
    with c2:
        origine = ("corretti dall'Amministrazione" if correzioni.get("primario") or correzioni.get("secondario")
                   else "ricavati dal logo" if t.da_logo else "predefiniti di ASSIST")
        st.markdown(f'Colori {origine}: '
                    + "".join(f'<span style="display:inline-block;width:26px;height:26px;border-radius:6px;'
                              f'background:{c};vertical-align:middle;margin:0 6px;border:1px solid #cfd6e2">'
                              f'</span><code>{esc(c)}</code>' for c in (t.fondo, t.accento)),
                    unsafe_allow_html=True)
        st.markdown("**Link di accesso del club** (la pagina di accesso con logo e colori):")
        st.code(link, language=None)
    with st.form(f"brand_{sid}"):
        k1, k2 = st.columns(2)
        primario = k1.color_picker("Colore principale (fascia in alto, scuro)", t.fondo)
        secondario = k2.color_picker("Colore di accento (pulsanti e strisce)", t.accento)
        logo_url = st.text_input("Indirizzo del logo (facoltativo)", correzioni.get("logo_url", ""),
                                 placeholder="lascia vuoto per quello del sito della Lega")
        fatto = st.form_submit_button("Salva il brand" if a.archivio.permanente
                                      else "Prepara il blocco per i Secrets")
    if not fatto:
        return
    valori = {"primario": primario, "secondario": secondario, "logo_url": logo_url.strip() or None}
    if a.archivio.permanente:
        a.archivio.set_brand(int(sid), valori, a.autore)
        tema_club.clear()
        if valori["logo_url"]:
            (brand.CACHE_LOGHI / f"{int(sid)}.png").unlink(missing_ok=True)
        st.success("Brand salvato: vale subito per tutti gli utenti del club.")
        st.rerun()
    righe = [f"[brand.{int(sid)}]", f'primario = "{primario}"', f'secondario = "{secondario}"']
    if valori["logo_url"]:
        righe.append(f'logo_url = "{valori["logo_url"]}"')
    st.code("\n".join(righe), language="toml")
    note_html("Incollalo nei Secrets (sostituendo un eventuale blocco [brand] della stessa "
              "squadra) e salva: i colori cambiano per tutti gli utenti del club.")


def _email_report(a: App, da_db: dict):
    """Gli indirizzi abbinati alle utenze: chi riceve report e riepilogo settimanale (solo l'amministratore)."""
    section("Indirizzi email", "abbinati alle utenze: report post-partita, scouting e riepilogo settimanale",
            key=None)
    try:
        iscritti = {r["utente"]: r for r in a.archivio.iscritti_email()}
    except Exception:
        note_html("Archivio non raggiungibile.")
        return
    if iscritti:
        si = lambda x: "sì" if x else "no"          # noqa: E731
        show(pd.DataFrame([{"Utente": u, "Club": r["club"] or "– (tutte le squadre)", "Email": r["email"],
                            "Post-partita": si(r["post_partita"]), "Scouting": si(r["scouting"]),
                            "Settimanale": si(r["settimanale"]),
                            "Inserita da": r["inserita_da"] or "l'utente",
                            "Aggiornata": ora_italiana(r["aggiornato_il"])} for u, r in iscritti.items()]), voci=[])
        senza = [u for u, d in sorted(da_db.items()) if u not in iscritti and d.get("attivo")
                 and d.get("ruolo") != "admin"]
        if senza:
            note_html("Senza email: " + ", ".join(senza))
    else:
        note_html("Nessun indirizzo abbinato. Puoi abbinarlo qui sotto, oppure l'utente lo lascia al primo accesso.")
    utenti = sorted(u for u, d in da_db.items() if d.get("ruolo") != "admin")
    if not utenti:
        return
    with st.form("abbina_email", clear_on_submit=False):
        c1, c2 = st.columns([1, 2])
        chi = c1.selectbox("Utente", utenti, index=None, placeholder="Scegli l'utente…")
        email = c2.text_input("Email", placeholder="nome@club.it", help="Vuota per togliere l'indirizzo.")
        c3, c4, c5 = st.columns(3)
        post = c3.checkbox("Post-partita", value=True)
        scout = c4.checkbox("Scouting avversaria", value=True)
        sett = c5.checkbox("Riepilogo settimanale", value=True)
        salva = st.form_submit_button("Salva l'indirizzo", type="primary")
    if salva:
        if chi is None:
            st.error("Scegli l'utente.")
            return
        indirizzo = _email_valida(email)
        if indirizzo is False:
            return
        a.archivio.set_email_report(chi, da_db[chi].get("club"), indirizzo, post, scout, sett, inserita_da=a.autore)
        st.success(f"«{chi}»: " + (f"report a {indirizzo}." if indirizzo else "indirizzo tolto."))
    note_html("I report partono dal controllo orario di GitHub (Actions › Report per email), il riepilogo il "
              "lunedì mattina (Actions › Riepilogo settimanale): servono i segreti SMTP_HOST, SMTP_USER, "
              "SMTP_PASSWORD, MITTENTE e ARCHIVIO_URL.")


def render(a: App):
    if a.utente.get("ruolo") != "admin" or a.utente.get("demo"):
        st.error("Pagina riservata all'amministratore.")
        return
    _stato_database(a)
    da_secrets = {k.lower(): dict(v) for k, v in (secrets().get("utenti") or {}).items()}
    try:
        da_db = a.archivio.users(anche_disattivi=True) if a.archivio.permanente else {}
    except Exception:
        da_db = {}
        st.error("Database non raggiungibile in questo momento: riprova tra poco.")
    _utenti_attivi(a, da_secrets, da_db)
    _attivita(a, da_db)
    _ritmo(a)
    _nuovo_accesso(a, {**da_secrets, **da_db})
    _nuovo_interregionale(a, {**da_secrets, **da_db})
    _email_report(a, da_db)
    _gestisci(a, da_secrets, da_db)
    _brand(a)
