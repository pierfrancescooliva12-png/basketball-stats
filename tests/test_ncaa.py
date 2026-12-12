"""NCAA Division I dal servizio di ESPN (basket.ncaa): una conference per campionato, squadre ospiti."""
import pandas as pd

from basket import analysis as A
from basket import config, db, ncaa
from basket import genius as G
from basket.contesto import Contesto, del_gruppo

ACC = {"codice": "ncaam_acc", **config.CAMPIONATI_GENIUS["ncaam_acc"]}


def _squadra(tid, nome, conf, lato, punti=None):
    return {"homeAway": lato, "score": None if punti is None else str(punti),
            "team": {"id": str(tid), "displayName": nome, "conferenceId": str(conf),
                     "logo": f"https://a.espncdn.com/i/teamlogos/ncaa/500/{tid}.png"}}


def _evento(eid, quando, casa, ospite, stato="STATUS_FINAL", anno=2027):
    return {"id": str(eid), "date": quando, "season": {"year": anno, "type": 2},
            "status": {"type": {"name": stato}},
            "competitions": [{"venue": {"fullName": "Cameron Indoor Stadium"}, "competitors": [casa, ospite]}]}


EVENTI = [
    # in conference, fuori conference in casa, fuori conference in trasferta (in casa della SEC)
    _evento(1, "2026-12-06T00:00Z", _squadra(150, "Duke Blue Devils", 2, "home", 80),
            _squadra(153, "North Carolina Tar Heels", 2, "away", 70)),
    _evento(2, "2026-12-09T01:30Z", _squadra(150, "Duke Blue Devils", 2, "home", 90),
            _squadra(261, "Vermont Catamounts", 1, "away", 60)),
    _evento(3, "2026-12-13T18:00Z", _squadra(57, "Florida Gators", 23, "home"),
            _squadra(153, "North Carolina Tar Heels", 2, "away"), stato="STATUS_SCHEDULED"),
    _evento(4, "2026-12-20T18:00Z", _squadra(150, "Duke Blue Devils", 2, "home"),
            _squadra(0, "TBD", 0, "away"), stato="STATUS_SCHEDULED"),
]


def test_conference_in_configurazione():
    assert len(config.CON_OSPITI) == 64 and {"ncaam_acc", "ncaaw_acc"} <= config.CON_OSPITI
    # femminile: stessi gruppi di ESPN tranne la Summit League, quattro quarti, squadre distinte
    assert "ncaaw_acc" in config.FEMMINILI and "ncaaw_acc" not in config.A_TEMPI
    assert ncaa._campionato("ncaaw", 47) == "ncaaw_summit" and ncaa._campionato("ncaam", 49) == "ncaam_summit"
    assert ncaa._campionato("ncaam", 47) is None
    assert G.squadra_id("ncaam", "Duke Blue Devils") != G.squadra_id("ncaaw", "Duke Blue Devils")
    assert config.categoria("ncaaw_acc") == "NCAA WBB (Stati Uniti)"
    assert config.CAMPIONATI["ncaam_acc"] == "NCAA MBB · ACC (Stati Uniti)"
    assert config.famiglia("ncaam_acc") == "ncaam_acc" != config.famiglia("ncaam_sec")
    # due tempi da 20 minuti, una sola categoria di mercato per tutte le conference
    assert "ncaam_acc" in config.A_TEMPI and "lba" not in config.A_TEMPI
    assert config.categoria("ncaam_acc") == config.categoria("ncaam_sec") == "NCAA MBB (Stati Uniti)"
    assert config.CRONACHE_A_RICHIESTA == config.CON_OSPITI
    assert ncaa.anno("x2627") == 2027


