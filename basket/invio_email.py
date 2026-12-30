"""Invio dei report per email: post-partita appena arrivano i dati della partita, scouting della
prossima avversaria appena lei (e la propria squadra) hanno giocato l'ultima partita.

Destinatari: gli indirizzi che gli utenti lasciano nella piattaforma (archivio, tabella
email_report) e, come prima, quelli della variabile ABBONATI.

Configurazione tramite variabili d'ambiente (in GitHub: Settings > Secrets and variables >
Actions):
    SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD, MITTENTE
    ABBONATI: JSON, es. [{"email": "staff@club.it", "squadra": "Forlì", "club": "forli"}]
    ARCHIVIO_URL (facoltativo): indirizzo dell'archivio del club (lo stesso di [database] url
    nei secrets della dashboard); con "club" nell'abbonato, il PDF include i giochi
    dell'avversaria disegnati sulla lavagna.
Se SMTP_HOST o ABBONATI mancano, non viene inviato nulla.

    python -m basket.invio_email            # invia
    python -m basket.invio_email --prova    # genera i PDF senza inviare
    python -m basket.invio_email --forza    # invia anche i report già inviati
    python -m basket.invio_email --controlla  # ci sono partite finite di cui mancano i dati?

Ogni report parte una sola volta per destinatario e partita: gli invii fatti sono registrati come
impronte (hash di indirizzo, tipo di report e partita), senza indirizzi in chiaro, nell'archivio
(con ARCHIVIO_URL) o in config.INVII_PATH.
"""

import argparse
import hashlib
import json
import logging
import os
import re
import smtplib
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from email.message import EmailMessage

from . import config, controllo_inglese, lingua, scouting
from .contesto import con_avversaria, del_gruppo, open_readonly
from .report_extra import build_post_partita
from .report_pdf import build_pdf, slug

log = logging.getLogger("basket.email")


def giochi_avversaria(sub: dict, avv_id: int) -> list[dict]:
    """Giochi dell'avversaria disegnati dallo staff, se l'archivio del club è raggiungibile."""
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url or not sub.get("club"):
        return []
    try:
        from .note import Archivio
        return Archivio(url).plays(sub["club"], avv_id)
    except Exception as e:                       # l'email parte comunque, senza i giochi
        log.warning("Giochi non disponibili per %s: %s", sub.get("club"), e)
        return []


def personalizza(sub: dict, tipo: str, riferimento) -> dict | None:
    """Le scelte salvate dallo staff per quel report (sezioni, note), se l'archivio è raggiungibile."""
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url or not sub.get("club"):
        return None
    try:
        from . import personalizza as PZ
        from .note import Archivio, normalizza_url
        return PZ.salvate(Archivio(normalizza_url(url)), sub["club"], tipo, riferimento) or None
    except Exception as e:                       # l'email parte comunque, con il report standard
        log.warning("Scelte del report non disponibili per %s: %s", sub.get("club"), e)
        return None


def situazioni_partita(sub: dict, ctx, sid: int, pid: str) -> dict:
    """Le situazioni segnalate sul video in quella partita, se lo staff l'ha già taggata."""
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url or not sub.get("club"):
        return {}
    try:
        from . import situazioni as SI
        from .note import Archivio, normalizza_url
        return SI.per_partita(Archivio(normalizza_url(url)), sub["club"], ctx, sid, pid)
    except Exception as e:                       # l'email parte comunque, senza le situazioni
        log.warning("Situazioni della partita non disponibili per %s: %s", sub.get("club"), e)
        return {}


def situazioni_avversaria(sub: dict, ctx, avv_id: int) -> dict:
    """Situazioni del loro attacco segnalate dallo staff sul video, se l'archivio è raggiungibile."""
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url or not sub.get("club"):
        return {}
    try:
        from . import situazioni as SI
        from .note import Archivio, normalizza_url
        return SI.per_report(Archivio(normalizza_url(url)), sub["club"], ctx, avv_id, nostri=False)
    except Exception as e:                       # l'email parte comunque, senza le situazioni
        log.warning("Situazioni non disponibili per %s: %s", sub.get("club"), e)
        return {}


