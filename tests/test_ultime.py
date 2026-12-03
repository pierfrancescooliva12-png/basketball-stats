import pytest

from basket import ultime as U
from basket.contesto import open_readonly


@pytest.fixture(scope="module")
def ctx():
    return open_readonly()


def test_squadra_e_giocatore(ctx):
    sid = int(ctx.bs.groupby("squadra_id").size().idxmax())
    for n in (5, 3):
        r = U.squadra(ctx.bs, sid, n)
        t = r["tabella"]
        assert list(t["chiave"]) == [v[0] for v in U.VOCI_SQUADRA]
        assert set(t["verso"]) <= {"meglio", "peggio", "simile", "–"}
        assert r["partite"]["recente"].sum() == n and 0 <= r["vinte"] <= n
        assert not t["testo_diff"].str.startswith("-0,0").any()
    g = ctx.players[ctx.players["squadra_id"] == sid].sort_values("minuti_pg").iloc[-1]["giocatore_id"]
    r = U.giocatore(ctx.bg, ctx.bs, g, sid, 3)
    assert r["tabella"]["Ultime"].notna().any() and r["giocate"] >= 5
    assert U.squadra(ctx.bs, -1) is None


def test_verso_e_testo():
    import pandas as pd
    t = U._confronto(pd.Series({"punti_subiti_pg": 80.0, "punti_pg": 70.0}),
                     pd.Series({"punti_subiti_pg": 70.0, "punti_pg": 70.5}), U.VOCI_SQUADRA[:2])
    assert list(t["verso"]) == ["simile", "peggio"]          # più punti subiti = peggio
    assert U._testo(-0.04, 1, "", True) == "0,0" and U._testo(1.26, 1, "%") == "1,3%"
