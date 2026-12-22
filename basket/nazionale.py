"""Posizioni nazionali di una squadra nelle leghe divise in conference (NCAA).

Scouting e «La mia squadra» confrontano una squadra con la sua conference. Qui le stesse otto voci
chiave si leggono su tutta la lega (tutte le conference insieme, ogni partita una volta sola): la
tabella di riepilogo si calcola dai tabellini con :func:`basket.db.lega_intera` e resta in memoria
finché l'archivio non cambia."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import analysis as A
from . import config, db


@lru_cache(maxsize=4)
def _riepilogo(percorso: str, mtime: float, stagione: str, lega: str) -> pd.DataFrame:
    conn = db.connect(percorso, readonly=True)
    try:
        db.lega_intera(conn, lega, config.conferenze(lega))
        return A.team_summary(A.load_box_squadra(conn, stagione))
    finally:
        conn.close()


def riepilogo(conn, lega: str, stagione: str = config.STAGIONE) -> pd.DataFrame:
    """team_summary di tutte le squadre della lega (una riga per squadra), dall'archivio di ``conn``."""
    percorso = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    if not percorso:                                 # archivio in memoria: niente da rileggere
        return pd.DataFrame()
    return _riepilogo(percorso, Path(percorso).stat().st_mtime, stagione, lega)


@lru_cache(maxsize=2)
def _tabellini(percorso: str, mtime: float, stagione: str, lega: str) -> pd.DataFrame:
    """Una riga per squadra e partita di tutta la lega, ogni squadra con la sua conference."""
    conn = db.connect(percorso, readonly=True)
    try:
        conf = dict(conn.execute(
            "SELECT squadra_id, campionato_id FROM main.iscritte WHERE stagione = ? AND campionato_id IN (%s)"
            % ",".join("?" * len(config.conferenze(lega))), (stagione, *config.conferenze(lega))).fetchall())
        db.lega_intera(conn, lega, config.conferenze(lega))
        bs = A.load_box_squadra(conn, stagione)
    finally:
        conn.close()
    return bs.assign(campionato_id=bs["squadra_id"].map(conf))


def tabellini(conn, bs: pd.DataFrame, stagione: str = config.STAGIONE,
              aggiunta: tuple[int, str] | None = None) -> pd.DataFrame | None:
    """I tabellini ``bs`` di una conference più quelli di tutte le altre squadre della lega, ognuna con la sua
    conference: la stessa tabella dà la posizione nella conference e quella su tutta la lega. Le squadre di
    ``bs`` restano come sono (anche con i filtri della pagina). ``aggiunta``: (squadra, sua conference), un'avversaria
    di un'altra conference: si confronta con la sua, non con quella di chi la studia. None fuori dalle leghe
    a conference e per la lega già aperta per intero."""
    camps = set(bs["campionato_id"].unique()) if bs is not None and not bs.empty else set()
    leghe = {config.lega(c) for c in camps}
    if len(leghe) != 1 or None in leghe or camps & set(config.LEGHE):
        return None
    percorso = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    if not percorso:
        return None
    tutte = _tabellini(percorso, Path(percorso).stat().st_mtime, stagione, leghe.pop())
    if aggiunta:
        bs = bs.assign(campionato_id=bs["campionato_id"].where(bs["squadra_id"] != aggiunta[0], aggiunta[1]))
    altre = tutte[~tutte["squadra_id"].isin(set(bs["squadra_id"])) & tutte["campionato_id"].notna()]
    return pd.concat([bs, altre.reindex(columns=bs.columns)], ignore_index=True)


def sul_campione(tot: pd.DataFrame, squadra_id: int) -> dict | None:
    """Come ranghi(), da un riepilogo già calcolato (spaccato.riepilogo di tabellini(), con i filtri della
    pagina), con in più ``conference`` e il numero delle sue squadre."""
    me = tot.loc[tot["squadra_id"] == squadra_id, "campionato_id"] if not tot.empty else tot
    lega = config.lega(me.iloc[0]) if len(me) else None
    if lega is None or me.iloc[0] in config.LEGHE:
        return None
    from . import spaccato as SP
    out = _ranghi(tot, squadra_id, lega)
    t = tot.set_index("squadra_id")
    for _, _, _, _, col, ordine in SP.VOCI:
        if col in t and col not in out["colonne"]:
            pos, _ = SP._posizione(t[col], squadra_id, ordine)
            if pos:
                out["colonne"][col] = pos
    return {**out, "conference": config.conferenza(me.iloc[0]),
            "squadre_conf": int((tot["campionato_id"] == me.iloc[0]).sum())}


