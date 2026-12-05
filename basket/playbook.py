"""Playbook e giochi da condividere tra allenatori.

Un playbook è un elenco ordinato di giochi della lavagna scelti dallo staff (si salvano gli id:
se un gioco viene modificato sulla lavagna, il playbook mostra la versione nuova).

Per mandare giochi a un altro allenatore ci sono due strade:
- dentro ASSIST, all'utente del destinatario: arrivano nella casella «Ricevuti» del suo club;
- con il PDF del playbook (WhatsApp, email…): chi non usa ASSIST lo legge come un normale PDF,
  chi usa ASSIST lo carica sulla piattaforma e ritrova i giochi modificabili sulla lavagna,
  perché il PDF porta con sé anche i disegni (nelle proprietà del documento).

Quello che arriva da fuori non è affidabile: prima di salvarlo si tiene solo la struttura di un
gioco della lavagna, con numeri veri per le coordinate e testi di lunghezza limitata.
"""

import base64
import binascii
import io
import json
import math
import secrets
import zlib

PREFISSO = "ASSIST-GIOCHI:1:"
MAX_GIOCHI = 60
MAX_FASI = 40
MAX_ELEMENTI = 300          # giocatori, linee, forme per fase
MAX_PUNTI = 400             # punti di una linea
MAX_TESTO = 1500
MAX_NOME = 120
MAX_BYTE = 3_000_000        # pacchetto decompresso


def nuovo_id(prefisso: str = "g") -> str:
    return prefisso + secrets.token_hex(6)


# ------------------------------------------------------------------ pulizia dei giochi

