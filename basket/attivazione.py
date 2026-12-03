"""Codice di attivazione di ASSIST offline (assistscouting.com/tagging).

Lo strumento offline funziona senza rete, quindi non può chiedere alla piattaforma se un'utenza è ancora attiva.
La piattaforma rilascia un codice firmato (Ed25519) che vale GIORNI giorni: lo strumento lo verifica da solo con
la chiave pubblica scritta nella pagina, anche senza rete. Il codice si rinnova quando l'utente apre la
piattaforma con l'utenza attiva; se l'utenza viene disattivata non si rinnova più e lo strumento si blocca alla
scadenza.

La chiave privata si crea una volta sola dal comando «Chiave ASSIST offline» su GitHub e resta nell'archivio:
non passa né dal codice né dalla chat. Il comando scrive nel log solo la chiave pubblica, da mettere nella pagina.

Formato del codice: "A1.<dati>.<firma>", dati = JSON {u: utente, c: club, s: scadenza AAAA-MM-GG} in base64url,
firma Ed25519 di "A1.<dati>" in base64url.
"""

import argparse
import base64
import json
import os
import sys
from datetime import date, timedelta

GIORNI = 30
CLUB = "__assist__"                 # le chiavi stanno nell'archivio, fuori dai dati dei club
CHIAVE = "offline:chiave"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _deb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def genera(archivio, nuova: bool = False) -> str:
    """Crea la coppia di chiavi se non c'è (o se nuova=True) e restituisce la chiave pubblica (base64url)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    esistente = archivio.video_dati(CLUB, CHIAVE)
    if esistente and not nuova:
        return esistente["pubblica"]
    k = Ed25519PrivateKey.generate()
    privata = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    pubblica = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    archivio.set_video_dati(CLUB, CHIAVE, {"privata": _b64(privata), "pubblica": _b64(pubblica)})
    return _b64(pubblica)


def configurata(archivio) -> bool:
    try:
        return bool(archivio.video_dati(CLUB, CHIAVE))
    except Exception:
        return False


def codice(archivio, utente: str, club: str | None, giorni: int = GIORNI, oggi: date | None = None) -> str | None:
    """Il codice dell'utente, valido giorni giorni da oggi; None se la chiave non è ancora stata creata."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    k = archivio.video_dati(CLUB, CHIAVE)
    if not k:
        return None
    scade = (oggi or date.today()) + timedelta(days=giorni)
    dati = _b64(json.dumps({"u": utente, "c": club or "", "s": scade.isoformat()}, separators=(",", ":")).encode())
    corpo = f"A1.{dati}"
    firma = Ed25519PrivateKey.from_private_bytes(_deb64(k["privata"])).sign(corpo.encode())
    return f"{corpo}.{_b64(firma)}"


def verifica(cod: str, pubblica: str, oggi: date | None = None) -> dict | None:
    """I dati del codice se la firma è valida e non è scaduto (come fa la pagina offline), altrimenti None."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        v, dati, firma = cod.split(".")
        if v != "A1":
            return None
        Ed25519PublicKey.from_public_bytes(_deb64(pubblica)).verify(_deb64(firma), f"A1.{dati}".encode())
        d = json.loads(_deb64(dati))
    except (ValueError, InvalidSignature):
        return None
    return d if date.fromisoformat(d["s"]) >= (oggi or date.today()) else None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Chiave di ASSIST offline")
    p.add_argument("--nuova", action="store_true", help="crea una chiave nuova (i codici già dati non valgono più)")
    args = p.parse_args(argv)
    url = os.environ.get("ARCHIVIO_URL", "").strip()
    if not url:
        print("Manca ARCHIVIO_URL.")
        return 1
    from .note import Archivio, normalizza_url
    pub = genera(Archivio(normalizza_url(url)), nuova=args.nuova)
    print(f"Chiave pubblica di ASSIST offline: {pub}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
