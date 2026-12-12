"""Spagna, campionati FEB (basket.feb): calendario di baloncestoenvivo.feb.es e partita nel formato FIBA."""
from basket import config
from basket import feb as F
from basket import genius as G


def _riga(pid, casa, sid_c, osp, sid_o, risultato):
    return (f'<tr><td class="equipo local"><img src="x"/><a href="https://baloncestoenvivo.feb.es/Equipo.aspx?i={sid_c}">'
            f'{casa}</a></td><td class="resultado"> <a href=\'https://baloncestoenvivo.feb.es/Partido.aspx?p={pid}\'>'
            f'{risultato}</a> </td><td class="equipo visitante"><a href="https://baloncestoenvivo.feb.es/Equipo.aspx?'
            f'i={sid_o}">{osp}</a></td></tr>')


def test_calendario():
    html = ("<h1 class='titulo-modulo'> Jornada 1 03/10/2026 </h1><table><tr><th>Local</th></tr>"
            + _riga(2522775, "AZULMARINO MALLORCA PALMA", 1008705, "VALENCIA B.C.", 1008686, "88-71")
            + "</table><h1> Jornada 30 21/04/2027 </h1><table><tr><th>Local</th></tr>"
            + _riga(2523014, "SPAR GIRONA", 1008963, "CB ATLANTICO", 1008381, "MIÉRCOLES") + "</table>")
    a, b = F.calendario_da_pagina(html, "lfendesa", "x2627")
    assert (a["genius_id"], a["squadra_casa"], a["squadra_ospite"], a["giornata"], a["data"]) == \
        ("2522775", "Azulmarino Mallorca Palma", "Valencia B.C.", 1, "2026-10-03")
    assert (a["stato"], a["punti_casa"], a["punti_ospite"]) == ("finished", 88, 71)
    assert a["loghi"][G.squadra_id("febf", "Valencia B.C.")] == "https://imagenes.feb.es/Imagen.aspx?i=1008686&ti=1"
    assert a["url"] == "https://baloncestoenvivo.feb.es/partido/2522775"
    assert (b["giornata"], b["data"], b["stato"], b["punti_casa"], b["squadra_ospite"]) == \
        (30, "2027-04-21", "ready", None, "CB Atlantico")


def test_campionati_registrati():
    for c in ("primerafeb", "lfendesa", "lfchallenge"):
        assert config.CAMPIONATI_GENIUS[c]["calendario"] == "feb"
        assert c in F.GRUPPI
    assert {"lfendesa", "lfchallenge"} <= config.FEMMINILI
    assert "primerafeb" not in config.CRONACA_DETTAGLIATA


def _p(pid, nome, no, titolare, **st):
    return {"id": str(pid), "name": nome, "no": str(no), "inn": "1" if titolare else "0", "min": "1200", **st}


def _e(num, azione, team=None, pid=None, q="1", tempo="09:00", lic=None, **extra):
    return {"num": str(num), "action": azione, "team": team, "idTeam": {"1": "10", "2": "20"}.get(team),
            "idPlayer": str(pid) if pid else None, "idLicense": lic, "quarter": q, "time": tempo,
            "text": extra.pop("text", ""), "deleted": None, "Position": extra.pop("Position", ""), **extra}


