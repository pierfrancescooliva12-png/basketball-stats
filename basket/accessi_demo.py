"""Passa all'accesso dimostrativo (solo visualizzazione) gli accessi generici della piattaforma.

Un accesso generico è un'utenza dell'archivio senza club, con il ruolo staff: vede tutte le squadre.
Con l'accesso dimostrativo continua a guardare le pagine dei dati, ma non scarica i report, non salva
niente e non apre gli strumenti (lavagne, video tagging, figurine, Chiedi ad ASSIST, guida). Gli
accessi dei club, gli amministratori e la B Interregionale non si toccano; un singolo utente si cambia
dalla pagina Amministrazione («Gestisci un utente»).

Lo avvia il comando «Accessi dimostrativi» su GitHub (workflow accessi_demo.yml), che legge l'indirizzo
dell'archivio dal segreto ARCHIVIO_URL. Senza «applica» conta soltanto, senza cambiare niente. Le utenze
in «eccetto» restano complete: se una di loro non esiste tra gli accessi generici il comando si ferma,
così un nome scritto male non toglie l'accesso completo alla persona sbagliata.

Uso locale:  python -m basket.accessi_demo --eccetto mario,anna [--applica]
I log su GitHub sono pubblici: dei nomi si stampano solo le prime due lettere.
"""

import argparse
import json
import os
import sys


def generici(utenti: dict) -> list[str]:
    """Le utenze senza club con il ruolo staff (attive o no), in ordine."""
    return sorted(u for u, d in utenti.items()
                  if not (d.get("club") or "").strip() and (d.get("ruolo") or "staff") == "staff")


def piano(utenti: dict, eccetto) -> dict:
    """Che cosa succede a ogni accesso generico: {"passano": [...], "restano": [...], "gia": [...],
    "sconosciuti": [...]} (sconosciuti: nomi in «eccetto» che non sono accessi generici)."""
    eccetto = {e.strip().lower() for e in (eccetto or []) if e and e.strip()}
    tutti = generici(utenti)
    return {"passano": [u for u in tutti if u not in eccetto and not utenti[u].get("sola_lettura")],
            "restano": [u for u in tutti if u in eccetto],
            "gia": [u for u in tutti if u not in eccetto and utenti[u].get("sola_lettura")],
            "sconosciuti": sorted(eccetto - set(tutti))}


def _per_log(utente: str) -> str:
    """Il nome da stampare nei log pubblici: le prime due lettere."""
    return (utente or "")[:2] + "…"


def _dati() -> dict:
    """Dati dal file dell'evento di GitHub (comando avviato a mano), altrimenti dalla riga di comando."""
    evento = os.environ.get("GITHUB_EVENT_PATH")
    if evento and os.path.exists(evento):
        with open(evento) as f:
            inputs = (json.load(f) or {}).get("inputs") or {}
        if inputs:
            return {"eccetto": inputs.get("eccetto", ""),
                    "applica": str(inputs.get("applica", "")).strip().lower() in ("true", "si", "sì", "1")}
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--eccetto", default="", help="utenze che restano complete, separate da virgola")
    p.add_argument("--applica", action="store_true", help="senza, conta soltanto")
    return vars(p.parse_args())


def main() -> int:
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url:
        print("Manca ARCHIVIO_URL: non è cambiato niente.")
        return 1
    from .note import Archivio, normalizza_url
    d = _dati()
    archivio = Archivio(normalizza_url(url))
    p = piano(archivio.users(anche_disattivi=True), d["eccetto"].split(","))
    print(f"Accessi generici: {len(p['passano']) + len(p['restano']) + len(p['gia'])} · "
          f"restano completi: {len(p['restano'])} · già dimostrativi: {len(p['gia'])} · "
          f"da passare: {len(p['passano'])} ({', '.join(_per_log(u) for u in p['passano']) or 'nessuno'})")
    if p["sconosciuti"]:
        print(f"Non è cambiato niente: {len(p['sconosciuti'])} delle utenze da lasciare complete non sono tra "
              f"gli accessi generici ({', '.join(_per_log(u) for u in p['sconosciuti'])}). Controlla i nomi.")
        return 1
    if not d["applica"]:
        print("Solo conteggio: non è cambiato niente.")
        return 0
    for u in p["passano"]:
        archivio.set_sola_lettura(u, True)
    dopo = archivio.users(anche_disattivi=True)
    rimasti = [u for u in p["passano"] if not dopo.get(u, {}).get("sola_lettura")]
    if rimasti:
        print(f"Attenzione: {len(rimasti)} utenze non risultano cambiate.")
        return 1
    print(f"Fatto: {len(p['passano'])} accessi passati alla sola visualizzazione.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
