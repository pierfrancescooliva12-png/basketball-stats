"""Abbina un indirizzo email a utenze già esistenti, come la sezione «Indirizzi email» della pagina Admin.

Lo avvia il comando «Abbina email» su GitHub (workflow abbina_email.yml), che legge l'archivio dal
segreto ARCHIVIO_URL. L'elenco arriva dal file dell'evento (una riga per utenza: «utente email»), così
gli indirizzi non compaiono nel log pubblico. Con l'indirizzo l'utenza riceve post-partita, scouting e
riepilogo settimanale; non si sovrascrive un indirizzo che l'utente ha scritto da sé.

Uso locale:  python -m basket.abbina_email "desiostaff daniele@club.it" "luccastaff coach@club.it"
"""

import json
import os
import sys

AUTORE = "ASSIST (automatico)"


def leggi_elenco(testo: str) -> list[tuple[str, str]]:
    """Coppie (utente, email) da righe «utente email» (separate da a capo, virgola o punto e virgola)."""
    out = []
    for riga in testo.replace(";", "\n").replace(",", "\n").splitlines():
        parti = riga.split()
        if len(parti) == 2:
            out.append((parti[0].strip().lower(), parti[1].strip()))
        elif parti:
            raise ValueError(f"riga non valida: «{riga.strip()}» (serve «utente email»)")
    return out


def abbina(archivio, coppie: list[tuple[str, str]]) -> list[str]:
    """Abbina gli indirizzi e restituisce una riga di esito per utenza (indirizzi nascosti)."""
    from .invio_email import nascondi, valida_email
    utenti = archivio.users(anche_disattivi=True)
    esiti = []
    for utente, testo in coppie:
        email = valida_email(testo)
        if utente not in utenti:
            esiti.append(f"{utente}: utenza inesistente, saltata")
            continue
        if not email:
            esiti.append(f"{utente}: email non valida, saltata")
            continue
        attuale = archivio.email_report(utente)
        if attuale and attuale["email"] and not attuale.get("inserita_da") and attuale["email"] != email:
            esiti.append(f"{utente}: ha già scritto da sé {nascondi(attuale['email'])}, lasciata com'è")
            continue
        archivio.set_email_report(utente, utenti[utente].get("club"), email, inserita_da=AUTORE)
        esiti.append(f"{utente}: email {nascondi(email)} abbinata")
    return esiti


def main(argv=None) -> int:
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url:
        print("Manca ARCHIVIO_URL: nessuna email abbinata.")
        return 1
    from .note import Archivio, normalizza_url
    testo = "\n".join(argv if argv is not None else sys.argv[1:])
    evento = os.environ.get("GITHUB_EVENT_PATH")
    if evento and os.path.exists(evento):
        with open(evento) as f:
            testo = ((json.load(f) or {}).get("inputs") or {}).get("elenco", "") or testo
    try:
        coppie = leggi_elenco(testo)
    except ValueError as e:
        print(f"Nessuna email abbinata: {e}")
        return 1
    esiti = abbina(Archivio(normalizza_url(url)), coppie)
    print("\n".join(esiti) or "Elenco vuoto.")
    return 0 if all("abbinata" in e or "lasciata" in e for e in esiti) else 1


if __name__ == "__main__":
    sys.exit(main())
