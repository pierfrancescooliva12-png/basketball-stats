"""Riepilogo settimanale per email: un promemoria di cosa offre ASSIST, con i numeri della squadra.

Parte il lunedì mattina (GitHub Actions › Riepilogo settimanale) a ogni indirizzo abbinato a un'utenza
che non l'ha tolto. Contiene:
- l'ultima partita della squadra, con i numeri essenziali e il confronto con la media della stagione;
- la prossima partita e il bilancio dell'avversaria;
- due funzioni della piattaforma da provare, diverse ogni settimana;
- il link alla piattaforma e come smettere di riceverlo.
Per un accesso senza squadra (generico) restano le funzioni da provare. Solo numeri e indicazioni su
dove guardare, nessuna istruzione tattica. Un riepilogo parte una sola volta per indirizzo e settimana.

    python -m basket.settimanale            # invia
    python -m basket.settimanale --prova    # scrive le email in reports/settimanale senza inviarle
"""

import argparse
import html
import logging
import os
from datetime import date, datetime

from . import config, scouting
from . import invio_email as IE
from .contesto import open_readonly

log = logging.getLogger("basket.settimanale")

# funzioni da ricordare a rotazione: (titolo, a cosa serve, pagina)
FUNZIONI = [
    ("Scouting dell'avversaria", "punti di forza e di debolezza, giocatori chiave, quintetti e finali punto a "
     "punto della prossima avversaria, con il report in PDF da dare allo staff", "scouting"),
    ("La mia squadra", "le vostre statistiche avanzate, i quintetti più efficaci e il rendimento partita per "
     "partita, confrontati con il campionato", "mia-squadra"),
    ("Sviluppo dei giocatori", "per ogni giocatore cosa fa bene, le aree di miglioramento rispetto ai pari "
     "ruolo e un obiettivo realistico, con la scheda in PDF", "sviluppo"),
    ("Lavagna dei giochi", "i vostri giochi e quelli delle avversarie disegnati e animati, da allegare ai "
     "report di scouting", "lavagna"),
    ("Lavagna sul video", "la cronaca della partita agganciata al vostro video, con le vostre segnalazioni: "
     "il video resta sul vostro dispositivo", "video"),
    ("Anteprima e scenari", "come si incastrano le vostre statistiche con quelle della prossima avversaria e "
     "quali voci pesano di più sul risultato", "anteprima"),
    ("Mercato", "giocatori del campionato confrontati per ruolo e caratteristiche, per individuare i profili "
     "che servono alla squadra", "mercato"),
    ("Partite", "box score, statistiche avanzate e andamento del punteggio di ogni partita del campionato",
     "partite"),
    ("Classifica", "la classifica con la forma recente, le vittorie attese e la forza del calendario",
     "classifica"),
    ("Programmi di allenamento", "sedute ed esercizi del club, pronti da stampare", "allenamento"),
]

STOP = ("Ricevi questa email perché il tuo indirizzo è abbinato alla tua utenza ASSIST. Per non riceverla più "
        "rispondi «stop», oppure togli la spunta «Riepilogo settimanale» dal pulsante «Email» in alto nella "
        "piattaforma.")


def settimana(oggi: date | None = None) -> str:
    a, s, _ = (oggi or date.today()).isocalendar()
    return f"{a}-W{s:02d}"


def da_provare(oggi: date | None = None, quante: int = 2) -> list[tuple[str, str, str]]:
    """Le funzioni della settimana: cambiano ogni settimana e girano tutte."""
    _, s, _ = (oggi or date.today()).isocalendar()
    inizio = (s * quante) % len(FUNZIONI)
    return [FUNZIONI[(inizio + i) % len(FUNZIONI)] for i in range(quante)]


def _pct(m, a) -> str:
    return f"{100 * m / a:.0f}%" if a else "–"


