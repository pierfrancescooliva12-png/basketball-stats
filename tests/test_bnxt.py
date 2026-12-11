"""BNXT League (basket.bnxt): calendario, chiave del sito e partita nel formato FIBA."""
import requests

from basket import bnxt as B
from basket import config
from basket import genius as G


def _squadra(side, nome, punti):
    return {"side": side, "finalScore": punti,
            "competition_team": {"name": nome, "team_logo": {"public_url": f"https://x/{side}.png"}}}


def _gara(gid, stato="finished", quando="2026-10-02 20:00:00", punti=(80, 75)):
    return {"id": gid, "game_time": quando, "status": stato, "arena": {"name": "Arena"},
            "competitors": [_squadra(1, "Donar Groningen", punti[0]), _squadra(2, "Spurs Kortrijk", punti[1])]}


def test_calendario():
    cal = B.calendario_da_elenco([_gara(1), _gara(2, "ready", "2026-10-10 18:00:00", (None, None)),
                                  {"id": 3, "competitors": []}], "bnxt", "x2627")
    assert [g["genius_id"] for g in cal] == ["1", "2"]
    a, b = cal
    assert (a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == ("2026-10-02", "20:00", "finished", 80, 75)
    assert (a["giornata"], b["giornata"], b["stato"], b["punti_casa"]) == (1, 2, "ready", None)
    assert a["loghi"][G.squadra_id("bnxt", "Spurs Kortrijk")] == "https://x/2.png"
    assert a["palazzetto"] == "Arena" and a["url"].endswith("/game-report/1")


class _Client:
    def __init__(self, pagine):
        self.pagine, self.chieste = pagine, []

    def get(self, url, params=None, headers=None):
        self.chieste.append((url, headers))
        r = requests.Response()
        r.status_code, r._content = 200, self.pagine[url].encode()
        return r


def test_chiave_letta_dal_codice_del_sito():
    B._chiave.clear()
    cl = _Client({f"{B.SITO}/en/": '<script src="/js/app.0a1b.js"></script>',
                  f"{B.SITO}/js/app.0a1b.js": 'e.headers["X-Authorization"]="prova-123",x=1'})
    assert B.chiave(cl) == "prova-123" and B.chiave(cl) == "prova-123"
    assert len(cl.chieste) == 2                                    # letta una volta sola
    B._chiave.clear()


def _gioc(pid, cognome, starter, **s):
    return {"player": {"id": pid, "first_name": "N", "last_name": cognome}, "starter": starter, "minute": 20,
            "jersey": pid, **s}


def _ev(cod, sub, q, m, s, casa, pid, sc=(0, 0), x=0, y=0, pid2=None):
    return {"event_code": cod, "event_subcode": sub, "period": q, "minute": m, "second": s, "is_home": casa,
            "player": {"id": pid} if pid else None, "player2": {"id": pid2} if pid2 else None,
            "current_home_score": sc[0], "current_away_score": sc[1], "x": x, "y": y, "order": m * 60 + s}


def test_fiba():
    box = [{"is_home": True, "players": [_gioc(1, "Uno", True, points=3, three_point_made=1, three_point_all=1),
                                         _gioc(2, "Due", False)]},
           {"is_home": False, "players": [_gioc(3, "Tre", True, points=2, two_point_made=1, two_point_all=1)]}]
    film = [_ev(1000, 3, 1, 0, 30, True, 1, (3, 0), x=75, y=20),
            _ev(1008, 0, 1, 0, 30, True, 2),
            _ev(1000, 2, 1, 2, 0, False, 3, (3, 2), x=10, y=40),
            _ev(1001, 4, 1, 2, 5, False, 3),
            _ev(1002, 0, 1, 2, 5, True, 1),
            _ev(1007, 30, 1, 5, 0, False, 3), _ev(1005, 22, 1, 5, 0, False, 3), _ev(1006, 0, 1, 5, 0, True, 1),
            _ev(1011, 0, 1, 6, 0, True, 2, pid2=1)]
    g = {"squadra_casa": "Casa", "squadra_ospite": "Ospite", "stato": "finished", "punti_casa": 3, "punti_ospite": 2}
    f = B.fiba(box, film, g)
    pbp = f["pbp"]
    tiri = [(e["actionType"], e["subType"], e["success"], e["gt"]) for e in pbp if "success" in e]
    assert tiri == [("3pt", "jumpshot", 1, "09:30"), ("2pt", "jumpshot", 1, "08:00"), ("freethrow", "", 0, "07:55")]
    assert [e["subType"] for e in pbp if e["actionType"] == "substitution"] == ["out", "in"]
    assert any(e["actionType"] == "foul" and e["subType"] == "offensive" for e in pbp)
    assert any(e["actionType"] == "turnover" and e["subType"] == "offensive" for e in pbp)
    assert G.finita(f) and (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (3, 2)
    assert f["tm"]["1"]["shot"][0]["x"] == 25 and f["tm"]["1"]["p1_score"] == 3
    assert f["tm"]["1"]["pl"]["1"]["sMinutes"] == "20:00"


def test_senza_cronaca_resta_il_tabellino():
    box = [{"is_home": True, "players": [_gioc(1, "Uno", True, points=3)]},
           {"is_home": False, "players": [_gioc(3, "Tre", True, points=2)]}]
    f = B.fiba(box, [], {"squadra_casa": "C", "squadra_ospite": "O", "stato": "finished",
                         "punti_casa": 3, "punti_ospite": 2})
    assert G.finita(f) and len(f["pbp"]) == 1 and f["tm"]["1"]["pl"]["1"]["sPoints"] == 3


def test_registrazione():
    G._carica_leghe()
    assert G.CALENDARI["bnxt"] is B.calendario and G.SCARICATORI["bnxt"] is B.scarica
    assert config.CAMPIONATI_GENIUS["bnxt"]["calendario"] == "bnxt"
