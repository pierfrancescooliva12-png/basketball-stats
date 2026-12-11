"""Germania, ProA (basket.proa): calendario dalla pagina «Spielplan», partita dal live della lega."""
from basket import config
from basket import genius as G
from basket import proa as P

_PAGINA = """
<h3 class="slide-entry-title entry-title" itemprop="headline">Spieltag 1</h3>
<table>
<tr class="myteam-table myteam-421 myteam-435">
<td><span class="responsive-table-tag">Datum </span>25.09.2026</td>
<td><span class="responsive-table-tag">Uhrzeit </span>20:00 Uhr</td>
<td><span class="responsive-table-tag">Heim </span>GIESSEN 46ers</td>
<td><span class="responsive-table-tag">Gast </span>Artland Dragons</td>
<td><span class="responsive-table-tag">Ergebnis </span><a href="http://live.2basketballbundesliga.de/g/2005820?s=boxscore">91:87</a></td>
</tr>
</table>
<h3 class="slide-entry-title entry-title" itemprop="headline">Spieltag 15</h3>
<table>
<tr class="myteam-table myteam-435 myteam-421">
<td>22.12.2026</td><td>19:00 Uhr</td><td>Artland Dragons</td><td>GIESSEN 46ers</td><td>--:--</td>
</tr>
</table>
<h3 class="slide-entry-title entry-title" itemprop="headline">BBL-Pokal 1. Pokalrunde</h3>
<table>
<tr class="myteam-table myteam-421 myteam-1">
<td>10.09.2026</td><td>18:30 Uhr</td><td>GIESSEN 46ers</td><td>ALBA BERLIN</td>
<td><a href="http://live.2basketballbundesliga.de/g/2006720?s=boxscore">86:93</a></td>
</tr>
</table>
"""


def test_calendario():
    cal = P.calendario_da_pagina(_PAGINA, "proa", "x2627")
    assert len(cal) == 2                                             # la coppa non entra
    a, b = cal
    assert (a["data"], a["ora"], a["giornata"], a["stato"], a["punti_casa"], a["punti_ospite"]) == \
        ("2026-09-25", "20:00", 1, "finished", 91, 87)
    assert a["genius_id"] == "421-435-1" and a["live"] == "2005820"
    assert a["loghi"][G.squadra_id("proa", "GIESSEN 46ers")] == \
        "https://api.2basketballbundesliga.de/pics2/2026_2027/lo/421"
    assert (b["stato"], b["live"], b["punti_casa"], b["giornata"]) == ("ready", None, None, 15)
    assert b["genius_id"] == "435-421-1"


def _box(team, pid, num, pts, ft, p2, p3, reb, ast, sec, dreb, oreb):
    return [4, 1, team, pid, 0, num, pts, ft[0], ft[1], 0, p2[0], p2[1], 0, p3[0], p3[1], 0, 1, reb, ast,
            0, 1, 2, 0, 0, sec, 0, dreb, oreb]


def _azione(n, q, team, p1, p2, sec, tipo, sub=0, extra=0, tiro=0, esito=0, x=0, y=0, ris=(0, 0)):
    return [1, n, q, team, p1, p2, sec, 0, 0, tipo, sub, extra, tiro, esito, ris[0], ris[1], x, y]


