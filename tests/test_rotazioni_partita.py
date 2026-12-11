"""Rotazioni e andamento: turni in campo, più/meno, vantaggio medio e grafico a quadranti."""

from types import SimpleNamespace

import pandas as pd
import pytest

from basket import rotazioni_partita as RP
from tests.test_approfondimenti import _cronaca_tmp, ctx  # noqa: F401  (fixture)


def test_turni_e_piu_meno():
    st = pd.DataFrame([
        {"squadra_id": 1, "partita_id": "p", "inizio": 0, "fine": 300, "quintetto": "a,b,c,d,e",
         "punti_fatti": 10, "punti_subiti": 4},
        {"squadra_id": 1, "partita_id": "p", "inizio": 300, "fine": 600, "quintetto": "a,b,c,d,f",
         "punti_fatti": 3, "punti_subiti": 8},
        {"squadra_id": 1, "partita_id": "p", "inizio": 600, "fine": 900, "quintetto": "e,b,c,d,f",
         "punti_fatti": 6, "punti_subiti": 6}])
    c = SimpleNamespace(stints=st, nomi_giocatori={})
    t = {x["giocatore_id"]: x for x in RP.turni(c, 1, "p")}
    assert t["a"]["intervalli"] == [(0, 600)] and t["a"]["piu_meno"] == 1 and t["a"]["titolare"]
    assert t["e"]["intervalli"] == [(0, 300), (600, 900)] and t["e"]["piu_meno"] == 6
    assert not t["f"]["titolare"] and t["f"]["minuti"] == 10
    ordine = [x["giocatore_id"] for x in RP.turni(c, 1, "p")]
    assert ordine[-1] == "f" and set(ordine[:5]) == set("abcde")
    pm = RP.piu_meno_stagione(c, 1).set_index("giocatore_id")
    assert pm.loc["b", "piu_meno"] == 1 and pm.loc["b", "partite"] == 1


def test_vantaggio_ai_minuti():
    v = RP._vantaggio_ai_minuti([(30.0, 2), (90.0, -1), (150.0, 3)], pd.Series([0, 1, 2, 3]).to_numpy())
    assert list(v) == [0, 2, -1, 3]


def test_su_partite_reali(ctx):  # noqa: F811
    from basket import grafici_pdf as GR
    from basket import report_extra as R
    sid = int(ctx.bs["squadra_id"].iloc[0])
    v, n = RP.vantaggio_medio(ctx, sid)
    assert n == 0 or len(v) == 41
    pid = R.ultima_partita(ctx, sid)
    punti, _ = GR.dati_andamento(ctx, sid, pid)
    assert all(a[0] < b[0] for a, b in zip(punti, punti[1:], strict=False))   # un punto per istante
    pdf = R.build_post_partita(ctx, sid, pid)
    assert pdf[:4] == b"%PDF"


def test_quadranti():
    pytest.importorskip("plotly")                        # l'aggiornamento notturno non installa Plotly
    pytest.importorskip("streamlit")
    from dashboard import quadranti_ui as Q
    righe = [{"campionato_id": "c", "squadra_id": i, "squadra": f"Squadra {i}", "t2a": 100, "t3a": 50 + i,
              **{k: 100 + i for k in Q.VOCI if k != "quota_3"}} for i in range(6)]
    p = Q.dati(pd.DataFrame(righe), "c")
    assert p["quota_3"].between(0, 100).all()
    for _, vx, vy in Q.PRESET:
        assert Q.figura(p, 2, vx, vy, {}) is not None
    assert "meglio" in Q._lato("ortg", True) and "meglio" in Q._lato("drtg", False)
    assert Q._lato("pace", True) == "ritmo alto"


def test_segmenti_on_off():
    st = pd.DataFrame([
        {"squadra_id": 1, "partita_id": "p", "inizio": 0, "fine": 300, "quintetto": "a,b,c,d,e",
         "punti_fatti": 10, "punti_subiti": 4},
        {"squadra_id": 1, "partita_id": "p", "inizio": 300, "fine": 600, "quintetto": "a,b,c,d,f",
         "punti_fatti": 3, "punti_subiti": 8}])
    c = SimpleNamespace(stints=st, nomi_giocatori={})
    t = {x["giocatore_id"]: x for x in RP.turni(c, 1, "p")}
    assert t["a"]["segmenti"] == [(0, 600, 1)]
    assert t["e"]["piu_meno"] == 6 and t["e"]["off"] == -5 and t["e"]["net"] == 11
    assert RP.segmenti_squadra(c, 1, "p") == [(0, 300, 6), (300, 600, -5)]


