"""Ungheria (basket.ungheria): calendario di mkosz.hu, tabellino e cronaca di hunbasket.hu nel formato FIBA."""
from basket import config
from basket import genius as G
from basket import ungheria as U


def _riga_cal(pid, casa, cod_c, osp, cod_o, data, ris):
    sq = "".join(f'<td><a href="https://mkosz.hu/csapat/x2627/hun/{cod}/x" title="{n}" class="hasLogo">{n}</a></td>'
                 for cod, n in ((cod_c, casa), (cod_o, osp)))
    return (f'<tr>{sq}<td><b>{data}</b></td><td style="width: 70px">18:00</td><td>'
            f'<a href="https://mkosz.hu/merkozes/x2627/hun/{pid}">\n {ris} </a></td>'
            '<td class="right non-breaking" title="Ludovika Aréna"><span>Ludovika Aréna</span></td></tr>')


def test_calendario():
    pagina = ("<table>" + _riga_cal("hun_1", "Alba Fehérvár", 9002, "Sopron KC", 9004, "2026. szeptember 25.", "98 - 82")
              + _riga_cal("hun_2", "Sopron KC", 9004, "Alba Fehérvár", 9002, "2027. március 6.", "0 - 0") + "</table>")
    a, b = U.calendario_da_pagina(pagina, "hunnb1", "x2627")
    assert (a["gameid"], a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == \
        ("hunnb1_hun_1", "2026-09-25", "18:00", "finished", 98, 82)
    assert (a["squadra_casa"], a["palazzetto"], a["giornata"]) == ("Alba Fehérvár", "Ludovika Aréna", 1)
    assert a["loghi"][G.squadra_id("hun", "Sopron KC")] == "https://hunbasketimg.webpont.com/art/logo/x2627-9004.gif"
    assert a["url"] == "https://hunbasket.hu/merkozes/x2627/hun/hun_1"
    assert (b["data"], b["stato"], b["punti_casa"]) == ("2027-03-06", "ready", None)
    assert b["giornata"] > a["giornata"]                       # la giornata è la settimana dalla prima partita
    f = U.calendario_da_pagina(pagina, "hunnb1f", "x2627")[0]
    assert f["lega"] == "hunf" and f["squadra_casa_id"] != a["squadra_casa_id"]


def _giocatore(cod, maglia, cognome, nome, titolare, punti, minuti, t2=(0, 0), t3=(0, 0), tl=(0, 0), rd=0, ro=0,
               rec=0, perse=0, falli=0, subiti=0, ass=0):
    scheda = (f'<a class="player-link" href="https://hunbasket.hu/jatekos/x2627/hun/{cod}/x"><span class="player-link-name">'
              f'<span class="player-name-span do-not-hide">\n{cognome} </span>\n<span>\n{nome} </span></span></a>')
    celle = [maglia, scheda,
             "*" if titolare else "", punti, minuti, t2[0], t2[1], "", 0, 0, "", t3[0], t3[1], "", tl[0], tl[1], "",
             rd, ro, rd + ro, rec, perse, falli, subiti, ass, 0, 0, 0, "", "", "", ""]
    return "<tr>" + "".join(f"<td>{c}</td>" for c in celle) + "</tr>"


def _tabella(cod, giocatori, punti, squadra=(0, 0, 0)):
    vuote = [""] * 32
    sq = list(vuote)
    sq[1], sq[17], sq[18], sq[21] = "<span>Csapat</span>", squadra[0], squadra[1], squadra[2]
    tot = list(vuote)
    tot[3] = punti
    return (f'<table><thead><tr><th colspan="32"><img src="https://hunbasketimg.webpont.com/art/logo/x2627-{cod}.gif"/>'
            '</th></tr></thead>' + "".join(giocatori)
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in (sq, tot)) + "</table>")


