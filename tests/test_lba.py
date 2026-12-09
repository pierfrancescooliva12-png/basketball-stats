"""Raccoglitore della Lega Basket Serie A: tabellino, cronaca e quintetti dai cambi."""

from basket import config, lba


def _riga(pid, cognome, starter, sec, pun=0, t2=(0, 0)):
    return {"player_id": pid, "player_num": pid % 100, "player_surname": cognome.upper(), "player_name": "Nome",
            "pun": pun, "sec": sec, "sf": "1" if starter else "0", "t2_r": t2[0], "t2_t": t2[1],
            "t3_r": 0, "t3_t": 0, "tl_r": 0, "tl_t": 0, "rimbalzi_o": 0, "rimbalzi_d": 0, "rimbalzi_t": 0,
            "ass": 0, "palle_p": 0, "palle_r": 0, "stoppate_dat": 0, "stoppate_sub": 0, "falli_c": 0,
            "falli_sf": 0, "val_lega": 0, "val_oer": 0}


def _partita():
    def squadra(base, punti):
        righe = [_riga(base + i, f"gioc{'abcdef'[i]}", i < 5, 2400 if i < 4 else 1200,
                       pun=punti if i == 0 else 0, t2=(1, 1) if (i == 0 and punti) else (0, 0)) for i in range(6)]
        return {"rows": righe, "team": {"rimbalzi_o": 1, "rimbalzi_d": 0, "palle_p": 0},
                "totals": {"pun": punti, "sec": 12000, "t2_r": punti // 2, "t2_t": punti // 2}}
    scores = {"scores": {"ht": squadra(100, 2), "vt": squadra(200, 0)}}
    match = {"h_team_id": 10, "v_team_id": 20, "q1_hs": 2, "q1_vs": 0}
    azioni = [
        {"description": "2 punti segnato", "player_id": 100, "team_id": 10, "period": 1, "minute": 1, "seconds": 0,
         "order": 100, "x": 5, "y": 50, "in_area": True, "dunk": 0, "score": "2 - 0",
         "action_1_qualifier_description": "Appoggio a canestro", "action_2_qualifier_description": "contropiede"},
        {"description": "Rimbalzi offensivi di squadra", "player_id": None, "team_id": 20, "period": 2,
         "minute": 3, "seconds": 0, "order": 200, "score": "2 - 0"},
        *[{"description": d, "player_id": p, "team_id": t, "period": 3, "minute": 0, "seconds": 0,
           "order": 300 + k, "score": "2 - 0"}
          for k, (d, p, t) in enumerate((("Uscita", 104, 10), ("Ingresso", 105, 10),
                                          ("Uscita", 204, 20), ("Ingresso", 205, 20)))],
        {"description": "Fine Tempo", "player_id": None, "team_id": None, "period": 4, "minute": 10,
         "seconds": 0, "order": 900, "score": "2 - 0"},
    ]
    # il sito le elenca dalla più recente
    return scores, match, {"pbp": {"actions": azioni[::-1], "ht_id": 10, "vt_id": 20}}


def test_tabellino_cronaca_e_quintetti():
    scores, match, pbp = _partita()
    box = lba.tabellino(scores, match)
    assert box["casa"]["id"] == lba.squadra_id(10) and box["casa"]["id"] >= 800_000_000
    assert sum(g["quintetto"] for g in box["casa"]["giocatori"]) == 5
    assert box["casa"]["totali"]["punti"] == 2 and box["casa"]["riga_squadra"]["rimb_off"] == 1
    ev = lba.cronaca(pbp, box)
    assert [e["tipo"] for e in ev] == ["tiro2_fatto", "rimb_off", "uscita", "cambio", "uscita", "cambio"]
    tiro = ev[0]
    assert tiro["secondi"] == 60 and tiro["zona"] == "area" and tiro["x"] == 5
    assert "fastbreak" in tiro["situazioni"] and tiro["giocatore_id"] == "LBA100"
    assert ev[1]["di_squadra"] and ev[1]["lato"] == "ospite"
    assert ev[2]["secondi"] == 1200
    _, q = lba.F.quintetti(ev, box)
    assert q["quintetti_ok"] and q["metodo"] == "cambi"


def test_secondi_e_campionato():
    assert lba._secondi({"period": 4, "minute": 10, "seconds": 0}) == (4, 2400)
    assert lba._secondi({"period": 5, "minute": 2, "seconds": 30}) == (5, 2550)
    assert "lba" in config.CAMPIONATI and "lba" not in config.FEMMINILI and "lba" in config.FUORI_LNP


def test_nomi_maiuscole():
    from basket import lba
    assert lba._cognome("MCGRUDER") == "McGruder"
    assert lba._cognome("DELLA VALLE") == "Della Valle"
    pbp = {"pbp": {"actions": [
        {"player_id": 7319, "player_name": "Rodney", "player_surname": "McGruder"},
        {"player_id": 1, "player_name": "X", "player_surname": "MAIUSCOLO"},
        {"player_id": None, "player_name": "", "player_surname": ""}]}}
    nomi = lba.nomi_cronaca(pbp)
    assert nomi == {lba.giocatore_id(7319): "Rodney McGruder"}
