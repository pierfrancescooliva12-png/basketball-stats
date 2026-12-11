"""Brasile (basket.brasile): calendario e partita dai dati di lnb.com.br nel formato FIBA."""
from basket import brasile as B
from basket import config
from basket import genius as G


def _riga(rid, giornata, casa, osp, ris=None, quando="04/12/2026 19:30", camp="2026/2027"):
    punti = (f'<a href="https://lnb.com.br/partidas/nbb-x-{rid}/"><span class="home">{ris[0]}</span> X '
             f'<span class="away">{ris[1]}</span></a>') if ris else '<a href="https://lnb.com.br/partidas/nbb-x/">-</a>'
    return (f'<tr class="with-hotel"><td class="position_value" data-label="JOGO" data-real-id="{rid}">1</td>'
            f'<td class="date_value" data-label="DATA"><span>{quando[:10]}</span> <span>{quando[11:]}</span></td>'
            f'<td class="home_team_value" data-label="CASA"><span>{casa}</span></td>'
            f'<td class="logo_home_team show-for-medium"> <img alt="" src="https://x/{casa}.png"> </td>'
            f'<td class="score_value">{punti}</td>'
            f'<td class="logo_visitor_team show-for-medium"> <img alt="" src="https://x/{osp}.png"> </td>'
            f'<td data-label="VISITANTE"><span>{osp}</span></td>'
            f'<td data-label="RODADA">{giornata}</td><td data-label="FASE">1º TURNO</td>'
            f'<td data-label="CAMPEONATO">{camp}</td><td data-label="GINÁSIO">Ginásio</td></tr>')


def test_calendario():
    html = ("<table>" + _riga(27202, "8ª RODADA", "Corinthians", "Unifacisa", (64, 74))
            + _riga(27300, "9ª RODADA", "Unifacisa", "Corinthians")
            + _riga(27202, "8ª RODADA", "Corinthians", "Unifacisa", (64, 74))
            + _riga(26000, "SEMIFINAL", "A", "B", (70, 60))
            + _riga(25000, "3ª RODADA", "A", "B", (70, 60), camp="2025/2026") + "</table>")
    cal = B.calendario_da_pagina(html, "nbb", "x2627")
    assert [g["genius_id"] for g in cal] == ["27202", "27300"]      # niente doppioni, playoff, altre stagioni
    a, b = cal
    assert (a["giornata"], a["data"], a["ora"], a["stato"]) == (8, "2026-12-04", "19:30", "finished")
    assert (a["punti_casa"], a["punti_ospite"], a["palazzetto"]) == (64, 74, "Ginásio")
    assert a["loghi"][G.squadra_id("nbb", "Unifacisa")] == "https://x/Unifacisa.png"
    assert a["loghi"][G.squadra_id("nbb", "Corinthians")] == "https://x/Corinthians.png"
    assert (b["stato"], b["punti_casa"]) == ("ready", None)


def _j(i, tipo, q, tempo, equipe="", gioc="", placar="0 x 0", desc="", x=None, y=None):
    d = {"id": str(i), "id_jogador": gioc, "equipe": equipe, "tipo": tipo, "tempo": tempo, "quarto": str(q),
         "placar": placar, "desc": desc}
    if x is not None:
        d.update(posXPerc=str(x), posYPerc=str(y))
    return d


def _p(pid, nome, num, equipe, titolare, p2="0/0 (0)", p3="0/0 (0)", ll="0/0 (0)", reb="0+0"):
    return {"id": pid, "nome": nome, "numero": num, "equipe": equipe, "titular": titolare,
            "avatar": f"https://x/{pid}.png", "tempo": ["40:00"], "p2": [p2], "p3": [p3], "ll": [ll],
            "reb": [reb], "ass": ["1"], "br": ["1"], "to": ["0"], "er": ["2"], "faltas": ["1"], "fr": ["1"]}


def _dati(status="2"):
    jog = [_j(9000, "SBE", 1, "10:00", "281", "1"), _j(100, "IQU", 1, "10:00"),
           _j(101, "A3C", 1, "09:40", "281", "1", "3 x 0", x=5.0, y=40.0),
           _j(102, "ASS", 1, "09:40", "281", "2"),
           _j(103, "A2E", 1, "09:20", "278", "5", x=90.0, y=30.0),
           _j(104, "ROE", 1, "09:18", "278"),
           _j(105, "VIA", 1, "09:10", "278", "5", desc="Weaver andou com a bola."),
           _j(106, "BOR", 1, "09:10", "281", "2"),
           _j(107, "FAC", 1, "09:00", "281", "1"), _j(108, "FAR", 1, "09:00", "278", "5"),
           _j(109, "LLC", 1, "09:00", "278", "5", "3 x 1"), _j(110, "LLE", 1, "09:00", "278", "5"),
           _j(111, "TET", 1, "08:00", "278"), _j(112, "SBS", 1, "08:00", "281", "2"),
           _j(113, "SBE", 1, "08:00", "281", "3"), _j(114, "FIQ", 1, "00:00"),
           _j(115, "IQU", 2, "10:00"), _j(116, "ENT", 2, "05:00", "278", "5", "3 x 3", x=94.0, y=50.0),
           _j(117, "FIQ", 2, "00:00")]
    return {"partida": {"status": status},
            "equipe1": {"id": "281"}, "equipe2": {"id": "278"},
            "placar": {"quartos": [{"quarto": "1", "pontos1": "3", "pontos2": "1"},
                                   {"quarto": "2", "pontos1": "0", "pontos2": "2"}]},
            "jogadas": list(reversed(jog)),                     # il sito le scrive dalla più recente
            "jogadores": [_p("1", "Gabriel", "2", "281", True, p3="1/1 (100)"),
                          _p("2", "M. Bonfim", "7", "281", True), _p("3", "Zé", "9", "281", False),
                          _p("5", "Weaver", "3", "278", True, p2="1/2 (50)", ll="1/2 (50)", reb="0+1")]}


