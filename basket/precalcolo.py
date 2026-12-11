"""Analisi della stagione preparate prima che arrivino gli utenti.

Ogni aggiornamento dei dati ripubblica la piattaforma, e il primo utente dopo il riavvio
aspettava qualche secondo mentre si calcolavano cronaca, quintetti, On-Off e profili delle
squadre. All'avvio (render_start.sh) questo modulo li calcola per la stagione in corso e li
salva su disco: la piattaforma li legge in pochi decimi di secondo. Il file vale solo per lo
stesso database e la stessa versione del codice di analisi; altrimenti si ricalcola come prima.
"""

import gc
import hashlib
import os
import pickle
import sys
import time
from pathlib import Path

from . import config, db
from .contesto import Contesto

CARTELLA = config.ROOT / ".cache" / "contesto"
# analisi che servono appena si entra (Home, Scouting, La mia squadra)
DA_PREPARARE = ("players", "profile", "lineups", "shots", "clutch_players", "assists", "fouls",
                "alerts", "_prior", "origini_partita", "rotazioni", "taglie", "momenti", "presenze",
                "fasi_tiro")
# analisi pesanti (decine di MB) che servono solo ad alcune pagine: in un file a parte, letto
# la prima volta che servono, per non occupare memoria finché nessuno le apre
PIGRE = ("leverage_eventi", "leverage")
_CODICE = ("analysis.py", "pbp.py", "contesto.py", "db.py", "approfondimenti.py", "previsioni.py",
           "leverage.py", "avvisi.py", "mercato.py", "impatto.py", "verifica_chiavi.py", "chiavi.py", "validazione.py", "precalcolo.py",
           "avanzate.py", "fasi_tiro.py")


def _chiave(stagione: str) -> str:
    h = hashlib.sha256()
    st = config.DB_PATH.stat()
    h.update(f"{st.st_size}:{st.st_mtime_ns}:{stagione}".encode())
    for nome in _CODICE:                      # codice cambiato: i risultati salvati non valgono più
        h.update((Path(__file__).parent / nome).read_bytes())
    return h.hexdigest()[:20]


def _gruppo(famiglia: str | None) -> str:
    return famiglia or "tutte"


def _file(stagione: str, parte: str = "", famiglia: str | None = None) -> Path:
    g = _gruppo(famiglia)
    return CARTELLA / f"{stagione}-{g}-{_chiave(stagione + ':' + g)}{'-' + parte if parte else ''}.pkl"


def famiglie(stagione: str = config.STAGIONE) -> list[str]:
    """I gruppi di campionati (config.FAMIGLIE) con partite nella stagione."""
    camps = [r[0] for r in db.connect(config.DB_PATH, readonly=True).execute(
        "SELECT DISTINCT campionato_id FROM partite WHERE stagione = ?", (stagione,))]
    return sorted({config.famiglia(c) for c in camps})


