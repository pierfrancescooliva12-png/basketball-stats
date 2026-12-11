"""ABA League (basket.aba): calendario e partita dalle pagine di aba-liga.com nel formato FIBA."""
from basket import aba, config
from basket import genius as G

S = "https://www.aba-liga.com"


def _riga_cal(n, casa, osp, ris, quando):
    link = f'{S}/match/{n}/26/1/Overview/q1/1/home/x/'
    return (f'<tr><td><p class="visible-xs"><a href="{link}" class="">AAA <span>:</span> BBB</a></p>'
            f'<p class="hidden-xs"><a href="{link}" class="">{casa} <span>:</span> {osp}</a></p></td>'
            f'<td class="scoretable"><a href="{link}">{ris}</a></td><td class="locationtable">{quando}</td>'
            f'<td></td><td>A</td></tr>')


CALENDARIO = (
    f'<a href="{S}/team/30/26/1/0/igokea/">Igokea m:tel</a><a href="{S}/team/2/26/1/0/cibona/">Cibona</a>'
    '<h4 class="panel-title"><a role="button">ROUND 1 <i class="fa"></i></a></h4><table><tbody>'
    + _riga_cal(1, "Igokea m:tel", "Cibona", "90 : 92", "Friday, 04.12.2026 18:30 CET")
    + _riga_cal(2, "Cibona", "Igokea m:tel", "", "Friday, 05.02.2027 - Monday, 08.02.2027")
    + '</tbody></table><h4 class="panel-title"><a>Final <i></i></a></h4><table><tbody>'
    + _riga_cal(3, "Cibona", "Igokea m:tel", "70 : 60", "Sunday, 04.10.2026 18:00 CET")
    + "</tbody></table>")


def test_calendario():
    cal = aba.calendario_da_pagina(CALENDARIO, "aba", "x2627")
    assert [g["genius_id"] for g in cal] == ["1", "2"]                  # la Supercoppa no
    a, b = cal
    assert (a["squadra_casa"], a["squadra_ospite"]) == ("Igokea m:tel", "Cibona")   # «:» nel nome
    assert (a["giornata"], a["data"], a["ora"], a["stato"]) == (1, "2026-12-04", "18:30", "finished")
    assert (a["punti_casa"], a["punti_ospite"]) == (90, 92)
    assert a["url"] == f"{S}/match/1/26/1/Overview/"
    assert a["loghi"][G.squadra_id("aba", "Cibona")] == f"{S}/images/club/100x100/2.png"
    assert (b["data"], b["ora"], b["stato"], b["punti_casa"]) == ("2027-02-05", None, "ready", None)


def _box(righe):
    return ('<table class="table match_boxscore_team_table"><thead></thead><tbody>'
            + "".join(righe) + "</tbody></table>")


def _gioc(num, pid, slug, nome, minuti, valori, titolare=False):
    stella = "*" if titolare else ""
    celle = "".join(f"<td>{v}</td>" for v in valori)
    return (f"<tr> <td>{num}</td> <td><a href='/player/{pid}/26/1/{slug}/'>{nome}</a> {stella}</td>"
            f"<td>{minuti}</td>{celle}</tr>")


def _vuoto(num, pid, slug, nome):
    return f"<tr> <td>{num}</td> <td><a href='/player/{pid}/26/1/{slug}/'>{nome}</a> </td> <td>00:00</td> <td colspan=26></td></tr>"


#           pts  %  2M 2A  %  3M 3A  %  FM FA  % D O T ass st to fv ag cm rv pa 2c fb +- val
VAL_A = [5, 50, 1, 1, 100, 1, 2, 50, 0, 0, 0, 1, 1, 2, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 3, 5]
VAL_B = [2, 50, 1, 2, 50, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, -3, 0]


def _cella(pid, slug, num, nome, testo):
    return f"<img> {num} <a href='/player/{pid}/26/1/{slug}/'>{nome}</a>. {testo}"


def _periodo(q, righe):
    """Le righe del periodo, scritte come sul sito: dalla più recente."""
    corpo = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in reversed(righe))
    return (f'<div role="tabpanel" class="tab-pane" id="q{q}"><table><thead><tr><td>A</td><td>Minute | Score</td>'
            f"<td>B</td></tr></thead><tbody>{corpo}</tbody></table></div>")


A1 = ("10", "1001", "aleksa-uskokovic", "USKOKOVIĆ A")
B1 = ("7", "2002", "keith-andre-wesson-jr", "WESSON JR K")