def abbonati() -> list[dict]:
    raw = os.environ.get("ABBONATI", "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.error("ABBONATI non è un JSON valido")
        return []
    return [d for d in data if d.get("email") and d.get("squadra")]


def impronta(email: str, tipo: str, partita_id: str) -> str:
    """Chiave di un invio: indirizzo, tipo di report e partita, senza salvare l'indirizzo."""
    base = f"{email.strip().lower()}|{tipo}|{partita_id}"
    return hashlib.sha256(base.encode()).hexdigest()[:20]


def valida_email(testo: str) -> str | None:
    """L'indirizzo ripulito, o None se non ha la forma di un'email."""
    e = (testo or "").strip().lower()
    return e if re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", e) and len(e) <= 120 else None


class Registro:
    """Report già inviati. Con l'archivio (ARCHIVIO_URL) stanno nel database, così il controllo
    orario non deve salvare nulla nel repository; senza, nel file data/invii_report.json."""

    def __init__(self, archivio=None):
        self.archivio = archivio
        self.fatti = set(archivio.invii_fatti()) if archivio is not None else set(invii_fatti())

    def __contains__(self, chiave: str) -> bool:
        return chiave in self.fatti

    def segna(self, chiavi: list[str]):
        if not chiavi:
            return
        self.fatti.update(chiavi)
        if self.archivio is not None:
            self.archivio.segna_invii(chiavi)
        else:
            registra_invii(chiavi)


def invii_fatti() -> dict:
    try:
        return json.loads(config.INVII_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def registra_invii(chiavi: list[str]):
    fatti = invii_fatti()
    oggi = date.today().isoformat()
    fatti.update({k: oggi for k in chiavi})
    # si tengono solo gli ultimi 400 invii: bastano per riconoscere i doppioni della stagione
    tenuti = dict(sorted(fatti.items(), key=lambda kv: kv[1])[-400:])
    config.INVII_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.INVII_PATH.write_text(json.dumps(tenuti, indent=0, sort_keys=True) + "\n")


def _archivio():
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url:
        return None
    try:
        from .note import Archivio, normalizza_url
        return Archivio(normalizza_url(url))
    except Exception as e:                       # senza archivio restano gli abbonati dei segreti
        log.warning("Archivio non raggiungibile: %s", e)
        return None


def destinatari(archivio=None) -> list[dict]:
    """Chi riceve i report: gli indirizzi lasciati dagli utenti nella piattaforma (con la scelta
    di quali report) e quelli della variabile ABBONATI (entrambi i report)."""
    out = [{**d, "post_partita": True, "scouting": True} for d in abbonati()]
    if archivio is not None:
        try:
            for r in archivio.iscritti_email():
                if r.get("club") and valida_email(r["email"]):
                    out.append({"email": r["email"], "squadra": r["club"], "club": r["club"],
                                "post_partita": r["post_partita"], "scouting": r["scouting"]})
        except Exception as e:
            log.warning("Iscritti non letti dall'archivio: %s", e)
    visti, unici = set(), []
    for d in out:                                # lo stesso indirizzo per la stessa squadra: una volta
        k = (d["email"].strip().lower(), str(d["squadra"]).strip().lower())
        if k not in visti:
            visti.add(k)
            unici.append(d)
    return unici


# ------------------------------------------------------------------ quando un report è pronto

ROMA = ZoneInfo("Europe/Rome")
RECENTE_GIORNI = 3            # una partita non in archivio dopo 3 giorni si considera rinviata


def _senza_doppioni(rows: list[tuple], giocate: set) -> list[tuple]:
    """La stessa partita può comparire in calendario con due codici (la Lega a volte la ripubblica con un
    codice nuovo, e quello vecchio resta): se ne tiene una sola, quella con i dati se c'è, altrimenti
    quella col codice più basso (la scelta è la stessa per le due squadre, così lo scouting le abbina)."""
    def numero(pid):
        coda = str(pid).rsplit("_", 1)[-1]
        return (0, int(coda), str(pid)) if coda.isdigit() else (1, 0, str(pid))
    scelte = {}
    for r in rows:
        chiave = (r[1], r[2], r[4], r[5])          # giornata, data, casa, ospite
        prima = scelte.get(chiave)
        if prima is None or ((r[0] in giocate, numero(prima[0])) > (prima[0] in giocate, numero(r[0]))):
            scelte[chiave] = r
    tenute = {id(r) for r in scelte.values()}
    return [r for r in rows if id(r) in tenute]


def _calendario(ctx, sid: int) -> list[dict]:
    """Le partite in calendario della squadra, in ordine, con l'ora d'inizio (ora italiana)."""
    rows = ctx.conn.execute(
        "SELECT partita_id, giornata, data, ora, squadra_casa_id, squadra_ospite_id FROM calendario "
        "WHERE stagione = ? AND (squadra_casa_id = ? OR squadra_ospite_id = ?) ORDER BY data, ora, partita_id",
        (ctx.stagione, sid, sid)).fetchall()
    out = []
    for pid, giornata, data, ora, casa, osp in _senza_doppioni(rows, set(ctx.bs["partita_id"])):
        try:
            inizio = datetime.fromisoformat(f"{data} {ora or '23:59'}")
        except ValueError:
            continue
        out.append({"partita_id": pid, "giornata": giornata, "data": data, "ora": ora, "casa_id": casa,
                    "ospite_id": osp, "inizio": inizio})
    return out


_GRUPPI: dict = {}           # i gruppi di campionati aperti oltre al contesto generale (conference NCAA)


def contesto_destinatario(ctx, sub: dict):
    """Il contesto del destinatario: quello generale o, per le squadre NCAA, la loro conference."""
    teams = scouting.find_team(ctx.conn, sub["squadra"])
    return del_gruppo(ctx, teams[0][0], _GRUPPI) if len(teams) == 1 else ctx


def _stessa_partita(a: str, b: str) -> bool:
    """La stessa partita: stesso codice, oppure la stessa partita NCAA vista dalle due conference
    (x2627_ncaam_acc_401… e x2627_ncaam_sec_401…)."""
    if a == b:
        return True
    ca, cb = (x.split("_", 1)[-1].rsplit("_", 1)[0] for x in (a, b))
    return (ca in config.CON_OSPITI and cb in config.CON_OSPITI
            and a.split("_", 1)[0] == b.split("_", 1)[0] and a.rsplit("_", 1)[-1] == b.rsplit("_", 1)[-1])


def stato_squadra(ctx, sid: int, adesso: datetime | None = None) -> dict:
    """{in_attesa: partita cominciata di cui non ci sono ancora i dati, prossima: prima partita
    non ancora cominciata}. adesso è l'ora italiana (senza fuso)."""
    adesso = adesso or datetime.now(ROMA).replace(tzinfo=None)
    giocate = set(ctx.bs["partita_id"])
    in_attesa = prossima = None
    for g in _calendario(ctx, sid):
        if g["partita_id"] in giocate:
            continue
        if g["inizio"] <= adesso:
            if adesso - g["inizio"] <= timedelta(days=RECENTE_GIORNI):
                in_attesa = g
        elif prossima is None:
            prossima = g
    return {"in_attesa": in_attesa, "prossima": prossima}


def serve_aggiornare(ctx, subs: list[dict], adesso: datetime | None = None) -> bool:
    """C'è una partita delle squadre seguite (o della loro prossima avversaria) cominciata da
    almeno un'ora e tre quarti di cui mancano ancora i dati: vale la pena scaricarli."""
    adesso = adesso or datetime.now(ROMA).replace(tzinfo=None)
    squadre = set()
    for sub in subs:
        teams = scouting.find_team(ctx.conn, sub["squadra"])
        if len(teams) != 1:
            continue
        mia = teams[0][0]
        mio = del_gruppo(ctx, mia, _GRUPPI)
        squadre.add((mia, mio))
        pr = stato_squadra(mio, mia, adesso)["prossima"]
        if pr:
            squadre.add((pr["ospite_id"] if pr["casa_id"] == mia else pr["casa_id"], mio))
    for sid, suo in squadre:
        g = stato_squadra(suo, sid, adesso)["in_attesa"]
        if g and adesso - g["inizio"] >= ATTESA_FINE:
            return True
    return False


ATTESA_FINE = timedelta(minutes=105)       # da quanto deve essere cominciata una partita per cercarne i dati
FINESTRA_RISULTATI = timedelta(hours=6)    # oltre, la partita la recuperano gli aggiornamenti a orario fisso


def risultati_da_pubblicare(ctx, adesso: datetime | None = None, campionati=None) -> list[str]:
    """Le partite di A2 e Serie B (tutte le squadre, non solo quelle che ricevono i report) cominciate
    da almeno un'ora e tre quarti e da meno di sei ore di cui mancano ancora i dati: appena finite,
    vanno scaricate e pubblicate sulla piattaforma senza aspettare l'aggiornamento a orario fisso."""
    adesso = adesso or datetime.now(ROMA).replace(tzinfo=None)
    campionati = tuple(campionati or config.CAMPIONATI_LNP)
    segni = ",".join("?" * len(campionati))
    rows = ctx.conn.execute(
        "SELECT partita_id, giornata, data, ora, squadra_casa_id, squadra_ospite_id FROM calendario "
        f"WHERE stagione = ? AND campionato_id IN ({segni}) AND data BETWEEN ? AND ? "
        "ORDER BY data, ora, partita_id",
        (ctx.stagione, *campionati, (adesso - timedelta(days=1)).date().isoformat(),
         adesso.date().isoformat())).fetchall()
    giocate = set(ctx.bs["partita_id"])
    out = []
    for pid, _giornata, data, ora, _casa, _osp in _senza_doppioni(rows, giocate):
        if pid in giocate or not ora:
            continue
        try:
            inizio = datetime.fromisoformat(f"{data} {ora}")
        except ValueError:
            continue
        if ATTESA_FINE <= adesso - inizio <= FINESTRA_RISULTATI:
            out.append(pid)
    return out


def lingua_di(ctx, sub: dict, squadra_id: int) -> str:
    """La lingua delle email e dei report: quella scelta dall'utente, altrimenti quella del campionato."""
    if sub.get("lingua") in ("it", "en"):
        return sub["lingua"]
    r = ctx.conn.execute("select campionato_id from squadre where squadra_id=?", (int(squadra_id),)).fetchone()
    return lingua.di_campionato(r[0] if r else None)


def prepare(ctx, sub: dict, adesso: datetime | None = None) -> list[tuple[str, str, list, str]]:
    """I report pronti per il destinatario: [(oggetto, testo, allegati, impronta)].

    - Post-partita: appena i dati dell'ultima partita della squadra sono in archivio.
    - Scouting della prossima avversaria: quando hanno giocato (e ci sono i dati) sia la squadra
      sia l'avversaria, cioè la prossima partita di tutte e due è proprio quella tra loro."""
    teams = scouting.find_team(ctx.conn, sub["squadra"])
    if len(teams) != 1:
        log.warning("Squadra '%s' non trovata o ambigua: %s", sub["squadra"], teams)
        return []
    mia_id, mia = teams[0]
    ctx = del_gruppo(ctx, mia_id, _GRUPPI)       # le squadre NCAA: il gruppo della loro conference
    adesso = adesso or datetime.now(ROMA).replace(tzinfo=None)
    en = lingua_di(ctx, sub, mia_id) == "en"
    lg = "en" if en else None
    firma = f"{config.BRAND} · {config.BRAND_TAGLINE}"
    cambia = ("You receive this email because your address is linked to your ASSIST account: you can change or "
              "remove it with the «Email» button at the top of the platform, or reply «stop»." if en else
              "Ricevi questa email perché il tuo indirizzo è abbinato alla tua utenza ASSIST: puoi cambiarlo o "
              "toglierlo dal pulsante «Email» in alto nella piattaforma, oppure rispondere «stop».")
    out = []
    mie = ctx.bs[ctx.bs["squadra_id"] == mia_id].sort_values(["data", "partita_id"])
    if sub.get("post_partita", True) and not mie.empty:
        u = mie.iloc[-1]
        try:
            recente = adesso - datetime.fromisoformat(str(u["data"])[:10]) <= timedelta(days=RECENTE_GIORNI + 1)
        except ValueError:
            recente = False
        if recente:
            try:
                pdf = build_post_partita(ctx, mia_id, u["partita_id"],
                                         situazioni=situazioni_partita(sub, ctx, mia_id, u["partita_id"]),
                                         personalizza=personalizza(sub, "post", f"{mia_id}:{u['partita_id']}"),
                                         lingua=lg)
                ris = f"{int(u['punti'])}-{int(u['punti_subiti'])}"
                if en:
                    esito = "win" if bool(u["vinta"]) else "loss"
                    oggetto = f"Post-game {mia} · {u['avversario']} ({ris})"
                    testo = (f"Hello,\n\nattached is the post-game report of {mia} against {u['avversario']} "
                             f"({esito} {ris}, round {int(u['giornata'])}).\n\n{cambia}\n\n{firma}")
                    nome = f"post_game_{slug(mia)}.pdf"
                    controllo_inglese.avvisa(pdf, f"post-game {mia}")
                else:
                    esito = "vittoria" if bool(u["vinta"]) else "sconfitta"
                    oggetto = f"Post-partita {mia} · {u['avversario']} ({ris})"
                    testo = (f"Buongiorno,\n\nin allegato il report post-partita di {mia} contro {u['avversario']} "
                             f"({esito} {ris}, {int(u['giornata'])}ª giornata).\n\n{cambia}\n\n{firma}")
                    nome = f"post_partita_{slug(mia)}.pdf"
                out.append((oggetto, testo, [(pdf, nome)], impronta(sub["email"], "post", u["partita_id"])))
            except ValueError:
                pass
    if sub.get("scouting", True):
        st_mia = stato_squadra(ctx, mia_id, adesso)
        g = st_mia["prossima"]
        if g and not st_mia["in_attesa"]:
            avv_id = g["ospite_id"] if g["casa_id"] == mia_id else g["casa_id"]
            # un'avversaria fuori conference (NCAA) si aggiunge al gruppo della squadra con tutta la sua
            # stagione: il report ha anche probabilità e chiavi della partita rispetto alla squadra
            suo = con_avversaria(ctx, mia_id, avv_id, _GRUPPI)
            st_avv = stato_squadra(suo, avv_id, adesso)
            avv = ctx.nomi_squadre.get(avv_id, str(avv_id))
            pronta = (not st_avv["in_attesa"] and st_avv["prossima"]
                      and _stessa_partita(st_avv["prossima"]["partita_id"], g["partita_id"])
                      and avv_id in set(suo.bs["squadra_id"]))
            if pronta:
                pdf = build_pdf(suo, avv_id, mia_id, giochi_avversaria(sub, avv_id),
                                situazioni=situazioni_avversaria(sub, suo, avv_id),
                                personalizza=personalizza(sub, "prepartita", avv_id), lingua=lg)
                if en:
                    dove = "home" if g["casa_id"] == mia_id else "away"
                    oggetto = f"Scouting {avv} · round {g['giornata']} ({g['data']})"
                    testo = (f"Hello,\n\nattached is the scouting report on {avv}, next opponent of "
                             f"{mia} ({dove}, round {g['giornata']}, {g['data']} {g['ora'] or ''}). "
                             f"It is updated to the last game played by {avv}.\n\n{cambia}\n\n{firma}")
                    controllo_inglese.avvisa(pdf, f"scouting {avv}")
                else:
                    dove = "in casa" if g["casa_id"] == mia_id else "in trasferta"
                    oggetto = f"Scouting {avv} · {g['giornata']}ª giornata ({g['data']})"
                    testo = (f"Buongiorno,\n\nin allegato il report di scouting su {avv}, prossima avversaria di "
                             f"{mia} ({dove}, {g['giornata']}ª giornata, {g['data']} {g['ora'] or ''}). "
                             f"È aggiornato all'ultima partita giocata da {avv}.\n\n{cambia}\n\n{firma}")
                out.append((oggetto, testo, [(pdf, f"scouting_{slug(avv)}.pdf")],
                            impronta(sub["email"], "scouting", g["partita_id"])))
            else:
                log.info("%s: scouting su %s non ancora pronto (si aspetta l'ultima partita)", mia, avv)
    return out


def nascondi(email: str) -> str:
    """L'indirizzo per i log (pubblici su GitHub): solo l'iniziale e il dominio."""
    nome, _, dominio = (email or "").partition("@")
    return f"{nome[:1]}***@{dominio}" if dominio else "***"


def send(msgs: list[tuple], inviati: list | None = None):
    """Invia i messaggi (destinatario, oggetto, testo, allegati[, html]); in `inviati` gli indici di
    quelli partiti (anche se poi uno fallisce)."""
    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, pwd = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
    mittente = os.environ.get("MITTENTE", user)
    with smtplib.SMTP(host, port, timeout=60) as smtp:
        smtp.starttls()
        if user:
            smtp.login(user, pwd)
        for to, oggetto, testo, allegati, *resto in msgs:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = mittente, to, oggetto
            m["Reply-To"] = os.environ.get("RISPONDI_A", config.CONTATTO)   # le risposte arrivano a info@
            m.set_content(testo)
            if resto and resto[0]:
                m.add_alternative(resto[0], subtype="html")
            for pdf, nome in allegati:
                m.add_attachment(pdf, maintype="application", subtype="pdf", filename=nome)
            smtp.send_message(m)
            if inviati is not None:
                inviati.append(len(inviati))
            log.info("Inviato a %s: %s", nascondi(to), oggetto)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Invio dei report post-partita e di scouting")
    ap.add_argument("--prova", action="store_true", help="genera senza inviare")
    ap.add_argument("--forza", action="store_true", help="invia anche i report già inviati")
    ap.add_argument("--controlla", action="store_true",
                    help="dice solo se ci sono partite finite di cui scaricare i dati (per il controllo orario)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    archivio = _archivio()
    subs = destinatari(archivio)
    if args.controlla:
        ctx = open_readonly()
        finite = risultati_da_pubblicare(ctx)
        serve = bool(finite) or (bool(subs) and serve_aggiornare(ctx, subs))
        log.info("Destinatari: %d · partite di A2 e B finite senza dati: %d · dati da scaricare: %s",
                 len(subs), len(finite), "sì" if serve else "no")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"aggiorna={'si' if serve else 'no'}\n")
        return 0
    if not subs:
        log.info("Nessun destinatario (né iscritti nella piattaforma né variabile ABBONATI): niente da inviare")
        return 0
    ctx = open_readonly()
    registro = Registro(archivio)
    msgs, chiavi = [], []
    for sub in subs:
        try:
            pronti = prepare(ctx, sub)
        except Exception as e:                   # un destinatario che dà errore non ferma gli altri
            log.warning("Report non preparato per la squadra '%s': %s", sub.get("squadra"), e)
            continue
        for *contenuto, chiave in pronti:
            if chiave in registro and not args.forza:
                continue
            msgs.append((sub["email"], *contenuto))
            chiavi.append(chiave)
    out = config.REPORTS_DIR / "pdf"
    out.mkdir(parents=True, exist_ok=True)
    for *_, allegati in msgs:
        for pdf, nome in allegati:
            (out / nome).write_bytes(pdf)
    if args.prova or not os.environ.get("SMTP_HOST"):
        log.info("Modalità prova o SMTP non configurato: %d report generati in %s", len(msgs), out)
        return 0
    if msgs:
        inviati = []
        try:
            send(msgs, inviati)
        finally:                                 # registrati anche se un invio successivo fallisce
            registro.segna(chiavi[:len(inviati)])
    else:
        log.info("Nessun report nuovo da inviare")
    return 0


if __name__ == "__main__":
    sys.exit(main())
