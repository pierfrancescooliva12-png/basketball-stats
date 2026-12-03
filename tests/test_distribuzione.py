import numpy as np
import pandas as pd

from basket import distribuzione as D


def _dati():
    rng = np.random.default_rng(1)
    players = pd.DataFrame({"giocatore_id": [f"g{i}" for i in range(40)], "squadra_id": 1, "campionato_id": "ita2",
                            "minuti_pg": 20.0, "punti_pg": rng.normal(10, 4, 40).clip(0),
                            "punti_p40": rng.normal(20, 6, 40).clip(0)})
    players.loc[0, "punti_pg"] = 22.0
    log = pd.DataFrame({"minuti": [30.0] * 12, "punti": [20, 24, 21, 23, 22, 25, 19, 22, 21, 23, 22, 22]})
    return players, log


def test_curva_e_posizione():
    players, log = _dati()
    x, y = D.curva(players["punti_pg"])
    assert len(x) == len(y) == 120 and (y >= 0).all()
    assert np.trapezoid(y, x) == __import__("pytest").approx(1, abs=0.1)
    r = D.posizione(players, log, "g0", 1, "ita2", "punti")
    assert r["percentile"] > 90 and r["netta"] and r["basso"] < r["valore"] < r["alto"]
    assert "nettamente sopra" in D.frase("Rossi", "punti", r)


def test_poche_partite_e_minuti():
    players, log = _dati()
    r = D.posizione(players, log.head(2), "g0", 1, "ita2", "punti")
    assert "troppe poche partite" in D.frase("Rossi", "punti", r)
    players["minuti_p40"] = 0
    players["minuti_pg"] = 20.0
    r = D.posizione(players, log, "g0", 1, "ita2", "minuti")
    assert D.frase("Rossi", "minuti", r).startswith("Rossi gioca più minuti")
    assert D.posizione(players, log, "nessuno", 1, "ita2", "punti") is None
