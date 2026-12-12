"""Gruppi di campionati: la piattaforma apre in memoria solo il gruppo del campionato scelto."""
import sqlite3

from basket import config, db


def test_ogni_campionato_ha_un_gruppo():
    assert config.famiglia("ita2") == config.famiglia("ita3_b") == "lnp"
    # club in campionato e in coppa: stesso gruppo, così il passaggio tra le due è immediato
    assert config.famiglia("lba") == config.famiglia("euroleague") == config.famiglia("eurocup_c") == "lba"
    assert config.famiglia("lbf_a2_a") == "lbf"
    assert config.famiglia("nuova_lega") == "nuova_lega"
    tutti = [c for camps in config.FAMIGLIE.values() for c in camps]
    # le leghe intere (NCAA con tutte le conference) non sono in archivio: si aprono da sole, a richiesta
    veri = [c for c in config.CAMPIONATI if c not in config.LEGHE]
    assert sorted(tutti) == sorted(veri) and len(tutti) == len(set(tutti))
    assert all(config.famiglia(k) == k and config.campionati_famiglia(k) == (k,) for k in config.LEGHE)


def test_connessione_limitata_ai_campionati(tmp_path):
    f = tmp_path / "prova.sqlite"
    conn = db.connect(f)
    conn.executemany("INSERT INTO squadre (squadra_id, nome) VALUES (?, ?)", [(1, "Uno"), (2, "Due")])
    conn.executemany("INSERT INTO partite (partita_id, gameid, campionato_id, stagione, giornata, "
                     "squadra_casa_id, squadra_ospite_id, punti_casa, punti_ospite) VALUES (?, ?, ?, 'x', 1, 1, 2, 0, 0)",
                     [("a", "1", "ita2"), ("b", "2", "lba"), ("c", "3", "euroleague")])
    conn.commit()
    ro = db.connect(f, readonly=True)
    db.limita(ro, config.campionati_famiglia("lba"))
    assert sorted(r[0] for r in ro.execute("SELECT partita_id FROM partite")) == ["b", "c"]
    db.limita(ro, ["ita2"])                                  # si può cambiare gruppo
    assert [r[0] for r in ro.execute("SELECT partita_id FROM partite")] == ["a"]
    # le altre connessioni (e il file) vedono tutto
    assert sqlite3.connect(f).execute("SELECT COUNT(*) FROM partite").fetchone()[0] == 3


def test_find_team_sceglie_tra_identificativi_dello_stesso_club():
    import sqlite3

    from basket import config, scouting
    c = sqlite3.connect(":memory:")
    c.executescript("""
        CREATE TABLE squadre(squadra_id INTEGER, nome TEXT);
        CREATE TABLE partite(partita_id TEXT, stagione TEXT, campionato_id TEXT);
        CREATE TABLE box_squadra(partita_id TEXT, squadra_id INTEGER);
    """)
    c.executemany("INSERT INTO squadre VALUES (?,?)",
                  [(1, "Armani Olimpia Milano"), (2, "Olimpia Milano"), (3, "EA7 Olimpia Milano Vecchia"),
                   (4, "Maxima Roma"), (5, "Maxima Roma")])
    c.executemany("INSERT INTO partite VALUES (?,?,?)",
                  [("a", config.STAGIONE, "lba"), ("b", config.STAGIONE, "euroleague"),
                   ("c", "2020-21", "lba"), ("d", config.STAGIONE, "lba"), ("e", config.STAGIONE, "eurocup_b")])
    c.executemany("INSERT INTO box_squadra VALUES (?,?)", [("a", 1), ("b", 2), ("c", 3), ("d", 4), ("e", 5)])
    assert [t[0] for t in scouting.find_team(c, "Armani Olimpia Milano")] == [1]
    assert [t[0] for t in scouting.find_team(c, "Olimpia Milano")] == [2]        # nome esatto
    assert [t[0] for t in scouting.find_team(c, "Maxima Roma")] == [4]           # campionato, non coppa
    assert [t[0] for t in scouting.find_team(c, "Olimpia")] == [1]               # stagione in corso, campionato
    assert scouting.find_team(c, "Nessuna") == []