def _numero(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    if not math.isfinite(v) or abs(v) > 10_000:
        return None
    return round(v, 2)


def _testo(v, n: int = MAX_TESTO) -> str:
    return v[:n] if isinstance(v, str) else ""


def _semplice(v, profondita: int = 0):
    """Valori secondari (campi che la lavagna aggiunge col tempo): solo tipi JSON semplici."""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return _numero(v)
    if isinstance(v, str):
        return _testo(v)
    if profondita >= 3:
        return None
    if isinstance(v, list):
        return [_semplice(x, profondita + 1) for x in v[:MAX_PUNTI]]
    if isinstance(v, dict):
        return {str(k)[:40]: _semplice(x, profondita + 1) for k, x in list(v.items())[:40]}
    return None


def _punti(v) -> list | None:
    if not isinstance(v, list) or not v:
        return None
    out = []
    for p in v[:MAX_PUNTI]:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            return None
        x, y = _numero(p[0]), _numero(p[1])
        if x is None or y is None:
            return None
        out.append([x, y])
    return out


def _elemento(e: dict, con_xy: bool) -> dict | None:
    if not isinstance(e, dict):
        return None
    out = {str(k)[:40]: _semplice(v) for k, v in list(e.items())[:40]
           if k not in ("x", "y", "punti")}
    if con_xy:
        x, y = _numero(e.get("x")), _numero(e.get("y"))
        if x is None or y is None:
            return None
        out["x"], out["y"] = x, y
    if "punti" in e:
        p = _punti(e["punti"])
        if p is None:
            return None
        out["punti"] = p
    elif not con_xy:
        return None
    return out


def pulisci_gioco(g) -> dict | None:
    """Gioco valido della lavagna (o None): struttura, numeri e lunghezze controllati."""
    if not isinstance(g, dict) or not isinstance(g.get("fasi"), list):
        return None
    fasi = []
    for f in g["fasi"][:MAX_FASI]:
        if not isinstance(f, dict):
            continue
        fase = {str(k)[:40]: _semplice(v) for k, v in list(f.items())[:40]
                if k not in ("giocatori", "linee", "forme", "nota")}
        fase["nota"] = _testo(f.get("nota"))
        for chiave, con_xy in (("giocatori", True), ("linee", False), ("forme", False)):
            if isinstance(f.get(chiave), list):
                fase[chiave] = [x for x in (_elemento(e, con_xy) for e in f[chiave][:MAX_ELEMENTI]) if x]
        fase.setdefault("giocatori", [])
        fase.setdefault("linee", [])
        fasi.append(fase)
    if not fasi:
        return None
    out = {str(k)[:40]: _semplice(v) for k, v in list(g.items())[:40]
           if k not in ("fasi", "nome", "id", "tipo", "video")}
    out["id"] = _testo(g.get("id"), 40) or nuovo_id()
    out["nome"] = _testo(g.get("nome"), MAX_NOME).strip()
    out["tipo"] = "avversaria" if g.get("tipo") == "avversaria" else "nostro"
    v = g.get("video")
    if isinstance(v, dict):
        tempi = v.get("tempi") if isinstance(v.get("tempi"), list) else []
        out["video"] = {"nome": _testo(v.get("nome"), MAX_NOME),
                        "tempi": [_numero(t) for t in tempi[:MAX_FASI]]}
    out["fasi"] = fasi
    return out


# ------------------------------------------------------------------ pacchetto da spedire

def da_spedire(giochi: list[dict]) -> list[dict]:
    """I giochi senza i campi interni della piattaforma (quelli che iniziano con "_")."""
    return [{k: v for k, v in g.items() if not str(k).startswith("_")} for g in giochi]


def pacchetto(nome: str, giochi: list[dict], tipo: str = "playbook") -> dict:
    """Quello che viaggia: il nome (del playbook o del gioco) e i giochi, nell'ordine."""
    return {"v": 1, "tipo": "gioco" if tipo == "gioco" else "playbook",
            "nome": _testo(nome, MAX_NOME), "giochi": [g for g in giochi][:MAX_GIOCHI]}


def pulisci_pacchetto(p) -> dict | None:
    if not isinstance(p, dict) or not isinstance(p.get("giochi"), list):
        return None
    giochi = [x for x in (pulisci_gioco(g) for g in p["giochi"][:MAX_GIOCHI]) if x]
    if not giochi:
        return None
    nome = _testo(p.get("nome"), MAX_NOME).strip() or giochi[0]["nome"] or "Giochi ricevuti"
    return pacchetto(nome, giochi, p.get("tipo", "playbook"))


def codifica(p: dict) -> str:
    """Testo compatto (compresso, base64) da mettere nelle proprietà del PDF."""
    dati = json.dumps(p, ensure_ascii=False, separators=(",", ":")).encode()
    return PREFISSO + base64.b64encode(zlib.compress(dati, 9)).decode()


def decodifica(testo: str) -> dict | None:
    testo = (testo or "").strip()
    i = testo.find(PREFISSO)
    if i < 0:
        return None
    try:
        z = zlib.decompressobj()
        dati = z.decompress(base64.b64decode(testo[i + len(PREFISSO):], validate=True), MAX_BYTE)
        if z.unconsumed_tail:
            return None
        return pulisci_pacchetto(json.loads(dati))
    except (ValueError, binascii.Error, zlib.error, RecursionError):
        return None


def leggi_file(contenuto: bytes) -> dict | None:
    """Giochi dentro un PDF di ASSIST (o in un file .json esportato): pacchetto pulito o None."""
    if not contenuto:
        return None
    if contenuto[:5] == b"%PDF-":
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(io.BytesIO(contenuto))
            try:
                chiavi = doc.get_metadata_dict().get("Keywords", "")
            finally:
                doc.close()
        except Exception:  # noqa: BLE001  (PDF rotto o non leggibile: niente giochi)
            return None
        return decodifica(chiavi)
    if len(contenuto) > MAX_BYTE:
        return None
    try:
        dati = json.loads(contenuto.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if isinstance(dati, dict) and "fasi" in dati:          # un gioco da solo
        dati = {"tipo": "gioco", "nome": dati.get("nome"), "giochi": [dati]}
    return pulisci_pacchetto(dati)


def copie(giochi: list[dict], provenienza: str) -> list[dict]:
    """Copie dei giochi ricevuti da salvare nell'archivio del club: id nuovi (non sovrascrivono
    i giochi già presenti) e la provenienza, per riconoscerli."""
    out = []
    for g in giochi:
        c = json.loads(json.dumps(g))
        c["id"] = nuovo_id()
        c["tipo"] = "nostro"
        c["ricevuto"] = _testo(provenienza, MAX_NOME)
        out.append(c)
    return out


def ordina(playbook: dict, giochi_club: dict) -> list[dict]:
    """Giochi del playbook nell'ordine scelto, saltando quelli eliminati dalla lavagna."""
    return [giochi_club[i] for i in playbook.get("giochi", []) if i in giochi_club]