def test_partita_nel_formato_fiba():
    init = {"player": {"11": {"name": "Max Mustermann", "sname": "Mustermann", "num": "7"},
                       "22": {"name": "John Doe", "sname": "Doe", "num": "5"},
                       "23": {"name": "Jim Roe", "sname": "Roe", "num": "9"}}}
    msg = [
        [7, 1, 1, 11, 0, 0, 0, 0], [7, 1, 2, 22, 0, 0, 0, 0],
        [3, 1, 1, 600, 0, 0, 0],
        _azione(2, 1, 1, 11, 0, 588, 3, 7, tiro=52, esito=1, x=140, y=40, ris=(2, 0)),     # appoggio segnato
        _azione(3, 1, 2, 22, 23, 560, 4, 6, tiro=51, esito=1, x=270, y=34, ris=(2, 3)),    # tripla con assist
        _azione(4, 1, 1, 11, 0, 540, 5, 1),                                    # fallo in attacco
        _azione(5, 1, 2, 22, 0, 530, 5, 7, extra=2),                           # fallo con 2 liberi
        _azione(6, 1, 1, 11, 0, 530, 6),                                       # fallo subito
        _azione(7, 1, 1, 11, 0, 530, 2, 8, esito=1, ris=(3, 3)),                           # libero segnato
        _azione(8, 1, 1, 11, 0, 530, 2, 9, esito=0),                           # libero sbagliato
        _azione(9, 1, 2, 0, 0, 525, 8, 0),                                     # rimbalzo di squadra
        _azione(10, 1, 2, 22, 23, 500, 13),                                    # cambio: esce 22, entra 23
        _azione(11, 1, 1, 0, 0, 480, 15, 18),                                  # 24 secondi
        [3, 2, 1, 0, 1, 3, 3],
        [3, 3, 5, 300, 0, 0, 0],
        _azione(12, 5, 2, 23, 0, 100, 2, 8, esito=1, ris=(3, 4)),
        _azione(13, 5, 2, 23, 0, 90, 3, 7, tiro=52, esito=1),                  # canestro annullato
        _azione(14, 5, 2, 23, 0, 80, 3, 7, tiro=53, esito=1),                  # schiacciata senza punteggio
        [3, 4, 5, 0, 2, 0, 3],
        _box(1, 11, 7, 3, (1, 2), (1, 1), (0, 0), 0, 0, 1500, 0, 0),
        _box(2, 22, 5, 3, (0, 0), (0, 0), (1, 1), 0, 0, 1200, 0, 0),
        _box(2, 23, 9, 1, (1, 1), (0, 0), (0, 0), 0, 1, 900, 0, 0),
    ]
    g = {"squadra_casa": "GIESSEN 46ers", "squadra_ospite": "Artland Dragons", "stagione": "x2627",
         "punti_casa": 3, "punti_ospite": 6}
    f = P.fiba(init, msg, g)
    assert G.finita(f)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (3, 6)
    pl = f["tm"]["1"]["pl"]["11"]
    assert (pl["firstName"], pl["familyName"], pl["starter"], pl["sMinutes"], pl["sFoulsOn"]) == \
        ("Max", "Mustermann", 1, "25:00", 1)
    assert pl["photoS"] == "https://api.2basketballbundesliga.de/pics2/2026_2027/pl/11"
    assert f["tm"]["2"]["pl"]["22"]["starter"] == 1
    tipi = [(e["actionType"], e["subType"], e["tno"], e["pno"]) for e in f["pbp"]]
    assert ("2pt", "layup", 1, 11) in tipi and ("3pt", "jumpshot", 2, 22) in tipi
    assert ("assist", "", 2, 23) in tipi
    assert ("foul", "offensive", 1, 11) in tipi and ("turnover", "offensive", 1, 11) in tipi
    assert ("foulon", "", 1, 11) in tipi and ("turnover", "24sec", 1, 0) in tipi
    assert ("substitution", "out", 2, 22) in tipi and ("substitution", "in", 2, 23) in tipi
    assert f["tm"]["2"]["tot_sReboundsTeamDefensive"] == 1 and f["tm"]["1"]["tot_sTurnoversTeam"] == 1
    fallo = next(e for e in f["pbp"] if e["actionType"] == "foul" and e["tno"] == 2)
    assert fallo["qualifier"] == ["shooting"]
    tripla = next(e for e in f["pbp"] if e["actionType"] == "3pt")
    assert tripla["gt"] == "09:20" and tripla["s2"] == 3
    ot = next(e for e in f["pbp"] if e["actionType"] == "freethrow" and e["tno"] == 2)
    assert (ot["period"], ot["periodType"]) == (1, "OVERTIME")
    # il canestro è a sinistra, a metà della larghezza; l'angolo da tre è vicino alla linea laterale
    s1, s2 = f["tm"]["1"]["shot"][0], f["tm"]["2"]["shot"][0]
    assert (round(s1["x"], 1), s1["y"]) == (5.6, 50.0)
    assert s2["y"] > 95 and s2["x"] < 10
    assert (f["tm"]["1"]["p1_score"], f["tm"]["2"]["p1_score"], f["tm"]["2"]["p5_score"]) == (3, 3, 3)


def test_messaggi():
    testo = '42[7,[20]]\x1e42[7,[1,2,1,1,0,0,600]]\x1e42[7,[0,5,1,590,2,0]]'
    assert P.messaggi(testo) == [[20], [1, 2, 1, 1, 0, 0, 600], [0, 5, 1, 590, 2, 0]]


def test_registrato():
    G._carica_leghe()
    assert config.CAMPIONATI_GENIUS["proa"]["calendario"] == "proa"
    assert "proa" in G.CALENDARI and "proa" in G.SCARICATORI


