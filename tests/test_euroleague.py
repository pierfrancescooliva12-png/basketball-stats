"""Raccoglitore EuroLeague / EuroCup: calendario, tabellino, cronaca, coordinate e quintetti dai cambi."""

import math

from basket import config
from basket import euroleague as E
from basket import lbf as F


def _gioc(pid, team, starter, minuti, punti=0, t2=(0, 0)):
    return {"Player_ID": f"P{pid:06d}   ", "IsStarter": int(starter), "Team": team, "Dorsal": str(pid % 100),
            "Player": f"COGNOME{pid}, NOME", "Minutes": minuti, "Points": punti,
            "FieldGoalsMade2": t2[0], "FieldGoalsAttempted2": t2[1], "FieldGoalsMade3": 0, "FieldGoalsAttempted3": 0,
            "FreeThrowsMade": 0, "FreeThrowsAttempted": 0, "OffensiveRebounds": 0, "DefensiveRebounds": 0,
            "TotalRebounds": 0, "Assistances": 0, "Steals": 0, "Turnovers": 0, "BlocksFavour": 0,
            "BlocksAgainst": 0, "FoulsCommited": 0, "FoulsReceived": 0, "Valuation": 0}


def _squadra(team, base, punti):
    righe = [_gioc(base + i, team, i < 5, "40:00" if i < 4 else "20:00", punti if i == 0 else 0,
                   (punti // 2, punti // 2) if i == 0 else (0, 0)) for i in range(6)]
    righe.append(_gioc(base + 9, team, False, "DNP"))
    return {"Team": team, "PlayersStats": righe,
            "tmr": {"OffensiveRebounds": 1, "DefensiveRebounds": 0, "Turnovers": 0},
            "totr": {"Minutes": "200:00", "Points": punti, "FieldGoalsMade2": punti // 2,
                     "FieldGoalsAttempted2": punti // 2}}


def _partita():
    g = {"gameid": "euroleague_7", "codice": 7, "competizione": "euroleague", "campionato": "euroleague",
         "stagione": "x2627", "codice_casa": "MIL", "codice_ospite": "PAR",
         "squadra_casa_id": E.squadra_id("euroleague", "MIL"), "squadra_ospite_id": E.squadra_id("euroleague", "PAR"),
         "punti_casa": 0, "punti_ospite": 2}
    # nel tabellino la squadra ospite viene per prima: l'abbinamento va fatto sui codici
    bs = {"Stats": [_squadra("PAR", 200, 2), _squadra("MIL", 100, 0)],
          "ByQuarter": [{"Team": "PAR", "Quarter1": 2, "Quarter2": 0, "Quarter3": 0, "Quarter4": 0},
                        {"Team": "MIL", "Quarter1": 0, "Quarter2": 0, "Quarter3": 0, "Quarter4": 0}]}
    ev = lambda n, t, team, pid, mt, **k: {"NUMBEROFPLAY": n, "PLAYTYPE": t, "CODETEAM": team,
                                           "PLAYER_ID": f"P{pid:06d}" if pid else "", "MARKERTIME": mt,
                                           "MINUTE": 1, **k}
    pbp = {"CodeTeamA": "PAR       ", "CodeTeamB": "MIL       ",
           "FirstQuarter": [ev(1, "BP", "", 0, ""), ev(3, "2FGM", "PAR", 200, "09:30", POINTS_A=2, POINTS_B=0),
                            ev(4, "O", "MIL", 0, "09:00")],
           "SecondQuarter": [], "ForthQuarter": [], "ExtraTime": [],
           "ThirdQuarter": [ev(10 + k, t, team, pid, "10:00") for k, (t, team, pid) in enumerate(
               (("OUT", "MIL", 104), ("IN", "MIL", 105), ("OUT", "PAR", 204), ("IN", "PAR", 205)))]}
    punti = {"Rows": [{"NUM_ANOT": 3, "COORD_X": 0, "COORD_Y": 50, "FASTBREAK": "1", "SECOND_CHANCE": "0",
                       "POINTS_OFF_TURNOVER": "0"}]}
    return g, bs, pbp, punti


def test_id_nomi_e_coordinate():
    a, b = E.squadra_id("euroleague", "MIL"), E.squadra_id("eurocup", "MIL")
    assert a != b and 700_000_000 <= a < 800_000_000 and 700_000_000 <= b < 800_000_000
    assert E.squadra_id("euroleague", "MIL") == a            # stabile tra un aggiornamento e l'altro
    assert E.giocatore_id("P011157   ") == "ELP011157"
    assert E.nome_leggibile("MCDANIELS, JALEN") == "Jalen McDaniels"
    assert E.nome_leggibile("WRIGHT IV, MCKINLEY") == "McKinley Wright IV"
    # una tripla dall'angolo (6,75 m sul lato) resta fuori dall'area e a 6,75 m dal canestro
    x, y = E.coordinate(675, 0)
    dist = math.hypot((x / 100 * 28 - 1.575), (y / 100 * 15 - 7.5))
    assert abs(dist - 6.75) < 0.01 and not F._in_area(x, y)
    assert F._in_area(*E.coordinate(0, 50))


def test_campionato_e_calendario():
    def m(code, fase="RS", gruppo="Group B", virtuale=False, giocata=True):
        club = lambda c: {"code": c, "name": c, "isVirtual": virtuale, "images": {"crest": f"https://x/{c}.png"}}
        return {"gameCode": code, "round": 3, "phaseType": {"code": fase}, "group": {"name": gruppo},
                "played": giocata, "utcDate": "2026-10-01T18:30:00Z", "venue": {"name": "Arena"},
                "local": {"club": club("AAA"), "score": 80}, "road": {"club": club("BBB"), "score": 70}}
    cal = E.calendario([m(1), m(2, fase="PO"), m(3, virtuale=True), m(4, giocata=False)], "eurocup", "x2627")
    assert [g["codice"] for g in cal] == [1, 4]
    assert cal[0]["campionato"] == "eurocup_b" and cal[0]["competizione"] == "eurocup"
    assert cal[0]["ora"] == "20:30" and cal[0]["stato"] == "finished" and cal[1]["punti_casa"] is None
    assert all(c in config.CAMPIONATI for c in ("euroleague", "eurocup_a", "eurocup_d"))
    assert E.codice_stagione("eurocup", "x2627") == "U2026"


def test_tabellino_cronaca_e_quintetti():
    g, bs, pbp, punti = _partita()
    box = E.tabellino(bs, g)
    assert box["casa"]["id"] == g["squadra_casa_id"] and box["ospite"]["totali"]["punti"] == 2
    assert len(box["casa"]["giocatori"]) == 6                    # chi non è entrato (DNP) resta fuori
    assert box["casa"]["riga_squadra"]["rimb_off"] == 1 and box["casa"]["totali"]["rimb_off"] == 1
    assert box["parziali"][0] == {"periodo": 1, "casa": 0, "ospite": 2}
    ev = E.cronaca(pbp, punti, box, g)
    tiro = next(e for e in ev if e["tipo"] == "tiro2_fatto")
    assert tiro["lato"] == "ospite" and (tiro["punti_casa"], tiro["punti_ospite"]) == (0, 2)
    assert tiro["secondi"] == 30 and tiro["zona"] == "area"
    assert "fastbreak" in tiro["situazioni"] and "pointsinthepaint" in tiro["situazioni"]
    rimb = next(e for e in ev if e["tipo"] == "rimb_off")
    assert rimb["lato"] == "casa" and rimb["di_squadra"]
    assert [e["tipo"] for e in ev if e["periodo"] == 3] == ["uscita", "cambio", "uscita", "cambio"]
    stints, q = F.quintetti(ev, box)
    assert q["quintetti_ok"] and q["metodo"] == "cambi"
    assert {s["quintetto"].count(",") for s in stints} == {4}


def test_falli():
    assert E._tipo("OF") == ("fallo", "offensive")
    assert E._tipo("CMU_FL") == ("fallo", "unsportsmanlike")
    assert E._tipo("CMT1")[0] == E._tipo("C")[0] == E._tipo("B")[0] == "fallo_tecnico"
    assert E._tipo("TOUT_TV") == (None, None)