def posizioni(conn, campionato_id: str | None, squadra_id: int, stagione: str = config.STAGIONE) -> dict | None:
    """Le otto voci chiave della squadra con la posizione in tutta la lega:
    ``{"lega", "nome", "squadre", "voci": [{"etichetta", "valore", "posizione", "squadre"}, …]}``.
    None se il campionato non è una conference o la squadra non è tra le iscritte della lega."""
    from . import scouting
    from . import sintesi as SI
    lega = config.lega(campionato_id) if campionato_id else None
    if lega is None or campionato_id in config.LEGHE:
        return None
    tot = riepilogo(conn, lega, stagione)
    if tot.empty or squadra_id not in set(tot["squadra_id"]):
        return None
    profilo, _, _ = scouting.profilo_squadra(tot, squadra_id)
    voci = SI.semaforo(profilo)
    if not voci:
        return None
    return {"lega": lega, "nome": config.LEGHE[lega].split(" (")[0], "squadre": len(tot), "voci": voci}


def striscia(conn, campionato_id: str | None, squadra_id: int, stagione: str = config.STAGIONE) -> str | None:
    """Una riga di testo con le posizioni nazionali, per i report:
    «Posizioni in tutta la NCAA MBB (365 squadre) · Offensive rating 12° · …»."""
    p = posizioni(conn, campionato_id, squadra_id, stagione)
    if p is None:
        return None
    return " · ".join([f"Posizioni in tutta la {p['nome']} ({p['squadre']} squadre)"]
                      + [f"{v['etichetta']} {v['posizione']}°" for v in p["voci"]])


def di_contesto(ctx, squadra_id: int) -> dict | None:
    """posizioni() per una squadra del contesto (anche l'avversaria aggiunta da un'altra conference)."""
    try:
        camp = ctx.profile.set_index("squadra_id")["campionato_id"].get(squadra_id)
    except KeyError:
        return None
    return posizioni(ctx.conn, camp, squadra_id, ctx.stagione)


def ranghi(conn, campionato_id: str | None, squadra_id: int, stagione: str = config.STAGIONE) -> dict | None:
    """Le posizioni su tutta la lega per ogni voce del profilo di squadra (non solo le otto chiave):
    ``{"nome", "squadre", "colonne": {colonna: posizione}, "metriche": {metrica: posizione}}``.
    Serve a scrivere, accanto alla posizione nella conference, quella su tutta la NCAA. None fuori
    dalle leghe a conference."""
    lega = config.lega(campionato_id) if campionato_id else None
    if lega is None or campionato_id in config.LEGHE:
        return None
    tot = riepilogo(conn, lega, stagione)
    if tot.empty or squadra_id not in set(tot["squadra_id"]):
        return None
    return _ranghi(tot, squadra_id, lega)


def _ranghi(tot: pd.DataFrame, squadra_id: int, lega: str) -> dict:
    from . import scouting
    profilo, _, _ = scouting.profilo_squadra(tot, squadra_id)
    colonne, metriche = {}, {}
    for _, x in profilo.iterrows():
        try:
            pos = int(str(x["Posizione"]).split("/")[0])
        except ValueError:
            continue
        if x.get("Colonna"):
            colonne[x["Colonna"]] = pos
        metriche[x["Metrica"]] = pos
    return {"nome": config.LEGHE[lega].split(" (")[0], "squadre": len(tot), "colonne": colonne,
            "metriche": metriche}


def ranghi_ctx(ctx, squadra_id: int) -> dict | None:
    """ranghi() per una squadra del contesto (anche l'avversaria aggiunta da un'altra conference)."""
    try:
        camp = ctx.profile.set_index("squadra_id")["campionato_id"].get(squadra_id)
    except KeyError:
        return None
    return ranghi(ctx.conn, camp, squadra_id, ctx.stagione) if camp else None


def con_posizione(frase: str, naz: dict | None) -> str:
    """Una voce del profilo («3P%: 29,1% (…) · 15° su 15, media …») con accanto la posizione su tutta la lega."""
    from .scouting import FACTORS
    col = next((c for c, (nome, _) in FACTORS.items() if nome == frase.split(":")[0]), None)
    t = testo(naz, col) if col else ""
    return f"{frase} · {t}" if t else frase


def testo(naz: dict | None, chiave: str, per: str = "colonne") -> str:
    """«354° su 365 in NCAA MBB» per una voce (colonna o metrica), stringa vuota se non c'è."""
    if not naz or chiave not in naz.get(per, {}):
        return ""
    return f"{naz[per][chiave]}° su {naz['squadre']} in {naz['nome']}"