def test_calendario_iscritte_e_ospiti():
    righe, iscritte = ncaa.calendario_da_eventi(EVENTI, ACC, "x2627")
    assert [r["gameid"] for r in righe] == ["ncaam_acc_1", "ncaam_acc_2", "ncaam_acc_3"]      # TBD escluso
    duke, unc = G.squadra_id("ncaam", "Duke Blue Devils"), G.squadra_id("ncaam", "North Carolina Tar Heels")
    assert iscritte == {duke, unc}
    a, b, c = righe
    # ora della costa est: le 00:00 UTC del 6 sono le 19:00 del 5
    assert (a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == ("2026-12-05", "19:00", "finished", 80, 70)
    assert a["palazzetto"] == "Cameron Indoor Stadium" and a["url"].endswith("/gameId/1")
    assert a["loghi"][duke].endswith("/150.png")
    # ogni squadra resta nella sua conference anche quando gioca in un'altra
    assert (b["campionato_casa"], b["campionato_ospite"]) == ("ncaam_acc", "ncaam_aeast")
    assert (c["campionato_casa"], c["campionato_ospite"]) == ("ncaam_sec", "ncaam_acc")
    assert c["stato"] == "ready" and c["punti_casa"] is None
    assert [r["giornata"] for r in righe] == [1, 1, 2]                 # la settimana dalla prima partita


def _atleta(aid, nome, stats, titolare=True):
    return {"athlete": {"id": str(aid), "displayName": nome, "jersey": str(aid % 100),
                        "position": {"abbreviation": "G"},
                        "headshot": {"href": f"https://a.espncdn.com/i/headshots/{aid}.png"}},
            "starter": titolare, "didNotPlay": False, "stats": stats}


CHIAVI = ["minutes", "points", "fieldGoalsMade-fieldGoalsAttempted",
          "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "freeThrowsMade-freeThrowsAttempted",
          "rebounds", "assists", "turnovers", "steals", "blocks", "offensiveRebounds", "defensiveRebounds", "fouls"]


def _azione(tipo, nome_tipo, testo, tempo, orologio, squadra, chi=(), casa=0, ospite=0, **extra):
    return {"type": {"id": str(tipo), "text": nome_tipo}, "text": testo, "period": {"number": tempo},
            "clock": {"displayValue": orologio}, "homeScore": casa, "awayScore": ospite,
            "team": {"id": str(squadra)} if squadra else None,
            "participants": [{"athlete": {"id": str(c)}} for c in chi], **extra}


def _riepilogo():
    box = {"players": [
        {"team": {"id": "150"}, "statistics": [{"keys": CHIAVI, "athletes": [
            _atleta(11, "Cooper Flagg", ["30", "5", "2-3", "1-1", "0-0", "1", "0", "1", "0", "0", "0", "1", "1"]),
            _atleta(12, "Kon Knueppel", ["10", "0", "0-0", "0-0", "0-0", "0", "1", "0", "0", "0", "0", "0", "0"], False),
            {"athlete": {"id": "13", "displayName": "Non Entrato"}, "didNotPlay": True, "stats": []}]}]},
        {"team": {"id": "261"}, "statistics": [{"keys": CHIAVI, "athletes": [
            _atleta(21, "TJ Long", ["40", "2", "1-2", "0-0", "0-1", "0", "0", "1", "0", "1", "0", "0", "1"])]}]}],
        "teams": [{"team": {"id": "150"}, "statistics": [{"name": "offensiveRebounds", "displayValue": "1"},
                                                          {"name": "defensiveRebounds", "displayValue": "1"},
                                                          {"name": "totalTurnovers", "displayValue": "1"}]}]}
    tiro = {"shootingPlay": True}
    plays = [
        _azione(558, "JumpShot", "Cooper Flagg makes 23-foot three point jumper (Kon Knueppel assists)", 1, "19:30",
                150, (11, 12), 3, 0, scoringPlay=True, scoreValue=3, pointsAttempted=3,
                coordinate={"x": 25, "y": 22}, **tiro),
        _azione(572, "LayUpShot", "TJ Long misses driving layup", 1, "19:00", 261, (21,), 3, 0,
                scoringPlay=False, pointsAttempted=2, coordinate={"x": 24, "y": 1}, **tiro),
        _azione(618, "Block Shot", "Cooper Flagg Block.", 1, "19:00", 150, (11,), 3, 0),
        _azione(586, "Offensive Rebound", "Vermont Offensive Team Rebound.", 1, "18:58", 261, (), 3, 0),
        _azione(519, "PersonalFoul", "Foul on TJ Long.", 1, "18:40", 261, (21,), 3, 0),
        _azione(598, "Lost Ball Turnover", "TJ Long turnover", 1, "18:40", 261, (21,), 3, 0),
        _azione(584, "Substitution", "Cooper Flagg subbing out for Duke", 1, "9:59", 150, (11,), 3, 0),
        _azione(584, "Substitution", "Kon Knueppel subbing in for Duke", 1, "9:59", 150, (12,), 3, 0),
        _azione(540, "MadeFreeThrow", "TJ Long misses free throw 1 of 1", 2, "12:00", 261, (21,), 3, 0,
                scoringPlay=False, coordinate={"x": 25, "y": 0}, **tiro),
        _azione(449, "Dead Ball Rebound", "Duke Deadball Team Rebound.", 2, "12:00", 150, (), 3, 0),
        _azione(572, "LayUpShot", "TJ Long makes layup", 2, "0:30", 261, (21,), 3, 2,
                scoringPlay=True, scoreValue=2, pointsAttempted=2, coordinate={"x": -214748340, "y": -214748365}, **tiro),
        _azione(574, "DunkShot", "Cooper Flagg makes 1-foot dunk", 3, "4:00", 150, (11,), 5, 2,
                scoringPlay=True, scoreValue=2, pointsAttempted=2, coordinate={"x": 25, "y": 0}, **tiro),
        _azione(402, "End Game", "End of Game", 3, "0:00", None, (), 5, 2),
    ]
    return {"header": {"competitions": [{"status": {"type": {"completed": True}}, "competitors": [
        {"homeAway": "home", "team": {"id": "150"}, "score": "5", "linescores": [{"displayValue": "3"}, {"displayValue": "0"}, {"displayValue": "2"}]},
        {"homeAway": "away", "team": {"id": "261"}, "score": "2", "linescores": [{"displayValue": "0"}, {"displayValue": "2"}, {"displayValue": "0"}]}]}]},
        "format": {"regulation": {"periods": 2, "clock": 1200.0}, "overtime": {"clock": 300.0}},
        "boxscore": box, "plays": plays}


def _partita():
    righe, _ = ncaa.calendario_da_eventi(EVENTI, ACC, "x2627")
    return dict(righe[1], punti_casa=5, punti_ospite=2)


def test_partita_nel_formato_fiba():
    d = ncaa.fiba(_riepilogo(), _partita())
    casa, ospite = d["tm"]["1"], d["tm"]["2"]
    assert (casa["score"], ospite["score"]) == (5, 2) and G.finita(d)
    flagg = casa["pl"]["1"]
    assert (flagg["firstName"], flagg["familyName"], flagg["starter"], flagg["sMinutes"]) == ("Cooper", "Flagg", 1, "30:00")
    assert (flagg["sTwoPointersMade"], flagg["sTwoPointersAttempted"], flagg["sThreePointersMade"]) == (1, 2, 1)
    assert flagg["assistId"] == G.giocatore_id("ncaam", "id11", "") and flagg["photoS"].endswith("/11.png")
    assert len(casa["pl"]) == 2                                   # chi non è entrato resta fuori
    assert ospite["pl"]["1"]["sBlocksReceived"] == 1              # stoppata sul tiro sbagliato
    # riga «Squadra»: totali ufficiali meno i giocatori
    assert (casa["tot_sReboundsTeamOffensive"], casa["tot_sReboundsTeamDefensive"], casa["tot_sTurnoversTeam"]) == (1, 0, 0)
    az = [(e["period"], e["periodType"], e["gt"], e["tno"], e["pno"], e["actionType"], e["subType"]) for e in d["pbp"]]
    # due tempi da 20': 19:30 del primo tempo -> primo periodo a 9:30; 9:59 -> secondo periodo
    assert az[0] == (1, "REGULAR", "09:30", 1, 1, "3pt", "jumpshot")
    assert az[1] == (1, "REGULAR", "09:30", 1, 2, "assist", "")
    assert az[2][5:] == ("2pt", "drivinglayup") and az[3][3:6] == (1, 1, "block")
    assert az[4] == (1, "REGULAR", "08:58", 2, 0, "rebound", "offensive")           # rimbalzo di squadra
    # fallo e palla persa dello stesso giocatore nello stesso istante: fallo in attacco
    assert az[5][5:] == ("foul", "offensive") and az[6][5:] == ("turnover", "offensive")
    assert az[7] == (2, "REGULAR", "09:59", 1, 1, "substitution", "out") and az[8][4:] == (2, "substitution", "in")
    # secondo tempo: 12:00 -> terzo periodo; il rimbalzo a palla morta non è un rimbalzo
    assert az[9] == (3, "REGULAR", "02:00", 2, 1, "freethrow", "1of1")
    assert az[10] == (4, "REGULAR", "00:30", 2, 1, "2pt", "layup")
    assert az[11] == (1, "OVERTIME", "04:00", 1, 1, "2pt", "dunk")                  # supplementare
    assert az[-1][5:] == ("game", "end") and (d["pbp"][-1]["s1"], d["pbp"][-1]["s2"]) == (5, 2)
    # posizione dei tiri: metri dalla linea di fondo (canestro a 1,575 m) in percentuale del campo FIBA
    tiri = {s["actionNumber"]: (s["x"], s["y"]) for s in casa["shot"] + ospite["shot"]}
    assert tiri[1] == (round((1.575 + 22 * 0.3048) / 28 * 100, 2), 50.0)
    assert len(tiri) == 3                                          # il tiro senza posizione resta senza
    # punti per periodo dalla cronaca, tolleranza sui minuti (arrotondati all'intero)
    assert [casa.get(f"p{i}_score") for i in (1, 2, 3, 4, 5)] == [3, 0, 0, 0, 2]
    assert d["tolleranza_minuti"] == 1.5
    box = G.tabellino(d, "ncaam", ("Duke Blue Devils", "Vermont Catamounts"))
    assert box["casa"]["totali"]["minuti"] == 225 and box["casa"]["totali"]["punti"] == 5


def test_cronaca_incompleta_resta_il_tabellino():
    s = _riepilogo()
    s["plays"] = s["plays"][:3]                                    # la cronaca si ferma sul 3-0…
    s["header"]["competitions"][0]["competitors"][0]["score"] = "12"   # …ma è finita 12-2
    d = ncaa.fiba(s, _partita())
    assert [e["actionType"] for e in d["pbp"]] == ["game"] and not d["tm"]["1"]["shot"]
    assert [d["tm"]["1"].get(f"p{i}_score") for i in (2, 4, 5)] == [3, 0, 2]       # i punti di ogni tempo
    s["boxscore"]["players"] = []
    assert ncaa.fiba(s, _partita()) is None                        # senza tabellino: non disponibile


class _Risposta:
    def __init__(self, dati):
        self.dati = dati

    def raise_for_status(self):
        pass

    def json(self):
        return self.dati


class _Client:
    n_requests = 0

    def __init__(self):
        self.chieste = []

    def get(self, url, params=None, headers=None):
        self.chieste.append((url.rsplit("/", 1)[-1], dict(params or {})))
        if url.endswith("/scoreboard"):
            return _Risposta({"events": EVENTI if params["dates"] == 2026 else []})
        return _Risposta(_riepilogo())


def test_importazione_e_squadre_ospiti(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CRONACA_DIR", tmp_path / "cronaca")
    monkeypatch.setattr(ncaa, "CACHE", tmp_path / "cache")
    conn = db.connect(tmp_path / "prova.sqlite")
    client = _Client()
    partite = [g for g in ncaa.calendario(client, ACC, "x2627", conn=conn) if g["gameid"] == "ncaam_acc_2"]
    partite[0].update(punti_casa=5, punti_ospite=2)
    assert [p["dates"] for _, p in client.chieste] == [2026, 2027]
    s = G.aggiorna(conn, client, "ncaam_acc", "x2627", partite, scarica=ncaa.scarica)
    assert (s["nuove"], s["errori"], s["dalla_fonte"]) == (1, [], [])
    # la stessa partita nell'altra conference non si scarica di nuovo
    assert ncaa.scarica(client, dict(partite[0], gameid="ncaam_aeast_2", campionato="ncaam_aeast"))["tm"]["1"]["score"] == 5
    assert [u for u, _ in client.chieste].count("summary") == 1
    duke, vermont = G.squadra_id("ncaam", "Duke Blue Devils"), G.squadra_id("ncaam", "Vermont Catamounts")
    # Vermont resta nella sua conference e nella ACC è ospite
    assert dict(conn.execute("SELECT squadra_id, campionato_id FROM squadre")) [vermont] == "ncaam_aeast"
    assert db.ospiti(conn, "x2627") == {("x2627", "ncaam_acc", vermont)}
    bs = A.load_box_squadra(conn, "x2627")
    assert list(bs["squadra_id"]) == [duke] and int(bs["opp_punti"].iloc[0]) == 2       # l'avversaria resta in opp_
    assert set(A.load_box_squadra(conn, "x2627", ospiti=True)["squadra_id"]) == {duke, vermont}
    assert set(A.load_box_giocatore(conn, "x2627")["squadra_id"]) == {duke}
    assert set(A.load_box_giocatore(conn, "x2627", ospiti=True)["squadra_id"]) == {duke, vermont}
    assert len(A.game_quality(conn, "x2627")) == 1
    # nel gruppo della conference: ospiti fuori dalle analisi, dentro i tabellini della partita
    ctx = Contesto(db.connect(tmp_path / "prova.sqlite", readonly=True), "x2627", "ncaam_acc")
    assert ctx.ospiti == {vermont} and set(ctx.bs_tutte["squadra_id"]) == {duke, vermont}
    assert set(ctx.players["squadra_id"]) == {duke}
    # anche le tabelle della stagione ricavate dalla cronaca: l'ospite resta solo nella cronaca
    assert set(ctx.ev["squadra_id"].dropna()) == {duke, vermont}
    for tab in (ctx.origins, ctx.momenti, ctx.fasi_tiro["attacco"], ctx.fasi_tiro["difesa"], ctx.runs_,
                ctx.on_off, ctx.lineups, ctx.shots, ctx.origini_concesse):
        assert tab.empty or set(tab["squadra_id"]) == {duke}
    assert not ctx.momenti.empty and set(ctx.momenti["squadre"]) == {1}
    # il contesto generale non contiene le conference NCAA; del_gruppo apre quella della squadra
    tutto = Contesto(db.connect(tmp_path / "prova.sqlite", readonly=True), "x2627")
    assert tutto.bs.empty
    senza = db.senza_campionati_con_ospiti(db.connect(tmp_path / "prova.sqlite", readonly=True))
    assert senza.execute("SELECT COUNT(*) FROM partite").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM partite").fetchone()[0] == 1
    # il bonus dei falli vale per tempo: nelle conference a due tempi non si calcola
    assert ctx.bonus.empty
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "prova.sqlite")
    aperti = {}
    suo = del_gruppo(tutto, duke, aperti)
    assert suo.famiglia == "ncaam_acc" and del_gruppo(tutto, duke, aperti) is suo and del_gruppo(suo, duke) is suo


def test_stessa_partita_vista_da_due_conference():
    from basket import invio_email as I
    assert I._stessa_partita("x2627_ncaam_acc_401", "x2627_ncaam_sec_401")
    assert not I._stessa_partita("x2627_ncaam_acc_401", "x2627_ncaam_sec_402")
    assert not I._stessa_partita("x2627_ncaam_acc_401", "x2526_ncaam_sec_401")
    assert I._stessa_partita("x2627_lba_12", "x2627_lba_12") and not I._stessa_partita("x2627_lba_12", "x2627_plk_12")


def test_senza_iscritte_nessun_ospite(tmp_path):
    conn = db.connect(tmp_path / "vuoto.sqlite")
    assert not db.ha_iscritte(conn) and db.ospiti(conn) == set()
    df = pd.DataFrame({"stagione": ["x2627"], "campionato_id": ["lba"], "squadra_id": [1]})
    assert A._senza_ospiti(df, conn, "x2627") is df


def test_avversaria_fuori_conference_aggiunta_al_gruppo(tmp_path):
    """Lo scouting di un'avversaria di un'altra conference: entra nel gruppo di chi la studia con tutta la
    sua stagione, senza doppioni e senza posto in classifica."""
    conn = db.connect(tmp_path / "prova.sqlite")
    partite = [("ncaam_acc", 10, 1, 2), ("ncaam_acc", 20, 1, 3),            # 20: ACC contro America East
               ("ncaam_aeast", 20, 1, 3), ("ncaam_aeast", 30, 3, 4), ("ncaam_aeast", 40, 5, 3),
               ("ncaam_aeast", 50, 4, 6)]
    for camp in ("ncaam_acc", "ncaam_aeast"):
        db.upsert_campionato(conn, camp, "x2627", camp)
    for sq, camp in ((1, "ncaam_acc"), (2, "ncaam_acc"), (3, "ncaam_aeast"), (4, "ncaam_aeast"),
                     (5, "ncaam_sec"), (6, "ncaam_sec")):
        db.upsert_squadra(conn, sq, f"Squadra {sq}", camp, "x2627")
    for camp, n, casa, osp in partite:
        pid = f"x2627_{camp}_{n}"
        conn.execute("INSERT INTO partite (partita_id, gameid, campionato_id, stagione, giornata, data, "
                     "squadra_casa_id, squadra_ospite_id, punti_casa, punti_ospite) VALUES (?,?,?,?,1,'2026-11-10',?,?,70,60)",
                     (pid, f"{camp}_{n}", camp, "x2627", casa, osp))
        conn.execute("INSERT INTO calendario (partita_id, gameid, campionato_id, stagione, giornata, data, "
                     "squadra_casa_id, squadra_ospite_id) VALUES (?,?,?,?,1,'2026-11-10',?,?)",
                     (pid, f"{camp}_{n}", camp, "x2627", casa, osp))
        for sq, avv, c, pt, sub in ((casa, osp, 1, 70, 60), (osp, casa, 0, 60, 70)):
            conn.execute("INSERT INTO box_squadra (partita_id, squadra_id, avversario_id, casa, punti, punti_subiti) "
                         "VALUES (?,?,?,?,?,?)", (pid, sq, avv, c, pt, sub))
    db.salva_iscritte(conn, "ncaam_acc", "x2627", [1, 2])
    db.salva_iscritte(conn, "ncaam_aeast", "x2627", [3, 4])
    conn.commit()

    def aperta():
        return db.limita(db.connect(tmp_path / "prova.sqlite", readonly=True), ["ncaam_acc"])

    c = aperta()
    assert db.squadra_aggiunta(c) is None and db.aggiungi_squadra(c, "ncaam_acc", 2) is None      # già iscritta
    assert db.aggiungi_squadra(c, "ncaam_acc", 6) is None                                         # senza conference
    assert db.aggiungi_squadra(c, "ncaam_acc", 3) == "ncaam_aeast" and db.squadra_aggiunta(c) == (3, "ncaam_acc")
    # le partite della ACC più quelle della squadra aggiunta nell'altra conference: la 20 una volta sola
    ids = sorted(r[0] for r in c.execute("SELECT partita_id FROM partite"))
    assert ids == ["x2627_ncaam_acc_10", "x2627_ncaam_acc_20", "x2627_ncaam_aeast_30", "x2627_ncaam_aeast_40"]
    assert {r[0] for r in c.execute("SELECT campionato_id FROM partite")} == {"ncaam_acc"}
    assert sorted(r[0] for r in c.execute("SELECT partita_id FROM calendario")) == ids
    assert c.execute("SELECT COUNT(*) FROM box_squadra").fetchone()[0] == 8
    # la squadra aggiunta è iscritta, le sue avversarie delle altre conference restano ospiti
    assert {q for _, _, q in db.ospiti(c, "x2627")} == {4, 5}
    bs = A.load_box_squadra(c, "x2627")
    assert bs.groupby("squadra_id").size().to_dict() == {1: 2, 2: 1, 3: 3}
    # una connessione nuova non ne risente
    assert {q for _, _, q in db.ospiti(aperta(), "x2627")} == {3}
    assert config.campionati_famiglia(config.famiglia_con("ncaam_acc", 3)) == ("ncaam_acc",)
    assert config.lega("ncaam_acc") == "ncaam" and config.lega("lba") is None
    assert config.conferenza("ncaaw_bigeast") == "Big East"


def _due_conference(tmp_path):
    """Due conference con una partita in comune (la 20, in archivio due volte) e una squadra non iscritta."""
    conn = db.connect(tmp_path / "prova.sqlite")
    partite = [("ncaam_acc", 10, 1, 2), ("ncaam_acc", 20, 1, 3), ("ncaam_aeast", 20, 1, 3),
               ("ncaam_aeast", 30, 3, 4), ("ncaam_aeast", 40, 5, 3)]
    for camp in ("ncaam_acc", "ncaam_aeast"):
        db.upsert_campionato(conn, camp, "x2627", camp)
    for sq, camp in ((1, "ncaam_acc"), (2, "ncaam_acc"), (3, "ncaam_aeast"), (4, "ncaam_aeast"), (5, "ncaam_sec")):
        db.upsert_squadra(conn, sq, f"Squadra {sq}", camp, "x2627")
    for camp, n, casa, osp in partite:
        pid = f"x2627_{camp}_{n}"
        conn.execute("INSERT INTO partite (partita_id, gameid, campionato_id, stagione, giornata, data, "
                     "squadra_casa_id, squadra_ospite_id, punti_casa, punti_ospite) VALUES (?,?,?,?,1,'2026-11-10',?,?,70,60)",
                     (pid, f"{camp}_{n}", camp, "x2627", casa, osp))
        conn.execute("INSERT INTO calendario (partita_id, gameid, campionato_id, stagione, giornata, data, "
                     "squadra_casa_id, squadra_ospite_id) VALUES (?,?,?,?,1,'2026-11-10',?,?)",
                     (pid, f"{camp}_{n}", camp, "x2627", casa, osp))
        for sq, avv, c, pt, sub in ((casa, osp, 1, 70, 60), (osp, casa, 0, 60, 70)):
            t3 = 6 + sq                               # tabellino completo, diverso da squadra a squadra
            conn.execute(
                "INSERT INTO box_squadra (partita_id, squadra_id, avversario_id, casa, minuti, punti, punti_subiti, "
                "t2m, t2a, t3m, t3a, tlm, tla, rimb_off, rimb_dif, rimb_tot, assist, perse, recuperate, stoppate, "
                "stoppate_subite, falli_commessi, falli_subiti, valutazione) "
                "VALUES (?,?,?,?,200,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, sq, avv, c, pt, sub, (pt - 3 * t3 - 10) // 2, 40, t3, 22, 10, 14, 8 + sq, 24, 32 + sq, 14,
                 10 + sq, 6, 3, 2, 18, 17, pt))
    db.salva_iscritte(conn, "ncaam_acc", "x2627", [1, 2])
    db.salva_iscritte(conn, "ncaam_aeast", "x2627", [3, 4])
    conn.commit()
    conn.close()
    return tmp_path / "prova.sqlite"


