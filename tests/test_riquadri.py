"""Pagine a riquadri: griglia, catalogo dello Scouting e traduzioni dei testi nuovi."""

import pytest

pytest.importorskip("streamlit")

from basket import lingua
from dashboard import riquadri as RQ
from dashboard.riquadri import Riquadro


def _r(chiave, larghezza, base=False):
    return Riquadro(chiave, chiave.title(), lambda cx: None, larghezza=larghezza, base=base)


def test_griglia_a_sei_colonne():
    righe = RQ.impagina([_r("a", 4), _r("b", 2), _r("c", 4), _r("d", 3), _r("e", 6), _r("f", 2), _r("g", 2)])
    assert [[x.chiave for x in riga] for riga in righe] == [["a", "b"], ["c"], ["d"], ["e"], ["f", "g"]]
    assert RQ.impagina([]) == []
    assert len(RQ.impagina([_r("x", 9)])) == 1         # larghezze fuori scala: una riga intera


def test_catalogo_dello_scouting():
    from dashboard import scouting_ui as SC
    chiavi = [r.chiave for r in SC.CATALOGO]
    assert len(chiavi) == len(set(chiavi)) and all(c.replace("_", "").isalnum() for c in chiavi)
    base = [r for r in SC.CATALOGO if r.base]
    assert [r.chiave for r in base] == ["sintesi", "four_factors", "giocatori", "ultime", "rotazione"]
    # la vista essenziale riempie le righe: 4+2, 4+2, 6
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina(base)] == [6, 6, 6]
    assert all(r.filtri for r in base[:4])              # i riquadri essenziali seguono i filtri
    assert {r.gruppo for r in SC.CATALOGO} == {"Squadra", "Giocatori", "Quintetti e rotazioni",
                                                "Gioco (dalla cronaca)", "Preparazione"}


def test_testi_dei_riquadri_in_inglese():
    from dashboard import scouting_ui as SC
    testi = [*RQ.ULTIME, *RQ.LUOGO, *RQ.ESITO, "Filtri", "Azzera i filtri", "Aggiungi un riquadro",
             "Personalizza la pagina", "Vista essenziale", "Tutti i riquadri", "non segue i filtri"]
    testi += [r.titolo for r in SC.CATALOGO] + [r.gruppo for r in SC.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []


def test_catalogo_della_mia_squadra():
    from dashboard import mia_ui as MI
    from dashboard import scouting_ui as SC
    chiavi = [r.chiave for r in MI.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    base = [r.chiave for r in MI.CATALOGO if r.base]
    assert base == ["sintesi", "four_factors", "aree", "ultime", "obiettivi_ff", "giocatori"]
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in MI.CATALOGO if r.base])] == [6, 6, 6, 6]
    # la preparazione della partita resta dello scouting; i riquadri presi da lì non entrano nella vista essenziale
    assert not {"chiavi", "obiettivi", "giochi", "note"} & set(chiavi)
    assert not any(r.base for r in MI.CATALOGO if r.chiave in MI._DA_SCOUTING)
    assert all(r.base for r in SC.CATALOGO if r.chiave == "rotazione")     # lo scouting non cambia
    testi = [r.titolo for r in MI.CATALOGO] + [r.gruppo for r in MI.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []
