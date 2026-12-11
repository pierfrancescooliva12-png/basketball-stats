"""Traduzione inglese dei testi di report e piattaforma."""
import json

import pytest

from basket import genere
from basket import lingua as L


@pytest.fixture
def en():
    with L.in_lingua("en"):
        yield


def test_italiano_di_base():
    assert L.attiva() == "it"
    assert L.t("Punti fatti") == "Punti fatti"
    assert genere.t("Punti fatti") == "Punti fatti"


def test_testi_fissi_e_numeri(en):
    assert L.t("Punti fatti") == "Points scored"
    assert L.t("88,4") == "88.4"
    assert L.t("12°") == "12th"
    assert L.t("1.234,5") == "1234.5"
    assert L.numero("21°") == "21st"
    assert L.numero("13°") == "13th"


def test_separatori_tag_e_prefissi(en):
    assert L.t("Quilmes · in attacco") == "Quilmes · on offense"
    assert L.t("<b>Punti fatti</b>") == "<b>Points scored</b>"
    assert L.t("• Punti fatti") == "• Points scored"


def test_nomi_propri_nei_modelli(en):
    assert L.t("Quilmes contro River") == "Quilmes vs River"
    assert L.t("Media Quilmes") == "Quilmes average"
    # {s} è un nome: un testo che inizia in minuscolo non è un nome
    assert L.t("Media del campionato 88,4") == "Media del campionato 88.4"


def test_nomi_del_contesto_mascherati(en):
    with L.con_nomi(["Fukushima Firebonds"]):
        assert L.t("Fukushima Firebonds") == "Fukushima Firebonds"


def test_paesi_nei_campionati(en):
    assert L.t("B.LEAGUE B.ONE (GIAPPONE)") == "B.LEAGUE B.ONE (JAPAN)"
    assert L.t("ABA League (Lega adriatica)") == "ABA League (Adriatic League)"
    assert L.t("NBB (Brasile)") == "NBB (Brazil)"


def test_femminile_in_inglese(en):
    with genere.femminile(True):
        assert genere.t("Con lui in campo e senza di lui") == "With her on court and without her"


def test_lingua_dei_campionati():
    assert L.di_campionato("ita2") == "it"
    assert L.di_campionato("lba") == "it"
    assert L.di_campionato("euroleague") == "it"
    assert L.di_campionato(None) == "it"
    assert L.di_campionato("bone") == "en"
    assert L.di_campionato("argf") == "en"


def test_catalogo_segnaposto_coerenti():
    """Ogni traduzione ha gli stessi segnaposto del testo italiano."""
    import re
    voci = {}
    for f in sorted(L._CARTELLA.glob("en*.json")):
        voci.update(json.loads(f.read_text(encoding="utf-8")))
    assert len(voci) > 900
    for it, en in voci.items():
        a = re.findall(r"\{(?:n\d*|s)\}", it)
        b = re.findall(r"\{(?:n\d*|s)\}", en)
        if any(x.startswith("{n") and x != "{n}" for x in b):
            continue                                   # ordine cambiato con {n0}, {n1}
        assert sorted(a) == sorted(b), it
