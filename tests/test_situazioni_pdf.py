import pandas as pd

from basket import situazioni as SI, situazioni_pdf as SP


def _sit():
    righe = []
    for i in range(12):
        righe.append({"partita_id": "p1", "azione": "Pick and roll", "schema": None, "attacco": "noi",
                      "esito": "canestro" if i < 9 else "tiro sbagliato", "punti": 2 if i < 9 else 0, "tiri": 1,
                      "canestri": 1 if i < 9 else 0, "fonte": "cronaca", "zona": "Pitturato", "con_tempo": True})
    for i in range(3):
        righe.append({"partita_id": "p2", "azione": "Post basso", "schema": "Horns", "attacco": "loro", "esito": "palla persa",
                      "punti": 0, "tiri": 0, "canestri": 0, "fonte": "staff", "zona": None, "con_tempo": False})
    return pd.DataFrame(righe).reindex(columns=SI.COLONNE)


def test_dati_e_frasi():
    d = SP.dati(_sit(), 100.0, 105.0, nostri=True)
    assert d["n"] == 15 and d["partite"] == 2 and d["staff"] == 3
    att = d["blocchi"][0]
    assert att["titolo"] == "Il nostro attacco" and att["azioni"][0] == {
        "nome": "Pick and roll", "n": 12, "quota": 100, "punti": 18, "p100": 150, "can": 9, "tiri": 12, "pct": 75, "perse": 0}
    assert d["blocchi"][1]["titolo"].startswith("La nostra difesa")
    f = SP.frasi(d)
    assert f == ["Il nostro attacco, la più frequente: Pick and roll (12 situazioni, 100% del totale, 18 punti, "
                 "75% al tiro)"]                                       # Post basso: 3 sole, non conta
    assert "media" not in " ".join(f)
    assert SP.dati(_sit().iloc[0:0], 100, 100, True) == {}
    assert SP.dati(_sit(), None, None, nostri=False)["blocchi"][0]["titolo"] == "Il loro attacco"
