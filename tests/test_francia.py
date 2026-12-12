"""Francia (basket.francia): calendario e partita dal servizio Sportradar della LNB nel formato FIBA."""
from basket import config
from basket import francia as F
from basket import genius as G

CASA, OSP = "e-casa", "e-osp"


def _fixture(fid, giornata, stato="CONFIRMED", punti=("80", "75"), quando="2026-12-05T18:00:00"):
    return {"fixtureId": fid, "round": f"Round: {giornata}", "startTimeLocal": quando, "venue": "Palais",
            "status": {"value": stato},
            "competitors": [{"name": "Saint-Quentin", "isHome": True, "entityId": CASA, "score": punti[0],
                             "logo": "https://x/stq.png"},
                            {"name": "Nanterre", "isHome": False, "entityId": OSP, "score": punti[1],
                             "logo": "https://x/ntr.png"}]}


def test_calendario():
    cal = F.calendario_da_elenco([_fixture("a", 11), _fixture("b", 12, "SCHEDULED", ("", "")),
                                  {"fixtureId": "c", "competitors": []}], "lnb", "x2627")
    assert [g["genius_id"] for g in cal] == ["a", "b"]
    a, b = cal
    assert (a["giornata"], a["data"], a["ora"], a["stato"]) == (11, "2026-12-05", "18:00", "finished")
    assert (a["punti_casa"], a["punti_ospite"], a["palazzetto"]) == (80, 75, "Palais")
    assert a["loghi"][G.squadra_id("lnb", "Nanterre")] == "https://x/ntr.png"
    assert (b["stato"], b["punti_casa"]) == ("ready", None)


def _persona(pid, nome, bib, starter, **s):
    stat = {"minutes": "PT20M30S", "points": 0, "foulsTotal": 0} | s
    return {"personId": pid, "personName": nome, "bib": bib, "starter": starter, "participated": True,
            "position": "G", "statistics": stat}


def _e(tipo, sub, clock, ent, pid=None, ok=None, x=None, y=None, sc=(0, 0)):
    return {"eventType": tipo, "eventSubType": sub, "clock": clock, "entityId": ent, "personId": pid,
            "success": ok, "x": x, "y": y, "scores": {CASA: sc[0], OSP: sc[1]}}


def test_fiba():
    casa = [_persona(f"c{i}", f"Nome Casa{i}", str(i), i <= 5) for i in range(1, 7)]
    casa[0]["statistics"] |= {"points": 3, "pointsThreeMade": 1, "pointsThreeAttempted": 1}
    osp = [_persona(f"o{i}", f"Nome Osp{i}", str(i), True) for i in range(1, 6)]
    osp[0]["statistics"] |= {"points": 2, "pointsTwoMade": 1, "pointsTwoAttempted": 2, "foulsTotal": 1}
    dettaglio = {"fixture": {"status": "CONFIRMED", "competitors": [{"entityId": CASA, "isHome": True},
                                                                     {"entityId": OSP, "isHome": False}]},
                 "statistics": {"data": {"base": {"home": {"persons": [{"rows": casa}]},
                                                  "away": {"persons": [{"rows": osp}]}}}}}
    cronaca = {"periodData": [{"periodId": 1, "teamScore": {CASA: 3, OSP: 2}, "events": [
        _e("3pt", "jumpShot", "PT9M40S", CASA, "c1", True, 10, 30, (3, 0)),
        _e("2pt", "layup", "PT9M20S", OSP, "o1", False, 90, 50, (3, 0)),
        _e("rebound", "offensive", "PT9M18S", OSP, None),
        _e("foul", "personal", "PT9M10S", OSP, "o1"),
        _e("foul", "drawn", "PT9M10S", CASA, "c2"),
        _e("substitution", "out", "PT9M0S", CASA, "c5"),
        _e("substitution", "in", "PT9M0S", CASA, "c6"),
        _e("2pt", "dunk", "PT8M50S", OSP, "o1", True, 92, 48, (3, 2)),
        _e("turnover", "badPass", "PT8M30S", CASA, "c2"),
        _e("timeOut", "full", "PT8M30S", OSP, None),
    ]}]}
    g = G.partita("lnb", "lnb", "x2627", "a", 11, "2026-12-05", "18:00", "Saint-Quentin", "Nanterre")
    f = F.fiba(dettaglio, cronaca, g)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (3, 2)
    assert (f["tm"]["1"]["p1_score"], f["tm"]["2"]["p1_score"]) == (3, 2)
    assert f["tm"]["2"]["tot_sReboundsTeamOffensive"] == 1
    assert f["tm"]["1"]["pl"]["2"]["sFoulsOn"] == 1
    tiri = {(s["x"], s["y"]) for s in f["tm"]["2"]["shot"]}
    assert tiri == {(10.0, 50.0), (8.0, 52.0)}                       # canestro a sinistra, come FIBA
    azioni = [(e["actionType"], e["subType"]) for e in f["pbp"]]
    assert azioni[:2] == [("game", "start"), ("period", "start")]
    assert ("3pt", "jumpshot") in azioni and ("turnover", "badpass") in azioni
    assert azioni[-2:] == [("period", "end"), ("game", "end")]
    assert G.finita(f)
    box = G.tabellino(f, "lnb", ("Saint-Quentin", "Nanterre"))
    assert box["casa"]["totali"]["punti"] == 3 and box["ospite"]["totali"]["punti"] == 2


def test_tempo():
    assert F._sec("PT9M46S") == 586 and F._sec("PT0M0.5S") == 0 and F._sec("PT10M") == 600


