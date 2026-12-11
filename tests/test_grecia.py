"""Grecia (basket.grecia): calendario da esake.gr e partita dai widget Basket Hotel nel formato FIBA."""
from basket import config
from basket import genius as G
from basket import grecia as GR


def test_traslittera():
    assert GR.traslittera("ΑΡΗΣ") == "Aris"
    assert GR.traslittera("ΠΑΝΑΘΗΝΑΪΚΟΣ AKTOR") == "Panathinaikos Aktor"
    assert GR.traslittera("ΔΟΞΑ ΛΕΥΚΑΔΑΣ") == "Doxa Lefkadas"
    assert GR.traslittera("VIKOS ΦALCONS") == "Vikos Falcons"
    assert GR.traslittera("ΠΑΟΚ") == "PAOK"


def _partita(gid, casa, osp, ris, quando="Σαβ 5 Δεκ - 17:30", giornata="09η Αγωνιστική"):
    return (f'<div class="esake-program-game"> <h5>{giornata}</h5>'
            f'<div class="esake-program-game-info one-col"><img src="/skn/clock.svg">{quando}</div>'
            f'<div class="esake-program-game-info one-col"><img src="/skn/pointer.svg">ΑΛΕΞΑΝΔΡΕΙΟ</div>'
            f'<a href="/el/action/EsakegameView?idgame={gid}&mode=3">x</a>'
            '<div class="esake-program-game-final-score row equal">'
            f'<div class="col-lg-5 text-right"><span>{casa}</span><img src="/dat/esaketeam/1/a.png"></div>'
            f'<div class="col-lg-2 text-center"><span>{ris}</span></div>'
            f'<div class="col-lg-5 text-left"><img src="/dat/esaketeam/2/b.png"><span>{osp}</span></div>'
            '</div></div></div><div class="esake-program-game-hidden-row"></div></div>')


def test_calendario():
    html = (_partita("09785B6D", "ΑΡΗΣ", "VIKOS<br/>ΦALCONS", "88&nbsp;-&nbsp;71")
            + _partita("0105F623", "ΠΑΟΚ", "ΑΕΚ", "-", "Σαβ 9 Ιαν - 16:00", "10η Αγωνιστική"))
    a, b = GR.calendario_da_pagina(html, "gbl", "x2627", 2026)
    assert (a["genius_id"], a["giornata"], a["data"], a["ora"]) == ("09785B6D", 9, "2026-12-05", "17:30")
    assert (a["squadra_casa"], a["squadra_ospite"], a["punti_casa"], a["punti_ospite"]) == ("Aris", "Vikos Falcons", 88, 71)
    assert a["stato"] == "finished" and a["palazzetto"] == "Alexandreio"
    assert a["loghi"][G.squadra_id("gbl", "Aris")] == "https://www.esake.gr/dat/esaketeam/1/a.png"
    assert (b["stato"], b["data"], b["giornata"], b["punti_casa"]) == ("ready", "2027-01-09", 10, None)


def _riga_box(num, nome, minuti, p2="", p3="", tl="", o="", d="", t="", ass="", pf="", rv="", to="", st="",
              bs="", bsa="", punti=""):
    celle = [num, nome, minuti, p2, "", p3, "", "", "", tl, "", o, d, t, ass, pf, rv, to, st, bs, bsa, "", "", punti]
    return '<tr class="row1">' + "".join(f"<td>{c}</td>" for c in celle) + "</tr>"


def _tabella(righe, team=("1", "0", "1", "2")):
    o, d, t, perse = team
    riga_team = "<tr><td colspan=2>Team</td>" + "<td></td>" * 9 + f"<td>{o}</td><td>{d}</td><td>{t}</td>" \
        + "<td></td><td></td><td></td>" + f"<td>{perse}</td>" + "<td></td>" * 6 + "</tr>"
    return "<table>" + "".join(righe) + riga_team + "</table>"


def _box():
    casa = [_riga_box(str(i), f"*Nome CASA{i}", "20:00") for i in range(1, 6)]
    casa[0] = _riga_box("1", "*Elijah MITROU-LONG", "20:00", p3="1/1", punti="3")
    casa.append(_riga_box("6", "Eric-Michael LIDDELL JR", "00:00"))
    osp = [_riga_box(str(i), f"*Nome OSP{i}", "20:00") for i in range(1, 6)]
    osp[0] = _riga_box("1", "*Nome OSP1", "20:00", p2="1/2", punti="2")
    return GR.tabellini(_tabella(casa) + _tabella(osp, ("0", "0", "0", "0")))


