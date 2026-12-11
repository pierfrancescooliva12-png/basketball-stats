"""Germania, easyCredit BBL (basket.bbl): calendario e partita dalle pagine del sito della lega."""
import json
import sqlite3
from datetime import date

from basket import bbl as B
from basket import config, db
from basket import genius as G


def _squadra(tid, nome):
    return {"seasonTeamId": tid, "teamId": tid, "name": nome, "logoUrl": f"https://logo/{tid}"}


def _gara(gid, giornata, casa=("418", "ratiopharm ulm"), osp=("420", "Bamberg Baskets"), status="OFFICIAL",
          punti=(84, 105), stage="MAIN_ROUND"):
    ris = None
    if punti:
        ris = {"homeTeamFinalScore": punti[0], "guestTeamFinalScore": punti[1],
               "homeTeamQ1Score": 19, "homeTeamQ2Score": 22, "homeTeamQ3Score": 15, "homeTeamQ4Score": 28,
               "guestTeamQ1Score": 31, "guestTeamQ2Score": 29, "guestTeamQ3Score": 23, "guestTeamQ4Score": 22,
               "homeTeamOT1Score": 0, "guestTeamOT1Score": 0}
    return {"id": str(gid), "seasonId": 2026, "competition": "BBL", "stage": stage, "status": status,
            "matchDay": giornata, "scheduledTime": "2026-12-07T19:00:00Z", "homeTeam": _squadra(*casa),
            "guestTeam": _squadra(*osp), "result": ris, "venue": {"name": "ratiopharm arena"}}