def _n(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def ultima_partita(ctx, sid: int) -> list[str]:
    """Righe sull'ultima partita giocata, con il confronto con la media della stagione."""
    mie = ctx.bs[ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if mie.empty:
        return []
    u = mie.iloc[-1]
    esito = "vittoria" if bool(u["vinta"]) else "sconfitta"
    vinte = int(mie["vinta"].astype(bool).sum())
    righe = [f"{u['squadra']} – {u['avversario']} {int(u['punti'])}-{int(u['punti_subiti'])} ({esito}, "
             f"{int(u['giornata'])}ª giornata). Bilancio: {vinte} vinte e {len(mie) - vinte} perse.",
             f"Tiro da 2 {int(u['t2m'])}/{int(u['t2a'])} ({_pct(u['t2m'], u['t2a'])}), da 3 {int(u['t3m'])}/"
             f"{int(u['t3a'])} ({_pct(u['t3m'], u['t3a'])}), liberi {int(u['tlm'])}/{int(u['tla'])}.",
             f"Rimbalzi {int(u['rimb_tot'])} (media {_n(mie['rimb_tot'].mean())}), assist {int(u['assist'])} "
             f"(media {_n(mie['assist'].mean())}), palle perse {int(u['perse'])} (media {_n(mie['perse'].mean())})."]
    return righe


def prossima_partita(ctx, sid: int, scouting_attivo: bool) -> list[str]:
    g = IE.stato_squadra(ctx, sid)["prossima"]
    if not g:
        return []
    avv_id = g["ospite_id"] if g["casa_id"] == sid else g["casa_id"]
    avv = ctx.nomi_squadre.get(avv_id, str(avv_id))
    dove = "in casa" if g["casa_id"] == sid else "in trasferta"
    quando = datetime.fromisoformat(g["data"]).strftime("%d/%m") + (f" alle {g['ora'][:5]}" if g["ora"] else "")
    righe = [f"{avv}, {dove}, {g['giornata']}ª giornata, {quando}."]
    loro = ctx.bs[ctx.bs["squadra_id"] == avv_id]
    if not loro.empty:
        vinte = int(loro["vinta"].astype(bool).sum())
        righe.append(f"{avv}: {vinte} vinte e {len(loro) - vinte} perse, {_n(loro['punti'].mean())} punti fatti e "
                     f"{_n(loro['punti_subiti'].mean())} subiti a partita.")
    if scouting_attivo:
        righe.append(f"Il report di scouting su {avv} ti arriva per email appena avrà giocato la sua ultima "
                     "partita prima della vostra.")
    return righe


def componi(ctx, sub: dict, oggi: date | None = None) -> tuple[str, str, str]:
    """(oggetto, testo, html) del riepilogo per un destinatario."""
    squadra, sid, camp = None, None, None
    if sub.get("squadra"):
        teams = scouting.find_team(ctx.conn, sub["squadra"])
        if len(teams) == 1:
            sid, squadra = teams[0]
            r = ctx.bs[ctx.bs["squadra_id"] == sid]
            camp = r["campionato_id"].iloc[0] if not r.empty else None
    link = config.APP_URL + (f"/?stagione={config.STAGIONE}&campionato={camp}" if camp else "")
    blocchi = []
    if sid is not None:
        blocchi.append(("L'ultima partita", ultima_partita(ctx, sid)))
        blocchi.append(("La prossima partita", prossima_partita(ctx, sid, sub.get("scouting", True))))
    funzioni = da_provare(oggi)
    blocchi.append(("Questa settimana su ASSIST",
                    [f"{t}: {d}. {config.APP_URL}/{p}" for t, d, p in funzioni]))
    blocchi = [(t, r) for t, r in blocchi if r]
    oggetto = f"ASSIST · la settimana di {squadra}" if squadra else "ASSIST · la tua settimana"
    firma = f"Team {config.BRAND} · {config.BRAND_TAGLINE}\n{config.CONTATTO} · https://{config.SITO}"
    testo = ("Buongiorno,\n\necco il riepilogo della settimana" + (f" per {squadra}" if squadra else "") + ".\n\n"
             + "\n\n".join(t.upper() + "\n" + "\n".join(f"- {x}" for x in r) for t, r in blocchi)
             + f"\n\nEntra nella piattaforma: {link}\n\nPer segnalazioni o richieste rispondi a questa email: "
             f"ogni suggerimento ci aiuta a migliorare ASSIST.\n\n{firma}\n\n{STOP}")
    e = html.escape

    def voce(x: str) -> str:
        for t, d, p in funzioni:
            if x.startswith(t + ":"):
                return f'<a href="{e(config.APP_URL)}/{p}" style="color:#c2552d"><b>{e(t)}</b></a>: {e(d)}.'
        return e(x)
    corpo = "".join(f'<h3 style="margin:22px 0 6px;font-size:15px;color:#1f1f1f">{e(t)}</h3><ul style="margin:0;'
                    f'padding-left:18px">' + "".join(f'<li style="margin:4px 0">{voce(x)}</li>' for x in r) + "</ul>"
                    for t, r in blocchi)
    pagina = (f'<div style="font-family:Arial,Helvetica,sans-serif;max-width:600px;color:#333;line-height:1.5;'
              f'font-size:14px"><div style="background:#faf9f5;padding:16px 20px;border-radius:8px">'
              f'<div style="font-size:20px;font-weight:bold;letter-spacing:1px;color:#1f1f1f">ASSIST</div>'
              f'<div style="color:#777;font-size:12px">{e(config.BRAND_TAGLINE)}</div></div>'
              f'<p>Buongiorno,</p><p>ecco il riepilogo della settimana{" per <b>" + e(squadra) + "</b>" if squadra else ""}.</p>'
              f'{corpo}<p style="margin-top:24px"><a href="{e(link)}" style="background:#c2552d;color:#fff;'
              f'padding:10px 18px;border-radius:6px;text-decoration:none;font-weight:bold">Entra in ASSIST</a></p>'
              f'<p>Per segnalazioni o richieste rispondi a questa email: ogni suggerimento ci aiuta a migliorare '
              f'ASSIST.</p><p><b>Team ASSIST</b><br>{e(config.CONTATTO)} · <a href="https://{config.SITO}">'
              f'{config.SITO}</a></p><p style="color:#999;font-size:11px">{e(STOP)}</p></div>')
    return oggetto, testo, pagina


def destinatari(archivio) -> list[dict]:
    """Gli indirizzi abbinati alle utenze attive di A2 e B Nazionale con il riepilogo attivo (uno per
    indirizzo): la B Interregionale ha un'altra piattaforma."""
    utenti = archivio.users(anche_disattivi=True)
    visti, out = set(), []
    for r in archivio.iscritti_email():
        email = IE.valida_email(r["email"])
        u = utenti.get(r["utente"], {})
        if not email or not r.get("settimanale", True) or email in visti:
            continue
        if not u.get("attivo", True) or u.get("ruolo") == "interregionale":
            continue
        visti.add(email)
        out.append({"email": email, "squadra": r.get("club"), "scouting": r.get("scouting", True)})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Riepilogo settimanale per email")
    ap.add_argument("--prova", action="store_true", help="scrive le email senza inviarle")
    ap.add_argument("--forza", action="store_true", help="invia anche a chi l'ha già ricevuto questa settimana")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    archivio = IE._archivio()
    if archivio is None:
        log.info("Archivio non configurato (ARCHIVIO_URL): nessun indirizzo, niente da inviare")
        return 0
    subs = destinatari(archivio)
    if not subs:
        log.info("Nessun indirizzo con il riepilogo settimanale attivo")
        return 0
    ctx = open_readonly()
    registro = IE.Registro(archivio)
    sett = settimana()
    msgs, chiavi = [], []
    for sub in subs:
        chiave = IE.impronta(sub["email"], "settimanale", sett)
        if chiave in registro and not args.forza:
            continue
        try:
            oggetto, testo, pagina = componi(ctx, sub)
        except Exception as e:                   # un destinatario che dà errore non ferma gli altri
            log.warning("Riepilogo non preparato per '%s': %s", sub.get("squadra"), e)
            continue
        msgs.append((sub["email"], oggetto, testo, [], pagina))
        chiavi.append(chiave)
    if args.prova or not os.environ.get("SMTP_HOST"):
        out = config.REPORTS_DIR / "settimanale"
        out.mkdir(parents=True, exist_ok=True)
        for i, m in enumerate(msgs):
            (out / f"riepilogo_{i + 1}.html").write_text(m[4])
        log.info("Modalità prova o SMTP non configurato: %d riepiloghi scritti in %s", len(msgs), out)
        return 0
    if msgs:
        inviati = []
        try:
            IE.send(msgs, inviati)
        finally:
            registro.segna(chiavi[:len(inviati)])
    log.info("Riepiloghi inviati: %d", len(msgs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
