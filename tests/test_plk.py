"""Polonia (basket.plk): calendario e partita dalla pagina di plk.pl nel formato FIBA."""
import json

from basket import config, plk
from basket import genius as G


def _pagina(*oggetti) -> str:
    """Una pagina con i dati serializzati come quelli del sito (più blocchi «push»)."""
    blocchi = "".join(f'<script>self.__next_f.push([1,{json.dumps(json.dumps(o, separators=(',', ':')))}])</script>' for o in oggetti)
    return f"<html><body>{blocchi}</body></html>"


def _gara(gid, giornata, casa, osp, finita=True, lega=2):
    return {"id": str(gid), "league": {"id": lega}, "queue": {"name": f"{giornata} kolejka"},
            "slug": f"{casa}-vs-{osp}".lower(), "isFinished": finita, "dateLocal": "2026-10-03 17:30",
            "resultHome": 80 if finita else 0, "resultGuest": 75 if finita else 0, "quarters": ["20:18"],
            "homeTeam": {"id": 1, "name": casa, "logoUrl": "https://x/1.png"},
            "guestTeam": {"id": 2, "name": osp, "logoUrl": "https://x/2.png"}}


def test_calendario_legge_tutte_le_liste_della_pagina():
    html = _pagina({"games": [_gara(10, 1, "Alfa", "Beta"), _gara(11, 1, "Gamma", "Delta", lega=5)]},
                   {"games": [_gara(10, 1, "Alfa", "Beta"), _gara(12, 2, "Beta", "Alfa", finita=False)]})
    cal = plk.calendario_da_pagina(plk.dati(html), "plk", "x2627")
    assert [g["genius_id"] for g in cal] == ["10", "12"]          # niente doppioni, solo la PLK
    a, b = cal
    assert (a["giornata"], a["data"], a["ora"], a["stato"]) == (1, "2026-10-03", "17:30", "finished")
    assert (a["punti_casa"], a["punti_ospite"]) == (80, 75)
    assert (b["stato"], b["punti_casa"]) == ("ready", None)
    assert a["url"] == "https://plk.pl/mecz/10/alfa-vs-beta"
    assert a["loghi"][G.squadra_id("plk", "Alfa")] == "https://x/1.png"


def test_azioni_polacche_nel_formato_fiba():
    assert plk._azione("celny rzut za 3 z wyskoku") == ("3pt", "jumpshot", True)
    assert plk._azione("niecelny rzut za 2 lay-up") == ("2pt", "layup", False)
    assert plk._azione("celny rzut za 2 dobitka wsad") == ("2pt", "tipindunk", True)
    assert plk._azione("celny rzut wolny") == ("freethrow", "", True)
    assert plk._azione("zbiórka w ataku") == ("rebound", "offensive", None)
    assert plk._azione("strata - złe podanie") == ("turnover", "badpass", None)
    assert plk._azione("faul w ataku") == ("foul", "offensive", None)
    assert plk._azione("faul niesportowy") == ("foul", "unsportsmanlike", None)
    assert plk._azione("zmiana - wejście") == ("substitution", "in", None)
    assert plk._azione("coś innego") is None


def _squadra(tid, nome, pid, punti):
    return {"teamId": tid, "teamName": nome,
            "players": [{"id": pid, "firstName": "Jan", "lastName": f"Nowak{tid}", "shirtNumber": "5",
                         "photoUrl": f"https://x/p{pid}.jpg"}],
            "playersStats": [{"playerId": pid, "isStart5": True, "playTimeSeconds": 2400, "points": punti,
                              "madeTwoPts": punti // 2, "attemptTwoPts": punti, "reboundsOffensive": 0,
                              "reboundsDefensive": 1, "reboundsTotal": 1}],
            "shots": [{"actionNumber": 3, "x": 40.5, "y": 20.1}]}


def test_partita_nel_formato_fiba():
    gioco = {"quarters": [
        {"quarterNumber": 1, "resultHome": 2, "resultAway": 0, "playByPlay": [
            {"actionNumber": 1, "time": "10:00:00", "teamId": 1, "playerId": 7, "actionSubType": "zmiana - wejście"},
            {"actionNumber": 2, "time": "09:40:00", "teamId": 2, "playerId": 8, "actionSubType": "faul osobisty"},
            {"actionNumber": 3, "time": "09:40:00", "teamId": 1, "playerId": 7, "isPointsChanged": True,
             "pointsHome": 1, "pointsGuest": 0, "actionSubType": "celny rzut wolny"},
            {"actionNumber": 4, "time": "09:40:00", "teamId": 1, "playerId": 7,
             "pointsHome": 0, "pointsGuest": 0, "actionSubType": "niecelny rzut wolny"},
            {"actionNumber": 5, "time": "09:20:00", "teamId": 2, "playerId": 0, "actionSubType": "zbiórka w obronie"},
            {"actionNumber": 6, "time": "00:00:00", "actionSubType": "koniec części gry"}]},
        {"quarterNumber": 5, "resultHome": 0, "resultAway": 0, "playByPlay": [
            {"actionNumber": 7, "time": "00:00:00", "actionSubType": "koniec meczu"}]}]}
    raw = plk.dati(_pagina({"teams": [_squadra(1, "Alfa", 7, 1), _squadra(2, "Beta", 8, 0)]}, gioco))
    g = G.partita("plk", "plk", "x2627", 10, 1, None, None, "Alfa", "Beta", punti_casa=1, punti_ospite=0)
    g["plk_casa"], g["plk_ospite"] = 1, 2
    f = plk.fiba(raw, g)
    casa, osp = f["tm"]["1"], f["tm"]["2"]
    assert casa["pl"]["7"]["familyName"] == "Nowak1" and casa["pl"]["7"]["sMinutes"] == "40:00"
    assert casa["pl"]["7"]["photoS"] == "https://x/p7.jpg" and casa["shot"][0]["x"] == 40.5
    assert casa["p1_score"] == 2 and osp["tot_sReboundsTeamDefensive"] == 1
    pbp = {e["actionNumber"]: e for e in f["pbp"]}
    assert pbp[2]["qualifier"] == ["shooting"]                  # fallo seguito da liberi avversari
    assert (pbp[3]["s1"], pbp[4]["s1"]) == (1, 1)               # il punteggio resta finché non cambia
    assert pbp[4]["success"] == 0 and pbp[1]["gt"] == "10:00"
    assert (pbp[7]["period"], pbp[7]["periodType"]) == (1, "OVERTIME")
    assert G.finita(f)


def test_polonia_registrata_come_campionato():
    assert config.CAMPIONATI["plk"] == "PLK (Polonia)" and config.famiglia("plk") == "pol"
    assert "plk" in config.CRONACA_DETTAGLIATA and "plk" in config.FUORI_LNP
    G._carica_leghe()
    assert "plk" in G.CALENDARI and "plk" in G.SCARICATORI
