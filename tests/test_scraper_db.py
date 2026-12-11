import json
from pathlib import Path

import pytest

from basket import db, update
from basket.scraper import ParseError, parse_boxscore, parse_schedule

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_parse_boxscore_totals_consistent():
    box = parse_boxscore(load("boxscore_ita2_412.html"))
    assert box["casa"]["nome"] == "Unieuro Forlì"
    assert box["casa"]["id"] == 10050
    assert box["ospite"]["id"] == 100118
    assert box["casa"]["totali"]["punti"] == 80
    assert box["ospite"]["totali"]["punti"] == 73
    for side in ("casa", "ospite"):
        team = box[side]
        assert sum(p["punti"] for p in team["giocatori"]) == team["totali"]["punti"]
        assert sum(p["minuti"] or 0 for p in team["giocatori"]) == pytest.approx(200)
        assert sum(p["t3m"] for p in team["giocatori"]) == team["totali"]["t3m"]
    assert [p["casa"] for p in box["parziali"]] == [31, 16, 18, 15]
    first = box["casa"]["giocatori"][0]
    assert first["giocatore_id"] == "A402160"
    assert first["quintetto"] is True
    assert (first["t2m"], first["t2a"], first["rimb_dif"]) == (4, 8, 4)


def test_parse_boxscore_rejects_unexpected_page():
    with pytest.raises(ParseError):
        parse_boxscore("<html><body>pagina cambiata</body></html>")


class FakeResponse:
    def __init__(self, status, text):
        self.status_code = status
        self.text = text

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeClient:
    """Serve la giornata 2 di A2 dal JSON salvato; box score solo per ita2_412."""

    def __init__(self):
        self.n_requests = 0
        self.urls = []
        sched = json.loads(load("schedule_ita2_r2.json"))
        self.schedule = [g for g in sched if g["gameid"] == "ita2_412"]

    def get(self, url, params=None):
        self.n_requests += 1
        self.urls.append((url, params))
        if params and params.get("task") == "schedule":
            if params["round"] == 2:
                return FakeResponse(200, json.dumps(self.schedule))
            return FakeResponse(404, '{"error":{"code":"102"}}')
        if url.endswith("/wp/match/ita2_412/ita2/x2627"):
            return FakeResponse(200, load("boxscore_ita2_412.html"))
        return FakeResponse(404, "")


def test_update_is_incremental(tmp_path, monkeypatch):
    from basket import config
    monkeypatch.setattr(config, "CRONACA_DIR", tmp_path / "cronaca")
    conn = db.connect(tmp_path / "t.sqlite")
    client = FakeClient()
    s = update.update_league(conn, client, "ita2", "x2627", {2})
    assert s["nuove"] == 1 and not s["errori"]
    row = conn.execute("SELECT punti_casa, punti_ospite FROM partite").fetchone()
    assert row == (80, 73)
    n_box = conn.execute("SELECT COUNT(*) FROM box_giocatore").fetchone()[0]
    assert n_box == 22
    bs = conn.execute(
        "SELECT casa, punti, punti_subiti, perse, perse_squadra FROM box_squadra "
        "ORDER BY casa DESC").fetchall()
    assert bs[0] == (1, 80, 73, 13, 0)
    assert bs[1] == (0, 73, 80, 14, 1)

    # Secondo giro: giornata completa, nessuna nuova richiesta al sito
    before = client.n_requests
    s = update.update_league(conn, client, "ita2", "x2627", {2})
    assert s["nuove"] == 0
    assert client.n_requests == before


def test_parse_schedule_and_giornate():
    games = parse_schedule(json.loads(load("schedule_ita2_r2.json")), "ita2", "x2627")
    assert len(games) == 10
    assert games[0]["data"] == "2026-10-03"
    assert update.parse_giornate("1-2") == {1, 2}
    assert update.parse_giornate("1,3,5-6") == {1, 3, 5, 6}


class _Risposta:
    def __init__(self, testo, status=200):
        self.text, self.status_code = testo, status

    def raise_for_status(self):
        pass

    def json(self):
        return json.loads(self.text)


class _Client:
    """Risponde in sequenza con i testi dati (l'ultimo si ripete)."""
    def __init__(self, testi):
        self.testi = list(testi)

    def get(self, url, params=None):
        return _Risposta(self.testi.pop(0) if len(self.testi) > 1 else self.testi[0])


def test_calendario_risposta_vuota_si_riprova(monkeypatch):
    from basket import scraper
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    giusta = load("schedule_ita2_r2.json")
    assert len(scraper.fetch_schedule(_Client(["", giusta]), "ita2", 2, "x2627")) == 10
    with pytest.raises(ParseError):
        scraper.fetch_schedule(_Client([""]), "ita2", 2, "x2627")


