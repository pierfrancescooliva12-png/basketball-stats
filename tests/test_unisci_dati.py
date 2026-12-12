"""Scaricamento in parallelo: copie del database per gruppo di leghe, poi riunite nel principale."""

import sqlite3

import pytest

from basket import db
from basket import unisci_dati as U


def _partita(c, pid, camp, casa, osp, punti):
    c.execute("INSERT INTO partite (partita_id, gameid, campionato_id, stagione, giornata, squadra_casa_id, "
              "squadra_ospite_id, punti_casa, punti_ospite) VALUES (?,?,?,?,?,?,?,?,?)",
              (pid, pid, camp, "s", 1, casa, osp, punti, 70))
    c.execute("INSERT INTO box_squadra (partita_id, squadra_id, avversario_id, casa, punti) VALUES (?,?,?,?,?)",
              (pid, casa, osp, 1, punti))


def _base(path):
    c = db.connect(path)
    for sid, nome, camp in ((1, "A", "ita2"), (2, "B", "ita2"), (3, "C", "isr"), (4, "D", "isr")):
        c.execute("INSERT INTO squadre (squadra_id, nome, campionato_id, stagione) VALUES (?,?,?,?)",
                  (sid, nome, camp, "s"))
    for pid, camp, casa, osp in (("s_ita2_1", "ita2", 1, 2), ("s_isr_1", "isr", 3, 4)):
        _partita(c, pid, camp, casa, osp, 80)
    c.commit()
    c.close()


def _righe(path, sql):
    c = sqlite3.connect(path)
    try:
        return sorted(c.execute(sql).fetchall())
    finally:
        c.close()


def test_copie_riunite_per_campionato(tmp_path):
    principale = tmp_path / "lnp.sqlite"
    cartella = tmp_path / "parallelo"
    _base(principale)
    a, b = U.prepara(["lnp", "estere"], principale, cartella)
    # gruppo LNP: corregge il punteggio e aggiunge una partita di A2, rinomina una squadra
    c = sqlite3.connect(a)
    c.execute("UPDATE partite SET punti_casa = 81 WHERE partita_id = 's_ita2_1'")
    _partita(c, "s_ita2_2", "ita2", 2, 1, 90)
    c.execute("UPDATE squadre SET nome = 'A nuova' WHERE squadra_id = 1")
    c.commit(); c.close()
    # gruppo estero: toglie la partita israeliana (doppione) e il suo tabellino
    c = sqlite3.connect(b)
    c.execute("DELETE FROM box_squadra WHERE partita_id = 's_isr_1'")
    c.execute("DELETE FROM partite WHERE partita_id = 's_isr_1'")
    c.commit(); c.close()
    esito = U.unisci(principale, cartella)
    assert esito == {"lnp": {"ita2"}, "estere": {"isr"}}
    assert _righe(principale, "SELECT partita_id, punti_casa FROM partite") == [("s_ita2_1", 81), ("s_ita2_2", 90)]
    assert _righe(principale, "SELECT partita_id, punti FROM box_squadra") == [("s_ita2_1", 80), ("s_ita2_2", 90)]
    assert ("A nuova",) in _righe(principale, "SELECT nome FROM squadre")
    assert not cartella.exists()


def test_stesso_campionato_in_due_gruppi_non_tocca_il_principale(tmp_path):
    principale = tmp_path / "lnp.sqlite"
    cartella = tmp_path / "parallelo"
    _base(principale)
    for p in U.prepara(["uno", "due"], principale, cartella):
        c = sqlite3.connect(p)
        c.execute("UPDATE partite SET punti_casa = punti_casa + 1 WHERE campionato_id = 'ita2'")
        c.commit(); c.close()
    prima = _righe(principale, "SELECT partita_id, punti_casa FROM partite")
    with pytest.raises(RuntimeError, match="due gruppi"):
        U.unisci(principale, cartella)
    assert _righe(principale, "SELECT partita_id, punti_casa FROM partite") == prima


def test_nessuna_copia_nessun_cambio(tmp_path):
    assert U.unisci(tmp_path / "lnp.sqlite", tmp_path / "parallelo") == {}


def test_squadra_aggiornata_da_un_gruppo_resta_aggiornata(tmp_path):
    """Il gruppo che non tocca una squadra non deve rimettere il nome vecchio (le copie si riuniscono
    in ordine alfabetico: «aaa» dopo l'aggiornamento di «000»)."""
    principale = tmp_path / "lnp.sqlite"
    cartella = tmp_path / "parallelo"
    _base(principale)
    primo, _ = U.prepara(["000", "aaa"], principale, cartella)
    c = sqlite3.connect(primo)
    c.execute("UPDATE squadre SET nome = 'C nuova' WHERE squadra_id = 3")
    c.commit(); c.close()
    U.unisci(principale, cartella)
    assert _righe(principale, "SELECT nome FROM squadre WHERE squadra_id = 3") == [("C nuova",)]