def _cronaca(righe):
    out = []
    for tempo, punteggio, lato, testo in righe:
        celle = f'<td colspan="2">{testo}</td>' if not lato else (
            f"<td>{testo}</td><td>&nbsp;</td>" if lato == "1" else f"<td>&nbsp;</td><td>{testo}</td>")
        out.append(f'<tr class="row1"><td class="first">{tempo}</td><td>{punteggio or "&nbsp;"}</td>{celle}</tr>')
    return GR.righe_cronaca("<table>" + "".join(out) + "</table>")


def test_tabellino():
    casa, _osp = _box()
    assert len(casa["giocatori"]) == 6 and casa["rimb_off"] == 1 and casa["perse"] == 2
    g1 = casa["giocatori"]["1"]
    assert (g1["firstName"], g1["familyName"], g1["starter"], g1["sThreePointersMade"]) == ("Elijah", "Mitrou-Long", 1, 1)
    assert casa["giocatori"]["6"]["familyName"] == "Liddell Jr" and casa["giocatori"]["6"]["starter"] == 0


def test_fiba():
    cronaca = _cronaca([
        ("00:00", "", "1", "<b>(1) Elijah MITROU-LONG</b> entered the court"),
        ("00:00", "", "", "<b>Start of game</b>"),
        ("00:00", "", "", "<b>Start of quarter 1</b>"),
        ("00:38", "3:0", "1", "<b>(1) Elijah MITROU-LONG</b> <b>performed a 3 points jump shot</b>"),
        ("00:38", "", "1", "<b>(2) Nome CASA2</b> made an <b>assist</b>"),
        ("01:10", "", "2", "<b>(1) Nome OSP1</b> <b>missed a 2 points lay-up</b>"),
        ("01:12", "", "1", "<b>(3) Nome CASA3</b> made a <b>defensive rebound</b>"),
        ("01:20", "", "1", "<b>(3) Nome CASA3</b> commited a personal foul on (1) Nome OSP1"),
        ("01:30", "", "1", "<b>(5) Nome CASA5</b> left the court"),
        ("01:30", "", "1", "<b>(6) Eric-Michael LIDDELL JR</b> entered the court"),
        ("02:00", "3:2", "2", "<b>(1) Nome OSP1</b> <b>performed a 2 points dunk</b>"),
        ("02:30", "", "1", "<b>(2) Nome CASA2</b> made a <b>bad pass</b>"),
        ("10:00", "", "", "<b>End of quarter 1</b>"),
        ("10:00", "", "", "<b>End of game</b>"),
    ])
    g = G.partita("gbl", "gbl", "x2627", "09785B6D", 9, "2026-12-05", "17:30", "Aris", "Vikos Falcons")
    f = GR.fiba(_box(), cronaca, g)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (3, 2)
    assert (f["tm"]["1"]["p1_score"], f["tm"]["2"]["p1_score"]) == (3, 2)
    azioni = [(e["actionType"], e["subType"], e["tno"], e["gt"]) for e in f["pbp"]]
    assert azioni[:2] == [("game", "start", 0, "10:00"), ("period", "start", 0, "10:00")]
    assert ("3pt", "jumpshot", 1, "09:22") in azioni and ("2pt", "dunk", 2, "08:00") in azioni
    assert ("foulon", "", 2, "08:40") in azioni and ("turnover", "badpass", 1, "07:30") in azioni
    assert ("substitution", "in", 1, "08:30") in azioni
    assert sum(1 for a in azioni if a[0] == "substitution") == 2         # il quintetto iniziale no
    assert azioni[-2:] == [("period", "end", 0, "00:00"), ("game", "end", 0, "00:00")]
    assert G.finita(f)
    box = G.tabellino(f, "gbl", ("Aris", "Vikos Falcons"))
    assert box["casa"]["totali"]["punti"] == 3 and box["ospite"]["totali"]["punti"] == 2


def test_id_partita():
    assert GR.id_partita("09785B6D") == 0x09785B6D
    assert GR.id_partita("DAA7CA1B") == -626537957


def test_registrazione():
    G._carica_leghe()
    assert "gbl" in G.CALENDARI and "gbl" in G.SCARICATORI
    assert config.CAMPIONATI_GENIUS["gbl"]["calendario"] == "gbl"
