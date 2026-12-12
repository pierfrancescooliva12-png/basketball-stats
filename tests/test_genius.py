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


class _Risposta:
    def __init__(self, dati):
        self.dati, self.status_code = dati, 200 if dati else 404

    def raise_for_status(self):
        pass

    def json(self):
        return self.dati


class _Client:
    n_requests = 0

    def __init__(self, partite):
        self.partite = partite

    def get(self, url):
        return _Risposta(next((v for k, v in self.partite.items() if f"/{k}/" in url), None))


def test_aggiorna_importa_solo_le_partite_giocate(tmp_path):
    from datetime import date

    from basket import db
    conn = db.connect(tmp_path / "prova.sqlite")
    cal = [G.partita("prova", "prova_a", "x2627", 11, 1, "2026-11-01", "18:00", "Squadra Casa", "Squadra Ospite"),
           G.partita("prova", "prova_a", "x2627", 12, 9, "2027-03-01", "18:00", "Squadra Ospite", "Squadra Casa")]
    client = _Client({11: _fiba()})
    s = G.aggiorna(conn, client, "prova_a", "x2627", cal, oggi=date(2026, 12, 11))
    assert s["nuove"] == 1 and not s["errori"]
    righe = conn.execute("SELECT giornata, stato, punti_casa, punti_ospite FROM calendario ORDER BY giornata").fetchall()
    assert [tuple(r) for r in righe] == [(1, "finished", 10, 8), (9, "ready", None, None)]
    # al giro successivo non si riscarica niente
    assert G.aggiorna(conn, client, "prova_a", "x2627", cal, oggi=date(2026, 12, 11))["nuove"] == 0


def test_partite_sparite_tolte_solo_con_calendario_intero(tmp_path, monkeypatch):
    from datetime import date

    from basket import config, db
    conn = db.connect(tmp_path / "prova.sqlite")
    vera = G.partita("prova", "prova_a", "x2627", 11, 1, "2026-11-01", "18:00", "Squadra Casa", "Squadra Ospite")
    stella = G.partita("prova", "prova_a", "x2627", 13, 9, "2027-01-15", "18:00", "Bianchi", "Neri")
    client = _Client({11: _fiba()})
    G.aggiorna(conn, client, "prova_a", "x2627", [vera, stella], oggi=date(2026, 12, 11))
    # senza «calendario_intero» la partita che sparisce dalla fonte resta
    G.aggiorna(conn, client, "prova_a", "x2627", [vera], oggi=date(2026, 12, 11))
    assert conn.execute("SELECT COUNT(*) FROM calendario").fetchone()[0] == 2
    monkeypatch.setitem(config.CAMPIONATI_GENIUS, "prova_a", {"calendario_intero": True})
    G.aggiorna(conn, client, "prova_a", "x2627", [vera], oggi=date(2026, 12, 11))
    assert [r[0] for r in conn.execute("SELECT gameid FROM calendario")] == [vera["gameid"]]
    nomi = {r[0] for r in conn.execute("SELECT nome FROM squadre")}
    assert nomi == {"Squadra Casa", "Squadra Ospite"}       # le squadre dell'esibizione escono
    # la partita già giocata resta anche se la fonte non la elenca più
    G.aggiorna(conn, client, "prova_a", "x2627", [stella], oggi=date(2026, 12, 11))
    assert vera["gameid"] in {r[0] for r in conn.execute("SELECT gameid FROM calendario")}


def test_calendari_registrati_per_nome():
    @G.calendario("prova_registro")
    def _cal(client, scheda, stagione):
        return []
    assert G.CALENDARI["prova_registro"] is _cal
    G.CALENDARI.pop("prova_registro")


def test_minuti_di_squadra_con_i_supplementari():
    f = _fiba()
    f["pbp"] = [{"actionType": "period", "period": 1, "periodType": "OVERTIME"},
                {"actionType": "game", "subType": "end", "period": 1, "periodType": "OVERTIME"}]
    assert G.tabellino(f, "prova")["casa"]["totali"]["minuti"] == 225


def test_omonimi_nella_stessa_partita_hanno_codici_diversi():
    f = _fiba()
    f["tm"]["2"]["pl"]["9"] = _giocatore("Ana", "Bianchi", 3, shirtNumber="9")     # omonima avversaria
    box = G.tabellino(f, "prova")
    ids = [g["giocatore_id"] for lato in ("casa", "ospite") for g in box[lato]["giocatori"]]
    assert len(ids) == len(set(ids))
    assert f["tm"]["2"]["pl"]["9"]["assistId"] in ids          # la cronaca la abbina con il codice


def test_errori_della_fonte_non_fanno_fallire_l_aggiornamento():
    import requests

    def http(codice):
        r = requests.Response()
        r.status_code = codice
        return requests.HTTPError(response=r)

    assert G.dalla_fonte(ValueError("statistiche non disponibili"))
    assert G.dalla_fonte(ValueError("punti ospite: FIBA 77, calendario 79"))
    assert G.dalla_fonte(http(404)) and G.dalla_fonte(http(503)) and G.dalla_fonte(requests.ConnectionError())
    assert not G.dalla_fonte(http(400)) and not G.dalla_fonte(KeyError("tm"))
    assert not G.dalla_fonte(ValueError("could not convert string to float"))


def test_partita_senza_statistiche_in_attesa_della_fonte(tmp_path):
    from datetime import date

    from basket import db
    conn = db.connect(tmp_path / "prova.sqlite")
    cal = [G.partita("prova", "prova_a", "x2627", 11, 1, "2026-11-01", "18:00", "Squadra Casa", "Squadra Ospite",
                     stato="finished")]
    s = G.aggiorna(conn, _Client({}), "prova_a", "x2627", cal, scarica=lambda c, g: None, oggi=date(2026, 12, 11))
    assert s["nuove"] == 0 and not s["errori"] and len(s["dalla_fonte"]) == 1


def test_lega_che_non_risponde_non_ferma_le_altre(tmp_path, monkeypatch):
    """Il sito della B.League che non risponde fermava tutte le leghe dopo di lei nell'elenco."""
    from basket import config
    chiamate = []

    def muto(client, scheda, stagione):
        chiamate.append(scheda["codice"])
        raise RuntimeError("Impossibile scaricare https://esempio dopo 3 tentativi")

    def vuoto(client, scheda, stagione):
        chiamate.append(scheda["codice"])
        return []

    monkeypatch.setattr(G, "_carica_leghe", lambda: None)
    monkeypatch.setitem(G.CALENDARI, "prova_muto", muto)
    monkeypatch.setitem(G.CALENDARI, "prova_vuoto", vuoto)
    monkeypatch.setattr(config, "CAMPIONATI_GENIUS", {"aaa": {"calendario": "prova_muto"},
                                                      "bbb": {"calendario": "prova_vuoto"}})
    assert G.main(["--campionati", "aaa,bbb", "--db", str(tmp_path / "x.sqlite")]) == 0
    assert chiamate == ["aaa", "bbb"]
