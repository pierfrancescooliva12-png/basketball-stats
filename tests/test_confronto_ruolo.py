"""Confronto dei giocatori con i pari ruolo: posizioni tra 0 e 100 e verso delle voci."""

from basket import config, db
from basket import confronto_ruolo as CR


def test_confronto_sui_dati_veri():
    from basket.contesto import Contesto
    if not config.DB_PATH.exists():
        return
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    sid = int(ctx.profile.iloc[0].squadra_id)
    righe = CR.tabella(ctx, sid)
    assert righe and all(r["ruolo"] in ("Esterno", "Ala", "Lungo", "Tutti i ruoli") for r in righe)
    for r in righe:
        assert r["pari"] >= CR.MIN_PARI
        for x in r["voci"].values():
            assert x["pct"] is None or 0 <= x["pct"] <= 100
    # palle perse: meno è meglio, quindi chi ne perde di più tra i suoi è in fondo
    tov = [(r["voci"]["tov_pct"]["valore"], r["voci"]["tov_pct"]["pct"]) for r in righe
           if r["voci"]["tov_pct"]["pct"] is not None and r["ruolo"] == righe[0]["ruolo"]]
    if len(tov) >= 2:
        tov.sort()
        assert tov[0][1] >= tov[-1][1]
