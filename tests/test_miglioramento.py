"""Aree da migliorare della propria squadra."""

import pandas as pd
import pytest

from basket import miglioramento as M


def _profilo():
    righe = []
    for i in range(8):
        righe.append({"squadra_id": i, "efg_pct": 52.0 + 0.2 * i, "tov_pct": 14.0, "orb_pct": 28.0,
                      "ft_rate": 0.23, "opp_efg_pct": 51.0, "opp_tov_pct": 14.0,
                      "drb_pct": 72.0, "opp_ft_rate": 0.23, "pace": 70.0, "net_rtg": 0.0,
                      "partite": 20, "tla": 400, "tlm": 300, "perse": 240,
                      "falli_commessi": 400})
    p = pd.DataFrame(righe)
    p.loc[0, "opp_efg_pct"] = 55.0          # la difesa della squadra 0 concede molto
    p.loc[0, "tlm"] = 240
    return p


def test_priorita_ordine_e_vittorie():
    pri = M.priorita(_profilo(), 0)
    top = pri.iloc[0]
    assert top["voce"] == "Tiro concesso agli avversari" and top["sotto_media"]
    assert top["obiettivo"] == pytest.approx(51.5) and top["vittorie"] > 0
    assert pri.loc[pri["voce"] == "Tiro dal campo (triple pesate)", "posizione"].iloc[0] == 8
    sopra = M.priorita(_profilo(), 7)
    r = sopra[sopra["voce"] == "Tiro dal campo (triple pesate)"].iloc[0]
    assert not r["sotto_media"] and r["obiettivo"] == r["migliori"]


def test_punti_regalati():
    p = _profilo()
    p["opp_rimb_off"] = [300] + [200] * (len(p) - 1)
    rg = M.punti_regalati(p, None, 0)
    assert list(rg["voce"])[0] == "Rimbalzi offensivi concessi a partita"
    assert set(rg["voce"]) == {"Falli commessi a partita", "Palle perse a partita", "Rimbalzi offensivi concessi a partita"}
    ro = rg.iloc[0]
    assert ro["valore"] == pytest.approx(15.0) and ro["posizione"] == len(p)
    assert not any("Punti" in v for v in rg["voce"])


def test_dettagli_giocatori():
    base = {"squadra_id": 1, "minuti_pg": 25.0, "tla": 80, "tlm": 60, "t3a": 100, "t3m": 35,
            "tla_pg": 1.0, "tl_pct": 75.0, "t3a_pg": 2.0, "t3_pct": 35.0, "perse_pg": 1.0,
            "fga_pg": 10.0, "tov_pct": 12.0, "ts_pct": 55.0, "usg_pct": 18.0,
            "falli_commessi_p40": 3.0}
    righe = [base | {"giocatore_id": f"g{i}", "giocatore": f"G{i}", "squadra_id": 2}
             for i in range(6)]
    righe.append(base | {"giocatore_id": "x", "giocatore": "Rossi", "tla_pg": 4.0,
                         "tl_pct": 50.0, "usg_pct": 28.0, "ts_pct": 45.0,
                         "falli_commessi_p40": 6.0})
    d = M.dettagli_giocatori(pd.DataFrame(righe), 1)
    assert set(d["area"]) == {"Tiri liberi", "Uso e resa al tiro", "Falli"}
    tl = d[d["area"] == "Tiri liberi"].iloc[0]
    assert tl["punti_pg"] == pytest.approx((0.75 - 0.5) * 4)
    assert any("Rossi" in x for x in M.sintesi(M.priorita(_profilo(), 0), pd.DataFrame(), d))


def test_tutte_insieme():
    pri = M.priorita(_profilo(), 0)
    t = M.tutte_insieme(pri, 0.0, 70.0)
    assert t["voci"] == int(pri["sotto_media"].sum())
    assert t["vittorie"] >= pri["vittorie"].max()


def test_quintetti_estremi():
    lu = pd.DataFrame({
        "squadra_id": [1] * 5 + [2],
        "quintetto": list("abcdef"), "giocatori": list("ABCDEF"),
        "minuti": [60.0, 6.0, 40.0, 30.0, 2.0, 50.0],
        "net_rtg": [10.0, 30.0, -12.0, 5.0, -50.0, 99.0]})
    migliori, peggiori, soglia = M.quintetti_estremi(lu, 1)
    assert soglia == 5                                   # 2% di 138 minuti, minimo 5
    # 60 minuti a +10 valgono più di 6 minuti a +30; sotto soglia (2 min) e altre squadre esclusi
    assert list(migliori["quintetto"]) == ["a", "b", "d"]
    assert list(peggiori["quintetto"]) == ["c"]
    assert M.quintetti_estremi(lu, 1, minuti_min=50)[0]["quintetto"].tolist() == ["a"]


def test_numeri_a_partita():
    me = pd.Series({"partite": 10, "pace": 70.0, "rimb_off": 110, "orb_pct": 30.0,
                    "tov_pct": 15.0, "fga": 600})
    base = M._base(me, "tov_pct")                         # 70 possessi + 11 rimbalzi offensivi
    assert base == pytest.approx(81) and M.a_partita("tov_pct", 15.0, base) == pytest.approx(12.15)
    assert M.a_partita("orb_pct", 30.0, M._base(me, "orb_pct")) == pytest.approx(11)
    assert M.a_partita("ft_rate", 0.2, M._base(me, "ft_rate")) == pytest.approx(12)
    r = {"colonna": "tov_pct", "valore": 15.0, "valore_n": 12.15}
    assert M.leggibile(r, "valore") == "15,0% (12,2)"
    assert M.leggibile({"colonna": "efg_pct", "valore": 52.34}, "valore") == "52,3%"
