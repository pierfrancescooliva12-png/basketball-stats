"""Archivio dei dati fuori dal repository: database, cronache ed export in uno spazio privato
compatibile S3 (Cloudflare R2).

Il repository è pubblico: i dati delle partite non devono stare lì, e crescendo con nuovi
campionati il database non ci sta più comodo. Lo spazio si configura con quattro variabili
d'ambiente (segreti su GitHub, variabili su Render), mai scritte nel codice:

    DATI_S3_ENDPOINT   https://<id account>.r2.cloudflarestorage.com
    DATI_S3_BUCKET     nome dello spazio (es. assist-dati)
    DATI_S3_KEY_ID     chiave di accesso
    DATI_S3_SECRET     segreto della chiave

Senza queste variabili non fa nulla: i dati restano quelli del repository come prima.

Come funziona:
- un indice (`manifest.json`) elenca ogni file con la sua impronta (md5) e dimensione;
- `scarica` porta in locale solo i file mancanti o cambiati; se lo spazio è vuoto lascia i file
  locali (primo avvio: il successivo `carica` li copia nello spazio);
- `carica` manda solo i file nuovi o cambiati e riscrive l'indice per ultimo. Se nel frattempo
  qualcun altro ha cambiato l'indice si ferma, per non perdere i suoi dati.

Uso: python -m basket.dati_remoti scarica | carica | stato
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import config

VARIABILI = ("DATI_S3_ENDPOINT", "DATI_S3_BUCKET", "DATI_S3_KEY_ID", "DATI_S3_SECRET")
PREFISSO = os.environ.get("DATI_S3_PREFIX", "dati/").strip("/") + "/"
INDICE = "manifest.json"
DATABASE = "data/lnp.sqlite"
# l'impronta dell'indice letto da `scarica`: `carica` controlla che nessuno l'abbia cambiato
STATO_LOCALE = config.ROOT / ".cache" / "dati_remoti.json"
COMPRESSI = {".sqlite"}       # il database viaggia compresso (circa un quarto della dimensione)
PARALLELI = 16                # trasferimenti insieme: le cronache sono migliaia di file piccoli
# le cronache lasciate nello spazio all'avvio (campionati di config.CRONACHE_A_RICHIESTA): si
# scaricano quando si apre il loro gruppo di campionati (assicura_cronache)
A_RICHIESTA = config.ROOT / ".cache" / "cronache_a_richiesta.json"
_blocco = threading.Lock()


def configurato() -> bool:
    return all(os.environ.get(v) for v in VARIABILI)


def endpoint() -> str:
    """Solo schema e host: chi copia l'indirizzo «S3 API» dello spazio si porta dietro anche
    /nome-spazio, che qui non va."""
    from urllib.parse import urlsplit

    u = urlsplit(os.environ["DATI_S3_ENDPOINT"].strip())
    return f"{u.scheme or 'https'}://{u.netloc or u.path.split('/')[0]}"


def problemi_configurazione() -> list[str]:
    """Controlli di forma sui valori, senza mostrarli (i log delle Actions sono pubblici)."""
    out = []
    host = endpoint().split("://", 1)[1]
    if not host.endswith(".r2.cloudflarestorage.com"):
        out.append("DATI_S3_ENDPOINT non è del tipo https://<id-account>.r2.cloudflarestorage.com")
    chiave = os.environ["DATI_S3_KEY_ID"].strip()
    segreto = os.environ["DATI_S3_SECRET"].strip()
    if len(chiave) != 32:
        out.append(f"DATI_S3_KEY_ID ha {len(chiave)} caratteri: l'Access Key ID di R2 ne ha 32")
    if len(segreto) != 64:
        out.append(f"DATI_S3_SECRET ha {len(segreto)} caratteri: il Secret Access Key di R2 ne ha 64 "
                   "(il «Token value» non va bene)")
    if os.environ["DATI_S3_BUCKET"].strip() != os.environ["DATI_S3_BUCKET"].strip().lower():
        out.append("DATI_S3_BUCKET contiene maiuscole: i nomi degli spazi R2 sono minuscoli")
    return out


def client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=endpoint(),
        aws_access_key_id=os.environ["DATI_S3_KEY_ID"].strip(),
        aws_secret_access_key=os.environ["DATI_S3_SECRET"].strip(),
        region_name="auto",
        config=Config(signature_version="s3v4", connect_timeout=10, read_timeout=60,
                      retries={"max_attempts": 3, "mode": "standard"}),
    )


def file_gestiti(root: Path = config.ROOT) -> list[Path]:
    """I file di dati che vivono nello spazio, come percorsi relativi alla radice del progetto."""
    out: list[Path] = []
    for rel in ("data/lnp.sqlite", "data/invii_report.json", "data/validazione.csv"):
        if (root / rel).is_file():
            out.append(Path(rel))
    out += sorted(p.relative_to(root) for p in (root / "data").glob("momenti_*.csv.gz"))
    cronaca = root / "data" / "cronaca"
    if cronaca.is_dir():
        out += sorted(p.relative_to(root) for p in cronaca.rglob("*") if p.is_file())
    reports = root / "reports"
    if reports.is_dir():
        out += sorted(p.relative_to(root) for p in reports.glob("*.xlsx"))
    return out


def impronta(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def _chiave(rel: Path) -> str:
    k = PREFISSO + rel.as_posix()
    return k + ".gz" if rel.suffix in COMPRESSI else k


@dataclass
class Indice:
    file: dict[str, dict]
    etag: str | None          # None = lo spazio è vuoto


def leggi_indice(s3, bucket: str) -> Indice:
    try:
        r = s3.get_object(Bucket=bucket, Key=PREFISSO + INDICE)
    except Exception as e:  # NoSuchKey arriva come ClientError
        if _non_trovato(e):
            return Indice({}, None)
        raise
    return Indice(json.loads(r["Body"].read()).get("file", {}), r.get("ETag"))


def _non_trovato(e: Exception) -> bool:
    codice = getattr(e, "response", {}).get("Error", {}).get("Code", "")
    return codice in ("NoSuchKey", "404", "NotFound")


def _etag_attuale(s3, bucket: str) -> str | None:
    try:
        return s3.head_object(Bucket=bucket, Key=PREFISSO + INDICE).get("ETag")
    except Exception as e:
        if _non_trovato(e):
            return None
        raise


def _salva_stato(etag: str | None) -> None:
    STATO_LOCALE.parent.mkdir(parents=True, exist_ok=True)
    STATO_LOCALE.write_text(json.dumps({"etag": etag}))


def _etag_letto() -> str | None:
    try:
        return json.loads(STATO_LOCALE.read_text()).get("etag")
    except (OSError, ValueError):
        return None


def campionato_cronaca(rel: str) -> tuple[str, str] | None:
    """(stagione, campionato) di un file di cronaca: data/cronaca/<stagione>/<campionato>_<partita>.json.gz."""
    parti = rel.split("/")
    if len(parti) != 4 or parti[:2] != ["data", "cronaca"] or "_" not in parti[3]:
        return None
    return parti[2], parti[3].rsplit("_", 1)[0]


def _prendi(s3, bucket: str, root: Path, rel: str, info: dict) -> None:
    dest = root / rel
    dati = s3.get_object(Bucket=bucket, Key=info["key"])["Body"].read()
    if info["key"].endswith(".gz") and not rel.endswith(".gz"):
        dati = gzip.decompress(dati)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{threading.get_ident()}.scarico")
    tmp.write_bytes(dati)
    tmp.replace(dest)


def scarica(s3, bucket: str, root: Path = config.ROOT, a_richiesta=frozenset()) -> dict:
    """Porta in locale i file dello spazio mancanti o diversi. Restituisce un riepilogo.

    Le cronache dei campionati ``a_richiesta`` restano nello spazio: l'elenco si salva in locale e
    ``assicura_cronache`` le scarica quando servono."""
    indice = leggi_indice(s3, bucket)
    _salva_stato(indice.etag)
    if indice.etag is None:
        return {"vuoto": True, "scaricati": 0, "uguali": 0, "rimandati": 0}
    da_scaricare, rimandati = [], {}
    for rel, info in indice.file.items():
        dest = root / rel
        if dest.is_file() and dest.stat().st_size == info["size"] and impronta(dest) == info["md5"]:
            continue
        c = campionato_cronaca(rel) if a_richiesta else None
        if c and c[1] in a_richiesta:
            rimandati[rel] = info
            continue
        da_scaricare.append((rel, info))

    with ThreadPoolExecutor(PARALLELI) as ex:
        list(ex.map(lambda v: _prendi(s3, bucket, root, *v), da_scaricare))
    if a_richiesta:
        A_RICHIESTA.parent.mkdir(parents=True, exist_ok=True)
        A_RICHIESTA.write_text(json.dumps({"file": rimandati}))
    scaricati = len(da_scaricare)
    uguali = len(indice.file) - scaricati - len(rimandati)
    return {"vuoto": False, "scaricati": scaricati, "uguali": uguali, "rimandati": len(rimandati)}


def assicura_cronache(campionati, stagione: str | None = None, root: Path = config.ROOT) -> int:
    """Scarica le cronache di questi campionati lasciate nello spazio all'avvio; quante ne ha prese.

    Non fa nulla se all'avvio non è rimasto indietro niente (aggiornamenti, test, sviluppo)."""
    camps = set(campionati) & set(config.CRONACHE_A_RICHIESTA)
    if not camps or not A_RICHIESTA.is_file() or not configurato():
        return 0
    with _blocco:
        try:
            in_attesa = json.loads(A_RICHIESTA.read_text()).get("file", {})
        except (OSError, ValueError):
            return 0
        scelti = []
        for rel, info in in_attesa.items():
            c = campionato_cronaca(rel)
            if c and c[1] in camps and (stagione is None or c[0] == stagione) and not (root / rel).is_file():
                scelti.append((rel, info))
        if not scelti:
            return 0
        s3, bucket = client(), os.environ["DATI_S3_BUCKET"].strip()
        with ThreadPoolExecutor(PARALLELI) as ex:
            list(ex.map(lambda v: _prendi(s3, bucket, root, *v), scelti))
        return len(scelti)


