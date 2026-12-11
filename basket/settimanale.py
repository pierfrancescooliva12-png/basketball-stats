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

from . import config, lingua, scouting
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
    ("Mercato", "giocatori del campionato confrontati per ruolo e caratteristiche, per individuare i profili "
     "che servono alla squadra", "mercato"),
    ("Partite", "box score, statistiche avanzate e andamento del punteggio di ogni partita del campionato",
     "partite"),
    ("Classifica", "la classifica con la forma recente, le vittorie attese e la forza del calendario",
     "classifica"),
    ("Programmi di allenamento", "sedute ed esercizi del club, pronti da stampare", "allenamento"),
]

FUNZIONI_EN = [
    ("Opponent scouting", "strengths and weaknesses, key players, lineups and close finishes of the next "
     "opponent, with the PDF report to share with the staff", "scouting"),
    ("My team", "your advanced stats, the most effective lineups and the game-by-game trend, compared with "
     "the league", "mia-squadra"),
    ("Player development", "for each player what he does well, the areas to improve compared with players in "
     "the same position and a realistic target, with the PDF sheet", "sviluppo"),
    ("Play board", "your plays and your opponents' plays drawn and animated, to attach to the scouting "
     "reports", "lavagna"),
    ("Video board", "the play-by-play linked to your video, with your notes: the video stays on your device",
     "video"),
    ("Market", "the league's players compared by position and profile, to find the profiles the team needs",
     "mercato"),
    ("Games", "box score, advanced stats and score flow of every league game", "partite"),
    ("Standings", "the standings with recent form, expected wins and strength of schedule", "classifica"),
    ("Training programs", "the club's sessions and drills, ready to print", "allenamento"),
]

STOP_EN = ("You receive this email because your address is linked to your ASSIST account. To stop receiving it "
           "reply «stop», or untick «Weekly summary» with the «Email» button at the top of the platform.")

STOP = ("Ricevi questa email perché il tuo indirizzo è abbinato alla tua utenza ASSIST. Per non riceverla più "
        "rispondi «stop», oppure togli la spunta «Riepilogo settimanale» dal pulsante «Email» in alto nella "
        "piattaforma.")


def settimana(oggi: date | None = None) -> str:
    a, s, _ = (oggi or date.today()).isocalendar()
    return f"{a}-W{s:02d}"


def da_provare(oggi: date | None = None, quante: int = 2, en: bool = False) -> list[tuple[str, str, str]]:
    """Le funzioni della settimana: cambiano ogni settimana e girano tutte."""
    _, s, _ = (oggi or date.today()).isocalendar()
    elenco = FUNZIONI_EN if en else FUNZIONI
    inizio = (s * quante) % len(elenco)
    return [elenco[(inizio + i) % len(elenco)] for i in range(quante)]


def _pct(m, a) -> str:
    return f"{100 * m / a:.0f}%" if a else "–"


def _n(x: float, en: bool = False) -> str:
    return f"{x:.1f}" if en else f"{x:.1f}".replace(".", ",")