def test_lega_intera_ogni_partita_una_volta(tmp_path):
    """La vista nazionale: tutte le conference come un campionato solo (codice della lega), la partita tra
    due conference una volta sola, iscritte tutte le squadre delle conference."""
    percorso = _due_conference(tmp_path)
    c = db.lega_intera(db.connect(percorso, readonly=True), "ncaam", ["ncaam_acc", "ncaam_aeast"])
    ids = sorted(r[0] for r in c.execute("SELECT partita_id FROM partite"))
    assert ids == ["x2627_ncaam_acc_10", "x2627_ncaam_acc_20", "x2627_ncaam_aeast_30", "x2627_ncaam_aeast_40"]
    assert {r[0] for r in c.execute("SELECT campionato_id FROM partite")} == {"ncaam"}
    assert sorted(r[0] for r in c.execute("SELECT partita_id FROM calendario")) == ids
    assert c.execute("SELECT COUNT(*) FROM box_squadra").fetchone()[0] == 8
    assert {q for _, _, q in db.ospiti(c, "x2627")} == {5}                  # non iscritta a nessuna conference
    bs = A.load_box_squadra(c, "x2627")
    assert bs.groupby("squadra_id").size().to_dict() == {1: 2, 2: 1, 3: 3, 4: 1}
    assert set(bs["campionato_id"]) == {"ncaam"}
    # la lega intera è un campionato «virtuale»: regole, genere e nome vengono dalle sue conference
    assert config.lega("ncaam") == "ncaam" and config.conferenza("ncaam") == "Tutte"
    assert "ncaam_acc" in config.conferenze("ncaam") and "ncaaw_acc" not in config.conferenze("ncaam")
    assert config.scheda("ncaam").get("tempi") == 2 and not config.scheda("ncaaw").get("tempi")
    assert "ncaaw" in config.FEMMINILI and "ncaam" not in config.FEMMINILI and "ncaam" in config.A_TEMPI
    assert config.campionati_famiglia(config.famiglia("ncaam")) == ("ncaam",)


