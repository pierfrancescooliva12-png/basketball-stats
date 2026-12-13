"""Spaccato della squadra (momenti, quintetti, giocatori), campione di partite e andamento dei giocatori."""

import pytest

from basket import spaccato as S
from basket.contesto import open_readonly


@pytest.fixture(scope="module")
def ctx():
    return open_readonly()


@pytest.fixture(scope="module")
def sid(ctx):
    pbp = set(ctx.ev["squadra_id"].dropna().astype(int)) if ctx.ev is not None and not ctx.ev.empty else set()
    conta = ctx.bs[ctx.bs["squadra_id"].isin(pbp)].groupby("squadra_id").size()
    if conta.empty:
        pytest.skip("cronaca non disponibile")
    return int(conta.idxmax())


def test_campione_ultime_partite(ctx, sid):
    tutte = S.partite_campione(ctx.bs, None)
    for n in (5, 3):
        c = S.partite_campione(ctx.bs, n)
        assert c.groupby("squadra_id").size().max() <= n
        mie = ctx.bs[ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])["partita_id"].tail(n)
        assert set(c.query("squadra_id == @sid")["partita_id"]) == set(mie)
        r = S.riepilogo(ctx.bs, n)
        assert r["partite"].max() <= n
    assert len(tutte) == len(ctx.bs)


def test_campione_con_filtri(ctx, sid):
    """Casa/trasferta, vinte/perse e ultime N si combinano; un numero da solo vale come «ultime N»."""
    assert S.campione(5) == S.Campione(ultime=5) and S.campione(None) == S.Campione()
    assert S.tutte(None) and S.tutte(S.Campione()) and not S.tutte(5) and not S.tutte(S.Campione(luogo="casa"))
    mie = ctx.bs[ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    casa = mie[mie["casa"].astype(bool)]
    c = S.partite_campione(ctx.bs, S.Campione(luogo="casa"))
    assert set(c.query("squadra_id == @sid")["partita_id"]) == set(casa["partita_id"])
    perse_fuori = mie[~mie["casa"].astype(bool) & ~mie["vinta"].astype(bool)]
    c = S.partite_campione(ctx.bs, S.Campione(ultime=2, luogo="trasferta", esito="perse"))
    assert set(c.query("squadra_id == @sid")["partita_id"]) == set(perse_fuori["partita_id"].tail(2))
    r = S.riepilogo(ctx.bs, S.Campione(esito="vinte"))
    io = r[r["squadra_id"] == sid]
    if not io.empty:                                  # solo vittorie: nessuna sconfitta nel riepilogo
        assert int(io.iloc[0]["perse_partite"]) == 0


def test_etichetta_del_campione():
    assert S.etichetta(None) == "tutte le partite" and S.etichetta(5) == "ultime 5 partite"
    assert S.etichetta(S.Campione(ultime=3, luogo="casa", esito="vinte")) == "ultime 3 vittorie in casa"
    assert S.etichetta(S.Campione(luogo="trasferta", esito="perse")) == "tutte le sconfitte in trasferta"
    from basket import lingua
    with lingua.in_lingua("en"):
        assert lingua.traduci(S.etichetta(S.Campione(ultime=3, luogo="casa", esito="vinte"))) == "last 3 home wins"
        assert lingua.traduci(S.etichetta(S.Campione(luogo="trasferta"))) == "all away games"


def test_momenti_con_media_e_posizione(ctx, sid):
    m = S.momenti(ctx.ev, ctx.bs, sid)
    assert {"1° quarto", "4° quarto"} <= set(m["momento"])
    assert list(m["momento"]) == [x for x in S.MOMENTI if x in set(m["momento"])]
    for k in ("ortg", "efg", "tov", "t3_rate"):
        assert m[k].between(0, 250).all()
        assert (m[f"{k}_pos"] >= 1).all() and (m[f"{k}_pos"] <= m[f"{k}_n"]).all()
    # i quarti sommano (circa) i punti della partita
    quarti = m[m["momento"].str.contains("quarto")]
    pf = ctx.bs[ctx.bs["squadra_id"] == sid]["punti"].mean()
    assert quarti["punti_pg"].sum() == pytest.approx(pf, rel=0.15)


def test_quintetti_e_dove_spiccano(ctx, sid):
    q = S.quintetti(ctx.ev, ctx.stints, ctx.bs, sid, nomi=ctx.nomi_giocatori)
    if not q.empty:
        assert (q["minuti"] >= 8).all() and q["minuti"].is_monotonic_decreasing
        assert q["giocatori"].str.contains("·").all()
    dove = S.dove_spiccano(ctx.bs, ctx.bg, ctx.ev, ctx.stints, sid, nomi=ctx.nomi_giocatori)
    assert len(dove) <= 4
    for v in dove:
        assert min(v["posizione"], v["squadre"] + 1 - v["posizione"]) <= 3
        assert S.titolo_voce(v).startswith(v["etichetta"])
        for titolo, testo in S.righe_voce(v):
            assert testo and "fortuna" not in testo.lower()
    for n in (5, 3):
        assert isinstance(S.dove_spiccano(ctx.bs, ctx.bg, ctx.ev, ctx.stints, sid, n), list)


def test_andamento_giocatori(ctx, sid):
    a = S.andamento_giocatori(ctx.bg, ctx.bs, sid)
    g = a[a["campione"] == "Stagione"].sort_values("minuti", ascending=False).iloc[0]
    t = S.tabella_andamento(a, g["giocatore_id"])
    assert list(t["Partite"])[:3] == ["Stagione", "Ultime 5", "Ultime 3"]
    assert set(t["Partite"]) <= set(S.CAMPIONI_GIOCATORE)
    mie = a[a["giocatore_id"] == g["giocatore_id"]].set_index("campione")["partite"]
    assert mie["Ultime 3"] == min(3, mie["Stagione"]) and mie["Ultime 5"] == min(5, mie["Stagione"])
    assert mie.get("Nelle vittorie", 0) + mie.get("Nelle sconfitte", 0) == mie["Stagione"]


def test_profilo_e_periodi_sul_campione(ctx, sid):
    prof, _, _ = S.profilo(ctx.bs, sid, 3)
    assert {"Pace (possessi/40')", "eFG%", "TOV%", "OREB%", "Opp. eFG%"} <= set(prof["Metrica"])
    per = S.periodi(ctx.quarters, ctx.bs, sid, 3)
    assert list(per["Periodo"])[:4] == ["Q1", "Q2", "Q3", "Q4"]


def test_terminologia_inglese():
    from basket import glossario, scouting, views
    etichette = {v[0] for v in scouting.FACTORS.values()}
    assert {"Pace (possessi/40')", "eFG%", "TOV%", "OREB%", "DREB%", "FT rate"} <= etichette
    assert not any(e.startswith(("Ritmo", "Rating ")) for e in etichette)
    mappe = [m for m in vars(views).values() if isinstance(m, dict)]
    assert any(m.get("fortuna") == "Vittorie vs attese" for m in mappe)
    assert not any(m.get("fortuna") == "Fortuna" or m.get("pace") == "Ritmo" for m in mappe)
    assert glossario.G["fortuna"].titolo == "Vittorie vs attese" and glossario.G["pace"].titolo == "Pace"


def test_pagina_di_confronto_nel_pdf(ctx, sid):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm

    from basket import report_pdf as R
    R._fonts()
    el = R.confronto_pdf(ctx, sid, R._styles(), A4[0] - 24 * mm)
    assert el and el[0].text.startswith("Tutte le partite e ultime 5 a confronto")
    assert any(type(x).__name__ == "Table" for x in el)