def ultima_partita(ctx, sid: int, en: bool = False) -> list[str]:
    """Righe sull'ultima partita giocata, con il confronto con la media della stagione."""
    mie = ctx.bs[ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if mie.empty:
        return []
    u = mie.iloc[-1]
    if en:
        vinte = int(mie["vinta"].astype(bool).sum())
        return [f"{u['squadra']} – {u['avversario']} {int(u['punti'])}-{int(u['punti_subiti'])} "
                f"({'win' if bool(u['vinta']) else 'loss'}, round {int(u['giornata'])}). "
                f"Record: {vinte} won and {len(mie) - vinte} lost.",
                f"2-point {int(u['t2m'])}/{int(u['t2a'])} ({_pct(u['t2m'], u['t2a'])}), 3-point {int(u['t3m'])}/"
                f"{int(u['t3a'])} ({_pct(u['t3m'], u['t3a'])}), free throws {int(u['tlm'])}/{int(u['tla'])}.",
                f"Rebounds {int(u['rimb_tot'])} (average {_n(mie['rimb_tot'].mean(), True)}), assists "
                f"{int(u['assist'])} (average {_n(mie['assist'].mean(), True)}), turnovers {int(u['perse'])} "
                f"(average {_n(mie['perse'].mean(), True)})."]
    esito = "vittoria" if bool(u["vinta"]) else "sconfitta"
    vinte = int(mie["vinta"].astype(bool).sum())
    righe = [f"{u['squadra']} – {u['avversario']} {int(u['punti'])}-{int(u['punti_subiti'])} ({esito}, "
             f"{int(u['giornata'])}ª giornata). Bilancio: {vinte} vinte e {len(mie) - vinte} perse.",
             f"Tiro da 2 {int(u['t2m'])}/{int(u['t2a'])} ({_pct(u['t2m'], u['t2a'])}), da 3 {int(u['t3m'])}/"
             f"{int(u['t3a'])} ({_pct(u['t3m'], u['t3a'])}), liberi {int(u['tlm'])}/{int(u['tla'])}.",
             f"Rimbalzi {int(u['rimb_tot'])} (media {_n(mie['rimb_tot'].mean())}), assist {int(u['assist'])} "
             f"(media {_n(mie['assist'].mean())}), palle perse {int(u['perse'])} (media {_n(mie['perse'].mean())})."]
    return righe


def prossima_partita(ctx, sid: int, scouting_attivo: bool, en: bool = False) -> list[str]:
    g = IE.stato_squadra(ctx, sid)["prossima"]
    if not g:
        return []
    avv_id = g["ospite_id"] if g["casa_id"] == sid else g["casa_id"]
    avv = ctx.nomi_squadre.get(avv_id, str(avv_id))
    if en:
        dove = "home" if g["casa_id"] == sid else "away"
        quando = datetime.fromisoformat(g["data"]).strftime("%d/%m") + (f" at {g['ora'][:5]}" if g["ora"] else "")
        righe = [f"{avv}, {dove}, round {g['giornata']}, {quando}."]
        loro = ctx.bs[ctx.bs["squadra_id"] == avv_id]
        if not loro.empty:
            vinte = int(loro["vinta"].astype(bool).sum())
            righe.append(f"{avv}: {vinte} won and {len(loro) - vinte} lost, {_n(loro['punti'].mean(), True)} points "
                         f"scored and {_n(loro['punti_subiti'].mean(), True)} allowed per game.")
        if scouting_attivo:
            righe.append(f"The scouting report on {avv} reaches you by email as soon as they have played their last "
                         "game before yours.")
        return righe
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


_TESTI = {
    "it": {"ultima": "L'ultima partita", "prossima": "La prossima partita", "settimana": "Questa settimana su ASSIST",
           "oggetto_sq": "ASSIST · la settimana di {}", "oggetto": "ASSIST · la tua settimana", "ciao": "Buongiorno,",
           "ecco": "ecco il riepilogo della settimana", "per": " per {}", "entra_testo": "Entra nella piattaforma",
           "entra": "Entra in ASSIST",
           "segnala": "Per segnalazioni o richieste rispondi a questa email: ogni suggerimento ci aiuta a migliorare "
                      "ASSIST."},
    "en": {"ultima": "The last game", "prossima": "The next game", "settimana": "This week on ASSIST",
           "oggetto_sq": "ASSIST · the week of {}", "oggetto": "ASSIST · your week", "ciao": "Hello,",
           "ecco": "here is the weekly summary", "per": " for {}", "entra_testo": "Open the platform",
           "entra": "Open ASSIST",
           "segnala": "For feedback or requests reply to this email: every suggestion helps us improve ASSIST."},
}


def componi(ctx, sub: dict, oggi: date | None = None) -> tuple[str, str, str]:
    """(oggetto, testo, html) del riepilogo per un destinatario."""
    squadra, sid, camp = None, None, None
    if sub.get("squadra"):
        teams = scouting.find_team(ctx.conn, sub["squadra"])
        if len(teams) == 1:
            sid, squadra = teams[0]
            r = ctx.bs[ctx.bs["squadra_id"] == sid]
            camp = r["campionato_id"].iloc[0] if not r.empty else None
    en = (sub.get("lingua") if sub.get("lingua") in ("it", "en")
          else lingua.di_campionato(camp) if camp else "it") == "en"
    link = config.APP_URL + (f"/?stagione={config.STAGIONE}&campionato={camp}" if camp else "")
    T = _TESTI["en" if en else "it"]
    blocchi = []
    if sid is not None:
        blocchi.append((T["ultima"], ultima_partita(ctx, sid, en)))
        blocchi.append((T["prossima"], prossima_partita(ctx, sid, sub.get("scouting", True), en)))
    funzioni = da_provare(oggi, en=en)
    blocchi.append((T["settimana"], [f"{t}: {d}. {config.APP_URL}/{p}" for t, d, p in funzioni]))
    blocchi = [(t, r) for t, r in blocchi if r]
    oggetto = T["oggetto_sq"].format(squadra) if squadra else T["oggetto"]
    firma = f"Team {config.BRAND} · {config.BRAND_TAGLINE}\n{config.CONTATTO} · https://{config.SITO}"
    stop = STOP_EN if en else STOP
    testo = (T["ciao"] + "\n\n" + T["ecco"] + (T["per"].format(squadra) if squadra else "") + ".\n\n"
             + "\n\n".join(t.upper() + "\n" + "\n".join(f"- {x}" for x in r) for t, r in blocchi)
             + f"\n\n{T['entra_testo']}: {link}\n\n{T['segnala']}\n\n{firma}\n\n{stop}")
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
              f'<p>{e(T["ciao"])}</p><p>{e(T["ecco"])}'
              f'{T["per"].format("<b>" + e(squadra) + "</b>") if squadra else ""}.</p>'
              f'{corpo}<p style="margin-top:24px"><a href="{e(link)}" style="background:#c2552d;color:#fff;'
              f'padding:10px 18px;border-radius:6px;text-decoration:none;font-weight:bold">{e(T["entra"])}</a></p>'
              f'<p>{e(T["segnala"])}</p><p><b>Team ASSIST</b><br>{e(config.CONTATTO)} · <a href="https://{config.SITO}">'
              f'{config.SITO}</a></p><p style="color:#999;font-size:11px">{e(stop)}</p></div>')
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
            oggetto, testo, pagina = componi(IE.contesto_destinatario(ctx, sub), sub)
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