def _pagina():
    casa = [_giocatore("A1", 4, "Kovács", "Ádám", True, 5, 30, t2=(1, 2), t3=(1, 1), ass=1, subiti=1),
            _giocatore("A2", 9, "Moss Jr", "Jarvis", False, 2, 10, tl=(2, 2), rd=1)]
    osp = [_giocatore("B1", 7, "Valerio-Bodon", "Vincent László", True, 2, 40, t2=(1, 1), perse=1, falli=1)]
    return ('<div class="main-info"> 2026. 12. 08. 7 - 2 (7-2,0-0,0-0,0-0) Helyszín: X</div>'
            + _tabella(9008, casa, 7, squadra=(1, 0, 0)) + _tabella(9004, osp, 2))


def _evento(q, tempo, punti, squadra, azione, cod="", nome="", esce=None):
    if azione == "időkérés":
        corpo = '<div class="game-event-item-meta">\n időkérés </div>'
    elif esce:
        corpo = (f'<strong>{nome}</strong> <span class="game-event-item-subtitle"">- csere -</span> <strong>{esce}</strong>')
    elif cod:
        corpo = (f'<div class="game-event-item-title"><span class="c-red"> 4</span> <strong>{nome}</strong> <span></span>'
                 f'</div><div class="game-event-item-subtitle">{azione}</div>')
    else:
        corpo = f'<div class="game-event-item-meta">{azione}</div>'
    return (f'<div class="game-event-row "><div class="game-event-row-flex-2"></div><div class="game-event-times">'
            f'<div class="game-event-result"><span class="c-green">{punti[0]}</span> -\n<span>{punti[1]}</span></div>'
            f'<div class="game-event-subresult">Q{q}        / {tempo}</div></div><div class="game-event-row-flex-2">'
            f'<img src="https://15th.webpont.com/art/player/profile/{cod}.png"/>{corpo}</div>'
            f'<img class="game-event-team-logo" src="https://hunbasketimg.webpont.com/art/logo/x2627-{squadra}.gif"/></div>')


def _cronaca():
    return ('<div class="game-events">'
            + _evento(1, "00:30", (2, 0), 9008, "sikeres közeli", "A1", "KOVÁCS&nbsp;Ádám")
            + _evento(1, "01:00", (2, 2), 9004, "sikeres zsákolás", "B1", "VALERIO&nbsp;Bodon Vincent")
            + _evento(1, "02:00", (2, 2), 9008, "kiharcolt foult", "A1", "KOVÁCS&nbsp;Ádám")
            + _evento(1, "02:00", (2, 2), 9008, "sikertelen közeli", "A1", "KOVÁCS&nbsp;Ádám")
            + _evento(1, "02:02", (2, 2), 9008, "védőlepattanó")
            + _evento(1, "03:00", (2, 2), 9008, "időkérés")
            + _evento(1, "03:00", (2, 2), 9008, "csere", "A2", "MOSS Jr. Jarvis", esce="KOVÁCS&nbsp;Ádám")
            + _evento(1, "04:00", (3, 2), 9008, "sikeres büntető", "A2", "MOSS Jr. Jarvis")
            + _evento(1, "04:00", (4, 2), 9008, "sikeres büntető", "A2", "MOSS Jr. Jarvis")
            + _evento(1, "05:00", (4, 2), 9004, "eladott labda", "B1", "VALERIO&nbsp;Bodon Vincent")
            + _evento(1, "05:00", (4, 2), 9004, "kapott blokk", "B1", "VALERIO&nbsp;Bodon Vincent")
            + _evento(1, "06:00", (4, 2), 9008, "csere", "A1", "KOVÁCS&nbsp;Ádám", esce="MOSS Jr. Jarvis")
            + _evento(1, "09:00", (7, 2), 9008, "sikeres hárompontos", "A1", "KOVÁCS&nbsp;Ádám")
            + "</div>")


G_ = {"squadra_casa": "Honvéd", "squadra_ospite": "Kaposvár", "lega": "hun"}


