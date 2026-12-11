"""Partite dalle statistiche live FIBA (basket.genius): tabellino dal solo file FIBA."""
from basket import genius as G


def _giocatore(nome, cognome, punti, minuti="20:00", starter=1, **extra):
    return {"firstName": nome, "familyName": cognome, "shirtNumber": "7", "starter": starter,
            "sMinutes": minuti, "sPoints": punti, "sTwoPointersMade": punti // 2,
            "sTwoPointersAttempted": punti, "sReboundsOffensive": 1, "sReboundsDefensive": 2,
            "sReboundsTotal": 3, "sAssists": 1, "sTurnovers": 1, **extra}


def _fiba():
    return {"tm": {
        "1": {"name": "Squadra Casa", "score": 10, "p1_score": 4, "p2_score": 2, "p3_score": 2, "p4_score": 2,
              "tot_sReboundsTeamOffensive": 1, "tot_sTurnoversTeam": 1,
              "pl": {"1": _giocatore("Ana", "Bianchi", 6), "2": _giocatore("Bea", "Rossi", 4),
                     "3": _giocatore("Cloe", "Verdi", 0, minuti="0:00", starter=0,
                                     sReboundsOffensive=0, sReboundsDefensive=0, sReboundsTotal=0,
                                     sAssists=0, sTurnovers=0)}},
        "2": {"name": "Squadra Ospite", "score": 8, "p1_score": 2, "p2_score": 2, "p3_score": 2, "p4_score": 2,
              "pl": {"1": _giocatore("Dea", "Neri", 8)}}},
        "pbp": [{"actionType": "game", "subType": "end", "period": 4}]}


def test_codici_stabili_e_separati_per_lega():
    assert G.squadra_id("nbl", "Sydney Kings") == G.squadra_id("nbl", "SYDNEY  kings")
    assert G.squadra_id("nbl", "Sydney Kings") != G.squadra_id("wnbl", "Sydney Kings")
    assert 600_000_000 <= G.squadra_id("nbl", "Sydney Kings") < 690_000_000
    a = G.giocatore_id("plk", "Łukasz", "Kolenda")
    assert a == G.giocatore_id("plk", "Lukasz", "KOLENDA") and a.startswith("GS") and len(a) == 12


def test_tabellino_dal_file_fiba():
    box = G.tabellino(_fiba(), "prova")
    casa = box["casa"]
    assert [g["nome"] for g in casa["giocatori"]] == ["Ana Bianchi", "Bea Rossi"]      # Verdi non è entrata
    assert casa["totali"]["punti"] == 10 and casa["totali"]["minuti"] == 200
    # i totali comprendono la riga «Squadra»
    assert casa["totali"]["rimb_off"] == 2 + 1 and casa["totali"]["perse"] == 2 + 1
    assert casa["totali"]["rimb_tot"] == casa["totali"]["rimb_off"] + casa["totali"]["rimb_dif"]
    assert [p["casa"] for p in box["parziali"]] == [4, 2, 2, 2]
    assert box["ospite"]["id"] == G.squadra_id("prova", "Squadra Ospite")
    # valutazione: 6 punti + 3 rimbalzi + 1 assist - 3 tiri sbagliati - 1 persa
    assert casa["giocatori"][0]["valutazione"] == 6 + 3 + 1 - 3 - 1


def test_minuti_e_partita_finita():
    assert G._minuti("26:10") == 26.17 and G._minuti("") == 0
    assert G.finita(_fiba()) and not G.finita({"pbp": [{"actionType": "2pt"}]})
    g = G.partita("prova", "prova_a", "x2627", 123, 1, "2026-12-01", "20:00", "Squadra Casa", "Squadra Ospite")
    assert g["gameid"] == "prova_a_123" and g["squadra_casa_id"] == G.squadra_id("prova", "Squadra Casa")