def prepara(stagione: str = config.STAGIONE, verifiche: bool = True, pigre: bool = True,
            famiglia: str | None = None) -> Path:
    """Calcola e salva le analisi della stagione (di un gruppo di campionati); restituisce il file."""
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), stagione, famiglia)
    for nome in DA_PREPARARE:
        getattr(ctx, nome)
    for camp in ctx.bs["campionato_id"].unique():      # forza delle squadre e fattore campo
        ctx.forze(camp), ctx.hca(camp)
    try:                                               # statistiche avanzate e confronto con/senza
        from . import avanzate
        avanzate.tabella(ctx), avanzate.on_off_squadra(ctx)
    except Exception:  # noqa: BLE001
        pass
    try:                                               # impatto dei giocatori (Scouting, obiettivi)
        from . import impatto
        impatto.storico(ctx)
    except Exception:  # noqa: BLE001
        pass
    dati = {k: v for k, v in vars(ctx).items()
            if k not in ("conn", "stagione", "famiglia", "_prossime", "_vigilie", "_verifiche")}
    CARTELLA.mkdir(parents=True, exist_ok=True)
    for vecchio in CARTELLA.glob(f"{stagione}-{_gruppo(famiglia)}-*.pkl"):
        vecchio.unlink(missing_ok=True)
    f = _file(stagione, famiglia=famiglia)
    tmp = f.with_suffix(".tmp")
    with open(tmp, "wb") as out:
        pickle.dump(dati, out, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(f)
    try:                                               # chiavi della vigilia contro le partite giocate
        from . import verifica_chiavi
        if not verifiche:
            raise RuntimeError("non richieste")
        _scrivi(_file(stagione, "verifiche", famiglia), verifica_chiavi.prepara_tutte(ctx))
    except Exception:  # noqa: BLE001  (si calcoleranno alla prima apertura)
        pass
    ctx.__dict__.pop("_verifiche", None)
    # memoria: prima delle analisi pesanti si libera tutto quello che non serve a calcolarle
    del dati
    tieni = {"conn", "stagione", "famiglia", "ev", "stints", "bs", "bg", "_prior", "_forze", "_hca"}
    for k in [k for k in vars(ctx) if k not in tieni]:
        del ctx.__dict__[k]
    gc.collect()
    for nome in PIGRE if pigre else ():
        try:
            _scrivi(_file(stagione, nome, famiglia), getattr(ctx, nome))
        except Exception:  # noqa: BLE001  (si calcolerà quando serve)
            pass
        if nome == "leverage_eventi":         # per i crediti basta la cronaca con gli swing
            ctx.__dict__.pop("ev", None)
            gc.collect()
    return f


def _scrivi(f: Path, dati):
    tmp = f.with_suffix(".tmp")
    with open(tmp, "wb") as out:
        pickle.dump(dati, out, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(f)


def _file_storico() -> Path:
    return CARTELLA / f"storico-{_chiave('tutte')}.pkl"


def prepara_storico() -> Path:
    """Archivio dei giocatori di tutte le stagioni (figurine, mercato, report del giocatore)."""
    from . import mercato
    dati = mercato.season_lines(db.connect(config.DB_PATH, readonly=True))
    CARTELLA.mkdir(parents=True, exist_ok=True)
    for vecchio in CARTELLA.glob("storico-*.pkl"):
        vecchio.unlink(missing_ok=True)
    f = _file_storico()
    _scrivi(f, dati)
    return f


def storico():
    """L'archivio delle stagioni preparato all'avvio, o None se va calcolato."""
    try:
        f = _file_storico()
        if f.exists():
            with open(f, "rb") as inp:
                return pickle.load(inp)
    except Exception:  # noqa: BLE001
        pass
    return None


def pigra(ctx: Contesto, nome: str):
    """Un'analisi pesante preparata all'avvio, o None se va calcolata."""
    try:
        f = _file(ctx.stagione, nome, getattr(ctx, "famiglia", None))
        if f.exists():
            with open(f, "rb") as inp:
                return pickle.load(inp)
    except Exception:  # noqa: BLE001
        pass
    return None


def carica(ctx: Contesto) -> bool:
    """Mette nel contesto le analisi salvate, se sono dello stesso database e codice."""
    try:
        f = _file(ctx.stagione, famiglia=getattr(ctx, "famiglia", None))
        if not f.exists():
            return False
        with open(f, "rb") as inp:
            dati = pickle.load(inp)
    except Exception:  # noqa: BLE001  (file rovinato o di un'altra versione: si ricalcola)
        return False
    for k, v in dati.items():
        ctx.__dict__.setdefault(k, v)
    ctx.__dict__["_preparato"] = True
    return True


if __name__ == "__main__":
    # su Render (512 MB) le verifiche delle chiavi (3-5 minuti) e le analisi pesanti (oltre 700 MB
    # di memoria con Serie A e femminile) facevano fallire l'avvio: si preparano solo con
    # PRECALCOLO_COMPLETO=1 (server con più memoria), altrimenti si calcolano quando servono
    completo = os.environ.get("PRECALCOLO_COMPLETO", "0") == "1"
    stagioni = sys.argv[1:] or [config.STAGIONE]
    # un gruppo di campionati alla volta (config.FAMIGLIE): la piattaforma apre solo il gruppo
    # del campionato scelto, e la memoria usata per prepararli resta quella del gruppo più grande
    for s in stagioni:
        for fam in famiglie(s):
            if set(config.campionati_famiglia(fam)) & set(config.CRONACHE_A_RICHIESTA):
                continue                      # gruppi con le cronache a richiesta: si preparano all'apertura
            t = time.time()
            try:
                f = prepara(s, verifiche=completo, pigre=completo, famiglia=fam)
                print(f"Analisi {s} ({fam}) pronte in {time.time() - t:.1f} s ({f.stat().st_size / 1e6:.1f} MB)")
            except Exception as e:  # noqa: BLE001  (l'avvio non deve fermarsi: si calcola al primo accesso)
                print(f"Analisi {s} ({fam}) non preparate: {e}")
            gc.collect()
    t = time.time()
    try:
        prepara_storico()
        print(f"Archivio delle stagioni pronto in {time.time() - t:.1f} s")
    except Exception as e:  # noqa: BLE001
        print(f"Archivio delle stagioni non preparato: {e}")
