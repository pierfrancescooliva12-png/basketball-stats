"""Crea l'accesso di un club nell'archivio, senza passare dalla pagina Admin.

Lo avvia il comando «Crea utenza» su GitHub (workflow crea_utenza.yml), che legge l'indirizzo
dell'archivio dal segreto ARCHIVIO_URL. Riceve il nome utente, la squadra e solo l'impronta della
password (pbkdf2, come la pagina Admin): la password in chiaro non passa mai di qui. Le regole sono
quelle della pagina Admin: nome valido e non già usato, squadra presa dall'elenco del campionato (o
nessuna, per l'accesso generico a tutte le squadre), cambio della password al primo accesso.

Il nome utente può essere anche l'email della persona; il ruolo può essere staff, interregionale o
admin (senza club).

Uso locale:  python -m basket.crea_utenza --utente ferrarastaff --club "Adamant Ferrara" --hash "pbkdf2_sha256$..."
Su GitHub i dati arrivano dal file dell'evento (GITHUB_EVENT_PATH), così non compaiono nel log.
"""

import argparse
import json
import os
import re
import sqlite3
import sys

from . import accesso, config

AUTORE = "ASSIST (automatico)"
TUTTE = {"", "tutte", "tutte le squadre", "-", "nessuna"}
RUOLI = ("staff", "interregionale", "admin")
_HASH = re.compile(r"pbkdf2_sha256\$\d+\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+")


def squadre(db: str = config.DB_PATH, stagione: str = config.STAGIONE) -> list[str]:
    """Nomi delle squadre della stagione in corso, come li usa la pagina Admin."""
    with sqlite3.connect(db) as c:
        righe = c.execute("SELECT DISTINCT nome FROM squadre WHERE stagione = ? ORDER BY nome",
                          (stagione,)).fetchall()
    return [r[0] for r in righe]


def trova_squadra(testo: str, nomi: list[str]) -> str:
    """Il nome esatto della squadra: uguale (senza maiuscole) o l'unico che contiene il testo."""
    t = (testo or "").strip().lower()
    uguali = [n for n in nomi if n.lower() == t]
    if uguali:
        return uguali[0]
    simili = [n for n in nomi if t and t in n.lower()]
    if len(simili) == 1:
        return simili[0]
    if not simili:
        raise ValueError(f"nessuna squadra del campionato corrisponde a «{testo}»")
    raise ValueError(f"«{testo}» è ambiguo: " + ", ".join(simili))


def prepara(utente: str, club: str | None, ruolo: str, impronta: str, esistenti,
            nomi: list[str]) -> tuple[str, str | None, str]:
    """Controlla i dati e li restituisce puliti (utente, club, ruolo); ValueError se qualcosa non va."""
    errore = accesso.errore_nome(utente, esistenti, email=True)
    if errore:
        raise ValueError(f"nome utente «{_per_log(utente)}»: {errore}")
    if ruolo not in RUOLI:
        raise ValueError(f"ruolo «{ruolo}» non previsto (solo {', '.join(RUOLI)})")
    if not _HASH.fullmatch((impronta or "").strip()):
        raise ValueError("impronta della password non valida: serve quella pbkdf2_sha256 della pagina Admin")
    club = (club or "").strip()
    if ruolo == "admin":
        if club and club.lower() not in TUTTE:
            raise ValueError("l'amministratore vede tutte le squadre: lascia vuoto il club")
        club = None
    elif ruolo == "interregionale":
        if not club:
            raise ValueError("per la B Interregionale serve il nome del club")
        club = club[:60]
    else:
        club = None if club.lower() in TUTTE else trova_squadra(club, nomi)
    return utente.strip().lower(), club, ruolo


def _per_log(utente: str) -> str:
    """Il nome utente da stampare (i log su GitHub sono pubblici): un'email resta nascosta."""
    from .invio_email import nascondi
    return nascondi(utente.strip().lower()) if "@" in (utente or "") else (utente or "").strip().lower()


def _dati() -> dict:
    """Dati dal file dell'evento di GitHub (comando avviato a mano), altrimenti dalla riga di comando."""
    evento = os.environ.get("GITHUB_EVENT_PATH")
    if evento and os.path.exists(evento):
        with open(evento) as f:
            inputs = (json.load(f) or {}).get("inputs") or {}
        if inputs:
            return {"utente": inputs.get("utente", ""), "club": inputs.get("club", ""),
                    "ruolo": inputs.get("ruolo") or "staff", "hash": inputs.get("hash", ""),
                    "email": inputs.get("email", ""),
                    "sola_lettura": str(inputs.get("sola_lettura", "")).strip().lower() in ("true", "si", "sì", "1")}
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--utente", required=True)
    p.add_argument("--club", default="")
    p.add_argument("--ruolo", default="staff", choices=RUOLI)
    p.add_argument("--hash", required=True)
    p.add_argument("--email", default="", help="indirizzo per report e riepilogo settimanale (facoltativo)")
    p.add_argument("--sola-lettura", dest="sola_lettura", action="store_true",
                   help="accesso dimostrativo: guarda ma non scarica, non salva e non apre gli strumenti")
    return vars(p.parse_args())


def main() -> int:
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url:
        print("Manca ARCHIVIO_URL: l'utenza non è stata creata.")
        return 1
    from .invio_email import nascondi, valida_email
    from .note import Archivio, normalizza_url
    d = _dati()
    archivio = Archivio(normalizza_url(url))
    email = valida_email(d.get("email") or "")
    try:
        if (d.get("email") or "").strip() and not email:
            raise ValueError("l'email non sembra un indirizzo valido")
        utente, club, ruolo = prepara(d["utente"], d["club"], d["ruolo"], d["hash"],
                                      archivio.users(anche_disattivi=True), squadre())
    except ValueError as e:
        print(f"Utenza non creata: {e}")
        return 1
    solo_vista = bool(d.get("sola_lettura")) and ruolo == "staff"
    archivio.add_user(utente, d["hash"].strip(), club, ruolo, AUTORE, sola_lettura=solo_vista)
    if email:
        archivio.set_email_report(utente, club, email, inserita_da=AUTORE)
    creato = archivio.users(anche_disattivi=True).get(utente)
    if not creato or not accesso.dati_utente({utente: creato}, utente):
        print(f"Utenza «{_per_log(utente)}» non trovata dopo la creazione: controllare la pagina Admin.")
        return 1
    print(f"Utenza «{_per_log(utente)}» creata · club: {club or 'tutte le squadre'} · ruolo: {ruolo} · "
          "cambio password al primo accesso" + (" · solo visualizzazione" if solo_vista else "")
          + (f" · email {nascondi(email)}" if email else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
