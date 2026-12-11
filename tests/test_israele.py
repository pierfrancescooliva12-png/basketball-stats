"""Israele (basket.israele): calendario dal sito della lega, partita da Segev Stats."""
from basket import config
from basket import genius as G
from basket import israele as I


def _gioco(gid, casa, osp, punti, data, segev, board="5", giornata="1"):
    return {"game_id": gid, "BOARD_ID": board, "game_date_txt": data, "TimeOfGame": "20:55",
            "team1_name_eng": casa, "team2_name_eng": osp, "score_team1": str(punti[0]),
            "score_team2": str(punti[1]), "ExternalID": segev, "gameNumber": giornata,
            "team1_logo": "https://www.basket.co.il/pics/a.png", "team2_logo": "", "PlaceOfGame": "Arena"}


def test_calendario():
    giochi = [_gioco("2", "Maccabi Ra&#39;anana", "Maccabi Tel Aviv", (0, 0), "02/05/2027", "0", giornata="26"),
              _gioco("1", "Maccabi Tel Aviv", "Hapoel Holon", (91, 76), "07/12/2026", "463", giornata="9"),
              _gioco("3", "Maccabi Tel Aviv", "Hapoel Holon", (101, 83), "17/09/2026", "393", board="34")]
    cal = I.calendario_da_giochi(giochi, "isr", "x2627")
    assert [g["genius_id"] for g in cal] == ["1", "2"]                # solo la Winner League, in ordine di data
    a, b = cal
    assert (a["data"], a["ora"], a["giornata"], a["stato"], a["punti_casa"], a["punti_ospite"]) == \
        ("2026-12-07", "20:55", 9, "finished", 91, 76)
    assert a["segev"] == "463" and a["palazzetto"] == "Arena"
    assert a["loghi"] == {G.squadra_id("isr", "Maccabi Tel Aviv"): "https://basket.co.il/pics/a.png"}
    assert b["stato"] == "ready" and b["segev"] is None and b["punti_casa"] is None
    assert b["squadra_casa"] == "Maccabi Ra'anana"
    assert I._anno("x2627") == 2027 and I._anno("x2526") == 2026
    assert [I._nome(x) for x in ("TJ", "IFFE", "AL", "MCGRUDER", "CLARK III")] == \
        ["TJ", "Iffe", "Al", "McGruder", "Clark III"]


def _azione(n, tipo, q, t, team_id, player_id, **par):
    return {"id": n, "type": tipo, "quarter": q, "quarterTime": t, "teamId": team_id, "playerId": player_id,
            "parameters": par}


def _box_giocatore(pid, maglia, quintetto, **st):
    return {"playerId": str(pid), "jerseyNumber": str(maglia), "starter": quintetto, "minutes": "20:00",
            **{k: str(v) for k, v in st.items()}}