def test_partita_nel_formato_fiba():
    f = B.fiba(_dati(), {"gameid": "nbb_1", "squadra_casa": "Corinthians", "squadra_ospite": "Unifacisa"})
    assert G.finita(f)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (3, 3)
    assert (f["tm"]["1"]["p1_score"], f["tm"]["2"]["p1_score"], f["tm"]["2"]["p2_score"]) == (3, 1, 2)
    w = f["tm"]["2"]["pl"]["5"]
    assert (w["familyName"], w["shirtNumber"], w["starter"], w["sPoints"]) == ("Weaver", "3", 1, 3)
    assert (w["sTwoPointersAttempted"], w["sFreeThrowsMade"], w["sReboundsDefensive"], w["sTurnovers"]) == (2, 1, 1, 2)
    azioni = [(e["tno"], e["pno"], e["actionType"], e["subType"], e.get("success")) for e in f["pbp"]]
    assert azioni[:2] == [(0, 0, "game", "start", None), (0, 0, "period", "start", None)]
    assert azioni[2] == (1, 1, "3pt", "jumpshot", 1)                 # il quintetto iniziale non è un cambio
    # tra il 1° e il 2° quarto è entrato Zé (3) per Gabriel (1): la lega non lo scrive
    q2 = [a for e, a in zip(f["pbp"], azioni, strict=True) if e["period"] == 2 and a[2] == "substitution"]
    assert q2 == [] or (1, 1, "substitution", "out", None) not in q2
    assert w["assistId"] == G.giocatore_id("nbb", "id5", "")
    assert (1, 1, "3pt", "jumpshot", 1) in azioni and (1, 2, "assist", "", None) in azioni
    assert (2, 0, "rebound", "offensive", None) in azioni and f["tm"]["2"]["tot_sReboundsTeamOffensive"] == 1
    assert (2, 5, "turnover", "travel", None) in azioni and (1, 2, "steal", "", None) in azioni
    assert (1, 1, "foul", "personal", None) in azioni and (2, 5, "foulon", "", None) in azioni
    assert (2, 5, "freethrow", "", 1) in azioni and (2, 0, "timeout", "full", None) in azioni
    assert (2, 5, "2pt", "dunk", 1) in azioni
    assert azioni[-1] == (0, 0, "game", "end", None)
    fallo = next(e for e in f["pbp"] if e["actionType"] == "foul")
    assert fallo["qualifier"] == ["shooting"]
    pos = {s["actionNumber"]: (s["x"], s["y"]) for k in "12" for s in f["tm"][k]["shot"]}
    tre = next(e for e in f["pbp"] if e["actionType"] == "3pt")
    errato = next(e for e in f["pbp"] if e["actionType"] == "2pt" and not e["success"])
    assert pos[tre["actionNumber"]] == (5.0, 40.0) and pos[errato["actionNumber"]] == (10.0, 70.0)
    assert G.tabellino(f, "nbb", ("Corinthians", "Unifacisa"))["ospite"]["totali"]["punti"] == 3


def test_partita_non_finita():
    f = B.fiba(_dati(status="1"), {"gameid": "nbb_1", "squadra_casa": "A", "squadra_ospite": "B"})
    assert not G.finita(f)


def test_registrata():
    G._carica_leghe()
    assert G.CALENDARI["nbb"] is B.calendario and G.SCARICATORI["nbb"] is B.scarica
    assert config.CAMPIONATI_GENIUS["nbb"]["famiglia"] == "nbb"


def test_cambi_tra_i_quarti_ricostruiti():
    jog = [_j(100, "IQU", 1, "10:00"), _j(101, "A2C", 1, "09:00", "281", "5", "2 x 0"),
           _j(102, "FIQ", 1, "00:00"), _j(103, "IQU", 2, "10:00"),
           _j(104, "A2C", 2, "09:00", "281", "6", "4 x 0"), _j(105, "A2C", 2, "08:00", "281", "1", "6 x 0"),
           _j(106, "FIQ", 2, "00:00")]
    gioc = [_p(str(i), f"G{i}", str(i), "281", i <= 5, p2="1/1 (100)" if i in (1, 5, 6) else "0/0 (0)")
            for i in range(1, 7)]
    dati = {"partida": {"status": "2"}, "equipe1": {"id": "281"}, "equipe2": {"id": "278"},
            "placar": {}, "jogadas": jog, "jogadores": gioc}
    f = B.fiba(dati, {"gameid": "nbb_2", "squadra_casa": "A", "squadra_ospite": "B"})
    cambi = [(e["pno"], e["subType"]) for e in f["pbp"] if e["actionType"] == "substitution"]
    assert cambi == [(5, "out"), (6, "in")]          # chi non agisce nel 2° quarto esce per ultimo
    assert f["tm"]["1"]["score"] == 6