def test_calendario_illeggibile_non_ferma_il_campionato(monkeypatch, tmp_path):
    from basket import scraper
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    monkeypatch.setattr(update, "GIORNATE_MANCANTI_STOP", 2)
    conn = db.connect(tmp_path / "t.sqlite")
    # giornata 1 illeggibile, poi giornate inesistenti: si va avanti e si segnala l'errore
    client = _Client([""] * 3 + ['{"error": "no"}'])
    s = update.update_league(conn, client, "ita2", "x2627", {1, 2, 3}, with_pbp=False)
    assert s["errori"] == ["ita2 giornata 1: calendario non disponibile"]


def test_partite_doppie_tolte_dal_calendario(tmp_path):
    """La stessa partita ripubblicata con un codice nuovo: resta quella scaricata (o il codice più basso)."""
    conn = db.connect(tmp_path / "t.sqlite")

    def riga(gameid, giornata, data, stato):
        return {"gameid": gameid, "campionato": "ita3_b", "stagione": "x2627", "giornata": giornata,
                "data": data, "ora": "18:00", "squadra_casa_id": 1, "squadra_casa": "Casa",
                "squadra_ospite_id": 2, "squadra_ospite": "Ospite", "punti_casa": None, "punti_ospite": None,
                "palazzetto": "", "stato": stato}
    db.save_calendario(conn, [riga("ita3_b_501", 12, "2026-12-06", "finished"), riga("ita3_b_809", 12, "2026-12-06", "ready"),
                              riga("ita3_b_816", 13, "2026-12-13", "ready"), riga("ita3_b_512", 13, "2026-12-13", "ready"),
                              riga("ita3_b_530", 14, "2026-12-20", "ready")])
    conn.execute("INSERT INTO partite (partita_id, gameid, campionato_id, stagione, giornata, squadra_casa_id, "
                 "squadra_ospite_id, punti_casa, punti_ospite) "
                 "VALUES ('x2627_ita3_b_501', 'ita3_b_501', 'ita3_b', 'x2627', 12, 1, 2, 75, 80)")
    assert db.togli_doppioni_calendario(conn, "ita3_b", "x2627") == 2
    rimaste = [r[0] for r in conn.execute("SELECT partita_id FROM calendario ORDER BY partita_id")]
    assert rimaste == ["x2627_ita3_b_501", "x2627_ita3_b_512", "x2627_ita3_b_530"]
    assert db.togli_doppioni_calendario(conn, "ita3_b", "x2627") == 0


def test_solo_vicine_salta_le_giornate_lontane_gia_note(monkeypatch, tmp_path):
    """Con --solo-vicine il calendario delle giornate già note che si giocano più avanti non si
    rilegge; quelle vicine, quelle mai lette e quelle con partite finite sì."""
    conn = db.connect(tmp_path / "t.sqlite")

    def riga(gameid, giornata, data, stato="ready"):
        return {"gameid": gameid, "campionato": "ita2", "stagione": "x2627", "giornata": giornata,
                "data": data, "ora": "18:00", "squadra_casa_id": 1, "squadra_casa": "Casa",
                "squadra_ospite_id": 2, "squadra_ospite": "Ospite", "punti_casa": None, "punti_ospite": None,
                "palazzetto": "", "stato": stato}
    db.save_calendario(conn, [riga("ita2_1", 1, "2026-12-12"), riga("ita2_2", 2, "2026-12-20"),
                              riga("ita2_3", 3, "2026-12-27"), riga("ita2_4", 3, None),
                              riga("ita2_5", 4, "2027-01-03", "finished")])
    oggi = "2026-12-11"
    assert not update._round_lontana(conn, "ita2", "x2627", 1, oggi)     # entro 4 giorni
    assert update._round_lontana(conn, "ita2", "x2627", 2, oggi)
    assert not update._round_lontana(conn, "ita2", "x2627", 3, oggi)     # una partita senza data
    assert not update._round_lontana(conn, "ita2", "x2627", 4, oggi)     # una partita finita
    assert not update._round_lontana(conn, "ita2", "x2627", 5, oggi)     # mai letta
    letti = []
    monkeypatch.setattr(update, "fetch_schedule", lambda c, lega, n, st: letti.append(n) or [])
    monkeypatch.setattr(update, "GIORNATE_MANCANTI_STOP", 9)
    update.update_league(conn, None, "ita2", "x2627", {1, 2, 3, 4, 5}, with_pbp=False, solo_vicine=True, oggi=oggi)
    assert letti == [1, 3, 4, 5]
    letti.clear()
    update.update_league(conn, None, "ita2", "x2627", {1, 2, 3, 4, 5}, with_pbp=False, oggi=oggi)
    assert letti == [1, 2, 3, 4, 5]
