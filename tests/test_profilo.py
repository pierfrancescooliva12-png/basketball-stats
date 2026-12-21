"""Il giocatore in grafici (basket.profilo): contro il ruolo, partita per partita, tra i pari; e le sue pagine nel PDF."""
import os

import pytest

from basket import config, db, lingua
from basket import profilo as P
from basket.contesto import Contesto


@pytest.fixture(scope="module")
def caso():
    if not os.path.exists(config.DB_PATH):
        pytest.skip("database non disponibile")
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    bs = ctx.bs
    sid = int(bs.groupby("squadra_id")["partita_id"].nunique().sort_values().index[-1])
    rosa = ctx.players[ctx.players["squadra_id"] == sid].sort_values("minuti", ascending=False)
    if rosa.empty:
        pytest.skip("nessun giocatore")
    return ctx, sid, str(rosa.iloc[0]["giocatore_id"])


def test_dove_si_distingue(caso):
    ctx, sid, gid = caso
    d = P.distingue(ctx, sid, gid)
    assert d and d["n"] >= P.MIN_PARI
    pct = [r["pct"] for r in d["righe"]]
    assert pct == sorted(pct, reverse=True) and all(0 <= p <= 100 for p in pct)
    assert {r["chiave"] for r in d["righe"]} <= {v[0] for v in P.VOCI_DISTINGUE}


def test_come_segna(caso):
    ctx, sid, gid = caso
    c = P.come_segna(ctx, sid, gid)
    for chi in ("io", "ruolo"):                      # le tre fonti dei punti fanno il totale
        assert sum(c["dna"][chi].values()) == pytest.approx(100, abs=0.6)
    assert c["dieta"] and sum(r["quota"] for r in c["dieta"]) == pytest.approx(100, abs=0.6)
    assert c["punti"] > 0 and c["pps"] > 0


def test_partite_e_confronti(caso):
    ctx, sid, gid = caso
    log = P.partite(ctx, sid, gid)
    box = ctx.bg[(ctx.bg["squadra_id"] == sid) & (ctx.bg["giocatore_id"].astype(str) == gid)]
    assert len(log) == box[box["minuti"] > 0]["partita_id"].nunique()
    assert int(log["punti"].sum()) == int(box["punti"].sum())
    assert set(log["risultato"].str[0]) <= {"V", "S"}
    k = P.costanza(ctx, sid, gid, log)
    assert k["minimo"] <= k["basso"] <= k["mediana"] <= k["alto"] <= k["massimo"] and k["dentro"] <= k["n"]
    for s in P.splits(log):
        assert s["na"] + s["nb"] == len(log) and s["righe"]


def test_tra_i_pari(caso):
    ctx, sid, gid = caso
    t = P.tra_i_pari(ctx, sid, gid)
    assert int(t["punti"]["io"].sum()) == 1
    assert t["simili"][0]["io"] and len(t["simili"]) >= 2
    compagni = set(ctx.players[ctx.players["squadra_id"] == sid]["giocatore"])
    assert not {r["giocatore"] for r in t["simili"][1:]} & compagni       # i simili sono di altre squadre
    assert all(0 <= c["pct"] <= 100 for r in t["simili"] for c in r["celle"] if c["pct"] is not None)


def test_sigle_in_inglese():
    assert (P.sigla_esito(True), P.sigla_campo(True)) == ("V", "C")
    with lingua.in_lingua("en"):
        assert (P.sigla_esito(True), P.sigla_esito(False)) == ("W", "L")
        assert (P.sigla_campo(True), P.sigla_campo(False)) == ("H", "A")


def test_con_e_senza_ha_le_voci_nuove():
    from basket import avanzate as AV
    chiavi = [v.chiave for v in AV.VOCI_ONOFF]
    assert {"opp_tov", "ftr", "opp_ftr"} <= set(chiavi) and len(chiavi) == len(set(chiavi))


def test_pagine_nel_report_individuale(caso):
    """Il PDF del giocatore porta le due pagine nuove, in italiano e in inglese."""
    import io
    pdfium = pytest.importorskip("pypdfium2")
    from basket import report_giocatore as RG
    ctx, sid, gid = caso

    def testi(pdf):
        doc = pdfium.PdfDocument(io.BytesIO(pdf))
        return [doc[i].get_textpage().get_text_range().lower() for i in range(len(doc))]

    it = testi(RG.build(ctx, sid, gid, foto=False))
    assert len(it) >= 4 and "gioco in grafici" in it[1] and "partita per partita" in it[2]
    with lingua.in_lingua("en"):
        en = testi(RG.build(ctx, sid, gid, foto=False))
    # «Tutte le statistiche» è l'ultima pagina, oppure la penultima dove c'è la mappa di tiro
    tutte = next(i for i, t in enumerate(it) if "tutte le statistiche" in t)
    assert tutte >= len(it) - 2 and "perc" in it[tutte]
    assert len(en) == len(it) and "game in charts" in en[1] and "game by game" in en[2]
    assert "all statistics" in en[tutte] and "con lui in campo" not in en[tutte]