def _pagina(pp: dict) -> str:
    return ('<html><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps({"props": {"pageProps": pp}}) + "</script></html>")


def test_partita():
    g = B.partita(_gara(2006837, 11), "bbl", "x2627")
    assert (g["data"], g["ora"], g["giornata"], g["stato"], g["punti_casa"], g["punti_ospite"]) == \
        ("2026-12-07", "20:00", 11, "finished", 84, 105)           # ora di Berlino
    assert g["genius_id"] == "2006837" and g["url"].endswith("/spiele/2006837")
    assert g["loghi"][G.squadra_id("bbl", "ratiopharm ulm")] == "https://logo/418"
    assert B.partita(_gara(2006820, 12, status="PRE", punti=None), "bbl", "x2627")["stato"] == "ready"


def test_dati_pagina_e_partite_vicine():
    pp = {"initialRecentGames": {"past": [_gara(2006830, 11)], "future": [_gara(2006812, 13, punti=None)]},
          "altro": {"x": [1, 2]}}
    assert B.dati_pagina(_pagina(pp)) == pp
    assert {g["id"] for g in B.partite_vicine(pp)} == {"2006830", "2006812"}


class _Risposta:
    def __init__(self, testo, codice=200):
        self.text, self.status_code = testo, codice

    def raise_for_status(self):
        if self.status_code >= 400:
            raise ValueError(self.status_code)


class _Client:
    def __init__(self, pagine):
        self.pagine, self.chieste = pagine, []

    def get(self, url):
        self.chieste.append(url)
        return _Risposta(*self.pagine.get(url, ("", 404)))


def test_calendario_legge_solo_le_partite_nuove(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_PAGINE", {})
    vicine = [_gara(i, 2) for i in range(2006910, 2006919)]   # giornata 2 giocata
    pagine = {f"{B.SITO}/": (_pagina({"x": {"present": vicine}}),)}
    for i in range(2006919, 2006928):                      # giornata 1, codici subito dopo
        pagine[f"{B.SITO}/spiele/{i}"] = (_pagina({"initialGameData": _gara(i, 1)}),)
    coppa = _gara(2006905, 1)
    coppa["competition"] = "BBL_CUP"                       # la coppa sta nello stesso blocco di codici
    pagine[f"{B.SITO}/spiele/2006905"] = (_pagina({"initialGameData": coppa}),)
    conn = db.connect(str(tmp_path / "a.sqlite"))
    db.save_calendario(conn, [B.partita(_gara(2006919, 1), "bbl", "x2627")])
    conn.commit()
    client = _Client(pagine)
    cal = B.calendario(client, {"codice": "bbl"}, "x2627", conn=conn, oggi=date(2026, 12, 10))
    assert len(cal) == 18 and "2006905" not in {g["genius_id"] for g in cal}
    letti = {u.rsplit("/", 1)[-1] for u in client.chieste if "/spiele/" in u}
    assert "2006919" not in letti                          # quella in archivio non si rilegge
    assert {str(i) for i in range(2006920, 2006928)} <= letti
    # si va avanti finché si trovano 15 codici vuoti di fila (la coppa non conta come vuoto)
    assert "2006942" in letti and "2006943" not in letti
    assert "2006890" in letti and "2006889" not in letti
    assert B.calendario(_Client({f"{B.SITO}/": (_pagina({}),)}), {"codice": "bbl"}, "x2526") == []


def _az(n, tipo, team="418", pid=None, q=1, gt="00:09:00", ok=False, qual=(), assist=None, xy=(0, 0), pts=None):
    a = {"id": n, "orderId": n, "type": tipo, "seasonTeamId": team, "period": q, "gameTime": gt,
         "isSuccessful": ok, "qualifiers": list(qual), "coordinates": {"x": xy[0], "y": xy[1]}}
    if pid:
        a["seasonPlayerId"] = pid
    if assist:
        a["assistingSeasonPlayerId"] = assist
    if pts:
        a["homeTeamPoints"], a["guestTeamPoints"] = pts
    return a


def _stat(pid, nome, starter, punti=0):
    return {"seasonPlayer": {"id": pid, "firstName": nome, "lastName": "Rossi", "imageUrl": f"https://foto/{pid}"},
            "shirtNumber": pid[-1], "isStartingFive": starter, "secondsPlayed": 600, "points": punti,
            "twoPointShotsMade": punti // 2, "twoPointShotsAttempted": punti // 2,
            "threePointShotsMade": 0, "threePointShotsAttempted": 0, "freeThrowsMade": 0, "freeThrowsAttempted": 0,
            "offensiveRebounds": 0, "defensiveRebounds": 1, "assists": 0, "turnovers": 0, "steals": 0,
            "blocks": 0, "foulsCommitted": 0, "foulsReceived": 0}


def _partita_prova(punti=(4, 0)):
    casa = [_stat(f"10{i}", f"C{i}", i < 5, 4 if i == 0 else 0) for i in range(6)]
    osp = [_stat(f"20{i}", f"O{i}", i < 5) for i in range(5)]
    azioni = [
        _az(1, "START", team="0", gt="00:10:00"),
        _az(2, "TWO_POINT_THROW", pid="100", ok=True, qual=("NEAR_DISTANCE", "DUNK"), assist="101",
            xy=(142, 39), pts=(2, 0)),
        _az(3, "THREE_POINT_THROW", team="420", pid="200", qual=("HALF_OR_FAR_DISTANCE", "JUMP_SHOT"),
            xy=(9, 37)),
        _az(4, "REBOUND", pid="102", qual=("DEFENSIVE",)),
        _az(5, "FOUL", team="420", pid="201", qual=("OFFENSIVE",)),
        _az(6, "RECEIVED_FOUL", pid="103"),
        _az(7, "SUBSTITUTION", pid="104", assist="105", gt="00:05:00"),
        _az(8, "TURN_OVER", pid="105", qual=("BAD_PASS",)),
        _az(9, "STEAL", team="420", pid="202"),
        _az(10, "TEAM_TURN_OVER", team="420", qual=("TIMEOUT_8",)),
        _az(11, "END", team="0", gt="00:00:00"),
        _az(12, "START", team="0", q=2, gt="00:10:00"),
        _az(13, "TWO_POINT_THROW", pid="100", q=2, ok=True, qual=("NEAR_DISTANCE", "LAYUP"), pts=(4, 0)),
        _az(14, "END", team="0", q=2, gt="00:00:00"),
        _az(15, "START", team="0", q=3, gt="00:10:00"),
        _az(16, "BLOCK", team="420", pid="203", q=3),
        _az(17, "END", team="0", q=3, gt="00:00:00"),
        _az(18, "START", team="0", q=4, gt="00:10:00"),
        _az(19, "TIME_OUT", team="420", q=4),
        _az(20, "END", team="0", q=4, gt="00:00:00"),
    ]
    gd = _gara(2006837, 11, punti=punti)
    gd["result"].update({f"homeTeamQ{q}Score": 0 for q in range(1, 5)} | {f"guestTeamQ{q}Score": 0
                                                                           for q in range(1, 5)})
    gd["result"]["homeTeamQ1Score"], gd["result"]["homeTeamQ2Score"] = 2, 2
    gs = {"actions": azioni, "homeTeam": {"id": "418", "playerStats": casa},
          "guestTeam": {"id": "420", "playerStats": osp}}
    g = G.partita("bbl", "bbl", "x2627", "2006837", 11, "2026-12-07", "20:00", "ratiopharm ulm",
                  "Bamberg Baskets")
    return gd, gs, g


def test_partita_nel_formato_fiba():
    gd, gs, g = _partita_prova()
    f = B.fiba(gd, gs, g)
    assert G.finita(f)
    t1, t2 = f["tm"]["1"], f["tm"]["2"]
    assert (t1["score"], t2["score"], t1["p1_score"], t1["p2_score"]) == (4, 0, 2, 2)
    assert t1["pl"]["100"]["firstName"] == "C0" and t1["pl"]["100"]["starter"] == 1
    assert t1["pl"]["105"]["starter"] == 0 and t1["pl"]["100"]["photoS"] == "https://foto/100"
    assert t2["tot_sTurnoversTeam"] == 1
    azioni = [(e["actionType"], e["subType"], e["tno"], e["pno"]) for e in f["pbp"]]
    assert ("2pt", "dunk", 1, 100) in azioni and ("assist", "", 1, 101) in azioni
    assert ("3pt", "jumpshot", 2, 200) in azioni
    assert ("foul", "offensive", 2, 201) in azioni and ("turnover", "offensive", 2, 201) in azioni
    assert ("foulon", "", 1, 103) in azioni and ("turnover", "badpass", 1, 105) in azioni
    assert ("substitution", "out", 1, 104) in azioni and ("substitution", "in", 1, 105) in azioni
    assert ("turnover", "8sec", 2, 0) in azioni and ("timeout", "full", 2, 0) in azioni
    tiro = next(e for e in f["pbp"] if e["actionType"] == "2pt")
    assert tiro["gt"] == "09:00" and tiro["s1"] == 2
    pos = t1["shot"][0]
    assert pos["actionNumber"] == tiro["actionNumber"] and pos["x"] < 10 and 45 < pos["y"] < 60
    box = G.tabellino(f, "bbl", ("ratiopharm ulm", "Bamberg Baskets"))
    assert box["casa"]["totali"]["punti"] == 4


def test_cronaca_incompleta_resta_il_tabellino():
    gd, gs, g = _partita_prova(punti=(30, 0))
    f = B.fiba(gd, gs, g)
    assert [e["actionType"] for e in f["pbp"]] == ["game"] and f["tm"]["1"]["shot"] == []
    assert f["tm"]["1"]["score"] == 30


def test_partita_non_finita():
    gd, gs, g = _partita_prova()
    gd["status"], gd["result"] = "LIVE", None
    gs["actions"] = gs["actions"][:6]
    assert not G.finita(B.fiba(gd, gs, g))


def test_registrato():
    G._carica_leghe()
    assert G.CALENDARI["bbl"] is B.calendario and G.SCARICATORI["bbl"] is B.scarica
    assert config.CAMPIONATI_GENIUS["bbl"]["famiglia"] == config.CAMPIONATI_GENIUS["proa"]["famiglia"]


def test_in_campo_a_inizio_periodo():
    az = [_az(1, "TWO_POINT_THROW", pid="100", q=2), _az(2, "SUBSTITUTION", pid="101", assist="105", q=2),
          _az(3, "REBOUND", pid="105", q=2), _az(4, "STEAL", pid="102", q=2)]
    assert B._in_campo_a_inizio_periodo(az, "418")[(2, "1")] == [100, 101, 102]


def test_noti_dall_archivio(tmp_path):
    conn = db.connect(str(tmp_path / "a.sqlite"))
    db.save_calendario(conn, [B.partita(_gara(2006837, 11), "bbl", "x2627")])
    noti = B._noti(conn, "bbl", "x2627")
    assert noti["2006837"]["stato"] == "finished" and noti["2006837"]["squadra_casa"] == "ratiopharm ulm"
    assert B._noti(None, "bbl", "x2627") == {}
    assert isinstance(conn, sqlite3.Connection)
