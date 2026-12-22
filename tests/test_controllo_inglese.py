"""Controllo dell'inglese: riconoscere i testi rimasti in italiano nei report per i club stranieri."""

import re

import pytest

from basket import avanzate as A
from basket import controllo_inglese as C
from basket import lingua


def test_riconosce_italiano_e_lascia_stare_inglese_e_nomi():
    assert C.parole_italiane("Who assists whom · canestri assisted")
    assert C.parole_italiane("Resa dal campo tra le più basse")
    assert C.parole_italiane("REALIZZAZIONE 12")
    assert not C.parole_italiane("Who assists whom · assisted baskets")
    assert not C.parole_italiane("Non-conference opponent (Metro): averages and ranks")
    assert not C.parole_italiane("Da Silva scored 12 points · IL · DEL")
    assert not C.parole_italiane("Andrés Pérez 14 pts", nomi=["Andrés Pérez"])


@pytest.fixture
def en():
    with lingua.in_lingua("en"):
        yield


def test_maiuscole_e_iniziale_maiuscola_dal_catalogo(en):
    assert lingua.traduci("Resa dal campo tra le più basse") == "Field goal efficiency among the lowest"
    assert lingua.traduci("IL TUO PROFILO") == "YOUR PROFILE"
    assert lingua.traduci("Chi serve chi · canestri assistiti") == "Who assists whom · assisted baskets"


def test_voci_avanzate_tradotte(en):
    """Le frasi delle voci avanzate (punti di forza e da migliorare del giocatore) sono tutte nel catalogo."""
    mancanti = []
    for _, _, voci in A.GRUPPI:
        for v in voci:
            for testo in (v.alto, v.basso):
                if testo and C.parole_italiane(lingua.traduci(re.sub(r"^.", lambda m: m.group(0).upper(), testo))):
                    mancanti.append(testo)
    assert not mancanti, mancanti


def test_report_giocatore_in_terza_persona_in_inglese(en):
    from basket import lingua
    for testo in ("Quanto gioco passa da lui e quanto rende", "Chi è in campo", "sopra la sua media",
                  "I giocatori del campionato più simili a lui", "Quanto è costante"):
        tradotto = lingua.t(testo)
        assert tradotto != testo and not re.search(r"\byou(r|rs)?\b", tradotto, re.IGNORECASE), tradotto


def test_frasi_composte_restano_intere():
    """Un {s} non prende un pezzo con separatori o un elenco; una nota in fondo non spezza il testo."""
    from basket import lingua
    with lingua.in_lingua("en"):
        assert lingua.t("Four Factors · vinte e perse, in casa e in trasferta") == "Four Factors · won and lost, home and away"
        assert lingua.t("Sopra la propria media: Anna Rossi (14 punti), Bea Neri (10 punti), Ciro Blu (13 punti).") == (
            "Above their average: Anna Rossi (14 points), Bea Neri (10 points), Ciro Blu (13 points).")
        assert lingua.t("Opp. TOV% (palle perse provocate): 16,2% (15,2 palle perse a partita) · 3° su 18 · "
                        "media del campionato 14,7%") == ("Opp. TOV% (forced turnovers): 16.2% (15.2 turnovers per game)"
                                                         " · 3rd of 18 · league average 14.7%")
        nota = lingua.t("I quintetti con almeno un minuto in campo, per minuti giocati. Non analizzati 4 quintetti "
                        "rimasti in campo meno di un minuto (2,1' in tutto). Punti: fatti-subiti con il quintetto in "
                        "campo; +/-: la differenza. Da 2, Da 3, TL: segnati/tentati (TL: tiri liberi). R.off e R.dif: "
                        "rimbalzi offensivi e difensivi; Rec: recuperi; Stopp.: stoppate. Poss.: possessi giocati; "
                        "Off e Def: punti segnati e subiti ogni 100 possessi; Net: la differenza. OR% e DR%: rimbalzi "
                        "offensivi e difensivi presi su quelli disponibili. ×3: tre difese di fila senza subire punti "
                        "(in tutta la partita Hawks 6). Con pochi possessi i valori oscillano molto. In questa partita "
                        "i quintetti ricostruiti si discostano fino a 1' dai minuti del tabellino per almeno un "
                        "giocatore: i valori sono indicativi.")
    assert not C.parole_italiane(nota), nota


def test_nome_con_particella_andato_a_capo():
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE giocatori (nome TEXT)")
    conn.execute("INSERT INTO giocatori VALUES ('Ana Beatriz Passos Alves da Silva')")
    nomi = sorted(C._nomi_da_togliere(conn), key=len, reverse=True)
    assert not C.parole_italiane("23 Ana Beatriz Passos Alves da\nSilva 12.4 3.1", nomi)
    assert not C.parole_italiane("23 Ana Beatriz Passos Alves\nda Silva 12.4 3.1", nomi)
    assert C.parole_italiane("Resa da tre punti", nomi)
