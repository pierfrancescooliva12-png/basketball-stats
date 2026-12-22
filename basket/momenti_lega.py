"""I momenti della partita di tutte le squadre di una lega a conference (NCAA), pronti per il confronto.

La posizione «in tutta la NCAA» per tempo, supplementari e clutch vuole la cronaca di migliaia di partite, che la
piattaforma apre solo una conference per volta. L'aggiornamento dei dati prepara qui i soli conteggi per
squadra, partita e momento (``data/momenti_<lega>_<stagione>.csv.gz``); medie e posizioni si calcolano quando
servono, anche con i filtri della pagina (ultime N, casa o trasferta, vinte o perse).

Uso: python -m basket.momenti_lega
"""
from __future__ import annotations

import gc
import gzip
import hashlib
import io
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import config, db
from . import spaccato as SP

VERSIONE = "1"                 # da cambiare quando cambiano i conteggi: il file si rifà


def percorso(lega: str, stagione: str = config.STAGIONE) -> Path:
    return config.DB_PATH.parent / f"momenti_{lega}_{stagione}.csv.gz"


def numero(partite: pd.Series) -> pd.Series:
    """Il numero in fondo all'identificativo (stagione_campionato_numero): lo stesso nelle due conference."""
    return partite.astype(str).str.rsplit("_", n=1).str[-1]


def _chiave(lega: str, stagione: str) -> str:
    """Impronta delle cronache della lega: se non sono cambiate il file resta quello."""
    h = hashlib.sha256(VERSIONE.encode())
    base = Path(config.CRONACA_DIR) / stagione
    for f in sorted(base.glob(f"{lega}_*")) if base.is_dir() else []:
        h.update(f"{f.name}:{f.stat().st_size};".encode())
    return h.hexdigest()[:20]


def _chiave_file(f: Path) -> str | None:
    try:
        with gzip.open(f, "rt", encoding="utf-8") as r:
            return r.readline().strip().lstrip("# ")
    except (OSError, EOFError, UnicodeDecodeError):
        return None


def prepara(lega: str, stagione: str = config.STAGIONE) -> Path | None:
    """Calcola e salva i conteggi della lega, una conference per volta (la memoria resta quella di una).
    None se non c'è niente da preparare o se il file è già aggiornato."""
    from .contesto import Contesto
    f, chiave = percorso(lega, stagione), _chiave(lega, stagione)
    if f.exists() and _chiave_file(f) == chiave:
        return None
    parti = []
    for camp in config.conferenze(lega):
        ctx = Contesto(db.connect(config.DB_PATH, readonly=True), stagione, config.famiglia(camp))
        try:
            if ctx.bs.empty or ctx.ev.empty:
                continue
            t = SP.conteggi_momenti(ctx.ev)
            parti.append(t[t["squadra_id"].isin(set(ctx.bs["squadra_id"]))])
        finally:
            ctx.conn.close()
            del ctx
            gc.collect()
    if not parti:
        return None
    t = pd.concat(parti, ignore_index=True)
    t["partita"] = numero(t.pop("partita_id"))
    chiavi = ["squadra_id", "partita", "momento"]
    t = t.drop_duplicates(chiavi).sort_values(chiavi)
    voci = [c for c in t.columns if c not in chiavi]
    t[voci] = t[voci].astype(int)
    testo = io.StringIO()
    t[chiavi + voci].to_csv(testo, index=False)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    # senza la data nel file: con gli stessi dati l'impronta non cambia e non si ricarica
    with open(tmp, "wb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as z:
        z.write(f"# {chiave}\n{testo.getvalue()}".encode())
    tmp.replace(f)
    return f


@lru_cache(maxsize=2)
def _leggi(f: str, mtime: float) -> pd.DataFrame:
    return pd.read_csv(f, skiprows=1, dtype={"partita": str, "momento": str})


def leggi(lega: str, stagione: str = config.STAGIONE) -> pd.DataFrame:
    """I conteggi della lega, vuoto se il file non c'è ancora o non si legge."""
    f = percorso(lega, stagione)
    try:
        return _leggi(str(f), f.stat().st_mtime)
    except (OSError, EOFError, ValueError):
        return pd.DataFrame()


def di_contesto(ctx, bs: pd.DataFrame) -> pd.DataFrame | None:
    """I conteggi di tutte le squadre della lega sulle partite di ``bs`` (nazionale.tabellini): quelle del
    contesto dalla sua cronaca, le altre dal file. None se il file non copre quasi tutta la lega: una
    posizione su metà delle squadre ingannerebbe."""
    lega = config.lega(bs["campionato_id"].iloc[0]) if not bs.empty else None
    if lega is None or ctx.ev is None or ctx.ev.empty:
        return None
    t = leggi(lega, ctx.stagione)
    if t.empty or t["squadra_id"].nunique() < 0.9 * bs["squadra_id"].nunique():
        return None
    nostre = set(ctx.bs["squadra_id"])
    qui = SP.conteggi_momenti(ctx.ev)
    altre = bs.loc[~bs["squadra_id"].isin(nostre), ["squadra_id", "partita_id"]]
    altre = altre.assign(partita=numero(altre["partita_id"])).merge(t, on=["squadra_id", "partita"])
    return pd.concat([qui[qui["squadra_id"].isin(nostre)], altre.drop(columns="partita")], ignore_index=True)


def tabella(ctx, n=None) -> pd.DataFrame:
    """spaccato.momenti_lega per una squadra del contesto: nelle leghe a conference con la posizione nella
    conference di ogni squadra e su tutta la lega; senza il file, solo tra le squadre del gruppo aperto."""
    if ctx.ev is None or ctx.ev.empty:
        return pd.DataFrame()
    bs = ctx.bs_confronto
    per = di_contesto(ctx, bs) if bs is not ctx.bs else None
    return SP.momenti_lega(ctx.ev, ctx.bs, n) if per is None else SP.momenti_lega(ctx.ev, bs, n, per)


if __name__ == "__main__":
    esito = 0
    for lega_ in config.LEGHE:
        try:
            fatto = prepara(lega_)
            print(f"{lega_}: " + (f"momenti pronti ({fatto.stat().st_size / 1e6:.1f} MB)" if fatto else "già aggiornati"))
        except Exception as exc:  # noqa: BLE001  (l'altra lega si prepara comunque)
            print(f"::warning::{lega_}: momenti non preparati ({type(exc).__name__}: {exc})")
            esito = 1
    sys.exit(esito)