def test_partita_nel_formato_fiba():
    # su Segev la squadra 33 è «casa», ma per la lega è l'ospite: il punteggio lo dice
    azioni = {"gameInfo": {"gameFinished": True,
                           "homeTeam": {"id": "33", "players": [{"id": "1", "firstName": "SHAWN",
                                                                  "lastName": "DAWSON", "jerseyNumber": 8}]},
                           "awayTeam": {"id": "2", "players": [{"id": "2", "firstName": "IFFE",
                                                                 "lastName": "LUNDBERG", "jerseyNumber": 5}]}},
              "actions": [
                  _azione(1, "game", 1, "10:00", 0, 0, type="start-of-game"),
                  _azione(2, "quarter", 1, "10:00", 0, 0, quarter=1, type="start-of-quarter"),
                  _azione(3, "shot", 1, "09:38", 2, 2, points=3, type="jump-shot", made="made",
                          coordX=750.0, coordY=832.0, fastBreak=False),
                  _azione(4, "shot", 1, "09:15", 33, 1, points=2, type="lay-up", made="missed",
                          coordX=750.0, coordY=157.5, fastBreak=True),
                  _azione(5, "rebound", 1, "09:13", 2, 0, type="defensive"),
                  {**_azione(12, "assist", 1, "09:35", 2, 2), "parentActionId": 3},
                  _azione(6, "turnover", 1, "09:00", 2, 2, type="bad-pass"),
                  _azione(7, "foul", 1, "08:50", 33, 1, type="personal", kind="offensive"),
                  _azione(8, "substitution", 1, "08:50", 33, 1, playerOut="8", playerIn=None),
                  _azione(9, "clock", 1, "08:49", 0, 0),
                  _azione(10, "quarter", 1, "00:00", 0, 0, quarter=1, type="end-of-quarter"),
                  _azione(11, "freeThrow", 5, "04:00", 2, 2, made="made"),
              ]}
    box = {"gameInfo": {"homeTeamId": "33", "awayTeamId": "2", "homeScore": "0", "awayScore": "4"},
           "homeTeam": {"players": [_box_giocatore(1, 8, True, fg_2m=0, fg_2mis=1, f=1)]},
           "awayTeam": {"players": [_box_giocatore(2, 5, True, fg_3m=1, fg_3mis=0, ft_m=1, points=4, to=1)]}}
    g = G.partita("isr", "isr", "x2627", "1", 1, None, None, "Maccabi Tel Aviv", "Maccabi Ashdod",
                  punti_casa=4, punti_ospite=0)
    f = I.fiba(azioni, box, g)
    casa, osp = f["tm"]["1"], f["tm"]["2"]
    assert casa["name"] == "Maccabi Tel Aviv" and "2" in casa["pl"] and "1" in osp["pl"]
    p = casa["pl"]["2"]
    assert (p["familyName"], p["firstName"], p["sThreePointersAttempted"], p["sFreeThrowsAttempted"]) == \
        ("Lundberg", "Iffe", 1, 1)
    assert osp["pl"]["1"]["sTwoPointersAttempted"] == 1
    assert (casa["score"], osp["score"], casa["p1_score"], casa["p5_score"]) == (4, 0, 3, 1)
    assert casa["tot_sReboundsTeamDefensive"] == 1
    pbp = {e["actionNumber"]: e for e in f["pbp"]}
    tiro3, tiro2 = next(e for e in pbp.values() if e["actionType"] == "3pt"), \
        next(e for e in pbp.values() if e["actionType"] == "2pt")
    assert (tiro3["tno"], tiro3["subType"], tiro3["success"], tiro3["s1"]) == (1, "jumpshot", 1, 3)
    assert (tiro2["tno"], tiro2["subType"], tiro2["success"], tiro2["qualifier"]) == (2, "layup", 0, ["fastbreak"])
    assert [(s["x"], s["y"]) for s in casa["shot"]] == [(round(832 / 28, 2), 50.0)]
    assert [(s["x"], s["y"]) for s in osp["shot"]] == [(round(157.5 / 28, 2), 50.0)]
    tipi = [(e["actionType"], e["subType"]) for e in f["pbp"]]
    assert ("turnover", "badpass") in tipi and ("foul", "offensive") in tipi and ("substitution", "out") in tipi
    assert next(e for e in f["pbp"] if e["actionType"] == "assist")["gt"] == "09:38"   # tempo del canestro
    ot = next(e for e in f["pbp"] if e["actionType"] == "freethrow")
    assert (ot["period"], ot["periodType"]) == (1, "OVERTIME")
    # la partita non è chiusa su Segev, ma il punteggio è quello ufficiale: si chiude
    assert G.finita(f)


def test_partita_aperta_con_punteggio_diverso_resta_aperta():
    azioni = {"gameInfo": {}, "actions": [_azione(1, "shot", 1, "09:00", 2, 2, points=2, made="made",
                                                  coordX=750.0, coordY=300.0)]}
    box = {"gameInfo": {"homeTeamId": "2", "awayTeamId": "33"}, "homeTeam": {"players": []},
           "awayTeam": {"players": []}}
    g = G.partita("isr", "isr", "x2627", "1", 1, None, None, "A", "B", punti_casa=80, punti_ospite=70)
    assert not G.finita(I.fiba(azioni, box, g))


def test_registrato():
    assert config.CAMPIONATI["isr"] == "Winner League (Israele)" and "isr" in config.CRONACA_DETTAGLIATA
    G._carica_leghe()
    assert "isr" in G.CALENDARI and "isr" in G.SCARICATORI
