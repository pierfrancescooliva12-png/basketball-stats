import pandas as pd

from basket import attenzione as AT


def _profilo(posizioni):
    nomi = {"ortg": "Offensive rating (ORtg)", "efg_pct": "eFG%", "orb_pct": "OREB%", "quota_tiri_3": "3PA rate",
            "drtg": "Defensive rating (DRtg)", "drb_pct": "DREB%", "pace": "Pace"}
    return pd.DataFrame([{"Metrica": nomi[c], "Valore": 50.0, "Media campionato": 50.0, "Posizione": f"{p}/20",
                          "A partita": None, "Colonna": c} for c, p in posizioni.items()])


def test_voci_agli_estremi():
    v = AT.squadra(_profilo({"ortg": 2, "efg_pct": 9, "orb_pct": 14, "drtg": 19, "drb_pct": 11, "pace": 7}))
    assert len(v["attacco"]) == 1 and v["attacco"][0].startswith("Offensive rating")
    assert len(v["difesa"]) == 1 and "19° su 20" in v["difesa"][0]
    assert len(v["ritmo"]) == 1


def test_nessuna_voce_agli_estremi_mostra_migliore_e_peggiore():
    v = AT.squadra(_profilo({"ortg": 10, "efg_pct": 9, "orb_pct": 14, "quota_tiri_3": 4,
                             "drtg": 14, "drb_pct": 11, "pace": 7}))
    assert v["attacco"] == [AT.voce(_profilo({"efg_pct": 9}).iloc[0]).join(["Posizione migliore · ", ""]),
                            AT.voce(_profilo({"orb_pct": 14}).iloc[0]).join(["Posizione peggiore · ", ""])]
    assert v["difesa"][0].startswith("Posizione migliore · DREB%")
    assert v["difesa"][1].startswith("Posizione peggiore · Defensive rating")
    assert not any("3PA" in x for x in v["attacco"])


def test_voce_con_posizione_nazionale():
    """Nelle leghe a conference la voce ha la posizione nella conference e su tutta la lega."""
    import pandas as pd
    x = pd.Series({"Colonna": "ortg", "Metrica": "Offensive rating (ORtg)", "Valore": 91.6, "Posizione": "15/15",
                   "Media campionato": 113.7})
    naz = {"nome": "NCAA MBB", "squadre": 365, "colonne": {"ortg": 354}, "metriche": {}}
    from basket import attenzione as AT
    t = AT.voce(x, naz)
    assert "15° su 15 nella conference" in t and "354° su 365 in NCAA MBB" in t
    assert "nella conference" not in AT.voce(x) and "NCAA" not in AT.voce(x)