def test_registrazione():
    G._carica_leghe()
    assert "lnb" in G.CALENDARI and "lnb" in G.SCARICATORI
    assert config.CAMPIONATI_GENIUS["lnb"]["calendario"] == "lnb"
    # Élite 2: stesso servizio e stessa lega (le squadre promosse o retrocesse restano le stesse)
    assert config.CAMPIONATI_GENIUS["lnb2"]["calendario"] == "lnb" and config.famiglia("lnb2") == "lnb"
    assert F.STAGIONI["lnb2"]["x2627"] and F.PAGINE["lnb2"] == "elite-2"
    g = F.calendario_da_elenco([_fixture("a", 11)], "lnb2", "x2627")[0]
    assert g["campionato"] == "lnb2" and "/elite-2/" in g["url"]


def test_supplementari():
    cronaca = {"periodData": [{"periodId": i, "events": []} for i in (1, 2, 3, 4)]
               + [{"periodId": 11, "isOvertime": True, "events": []}, {"periodId": 12, "events": []}]}
    assert [q for q, _ in F._periodi(cronaca)] == [1, 2, 3, 4, 5, 6]


def test_giocatore_doppio_e_titolari():
    """La fonte registra due volte lo stesso giocatore (stesso numero): resta quello della cronaca,
    e i titolari tornano cinque."""
    casa = [_persona(f"c{i}", f"Nome Casa{i}", str(i), i <= 5) for i in range(1, 6)]
    osp = [_persona(f"o{i}", f"Nome Osp{i}", str(i), True) for i in range(1, 6)]
    osp.append(_persona("o5bis", "Nome Osp5b", "5", True))
    dettaglio = {"fixture": {"status": "CONFIRMED", "competitors": [{"entityId": CASA, "isHome": True},
                                                                     {"entityId": OSP, "isHome": False}]},
                 "statistics": {"data": {"base": {"home": {"persons": [{"rows": casa}]},
                                                  "away": {"persons": [{"rows": osp}]}}}}}
    cronaca = {"periodData": [{"periodId": 1, "events": [
        _e("2pt", "layup", "PT9M0S", OSP, f"o{i}", False, 90, 50) for i in range(1, 6)]}]}
    g = G.partita("lnb", "lnb", "x2627", "a", 1, "2026-12-05", "18:00", "Saint-Quentin", "Nanterre")
    f = F.fiba(dettaglio, cronaca, g)
    assert len(f["tm"]["2"]["pl"]) == 5
    assert sum(x["starter"] for x in f["tm"]["2"]["pl"].values()) == 5


def test_partita_di_oggi_non_finita():
    import pytest
    with pytest.raises(ValueError, match="non ancora finita"):
        F.scarica(None, {"genius_id": "x", "stato": "ready"})


def test_austria_e_finlandia():
    G._carica_leghe()
    assert F._api("atsl").endswith("/embed/260/") and F._api("lnb") == F.API
    assert (F._locale("fikl"), F._locale("lnb")) == ("en", "fr")
    for camp, lega in (("atsl", "aut"), ("atslf", "autf"), ("fikl", "fin"), ("fiklf", "finf")):
        assert config.CAMPIONATI_GENIUS[camp]["calendario"] == "lnb"
        g = F.calendario_da_elenco([_fixture("a", 3)], camp, "x2627")[0]
        assert g["lega"] == lega and g["campionato"] == camp
        assert g["loghi"][G.squadra_id(lega, "Nanterre")] == "https://x/ntr.png"
    assert config.CAMPIONATI_GENIUS["atslf"]["femminile"] and config.CAMPIONATI_GENIUS["fiklf"]["femminile"]


def test_seconde_serie_di_austria_e_finlandia():
    assert F._api("atb2l").endswith("/embed/262/") and F._api("fi1a").endswith("/embed/322/")
    for camp, lega in (("atb2l", "aut"), ("fi1a", "fin")):
        assert config.CAMPIONATI_GENIUS[camp]["calendario"] == "lnb"
        assert F.calendario_da_elenco([_fixture("a", 3)], camp, "x2627")[0]["lega"] == lega
    assert config.famiglia("atb2l") == config.famiglia("atsl")
    assert config.famiglia("fi1a") == config.famiglia("fikl")
    assert "x2627" in F.STAGIONI["fi1a"]                 # la Finlandia sceglie la competizione dalla stagione


def test_bulgaria_montenegro_e_lettonia():
    for camp, sito, lega in (("bgnbl", 311, "bul"), ("mneckl", 326, "mne"), ("lvlbl2", 120, "lva")):
        assert F._api(camp).endswith(f"/embed/{sito}/")
        assert config.CAMPIONATI_GENIUS[camp]["calendario"] == "lnb" and config.famiglia(camp) == lega
        assert "x2627" in F.STAGIONI[camp]
        assert F.calendario_da_elenco([_fixture("a", 3)], camp, "x2627")[0]["lega"] == lega


def test_senza_giornata_si_usa_la_settimana():
    class Risposta:
        def __init__(self, partite):
            self._p = partite

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"fixtures": self._p}}

    class Client:
        def get(self, url):
            giocate = "sub=RESULTS" in url
            x = _fixture("r" if giocate else "f", 0, stato="CONFIRMED" if giocate else "SCHEDULED",
                         quando="2026-10-03T18:00:00" if giocate else "2026-10-24T18:00:00")
            x["round"] = None
            return Risposta([x])

    a, b = sorted(F.calendario(Client(), {"codice": "lvlbl2"}, "x2627"), key=lambda g: g["data"])
    assert (a["giornata"], b["giornata"]) == (1, 4)