class Conflitto(RuntimeError):
    """L'indice nello spazio è cambiato dopo `scarica`: un altro aggiornamento ha salvato."""


def carica(s3, bucket: str, root: Path = config.ROOT, forza: bool = False) -> dict:
    """Manda nello spazio i file locali nuovi o cambiati, poi l'indice aggiornato."""
    attuale = _etag_attuale(s3, bucket)
    if not forza and attuale is not None and attuale != _etag_letto():
        raise Conflitto("i dati nello spazio sono cambiati dopo lo scaricamento: niente salvato")
    remoto = leggi_indice(s3, bucket).file if attuale is not None else {}
    nuovo: dict[str, dict] = {}
    da_caricare = []
    for rel in file_gestiti(root):
        src = root / rel
        info = {"md5": impronta(src), "size": src.stat().st_size, "key": _chiave(rel)}
        nuovo[rel.as_posix()] = info
        prima = remoto.get(rel.as_posix())
        if not (prima and prima["md5"] == info["md5"] and prima["key"] == info["key"]):
            da_caricare.append((rel, info))

    def uno(voce):
        rel, info = voce
        dati = (root / rel).read_bytes()
        if info["key"].endswith(".gz") and rel.suffix != ".gz":
            dati = gzip.compress(dati, compresslevel=6)
        s3.put_object(Bucket=bucket, Key=info["key"], Body=dati)

    with ThreadPoolExecutor(PARALLELI) as ex:
        list(ex.map(uno, da_caricare))
    caricati = len(da_caricare)
    # i file spariti in locale restano nell'indice: un aggiornamento parziale non cancella nulla
    for rel, info in remoto.items():
        nuovo.setdefault(rel, info)
    corpo = json.dumps({"aggiornato": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "file": nuovo}, indent=0).encode()
    r = s3.put_object(Bucket=bucket, Key=PREFISSO + INDICE, Body=corpo,
                      ContentType="application/json")
    _salva_stato(r.get("ETag"))
    return {"caricati": caricati, "totale": len(nuovo)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("azione", choices=("scarica", "carica", "stato"))
    ap.add_argument("--forza", action="store_true",
                    help="carica anche se i dati nello spazio sono cambiati dopo lo scaricamento")
    ap.add_argument("--cronache-a-richiesta", action="store_true",
                    help="lascia nello spazio le cronache dei campionati di config.CRONACHE_A_RICHIESTA: "
                         "la piattaforma le scarica quando si apre il loro gruppo")
    ap.add_argument("--obbligatorio", action="store_true",
                    help="i dati stanno solo nello spazio: errore se non è configurato o se dopo lo "
                         "scaricamento manca il database")
    a = ap.parse_args(argv)
    if not configurato():
        if a.obbligatorio:
            print("::error::Spazio dati non configurato: i dati non sono più nel repository. "
                  "Servono i segreti DATI_S3_*.", file=sys.stderr)
            return 1
        print("Spazio dati non configurato: si usano i file del repository.")
        return 0
    for p in problemi_configurazione():
        print(f"::warning::Spazio dati: {p}")
    s3, bucket = client(), os.environ["DATI_S3_BUCKET"].strip()
    inizio = time.monotonic()
    try:
        return _esegui(a, s3, bucket)
    except Exception as e:  # noqa: BLE001 - qualsiasi errore dello spazio: messaggio senza segreti
        codice = getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)
        print(f"::error::Spazio dati non raggiungibile ({codice}). Controlla i segreti DATI_S3_*.",
              file=sys.stderr)
        return 1
    finally:
        print(f"Spazio dati: {a.azione} in {time.monotonic() - inizio:.0f} s", flush=True)


