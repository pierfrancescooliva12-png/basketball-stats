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
    assert sorted(tutti) == sorted(config.CAMPIONATI) and len(tutti) == len(set(tutti))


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
