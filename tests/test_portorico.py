"""Porto Rico, BSN (basket.portorico): calendario e partite dall'API GraphQL del sito della lega."""
import requests

from basket import config, portorico
from basket import genius as G

CASA, OSP = "tc", "to"


def _partita_api(pid="m1", stato="COMPLETE", pc="81", po="74"):
    return {"providerId": pid, "startAt": "2026-08-24 00:00:00+00:00", "status": stato, "venue": {"name": "Coliseo"},
            "homeTeam": {"code": "BAY", "name": "Vaqueros de Bayamón", "score": pc},
            "visitorTeam": {"code": "AGU", "name": "Santeros de Aguada", "score": po}}


def test_calendario():
    a, b = portorico.calendario_da_elenco(
        [_partita_api(), _partita_api("m2", "SCHEDULED", None, None) | {"startAt": "2026-08-31 23:30:00+00:00"}],
        "bsn", "x2627")
    assert (a["genius_id"], a["data"], a["ora"], a["giornata"]) == ("m1", "2026-08-23", "20:00", 1)
    assert (a["stato"], a["punti_casa"], a["punti_ospite"], a["palazzetto"]) == ("finished", 81, 74, "Coliseo")
    assert a["squadra_casa_id"] == G.squadra_id("bsn", "Vaqueros de Bayamón")
    assert (b["stato"], b["punti_casa"], b["giornata"]) == ("ready", None, 2)


def _riga(pid, nome, num, minuti, punti, m2=0, a2=0):
    return {"player": {"providerId": pid, "name": nome, "shirtNumber": num, "playingPosition": "G",
                       "avatarUrl": f"https://img/{pid}"},
            "boxscore": {"minutes": minuti, "points": punti, "reboundsTotal": 1, "offensiveRebounds": 0,
                         "assists": 0, "twoPointersMade": m2, "twoPointersAttempted": a2, "threePointersMade": 0,
                         "threePointersAttempted": 0, "freeThrowsMade": 0, "freeThrowsAttempted": 0,
                         "foulsPersonal": 0, "foulsDrawn": 0, "steals": 0, "blocks": 0, "turnovers": 0}}


def _ev(q, clock, squadra, chi, tipo, sub=None, ok=None, hs=0, vs=0, x=None, y=None, nome=None):
    return {"period": q, "clock": clock, "teamProviderId": squadra, "playerProviderId": chi, "playerName": nome,
            "eventType": tipo, "subType": sub, "success": ok, "homeScore": hs, "visitorScore": vs, "x": x, "y": y}


def _dati():
    casa = [_riga(f"c{i}", f"C. Casa{i}", str(i), 20.0, 2 if i == 1 else 0, *(1, 1) if i == 1 else (0, 0))
            for i in range(1, 7)] + [_riga("c9", "N. Panchina", "9", 0.0, 0)]
    casa[-1]["boxscore"]["reboundsTotal"] = 0
    osp = [_riga(f"o{i}", f"O. Osp{i}", str(i), 20.0, 0) for i in range(1, 6)]
    cronaca = [_ev(1, "10:00", None, None, "period", "start")]
    cronaca += [_ev(1, "9:50", CASA if i <= 5 else OSP, f"c{i}" if i <= 5 else f"o{i - 5}", "rebound", "defensive")
                for i in range(1, 11)]
    cronaca += [_ev(1, "9:43", CASA, "c1", "2pt", "layup", True, 2, 0, 95.2, 49.9, "Carlos Casa1"),
                _ev(1, "9:30", OSP, None, "rebound", "offensive"),
                _ev(1, "9:00", CASA, "c5", "substitution", "out"), _ev(1, "9:00", CASA, "c6", "substitution", "in"),
                _ev(1, "0:00", None, None, "period", "end")]
    return {"casa": casa, "ospite": osp, "matchPlayByPlay": cronaca}


SQUADRE = {"status": "COMPLETE", "homeTeam": {"providerId": CASA, "name": "Vaqueros", "score": "2", "logoUrl": "https://l/c"},
           "visitorTeam": {"providerId": OSP, "name": "Santeros", "score": "0", "logoUrl": "https://l/o"}}
G_ = {"genius_id": "m1", "stato": "finished", "squadra_casa": "Vaqueros", "squadra_ospite": "Santeros"}


def test_fiba():
    f = portorico.fiba(SQUADRE, _dati(), G_)
    casa = f["tm"]["1"]
    assert len(casa["pl"]) == 6                               # chi non ha giocato non c'è
    assert sum(x["starter"] for x in casa["pl"].values()) == 5
    c1 = casa["pl"]["1"]
    assert (c1["firstName"], c1["familyName"], c1["sMinutes"], c1["sPoints"]) == ("Carlos", "Casa1", "20:00", 2)
    assert c1["photoS"] == "https://img/c1"
    assert (casa["score"], f["tm"]["2"]["score"]) == (2, 0)
    assert f["tm"]["2"]["tot_sReboundsTeamOffensive"] == 1
    tiro = casa["shot"][0]                                    # canestro a sinistra, come FIBA
    assert (tiro["x"], tiro["y"]) == (4.8, 50.1)
    tipi = [(e["actionType"], e.get("subType")) for e in f["pbp"]]
    assert tipi[0] == ("game", "start") and tipi[-1] == ("game", "end")
    assert ("substitution", "in") in tipi and ("2pt", "layup") in tipi


class _Client:
    def __init__(self):
        self.richieste = []

    def post_json(self, url, dati):
        self.richieste.append(dati["operationName"])
        r = requests.Response()
        r.status_code = 200
        risposta = {"squadre": {"match": SQUADRE}, "partita": _dati()}[dati["operationName"]]
        import json
        r._content = json.dumps({"data": risposta}).encode()
        return r


def test_scarica_con_loghi():
    f = portorico.scarica(_Client(), dict(G_))
    assert f["loghi"][G.squadra_id("bsn", "Santeros")] == "https://l/o"
    assert f["tm"]["1"]["score"] == 2


def test_partita_non_finita():
    import pytest
    with pytest.raises(ValueError, match="non ancora finita"):
        portorico.scarica(_Client(), dict(G_, stato="ready"))


def test_registrazione():
    G._carica_leghe()
    assert config.CAMPIONATI_GENIUS["bsn"]["calendario"] == "bsn"
    assert G.CALENDARI["bsn"] is portorico.calendario and G.SCARICATORI["bsn"] is portorico.scarica


def test_giocatore_mancante_dal_tabellino():
    """L'API a volte non dà la riga di un giocatore: la si ricava dalla cronaca (punti e minuti)."""
    d = _dati()
    d["matchPlayByPlay"][-1:-1] = [
        _ev(1, "5:00", CASA, "c1", "substitution", "out"), _ev(1, "5:00", CASA, "cx", "substitution", "in", nome="Xavier Nuovo"),
        _ev(1, "4:00", CASA, "cx", "3pt", "jumpShot", True, 5, 0, 30, 50, "Xavier Nuovo")]
    f = portorico.fiba(SQUADRE, d, G_)
    x = next(p for p in f["tm"]["1"]["pl"].values() if p["familyName"] == "Nuovo")
    assert (x["firstName"], x["sPoints"], x["sThreePointersMade"], x["sMinutes"], x["starter"]) == ("Xavier", 3, 1, "5:00", 0)