def test_in_campo_a_inizio_periodo():
    # nel 2° periodo: 1 e 2 fanno un'azione, 3 esce prima di entrare, 9 entra per primo
    msg = [_azione(1, 2, 1, 1, 0, 590, 7), _azione(2, 2, 1, 3, 9, 580, 13), _azione(3, 2, 1, 2, 0, 570, 9),
           _azione(4, 2, 1, 9, 0, 560, 3, 7, esito=0)]
    assert P._in_campo_a_inizio_periodo(msg) == {(2, "1"): [1, 3, 2]}
    assert P._entrati(msg, 2, "1") == {9}


def test_cronaca_incompleta_resta_il_tabellino():
    # il live non ha il primo periodo: la cronaca si scarta, punteggio e parziali sono quelli ufficiali
    msg = [[3, 1, 2, 600, 0, 0, 0], _azione(2, 2, 1, 11, 0, 500, 3, 7, tiro=52, esito=1, x=140, y=40, ris=(12, 0)),
           [3, 3, 2, 0, 1, 2, 0], [3, 4, 4, 0, 2, 0, 0], [0, 5, 4, 0, 12, 0],
           _box(1, 11, 7, 12, (0, 0), (6, 6), (0, 0), 0, 0, 2400, 0, 0)]
    f = P.fiba({"player": {}}, msg, {"squadra_casa": "A", "squadra_ospite": "B", "stagione": "x2627"})
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (12, 0)
    assert [e["actionType"] for e in f["pbp"]] == ["game"] and G.finita(f)
    assert f["tm"]["1"]["shot"] == [] and f["tm"]["1"]["p2_score"] == 2


_PROB = """
<h3 class="av-special-heading-tag">ProB Nord</h3>
<h3 class="slide-entry-title entry-title" itemprop="headline">Spieltag 1</h3>
<table><tr class="myteam-table myteam-501 myteam-502">
<td>26.09.2026</td><td>19:30 Uhr</td><td>Uni Baskets Münster</td><td>SC Rist Wedel</td>
<td><a href="http://live.2basketballbundesliga.de/g/2007001?s=boxscore">71:49</a></td></tr></table>
<h3 class="av-special-heading-tag">ProB Süd</h3>
<h3 class="slide-entry-title entry-title" itemprop="headline">Spieltag 1</h3>
<table><tr class="myteam-table myteam-601 myteam-602">
<td>26.09.2026</td><td>19:30 Uhr</td><td>Dresden Titans</td><td>BBC Coburg</td><td>--:--</td></tr></table>
"""


def test_prob_gironi_separati():
    nord = P.calendario_da_pagina(P.girone(_PROB, "ProB Nord"), "prob_nord", "x2627", lega="prob")
    sud = P.calendario_da_pagina(P.girone(_PROB, "ProB Süd"), "prob_sued", "x2627", lega="prob")
    assert [(p["squadra_casa"], p["stato"]) for p in nord] == [("Uni Baskets Münster", "finished")]
    assert [(p["squadra_casa"], p["campionato"]) for p in sud] == [("Dresden Titans", "prob_sued")]
    assert P.girone(_PROB, "ProA") == ""


def test_prob_registrato():
    G._carica_leghe()
    for c in ("prob_nord", "prob_sued"):
        assert config.CAMPIONATI_GENIUS[c]["calendario"] == "prob"
    assert G.CALENDARI["prob"] is P.calendario_prob and "prob" in G.SCARICATORI


def test_giocatore_senza_nome():
    # il live non ha il nome: il giocatore ha un nome provvisorio e un identificativo suo
    init = {"player": {"11": {"name": "", "sname": "", "num": "7"}, "12": {"name": "", "sname": "", "num": ""}}}
    msg = [_box(1, 11, 7, 0, (0, 0), (0, 0), (0, 0), 0, 0, 600, 0, 0),
           _box(1, 12, 0, 0, (0, 0), (0, 0), (0, 0), 0, 0, 600, 0, 0)]
    g = {"squadra_casa": "A", "squadra_ospite": "B", "stagione": "x2627", "lega": "prob"}
    pl = P.fiba(init, msg, g)["tm"]["1"]["pl"]
    assert pl["11"]["familyName"] == "#7" and pl["12"]["familyName"] == "#12"
    assert pl["11"]["assistId"] != pl["12"]["assistId"]