def _esegui(a, s3, bucket: str) -> int:
    if a.azione == "stato":
        indice = leggi_indice(s3, bucket)
        mb = sum(i["size"] for i in indice.file.values()) / 1e6
        print(f"Spazio dati: {len(indice.file)} file, {mb:.1f} MB"
              + (" (vuoto)" if indice.etag is None else ""))
        return 0
    if a.azione == "scarica":
        r = scarica(s3, bucket, a_richiesta=frozenset(config.CRONACHE_A_RICHIESTA)
                    if a.cronache_a_richiesta else frozenset())
        if r["vuoto"]:
            print("Spazio dati vuoto: restano i file locali (il prossimo salvataggio li copia).")
        else:
            print(f"Dati scaricati: {r['scaricati']} file aggiornati, {r['uguali']} già uguali"
                  + (f", {r['rimandati']} cronache a richiesta." if r["rimandati"] else "."))
        if a.obbligatorio and not (config.ROOT / DATABASE).is_file():
            print("::error::Database assente dopo lo scaricamento dallo spazio dati.", file=sys.stderr)
            return 1
        return 0
    if not (config.ROOT / DATABASE).is_file():
        # senza database l'indice nuovo lo toglierebbe dallo spazio: meglio fermarsi
        print("::error::Database locale assente: non salvo nulla nello spazio.", file=sys.stderr)
        return 1
    try:
        r = carica(s3, bucket, forza=a.forza)
    except Conflitto as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    print(f"Dati salvati: {r['caricati']} file nuovi o cambiati su {r['totale']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