def test_contesto_nazionale_senza_cronaca(tmp_path, monkeypatch):
    """Il contesto della lega intera lavora sui soli tabellini: nessuna cronaca letta, classifica di tutte."""
    percorso = _due_conference(tmp_path)
    monkeypatch.setattr(config, "CRONACA_DIR", tmp_path / "cronaca")
    monkeypatch.setitem(config.CAMPIONATI_GENIUS, "ncaam_aeast",
                        dict(config.CAMPIONATI_GENIUS["ncaam_acc"], nome="America East"))
    ctx = Contesto(db.connect(percorso, readonly=True), "x2627", "ncaam")
    assert ctx.senza_cronaca and ctx.ev.empty and ctx.stints.empty
    assert sorted(ctx.profile["squadra_id"]) == [1, 2, 3, 4]
    assert set(ctx.profile["campionato_id"]) == {"ncaam"}
    assert not Contesto(db.connect(percorso, readonly=True), "x2627", "ncaam_acc").senza_cronaca


def test_posizioni_nazionali(tmp_path, monkeypatch):
    """Le voci chiave di una squadra su tutta la lega, accanto a quelle di conference."""
    from basket import lingua
    from basket import nazionale as NZ
    percorso = _due_conference(tmp_path)
    monkeypatch.setitem(config.CAMPIONATI_GENIUS, "ncaam_aeast",
                        dict(config.CAMPIONATI_GENIUS["ncaam_acc"], nome="America East"))
    conn = db.connect(percorso, readonly=True)
    tot = NZ.riepilogo(conn, "ncaam", "x2627")
    assert sorted(tot["squadra_id"]) == [1, 2, 3, 4]
    assert NZ.posizioni(conn, "a2", 1, "x2627") is None                      # non è una conference
    assert NZ.posizioni(conn, "ncaam", 1, "x2627") is None                   # già la lega intera
    assert NZ.posizioni(conn, "ncaam_acc", 5, "x2627") is None               # non iscritta
    p = NZ.posizioni(conn, "ncaam_acc", 1, "x2627")
    assert p["nome"] == "NCAA MBB" and p["squadre"] == 4
    assert all(v["squadre"] == 4 and 1 <= v["posizione"] <= 4 for v in p["voci"])
    testo = NZ.striscia(conn, "ncaam_aeast", 3, "x2627")
    assert testo.startswith("Posizioni in tutta la NCAA MBB (4 squadre) · ")
    with lingua.in_lingua("en"):
        assert lingua.traduci(testo).startswith("Ranks across all of NCAA MBB (4 teams) · ")
