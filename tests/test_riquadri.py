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


def test_catalogo_della_scheda_giocatore():
    from dashboard import giocatore_ui as GI
    chiavi = [r.chiave for r in GI.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    base = [r.chiave for r in GI.CATALOGO if r.base]
    assert base == ["profilo", "andamento", "scheda", "game_log"]
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in GI.CATALOGO if r.base])] == [6, 6, 6]
    # andamento e game log seguono i filtri; gli altri dichiarano di restare sulla stagione
    assert {r.chiave for r in GI.CATALOGO if r.filtri} == {"andamento", "game_log"}
    testi = [r.titolo for r in GI.CATALOGO] + [r.gruppo for r in GI.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []


def test_partite_del_giocatore_nel_campione():
    """I filtri scelgono le partite della squadra: del giocatore restano quelle giocate tra quelle."""
    import pandas as pd

    from basket import spaccato as S
    from dashboard import giocatore_ui as GI

    bs = pd.DataFrame({"squadra_id": [1] * 4, "partita_id": [10, 11, 12, 13],
                       "data": ["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"],
                       "giornata": [1, 2, 3, 4], "casa": [1, 0, 1, 0], "vinta": [1, 0, 0, 1]})
    log = pd.DataFrame({"partita_id": [10, 11, 13], "punti": [8, 12, 20]})

    from types import SimpleNamespace
    a = SimpleNamespace(ctx=SimpleNamespace(bs=bs))
    tutte = GI._nel_campione(a, 1, log, S.Campione(None, None, None))
    assert list(tutte["partita_id"]) == [10, 11, 13]
    ultime2 = GI._nel_campione(a, 1, log, S.Campione(2, None, None))
    assert list(ultime2["partita_id"]) == [13]                    # la 12 non l'ha giocata
    fuori = GI._nel_campione(a, 1, log, S.Campione(None, "trasferta", None))
    assert list(fuori["partita_id"]) == [11, 13]


def test_catalogo_della_pagina_partite():
    from dashboard import partita_ui as PA
    chiavi = [r.chiave for r in PA.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    assert [r.chiave for r in PA.CATALOGO if r.base] == ["andamento", "box_casa", "box_ospite"]
    assert not any(r.filtri for r in PA.CATALOGO)                  # una partita sola: niente filtri sul campione
    # i box score ci sono sempre; il resto dichiara quando ha i dati (cronaca, mappa, leverage)
    assert [r.chiave for r in PA.CATALOGO if r.serve is None] == ["box_casa", "box_ospite"]
    testi = [r.titolo for r in PA.CATALOGO] + [r.gruppo for r in PA.CATALOGO] + [r.nota for r in PA.CATALOGO if r.nota]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []
    assert PA._giorno("2026-12-06") == "06/12/2026" and PA._giorno(None) == ""


def test_serie_aperta_e_menu_in_inglese():
    """La serie nella riga «Forma» («4 vittorie di fila») e il menu Previsioni, visti nella pagina in inglese."""
    with lingua.in_lingua("en"):
        assert lingua.traduci("4 vittorie di fila") == "4 wins in a row"
        assert lingua.traduci("2 sconfitte di fila") == "2 losses in a row"
        assert lingua.traduci("Previsioni") == "Predictions"