def test_tabellino():
    tm, squadre, giocatori = U.tabellino(_pagina(), G_)
    assert squadre == {"9008": "1", "9004": "2"} and giocatori == {"A1": ("1", 1), "A2": ("1", 2), "B1": ("2", 1)}
    p = tm["1"]["pl"]["1"]
    assert (p["familyName"], p["firstName"], p["shirtNumber"], p["starter"], p["sMinutes"]) == \
        ("Kovács", "Ádám", "4", 1, "30:00")
    assert (p["sPoints"], p["sTwoPointersMade"], p["sTwoPointersAttempted"], p["sThreePointersMade"]) == (5, 1, 2, 1)
    assert p["photoS"].endswith("/A1.png") and p["assistId"] == G.giocatore_id("hun", "", "#A1")
    assert (tm["1"]["score"], tm["2"]["score"], tm["1"]["tot_sReboundsTeamDefensive"]) == (7, 2, 1)
    assert (tm["1"]["p1_score"], tm["2"]["p1_score"]) == (7, 2)
    assert U.tabellino("<html></html>", G_) is None


def test_cronaca_nel_formato_fiba():
    dati = U.tabellino(_pagina(), G_)
    f = U.fiba(*dati, U.eventi_da_pagina(_cronaca()))
    ev = [(e["actionType"], e["subType"], e["tno"], e["pno"], e["gt"]) for e in f["pbp"]]
    assert ev[0][:2] == ("game", "start") and ev[-1][:2] == ("game", "end") and f["tolleranza_minuti"] == 1.5
    assert ("2pt", "", 1, 1, "09:30") in ev and ("2pt", "dunk", 2, 1, "09:00") in ev
    # il fallo: la cronaca dice solo chi lo subisce, lo commette la squadra avversaria
    assert ("foul", "personal", 2, 0, "08:00") in ev and ("foulon", "", 1, 1, "08:00") in ev
    assert ("rebound", "defensive", 1, 0, "07:58") in ev and ("timeout", "full", 1, 0, "07:00") in ev
    # cambio: entra il primo nome (ha la foto), esce il secondo (riconosciuto dal nome della cronaca)
    i = ev.index(("substitution", "out", 1, 1, "07:00"))
    assert ev[i + 1] == ("substitution", "in", 1, 2, "07:00")
    assert ("substitution", "out", 1, 2, "04:00") in ev and ("substitution", "in", 1, 1, "04:00") in ev
    assert not any(e[0] == "block" for e in ev)                                  # «kapott blokk» è il tiro stoppato
    tiri = [e for e in f["pbp"] if e["actionType"] in ("2pt", "3pt", "freethrow")]
    assert [e.get("success") for e in tiri] == [1, 1, 0, 1, 1, 1]
    assert (f["pbp"][-1]["s1"], f["pbp"][-1]["s2"]) == (7, 2)
    assert G.finita(f)


def test_senza_cronaca_o_incompleta_resta_il_tabellino():
    dati = U.tabellino(_pagina(), G_)
    solo = U.fiba(*dati, [])
    assert [e["actionType"] for e in solo["pbp"]] == ["game"] and G.finita(solo)
    assert (solo["pbp"][0]["s1"], solo["pbp"][0]["s2"]) == (7, 2)
    corta = U.eventi_da_pagina(_cronaca())[:2]                                    # si ferma sul 2-2: mancano 5 punti
    assert len(U.fiba(*U.tabellino(_pagina(), G_), corta)["pbp"]) == 1


def test_campionati_registrati():
    G._carica_leghe()
    assert "hun" in G.CALENDARI and "hun" in G.SCARICATORI
    for camp in ("hunnb1", "hunnb1f"):
        assert config.CAMPIONATI_GENIUS[camp]["calendario"] == "hun" and camp in U.NAT
        assert config.famiglia(camp) == "hun"
    assert "hunnb1f" in config.FEMMINILI and "hunnb1" not in config.FEMMINILI
    assert not {"hunnb1", "hunnb1f"} & config.CRONACA_DETTAGLIATA      # niente tipo di tiro né di palla persa
    assert U.data_ungherese("2027. február 3.") == "2027-02-03" and U.data_ungherese("x") is None
