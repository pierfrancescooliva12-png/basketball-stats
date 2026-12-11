"""Spagna (basket.spagna): calendario e partita ACB dalle pagine Next.js di acb.com nel formato FIBA."""
import json

from basket import config
from basket import genius as G
from basket import spagna as S


def _pagina(oggetto) -> str:
    """Una pagina Next.js con l'oggetto nei dati, spezzato in due pezzi come fa il sito."""
    testo = '0:["x"]\n4f:' + json.dumps(oggetto, separators=(",", ":"))
    meta = len(testo) // 2
    return "".join(f'<script>self.__next_f.push([1,{json.dumps(p)}])</script>' for p in (testo[:meta], testo[meta:]))


def _squadra(i, nome):
    return {"id": 4400 + i, "fullName": nome, "shortName": nome, "logo": f"https://static.acb.com/{i}.png"}


def test_calendario():
    dati = {"nav": {"teams": ["menu"]},
            "props": {"data": {
                "teams": [_squadra(0, "Real Madrid"), _squadra(1, "Barça"), _squadra(2, "Unicaja")],
                "rounds": [{"id": 1, "roundNumber": 3, "matches": [
                    {"id": 105400, "homeTeam": "$4f:props:data:teams:1", "awayTeam": "$4f:props:data:teams:0",
                     "homeTeamScore": 88, "awayTeamScore": 91, "startDateTime": "2026-10-11T16:30:00Z",
                     "matchStatus": "FINALIZED", "seasonStartYear": 2026},
                    {"id": 105401, "homeTeam": "$4f:props:data:teams:2", "awayTeam": "$4f:props:data:teams:1",
                     "homeTeamScore": None, "awayTeamScore": None, "startDateTime": "2026-12-20T11:00:00Z",
                     "matchStatus": "NOT_STARTED", "seasonStartYear": 2026},
                    {"id": 105402, "homeTeam": "$4f:props:data:teams:0", "awayTeam": "$4f:props:data:teams:2",
                     "homeTeamScore": None, "awayTeamScore": None, "startDateTime": None,
                     "matchStatus": "UNSCHEDULED", "seasonStartYear": 2026}]}]}}}
    testo = S.dati_pagina(_pagina(dati))
    a, b, c = S.calendario_da_pagina(testo, "acb", "x2627")
    assert (a["genius_id"], a["squadra_casa"], a["squadra_ospite"], a["giornata"]) == ("105400", "Barça", "Real Madrid", 3)
    assert (a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == ("2026-10-11", "18:30", "finished", 88, 91)
    assert a["loghi"][G.squadra_id("acb", "Real Madrid")] == "https://static.acb.com/0.png"
    assert a["url"] == "https://live.acb.com/partidos/105400/estadisticas"
    assert (b["data"], b["ora"], b["stato"], b["punti_casa"]) == ("2026-12-20", "12:00", "ready", None)
    assert (c["data"], c["stato"]) == (None, "postponed")
    # la pagina di un'altra stagione non dà partite
    assert S.calendario_da_pagina(testo, "acb", "x2526") == []


def _giocatore(pid, nome, cognome, titolare, punti=0, **extra):
    return {"player": {"id": pid, "firstName": nome, "lastName": cognome, "shirtNumber": str(pid % 100),
                       "headshotImageUrl": f"https://static.acb.com/f{pid}.jpg"},
            "playTime": "20:00", "isStarted": titolare, "points": punti, **extra}


def _azione(order, tipo, local=None, pid=None, q=1, minuto=10, secondo=0, casa=0, ospiti=0):
    return {"order": order, "playType": tipo, "quarter": q, "minute": minuto, "second": secondo, "local": local,
            "playerLicenseId": pid, "scoreHome": casa, "scoreAway": ospiti}


def test_fiba():
    casa = [_giocatore(100 + i, "Nome", f"Casa{i}", True) for i in range(5)]
    casa[0] |= {"points": 3, "threePointersMade": 1, "threePointersAttempted": 1}
    osp = [_giocatore(200 + i, "Nome", f"Ospite{i}", i < 5) for i in range(6)]
    osp[0] |= {"points": 2, "twoPointersMade": 1, "twoPointersAttempted": 1}
    stat = {"matchFinished": True, "teamBoxscores": [
        {"statsByPeriods": [{"quarter": 0, "stats": {"players": casa, "total": {"points": 3}}},
                            {"quarter": 1, "stats": {"players": casa, "total": {"points": 3}}}]},
        {"statsByPeriods": [{"quarter": 0, "stats": {"players": osp, "total": {"points": 2}}},
                            {"quarter": 1, "stats": {"players": osp, "total": {"points": 2}}}]}]}
    azioni = [  # in ordine inverso, come nella pagina
        _azione(900, 123, q=4, minuto=0),
        _azione(800, 116, q=1, minuto=0),
        _azione(700, 112, False, 205, minuto=7), _azione(690, 115, False, 204, minuto=7),
        _azione(680, 113, True, minuto=7),
        _azione(600, 100, False, 200, minuto=7, secondo=50, casa=3, ospiti=2),
        _azione(550, 106, True, minuto=8), _azione(540, 104, False, minuto=8, secondo=30),
        _azione(500, 109, True, 103, minuto=8, secondo=40), _azione(510, 106, True, 103, minuto=8, secondo=40),
        _azione(400, 97, False, 201, minuto=9), _azione(410, 104, True, 102, minuto=8, secondo=58),
        _azione(300, 94, True, 100, minuto=9, secondo=20, casa=3), _azione(310, 107, True, 101, minuto=9, secondo=20),
        _azione(200, 121, q=1), _azione(100, 599, True, 100), _azione(90, 178, True, 100),
    ]
    g = G.partita("acb", "acb", "x2627", "105400", 3, "2026-10-11", "18:30", "Barça", "Real Madrid")
    f = S.fiba(stat, azioni, g)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"], f["tm"]["1"]["p1_score"]) == (3, 2, 3)
    pl = f["tm"]["1"]["pl"]["100"]
    assert (pl["familyName"], pl["starter"], pl["sThreePointersMade"], pl["photoS"]) == \
        ("Casa0", 1, 1, "https://static.acb.com/f100.jpg")
    assert f["tm"]["2"]["pl"]["205"]["starter"] == 0
    # omonimi in squadre diverse: codici diversi, dalla licenza della lega
    assert pl["assistId"] == G.giocatore_id("acb", "", "#100") != f["tm"]["2"]["pl"]["200"]["assistId"]
    az = [(e["actionType"], e["subType"], e["tno"], e["gt"]) for e in f["pbp"]]
    assert az[:3] == [("game", "start", 0, "10:00"), ("period", "start", 0, "10:00"), ("3pt", "", 1, "09:20")]
    tiro = f["pbp"][2]
    assert (tiro["success"], tiro["s1"], tiro["pno"]) == (1, 3, 100)
    assert ("assist", "", 1, "09:20") in az and ("2pt", "", 2, "09:00") in az
    assert ("foul", "offensive", 1, "08:40") in az and ("turnover", "offensive", 1, "08:40") in az
    assert f["tm"]["2"]["tot_sReboundsTeamDefensive"] == 1 and f["tm"]["1"]["tot_sTurnoversTeam"] == 1
    sch = next(e for e in f["pbp"] if e["subType"] == "dunk")
    assert (sch["tno"], sch["success"], sch["s2"]) == (2, 1, 2)
    assert ("timeout", "full", 1, "07:00") in az
    assert ("substitution", "in", 2, "07:00") in az and ("substitution", "out", 2, "07:00") in az
    assert az[-2:] == [("period", "end", 0, "00:00"), ("game", "end", 0, "00:00")]
    assert G.finita(f)
    box = G.tabellino(f, "acb", ("Barça", "Real Madrid"))
    assert (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]) == (3, 2)


def test_valore():
    testo = '{"teams":["a"],"x":{"teams":[{"fullName":"Real Madrid"}]}}'
    assert S._valore(testo, "teams") == ["a"]
    assert S._valore(testo, "teams", S._elenco_di("fullName")) == [{"fullName": "Real Madrid"}]
    assert S._valore(testo, "rounds") is None


def test_registrazione():
    G._carica_leghe()
    assert "acb" in G.CALENDARI and "acb" in G.SCARICATORI
    assert config.CAMPIONATI_GENIUS["acb"]["dettagliata"] is False and config.famiglia("acb") == "esp"
    assert "acb" not in config.FEMMINILI


def test_scarica_partita_di_oggi(monkeypatch):
    import pytest
    monkeypatch.setattr(S, "_pagina", lambda *a, **k: {"matchFinished": False, "teamBoxscores": []})
    g = G.partita("acb", "acb", "x2627", "105472", 11, "2026-12-11", "20:00", "Barça", "Real Madrid")
    with pytest.raises(ValueError, match="non ancora finita"):
        S.scarica(None, g)
    assert S.scarica(None, g | {"stato": "finished"}) is None
