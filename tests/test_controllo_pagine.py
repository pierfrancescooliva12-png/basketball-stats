"""Prova delle pagine: scelta dei club e testi visibili (la prova vera gira nelle verifiche giornaliere)."""

import sqlite3

from dashboard import controllo_pagine as C


def test_testo_visibile_senza_stili_e_tag():
    assert C._visibile("<style>.x{color:red}</style><b>Prossima</b> partita") == "Prossima  partita"
    assert C._visibile("<script>var a=1</script>") == ""


def test_club_da_provare_solo_nomi_unici():
    c = sqlite3.connect(":memory:")
    c.executescript("""
        CREATE TABLE squadre (squadra_id INTEGER, nome TEXT);
        CREATE TABLE partite (partita_id TEXT, campionato_id TEXT, stagione TEXT);
        CREATE TABLE box_squadra (partita_id TEXT, squadra_id INTEGER);
        INSERT INTO squadre VALUES (1, 'Doppia'), (2, 'Doppia'), (3, 'Unica'), (4, 'Straniera');
        INSERT INTO partite VALUES ('a', 'ita2', 's'), ('b', 'ita2', 's'), ('c', 'isr', 's');
        INSERT INTO box_squadra VALUES ('a', 1), ('b', 1), ('a', 3), ('c', 4);
    """)
    assert C.club_da_provare(c, quanti_esteri=1, stagione="s") == [("ita2", "Unica"), ("isr", "Straniera")]
