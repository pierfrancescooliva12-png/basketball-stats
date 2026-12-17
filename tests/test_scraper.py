

def test_cronaca_non_ancora_pubblicata():
    import pytest

    from basket.scraper import NonDisponibile, ParseError, parse_pbp
    pagina = ("<html><body><div class='region-content'><h1>Casa VS Ospite</h1>"
              "<p>I dati di questa partita non sono ancora disponibili.</p></div></body></html>")
    with pytest.raises(NonDisponibile):
        parse_pbp(pagina)
    with pytest.raises(ParseError):
        parse_pbp("<html><body><p>pagina diversa</p></body></html>")


def test_box_score_non_ancora_pubblicato():
    import pytest

    from basket.scraper import NonDisponibile, ParseError, parse_boxscore
    with pytest.raises(NonDisponibile):
        parse_boxscore("<html><body><p>I dati di questa partita non sono ancora disponibili.</p></body></html>")
    with pytest.raises(ParseError):
        parse_boxscore("<html><body><p>pagina diversa</p></body></html>")


def test_partita_live_rimasta_aperta_vale_finita():
    """La LNP a volte lascia «live» una partita finita (Desio-Ferrara, 16/12): dopo qualche ora
    dalla palla a due, con il punteggio, va importata come finita."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from basket.scraper import parse_schedule
    g = {"gameid": "ita3_a_519", "round": "14", "date": "16/12/2026", "time": "21:00",
         "teamid_home": "9710", "teamname_home": "Rimadesio Desio",
         "teamid_away": "5002829", "teamname_away": "Adamant Ferrara",
         "score_home": "83", "score_away": "77", "game_status": "live"}
    roma = ZoneInfo("Europe/Rome")
    dopo = parse_schedule([g], "ita3_a", "x2627", adesso=datetime(2026, 12, 17, 9, 0, tzinfo=roma))
    assert dopo[0]["stato"] == "finished"
    durante = parse_schedule([g], "ita3_a", "x2627", adesso=datetime(2026, 12, 16, 22, 30, tzinfo=roma))
    assert durante[0]["stato"] == "live"
    senza_punti = dict(g, score_home="", score_away="")
    assert parse_schedule([senza_punti], "ita3_a", "x2627",
                          adesso=datetime(2026, 12, 17, 9, 0, tzinfo=roma))[0]["stato"] == "live"
    pronta = dict(g, game_status="ready", score_home="", score_away="")
    assert parse_schedule([pronta], "ita3_a", "x2627")[0]["stato"] == "ready"
