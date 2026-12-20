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


def test_una_partita(tmp_path):
    from basket.note import Archivio

    class Ctx:
        ev = pd.DataFrame([{"partita_id": "p1", "n": 1, "periodo": 1, "secondi": 100, "squadra_id": 1,
                            "tipo": "tiro3_fatto", "squadra_casa_id": 1, "squadra_ospite_id": 2}])
    a = Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    assert SI.per_partita(a, "club", Ctx, 1, "p1") == {}
    a.set_video_dati("club", "partita:p1", {"segnalazioni": [
        {"id": "a", "azione": "Isolamento", "t": 5, "p": 1, "gs": 98},
        {"id": "b", "azione": "Isolamento", "t": 9, "esito": "x", "lato": "A"}]})
    d = SI.per_partita(a, "club", Ctx, 1, "p1")
    assert d["n"] == 2 and d["blocchi"][0]["azioni"][0]["punti"] == 3
    assert SP.frasi(d, 2)[0].startswith("Il nostro attacco, la più frequente: Isolamento (2 situazioni")
    assert SP.frasi(d) == []                                    # con la soglia normale (5) non basta


def test_frasi_e_giochi_in_inglese():
    """Nei report in inglese le situazioni e i giochi dello staff non restano in italiano (scouting di
    MKS Dąbrowa Górnicza, dicembre 2026)."""
    from basket import lavagna as L
    from basket import lingua
    d = SP.dati(_sit(), nostri=False)
    with lingua.in_lingua("en"):
        f = SP.frasi(d)
        assert f == [("Their offense, most frequent: Pick and roll (12 situations, 100% of the total, 18 points, "
                      "75% shooting)")]
        assert L.descrizione_difesa({"difesaTipo": "uomo", "copertura": "drop"}).startswith(
            "Defense: man-to-man; on the pick and roll: drop.")
        for it, en in (("Fase 1", "Phase 1"), ("2 fasi", "2 phases"), ("Pitturato", "Paint"),
                       ("45° sinistro da 3", "Left wing 3"), ("Punti concessi", "Points allowed"),
                       ("LE PIÙ USATE", "MOST USED"), ("I giochi", "Plays")):
            assert lingua.traduci(it) == en
    assert SP.frasi(d)[0].startswith("Il loro attacco, la più frequente")
