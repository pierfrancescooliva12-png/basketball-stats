"""Azioni nel dettaglio (Serie A e femminile): categorie e azioni collegate."""

import pandas as pd

from basket import azioni as A


def _ev(righe):
    campi = ["tipo", "squadra_id", "giocatore_id", "secondi", "sotto", "zona"]
    d = pd.DataFrame([dict(zip(campi, r)) for r in righe])
    d["partita_id"], d["situazioni"], d["avversario_id"] = "p", None, d["squadra_id"].map({1: 2, 2: 1})
    return d


def test_categorie_e_collegamenti():
    e = A.arricchisci(_ev([
        ("tiro3_fatto", 1, "a", 10, "Tiro in sospensione", "tre"),
        ("assist", 1, "b", 10, None, None),
        ("persa", 2, "x", 20, "badpass", None),
        ("recupero", 1, "a", 20, None, None),
        ("tiro2_sbagliato", 2, "y", 30, "Da penetrazione", "area"),
        ("stoppata", 1, "c", 30, None, None),
        ("tiro2_fatto", 1, "c", 40, "layup", "area"),
        ("fallo", 2, "y", 40, "personal", None),
        ("fallo_subito", 1, "c", 40, None, None),
        ("fallo", 1, "a", 50, "offensivo", None),
        ("fallo_subito", 2, "x", 50, None, None),
        ("persa", 1, "a", 50, None, None),
        ("tiro2_fatto", 2, "y", 60, "Schiacciata", "schiacciata"),
    ]))
    assert list(e["tipo_tiro"].dropna()) == ["sospensione", "penetrazione", "appoggio", "schiacciata"]
    assert e.loc[0, "assistente"] == "b" and e.loc[0, "assistito"]
    assert e.loc[2, "rubata_da"] == "a" and e.loc[2, "tipo_persa"] == "passaggio"
    assert e.loc[4, "stoppato_da"] == "c"
    assert e.loc[6, "and_one"] and not e.loc[0, "and_one"]
    assert e.loc[10, "sfondamento"]                       # fallo offensivo provocato da x
    assert e.loc[11, "tipo_persa"] == "offensivo"         # Serie A: la persa senza tipo dal fallo offensivo
    assert e.loc[7, "tipo_fallo"] == "personale" and e.loc[9, "tipo_fallo"] == "offensivo"


def test_per_tipo_tiro():
    e = A.arricchisci(_ev([
        ("tiro3_fatto", 1, "a", 10, "jumpshot", "tre"),
        ("tiro3_sbagliato", 1, "a", 20, "Tiro in sospensione", "tre"),
        ("tiro2_fatto", 1, "b", 30, "layup", "area"),
        ("assist", 1, "a", 30, None, None),
    ]))
    t = e[e["tipo"].isin(A.TIRI_CAMPO)]
    d = A.per_tipo_tiro(t, t).set_index("tipo")
    assert d.loc["sospensione", "tiri"] == 2 and d.loc["sospensione", "pct"] == 50
    assert d.loc["appoggio", "assistiti"] == 100 and round(d.loc["appoggio", "quota"]) == 33
    assert A.arricchisci(pd.DataFrame()).empty