def test_partita_avanzata(ctx):  # noqa: F811
    from basket import partita_avanzata as PA
    from basket import report_extra as R
    sid = int(ctx.bs["squadra_id"].iloc[0])
    pid = R.ultima_partita(ctx, sid)
    q = PA.per_quarto(ctx, sid, pid)
    riga = ctx.bs[(ctx.bs["partita_id"] == pid) & (ctx.bs["squadra_id"] == sid)].iloc[0]
    assert q[q["squadra_id"] == sid]["punti"].sum() == ctx.ev[(ctx.ev["partita_id"] == pid)
                                                              & (ctx.ev["squadra_id"] == sid)]["punti"].sum()
    t, s = PA.attesi(ctx, sid, pid)
    tot = t.set_index("chiave").loc["totale"]
    assert tot["reali"] == t[t["chiave"] != "totale"]["reali"].sum()
    b = PA.box_avanzato(ctx, sid, pid)
    assert not b.empty and b["punti"].sum() == riga["punti"]
    PA.quintetti(ctx, sid, pid)
    assert PA.stop_totali(ctx, sid, pid) >= 0


def test_stop_consecutivi():
    from basket import partita_avanzata as PA
    az = pd.DataFrame({"avversario_id": [1] * 8, "periodo": [1] * 6 + [2] * 2, "inizio": range(8),
                       "punti": [0, 0, 0, 0, 2, 0, 0, 0]})
    assert PA._stop_consecutivi(az, 1) == [2.0]       # la terna nel 2° periodo si interrompe al cambio


def test_rotazioni_anche_con_quintetti_non_verificati(monkeypatch):
    """Le partite con i quintetti non verificati hanno comunque le rotazioni, con la nota sullo scarto."""
    import sqlite3

    import pytest

    from basket import config, db
    from basket import rotazioni_partita as RP
    from basket.contesto import Contesto
    monkeypatch.setattr(config, "CRONACA_DIR", config.ROOT / "data" / "cronaca")   # le cronache vere, in lettura
    try:
        conn = db.connect(config.ROOT / "data" / "lnp.sqlite", readonly=True)
        pids = [r[0] for r in conn.execute("SELECT partita_id FROM pbp_qualita WHERE quintetti_ok = 0 "
                                           "AND partita_id LIKE 'x2627%'")]
    except sqlite3.Error:
        pytest.skip("database non disponibile")
    ctx = Contesto(conn, config.STAGIONE)
    pid = next((p for p in pids if not RP.stints_partita(ctx, p).empty), None)
    if pid is None:
        pytest.skip("nessuna partita con quintetti ricostruiti ma non verificati")
    sid = int(ctx.bs.loc[ctx.bs["partita_id"] == pid, "squadra_id"].iloc[0])
    assert pid not in set(ctx.stints["partita_id"])        # la stagione resta sui soli quintetti verificati
    assert RP.turni(ctx, sid, pid)
    assert "indicativi" in RP.nota_scarto(ctx, pid)


def test_quintetti_sotto_il_minuto_esclusi(monkeypatch):
    from basket import partita_avanzata as PA
    finti = pd.DataFrame({"giocatori": ["A", "B", "C"], "minuti": [6.0, 0.5, 0.3]})
    monkeypatch.setattr(PA, "quintetti", lambda ctx, sid, pid, minuti_min=0.0: finti)
    q, nota = PA.quintetti_analizzati(None, 1, "p")
    assert list(q["giocatori"]) == ["A"]
    assert nota == "Non analizzati 2 quintetti rimasti in campo meno di un minuto (0,8' in tutto)."
    monkeypatch.setattr(PA, "quintetti", lambda ctx, sid, pid, minuti_min=0.0: finti.head(1))
    assert PA.quintetti_analizzati(None, 1, "p")[1] == ""