def _pagina():
    box = ('<div id="Boxscore">'
           + _box([_gioc(10, 1001, "aleksa-uskokovic", "Uskoković A.", "40:00", VAL_A, True),
                   _vuoto(11, 1003, "nikola-zec", "Zec N.")])
           + _box([_gioc(7, 2002, "keith-andre-wesson-jr", "Wesson JR K.", "40:00", VAL_B, True)])
           + "</div>")
    q1 = [("", "game started", ""), ("", "start of 1. quarter", ""),
          (_cella(A1[1], A1[2], A1[0], A1[3], "in starting lineup"), "", ""),
          (_cella(A1[1], A1[2], A1[0], A1[3], "made 3 points (jump shot)"), "09:40 3 : 0", ""),
          ("", "09:20", _cella(B1[1], B1[2], B1[0], B1[3], "missed 2 points (drivinglayup)")),
          ("(offensive)", "09:18", ""),
          ("", "09:10", _cella(B1[1], B1[2], B1[0], B1[3], "turnover (bad pass)")),
          (_cella(A1[1], A1[2], A1[0], A1[3], "steal"), "09:10", ""),
          ("", "Timeout 08:00", ""),
          ("", "end of 1. quarter", "")]
    q2 = [("", "start of 2. quarter", ""),
          ("", "05:00 3 : 2", _cella(B1[1], B1[2], B1[0], B1[3], "made 2 points (layup)")),
          (_cella(A1[1], A1[2], A1[0], A1[3], "made 2 points (dunk)"), "04:00 5 : 2", ""),
          (_cella(A1[1], A1[2], A1[0], A1[3], "foul (offensive)"), "03:00", ""),
          (_cella(A1[1], A1[2], A1[0], A1[3], "turnover (offensive)"), "03:00", ""),
          ("(foul)", "03:00", ""), ("", "02:00", "(coachTechnical)"),
          ("", "end of 2. quarter", "")]
    q3 = [("", "start of 3. quarter", ""), ("", "end of 3. quarter", "")]
    q4 = [("", "start of 4. quarter", ""), ("", "end of 4. quarter", ""), ("", "game finished", "")]
    pbp = ('<div id="PlayByPlay">' + _periodo(1, q1) + _periodo(2, q2) + _periodo(3, q3) + _periodo(4, q4)
           + '<div id="q5"></div></div><!-- Overview -->')
    return box + pbp


def _g():
    return {"gameid": "aba_1", "squadra_casa": "Vienna", "squadra_ospite": "Derby", "stagione": "x2627"}


def test_partita_nel_formato_fiba():
    tiri = [{"ekipa": "1", "koordinata_x": 20.0, "koordinata_y": "50", "koordinata_uspeh": "1",
             "player_id": "1001", "player_name": "Aleksa Uskoković"},
            {"ekipa": "1", "koordinata_x": 4.0, "koordinata_y": "48", "koordinata_uspeh": "1",
             "player_id": "1001", "player_name": "Aleksa Uskoković"},
            {"ekipa": "2", "koordinata_x": 95.0, "koordinata_y": "40", "koordinata_uspeh": "0",
             "player_id": "2002", "player_name": "Keith Andre Wesson JR"},
            {"ekipa": "2", "koordinata_x": 94.0, "koordinata_y": "50", "koordinata_uspeh": "1",
             "player_id": "2002", "player_name": "Keith Andre Wesson JR"}]
    f = aba.fiba(_pagina(), tiri, _g())
    assert G.finita(f)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"]) == (5, 2)
    assert (f["tm"]["1"]["p1_score"], f["tm"]["1"]["p2_score"], f["tm"]["2"]["p2_score"]) == (3, 2, 2)
    a = f["tm"]["1"]["pl"]["1001"]
    assert (a["firstName"], a["familyName"], a["shirtNumber"], a["starter"]) == ("Aleksa", "Uskoković", "10", 1)
    assert (a["sPoints"], a["sThreePointersMade"], a["sReboundsTotal"], a["sFoulsOn"]) == (5, 1, 2, 0)
    assert a["photoS"] == f"{S}/stats/img/foto/1001.png"
    assert f["tm"]["1"]["pl"]["1003"]["sMinutes"] == "0:00"
    b = f["tm"]["2"]["pl"]["2002"]
    assert (b["firstName"], b["familyName"]) == ("Keith Andre", "Wesson JR")
    azioni = [(e["tno"], e["pno"], e["actionType"], e["subType"], e.get("success")) for e in f["pbp"]]
    assert azioni[:2] == [(0, 0, "game", "start", None), (0, 0, "period", "start", None)]
    assert (1, 1001, "3pt", "jumpshot", 1) in azioni
    assert (2, 2002, "2pt", "drivinglayup", 0) in azioni
    assert (1, 0, "rebound", "offensive", None) in azioni and f["tm"]["1"]["tot_sReboundsTeamOffensive"] == 1
    assert (2, 2002, "turnover", "badpass", None) in azioni
    assert (1, 1001, "steal", "", None) in azioni
    assert (0, 0, "timeout", "full", None) in azioni
    assert (1, 1001, "foul", "offensive", None) in azioni and (1, 1001, "turnover", "offensive", None) in azioni
    assert (2, 0, "foul", "coachtechnical", None) in azioni
    assert not any(t == 1 and p == 0 and a == "foul" for t, p, a, _, _ in azioni)   # «(foul)» è il bonus
    assert azioni[-1] == (0, 0, "game", "end", None)
    tiro = next(e for e in f["pbp"] if e["actionType"] == "3pt")
    assert tiro["gt"] == "09:40" and (tiro["s1"], tiro["s2"]) == (3, 0)
    # posizioni: abbinate nell'ordine, ogni squadra verso il canestro di sinistra
    pos = {s["actionNumber"]: (s["x"], s["y"]) for k in "12" for s in f["tm"][k]["shot"]}
    assert pos[tiro["actionNumber"]] == (20.0, 50.0)
    sbagliato = next(e for e in f["pbp"] if e["actionType"] == "2pt" and e["tno"] == 2 and not e["success"])
    assert pos[sbagliato["actionNumber"]] == (5.0, 60.0)
    box = G.tabellino(f, "aba", ("Vienna", "Derby"))
    assert box["casa"]["totali"]["punti"] == 5