def test_fiba():
    casa = [_p(100 + i, f"A. CASA{i}", i, True) for i in range(5)]
    casa[0] |= {"pts": "3", "p3m": "1", "p3a": "1"}
    osp = [_p(200 + i, f"B. OSPITE{i}", i, i < 5) for i in range(6)]
    osp[0] |= {"pts": "2", "p2m": "1", "p2a": "2"}
    box = {"HEADER": {"status": "3", "QUARTERS": {"QUARTER": [{"n": "1", "scoreA": "3", "scoreB": "2"}]}},
           "BOXSCORE": {"TEAM": [{"TOTAL": {"id": "10", "pts": "3"}, "PLAYER": casa},
                                 {"TOTAL": {"id": "20", "pts": "2"}, "PLAYER": osp}]}}
    cronaca = [
        _e(1, "period", text="Comienzo del Cuarto 1", tempo="10:00"),
        _e(2, "shoot", "2", 200, lic="L200", logParam4="0", logParam6="2", Position="12.9|50.1", tempo="09:40"),
        _e(3, "rebound", "2", 201, lic="L201", tempo="09:38"),                        # offensivo
        _e(4, "shoot", "2", 200, logParam4="1", logParam6="2", Position="88|40", scoreA="0", scoreB="2",
           tempo="09:35"),
        _e(5, "shoot", "1", 100, lic="L100", logParam4="1", logParam6="3", Position="70|20", scoreA="3",
           scoreB="2", tempo="09:10"),
        _e(6, "assist", "1", 101),
        _e(7, "foul", "2", 202, logParam3="1", logParam4="L100", tempo="08:00"),
        _e(8, "subst", "2", 205, text="Sustitución (Entra a pista)", tempo="08:00"),
        _e(9, "subst", "2", 204, text="Sustitución (Sale de pista)", tempo="08:00"),
        _e(10, "lose", "1", None, tempo="07:00"),
        _e(11, "period", text="Fin del Cuarto 1", tempo="00:00"),
    ]
    f = F.fiba(box, cronaca, {"squadra_casa": "Casa", "squadra_ospite": "Ospite"})
    assert set(f["tm"]["1"]["pl"]) == {str(100 + i) for i in range(5)}
    p = f["tm"]["1"]["pl"]["100"]
    assert (p["firstName"], p["familyName"], p["starter"], p["sMinutes"]) == ("A.", "Casa0", 1, "20:00")
    assert p["photoS"] == "https://imagenes.feb.es/foto.aspx?c=100"
    assert f["tm"]["2"]["pl"]["205"]["starter"] == 0
    assert (f["tm"]["1"]["p1_score"], f["tm"]["2"]["p1_score"]) == (3, 2)
    tipi = [(e["actionType"], e["subType"]) for e in f["pbp"]]
    assert tipi[:3] == [("game", "start"), ("period", "start"), ("2pt", "")]
    assert ("rebound", "offensive") in tipi
    assert ("foulon", "") in tipi and ("substitution", "in") in tipi
    assert tipi[-2:] == [("period", "end"), ("game", "end")]
    assert f["tm"]["1"]["tot_sTurnoversTeam"] == 1
    tre = next(e for e in f["pbp"] if e["actionType"] == "3pt")
    assert (tre["s1"], tre["s2"], tre["gt"], tre["success"]) == (3, 2, "09:10", 1)
    # tiri con la posizione: canestro a sinistra, come nel file FIBA
    xs = [(s["x"], s["y"]) for s in f["tm"]["2"]["shot"]]
    assert xs == [(12.9, 50.1), (12.0, 60.0)]
    assert f["tm"]["1"]["shot"] == [{"actionNumber": tre["actionNumber"], "x": 30.0, "y": 80.0}]
    subito = next(e for e in f["pbp"] if e["actionType"] == "foulon")
    assert (subito["tno"], subito["pno"]) == (1, 100)


def test_nomi():
    assert F.nome_squadra("BAXI FERROL") == "Baxi Ferrol"
    assert F.nome_squadra("CB ATLANTICO") == "CB Atlantico"
    assert F._giocatore("M. BOTA GARCIA") == ("M.", "Bota Garcia")
    assert F.data_partita("09-12-2026 - 19:00") == "2026-12-09"



