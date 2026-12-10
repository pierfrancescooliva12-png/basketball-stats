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


def test_info_giocatore_e_foto():
    from basket import lba
    from basket import scheda_giocatori as S
    d = {"player": {"birth_date": "1991-05-21", "player_alpha3": "USA", "height": 193, "weight": 93,
                    "team_name": "Scafati", "player_role_description": "Playmaker", "player_number": "17",
                    "photo_picture_key": "ABC"}, "cdn_url": "https://cdn.example"}
    info = lba.info_giocatore(d)
    assert info["ruolo"] == "Play" and info["foto_url"] == "https://cdn.example/ABC"
    assert info["altezza_cm"] == 193 and info["nazionalita"] == "USA"
    # senza indirizzo salvato non si cerca la foto sul sito LNP
    assert S.foto_url("LBA1", {}, "x2627") == "" and S.scarica_foto("LBA1", "") is None
    assert S.foto_url("A1", {}, "x2627").startswith("http://lnp.webpont.com")


def test_riduci_foto():
    from io import BytesIO

    from PIL import Image

    from basket import scheda_giocatori as S
    im = Image.effect_noise((1600, 2400), 80).convert("RGBA")
    buf = BytesIO()
    im.save(buf, "PNG")
    out = S.riduci(buf.getvalue())
    assert out[:3] == b"\xff\xd8\xff" and len(out) < len(buf.getvalue())
    assert max(Image.open(BytesIO(out)).size) <= S.FOTO_MAX_PX
    assert S.riduci(b"piccola") == b"piccola"


def test_foto_giocatrici_fiba(tmp_path):
    from basket import db, lbf
    conn = db.connect(str(tmp_path / "t.sqlite"))
    conn.executemany("INSERT INTO giocatori (giocatore_id, nome) VALUES (?, ?)",
                     [("LBFa", "A"), ("LBFb", "B"), ("LBFc", "C")])
    fiba = {"tm": {"1": {"pl": {"1": {"photoS": "https://img/s.jpg", "photoT": "https://img/t.jpg",
                                      "shirtNumber": "6", "playingPosition": "G"}}},
                   "2": {"pl": {"4": {"photoT": "https://img/t2.jpg"}, "5": {}}}}}
    pno = {"casa": {1: "LBFa"}, "ospite": {4: "LBFb", 5: "LBFc"}}
    assert lbf.salva_foto(conn, fiba, pno) == 2
    r = dict(conn.execute("SELECT giocatore_id, foto_url FROM giocatori_info").fetchall())
    assert r == {"LBFa": "https://img/s.jpg", "LBFb": "https://img/t2.jpg"}
    assert lbf.salva_foto(conn, fiba, pno) == 0          # già salvate: non si riscrivono
