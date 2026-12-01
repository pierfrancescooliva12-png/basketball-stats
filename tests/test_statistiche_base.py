"""Statistiche di base nei report: medie di squadra, tabellino dei giocatori e della partita."""

from basket import config, db
from basket import statistiche_base as SB


def _ctx():
    from basket.contesto import Contesto
    if not config.DB_PATH.exists():
        return None
    return Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)


def test_formati():
    assert SB._tiri(5.75, 10) == "5,8/10,0 · 57,5%"
    assert SB._tiri(0, 0) == "–" and SB._it(None) == "–"


def test_squadra_giocatori_e_partita_sui_dati_veri():
    ctx = _ctx()
    if ctx is None:
        return
    r = ctx.profile.iloc[0]
    sid, camp = int(r.squadra_id), r.campionato_id
    righe = SB.squadra_stagione(ctx, sid, camp)
    voci = [x[0] for x in righe]
    assert voci[0] == "Media a partita" and "Tiri da 3" in voci and "Valutazione" in voci
    punti = next(x for x in righe if x[0] == "Punti")
    media = ctx.bs[ctx.bs["squadra_id"] == sid]["punti"].mean()
    assert punti[1] == f"{media:.1f}".replace(".", ",")
    g = SB.giocatori_stagione(ctx, sid)
    assert g[0] == SB.COLONNE_GIOCATORI and len(g) > 5 and all(len(x) == len(SB.COLONNE_GIOCATORI) for x in g)
    pid = ctx.bs[ctx.bs["squadra_id"] == sid]["partita_id"].iloc[0]
    p = SB.squadra_partita(ctx, sid, pid)
    assert len(p) == len(SB.VOCI_SQUADRA) + 1 and all(len(x) == 3 for x in p)