def test_squadre_femminili_separate_dalle_maschili():
    """Movistar Estudiantes gioca sia la Primera FEB sia la Liga Femenina: due squadre diverse."""
    html = ("<h1> Jornada 1 04/10/2026 </h1><table><tr><th>Local</th></tr>"
            + _riga(10, "MOVISTAR ESTUDIANTES", 1, "HLA ALICANTE", 2, "80-70") + "</table>")
    (m,) = F.calendario_da_pagina(html, "primerafeb", "x2627")
    (f,) = F.calendario_da_pagina(html, "lfendesa", "x2627")
    assert m["squadra_casa_id"] != f["squadra_casa_id"]
    assert (m["lega"], f["lega"]) == ("feb", "febf")


def _pagina_gironi(mostrato):
    opzioni = "".join(f'<option {"selected=\"selected\" " if lettera == mostrato else ""}value="{v}">Liga Regular '
                      f'&quot;{lettera}&quot;</option>' for lettera, v in (("A", "91"), ("B", "92")))
    return ('<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="abc&amp;d" />'
            '<select name="_ctl0:MainContentPlaceHolderMaster:gruposDropDownList" id="g">'
            f'{opzioni}<option value="93">Copa</option></select>')


def test_gironi_della_segunda_feb():
    gironi = F.gironi_della_pagina(_pagina_gironi("A"))
    assert gironi == {"A": ("91", True), "B": ("92", False)}          # le coppe restano fuori
    campi = F.modulo_girone(_pagina_gironi("A"), "92", 2026)
    assert campi["__VIEWSTATE"] == "abc&d"
    assert campi["__EVENTTARGET"] == "_ctl0$MainContentPlaceHolderMaster$gruposDropDownList"
    assert campi["_ctl0:MainContentPlaceHolderMaster:gruposDropDownList"] == "92"
    assert campi["_ctl0:MainContentPlaceHolderMaster:temporadasDropDownList"] == "2026"


def test_calendario_del_secondo_girone():
    class Risposta:
        def __init__(self, testo):
            self.content = testo.encode()

        def raise_for_status(self):
            pass

    class Client:
        def __init__(self):
            self.inviati = []

        def get(self, url):
            return Risposta(_pagina_gironi("A"))

        def post_form(self, url, campi):
            self.inviati.append(campi)
            return Risposta(_pagina_gironi("B") + "<h1> Jornada 2 10/10/2026 </h1><table><tr><th>Local</th></tr>"
                            + _riga(7, "C.B. PRAT", 1, "AMICS CASTELLO", 2, "70-60") + "</table>")

    c = Client()
    assert F.calendario(c, {"codice": "segundafeb_oeste"}, "x2627") == []      # girone A: la pagina aperta
    assert not c.inviati
    (g,) = F.calendario(c, {"codice": "segundafeb_este"}, "x2627")
    assert c.inviati[0]["_ctl0:MainContentPlaceHolderMaster:gruposDropDownList"] == "92"
    assert (g["campionato"], g["giornata"], g["punti_casa"]) == ("segundafeb_este", 2, 70)
    for camp in ("segundafeb_oeste", "segundafeb_este"):
        assert config.CAMPIONATI_GENIUS[camp]["calendario"] == "feb"
        assert config.categoria(camp) == "Segunda FEB (Spagna)"
        assert config.famiglia(camp) == "esp"


def test_seconda_squadra_con_lo_stesso_nome_ha_un_altro_codice():
    html = ("<h1> Jornada 1 03/10/2026 </h1><table><tr><th>Local</th></tr>"
            + _riga(1, "MOVISTAR ESTUDIANTES", 5, "C.B. GETAFE", 6, "80-70") + "</table>")
    prima = F.calendario_da_pagina(html, "primerafeb", "x2627")[0]
    seconda = F.calendario_da_pagina(html, "segundafeb_oeste", "x2627")[0]
    assert prima["squadra_casa"] == seconda["squadra_casa"] == "Movistar Estudiantes"
    assert prima["squadra_casa_id"] != seconda["squadra_casa_id"]
    assert seconda["squadra_casa_id"] == F.calendario_da_pagina(html, "segundafeb_este", "x2627")[0]["squadra_casa_id"]
