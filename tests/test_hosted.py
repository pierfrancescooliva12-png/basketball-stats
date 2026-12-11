"""Leghe dalle pagine Genius «hosted» (basket.hosted, ENBL e NBL neozelandese): una fase per pagina, giornata = settimana."""
from test_inghilterra import _partita

from basket import config, hosted, inghilterra
from basket import genius as G

H = "https://hosted.dcd.shared.geniussports.com/ENBL/en/competition/50063"


class _Client:
    def __init__(self, pagine):
        self.pagine, self.chieste = pagine, []

    def get(self, url):
        self.chieste.append(url)
        import requests
        r = requests.Response()
        r.status_code, r._content = 200, self.pagine[url].encode()
        return r


GIRONI = (f'<a href="{H}/schedule?phaseName=Group A&amp;" class = "menuoption ">Group A</a>'
          f'<a href="{H}/schedule?phaseName=Group B&amp;" class = "menuoption currentoption">Group B</a>')
A = _partita(1, "STATUS_COMPLETE", "Donar Groningen", "BK Liepaja", "Oct 6, 2026, 7:30 PM", "90", "80")
B = _partita(2, "STATUS_COMPLETE", "BC CIU", "Pully Lausanne Foxes", "Oct 14, 2026, 6:00 PM", "97", "88")
B2 = _partita(3, "STATUS_SCHEDULED", "SYNTAINICS MBC", "Bristol Flyers", "Dec 16, 2026, 7:00 PM")


def test_fasi():
    assert hosted.fasi(GIRONI + GIRONI) == ["Group A", "Group B"]


def test_calendario_tutti_i_gironi_e_settimane():
    cl = _Client({f"{H}/schedule": GIRONI + B + B2, f"{H}/schedule?phaseName=Group%20A": A,
                  f"{H}/schedule?phaseName=Group%20B": B + B2})
    righe = {r["genius_id"]: r for r in hosted.calendario_enbl(cl, {"codice": "enbl"}, "x2627")}
    assert sorted(righe) == ["1", "2", "3"]
    assert [righe[i]["giornata"] for i in ("1", "2", "3")] == [1, 2, 11]
    assert righe["1"]["lega"] == "enbl" and righe["1"]["url"] == f"{H}/match/1/boxscore"
    assert righe["1"]["loghi"][G.squadra_id("enbl", "BK Liepaja")] == "https://img/1a.png"
    assert hosted.calendario_enbl(cl, {"codice": "enbl"}, "x2526") == []


def test_data_nel_formato_neozelandese():
    assert inghilterra._data_ora("9 Apr 2026, 7:00 pm") == ("2026-04-09", "19:00")
    assert inghilterra._data_ora("Sep 18, 2026, 7:30 PM") == ("2026-09-18", "19:30")
    assert inghilterra._data_ora("9 Apr 2026") == ("2026-04-09", None)


def test_per_settimana():
    r = inghilterra.per_settimana([{"data": "2026-10-13"}, {"data": "2026-10-06"}, {"data": None}])
    assert [x["giornata"] for x in r] == [2, 1, 0]


def test_registrazione():
    G._carica_leghe()
    assert config.CAMPIONATI_GENIUS["enbl"]["calendario"] == "enbl"
    assert G.CALENDARI["enbl"] is hosted.calendario_enbl
    assert G.CALENDARI["nznbl"] is hosted.calendario_nznbl


def test_leghe_extraeuropee_registrate():
    G._carica_leghe()
    for lega in ("lub", "ibl"):
        assert config.CAMPIONATI_GENIUS[lega]["calendario"] == lega
        assert G.CALENDARI[lega] is hosted.CALENDARI[lega]
    assert "bal" not in config.CAMPIONATI_GENIUS and "geo" not in config.CAMPIONATI_GENIUS


def test_svezia_registrata():
    G._carica_leghe()
    assert G.CALENDARI["sbl"] is hosted.CALENDARI["sbl"] and G.CALENDARI["sbld"] is hosted.CALENDARI["sbld"]
    assert config.CAMPIONATI_GENIUS["sbld"]["femminile"] and not config.CAMPIONATI_GENIUS["sbl"].get("femminile")


def test_turni_wbbl():
    W = "https://hosted.dcd.shared.geniussports.com/WBBL/en/competition/49542"
    t = (f'<a href="{W}/schedule?phaseName=Championship&amp;roundNumber=1&amp;">1</a>'
         f'<a href="{W}/schedule?phaseName=Championship&amp;roundNumber=2&amp;">2</a>'
         f'<a href="{W}/schedule?phaseName=Championship&amp;roundNumber=0&amp;">tutti</a>')
    assert hosted.turni(t) == {"phaseName=Championship&roundNumber=1": 1, "phaseName=Championship&roundNumber=2": 2}
    assert hosted.turni(GIRONI) == {}
    assert "wbbl" in hosted.PER_TURNO and "enbl" not in hosted.PER_TURNO


def test_leghe_britanniche_registrate():
    G._carica_leghe()
    for lega in ("wbbl", "nbl1"):
        assert G.CALENDARI[lega] is hosted.CALENDARI[lega]
    assert config.CAMPIONATI_GENIUS["wbbl"]["femminile"] and not config.CAMPIONATI_GENIUS["nbl1"].get("femminile")