def test_tiri_che_non_tornano_restano_senza_posizione():
    tiri = [{"ekipa": "1", "koordinata_x": 20.0, "koordinata_y": "50", "koordinata_uspeh": "0",
             "player_id": "1001", "player_name": "Aleksa Uskoković"}]
    f = aba.fiba(_pagina(), tiri, _g())
    assert f["tm"]["1"]["shot"] == [] and f["tm"]["2"]["shot"] == []
    assert f["tm"]["1"]["pl"]["1001"]["firstName"] == "Aleksa"           # il nome dal tabellino


def test_azioni():
    assert aba.azione("made free throw (1of1)") == ("freethrow", "", True)
    assert aba.azione("missed 2 points (tip inlayup)") == ("2pt", "tipinlayup", False)
    assert aba.azione("made 2 points (eurostep)") == ("2pt", "drivinglayup", True)
    assert aba.azione("missed 3 points (pullupjump shot)") == ("3pt", "pullupjumpshot", False)
    assert aba.azione("foul (disruptive)") == ("foul", "personal", None)
    assert aba.azione("foul on") == ("foulon", "", None)
    assert aba.azione("turnover (3sec)") == ("turnover", "3sec", None)
    assert aba.azione("substitution (in)") == ("substitution", "in", None)
    assert aba.azione("jumpball (won)") is None


def test_registrata():
    G._carica_leghe()
    assert G.CALENDARI["aba"] is aba.calendario and G.SCARICATORI["aba"] is aba.scarica
    assert config.CAMPIONATI_GENIUS["aba"]["calendario"] == "aba"


def test_aba2_sottodominio_e_nomi_con_kk():
    D = "https://druga.aba-liga.com"
    link = f"{D}/match/7/26/2/Overview/q1/1/home/x/"
    pagina = (f'<a href="{D}/team/76/26/2/0/borac/">KK Borac WWIN</a>'
              f'<a href="{D}/team/80/26/2/0/sencur/">KK Gorenjska gradbena družba Šenčur</a>'
              '<h4 class="panel-title"><a>ROUND 1 <i></i></a></h4><table><tbody>'
              f'<tr><td><p class="hidden-xs"><a href="{link}">Borac WWIN <span>:</span> GGD Šenčur</a></p></td>'
              f'<td><a href="{link}">80 : 70</a></td><td>Sunday, 04.10.2026 18:00 CET</td></tr>'
              '</tbody></table>')
    (g,) = aba.calendario_da_pagina(pagina, "aba2", "x2627", "aba2")
    assert g["lega"] == "aba2" and g["url"] == f"{D}/match/7/26/2/Overview/"
    assert sorted(g["loghi"].values()) == [aba.LOGO.format(id=76), aba.LOGO.format(id=80)]
    assert aba.calendario_da_pagina(pagina, "aba", "x2627") == []         # partite della ABA 2, non della ABA
    assert config.CAMPIONATI_GENIUS["aba2"]["calendario"] == "aba"
