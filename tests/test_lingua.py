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
    # (e un testo del catalogo con l'iniziale maiuscola si traduce come quello in minuscolo)
    assert L.t("Media del campionato 88,4") == "League average 88.4"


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
        b = [x.replace("{c}", "{n}") for x in re.findall(r"\{(?:n\d*|s|c)\}", en)]   # {c}: numero senza ordinale
        if any(x.startswith("{n") and x != "{n}" for x in b):
            continue                                   # ordine cambiato con {n0}, {n1}
        if it in ("Media · {n} destra", "Media · {n} sinistra"):
            continue                                   # «45°» diventa «wing»
        assert sorted(a) == sorted(b), it


def test_paesi_solo_nel_pezzo_e_resto_tradotto(en):
    """Un testo con il paese e altri pezzi: si traduce anche il resto, non solo il paese."""
    assert L.t("Liga Endesa (Spagna) · 97 partite, fino alla 11ª giornata · modalità demo") == \
        "Liga Endesa (Spain) · 97 games, through the 11th round · demo mode"
    assert L.t("Basketligan (Svezia)") == "Basketligan (Sweden)"


def test_ordinali_gia_inglesi_e_motivi(en):
    assert L.t("Perché: Palle perse % 15,3 (12° su 18, media 14,7)") == "Why: Turnover % 15.3 (12th of 18, avg 14.7)"
    assert L.t("Palle perse % 15.3 (12th su 18, media 14.7)") == "Turnover % 15.3 (12th of 18, avg 14.7)"


def test_esatto_non_traduce_a_pezzi(en):
    assert L.esatto("Metà campo") == "Half court"
    assert L.esatto("Blocco · poi taglio al ferro dal lato debole") == "Blocco · poi taglio al ferro dal lato debole"


def test_attributi_html_tradotti(en):
    pytest.importorskip("streamlit")                     # l'aggiornamento notturno non installa Streamlit
    from dashboard import lingua_ui
    out = lingua_ui._html('<summary aria-label="Spiegazione: Leve della partita">?</summary>')
    assert 'aria-label="Explanation: Game levers"' in out


def test_componenti_con_lo_stesso_traduttore():
    """Le pagine dei componenti contengono la stessa versione di dashboard/traduttore_dom.js."""
    from pathlib import Path
    base = Path(__file__).resolve().parents[1] / "dashboard"
    js = (base / "traduttore_dom.js").read_text()
    for f in ("telestrator/index.html", "tocchi/index.html", "lavagna/componente/index.html"):
        assert js in (base / f).read_text(), f
    assert L.voci_componenti() is None
    with L.in_lingua("en"):
        assert L.voci_componenti()["Salva gioco"] == "Save play"


def test_home_del_club_in_inglese(en):
    """Le schede della Home viste da un club: titoli, righe e frasi dell'ultima partita."""
    for it, eng in [("Prossima partita", "Next game"), ("Ultima partita", "Last game"), ("La tua squadra", "Your team"),
                    ("Punteggio atteso", "Expected score"), ("4 giorni", "4 days"), ("Forma", "Form"),
                    ("Avvisi della settimana", "Alerts of the week"), ("Esci", "Log out"), ("Chiedi", "Ask")]:
        assert L.traduci(it) == eng
    assert L.traduci("Vinta: la voce che ha pesato di più è Liberi concessi per tiro (0.10, media stagionale 0.20)."
                     ).startswith("Won: the stat that weighed the most is Free throws allowed per shot")
    assert L.traduci("Prepara un allenamento di 90 minuti: 15 di riscaldamento, 30 di pick and roll 2c2, 25 di tiro, "
                     "20 di 5c5.").startswith("Prepare a 90-minute practice")


def test_locandina_in_inglese(en):
    pytest.importorskip("streamlit")
    from dashboard import locandina
    assert locandina.giornata(6) == "Round 6"
    assert locandina.quando("2026-12-12", "17:00") == "Saturday, December 12 · 17:00"
    with L.in_lingua("it"):
        assert locandina.giornata(6) == "6ª giornata"
        assert locandina.quando("2026-12-12", "17:00") == "Sabato 12 dicembre · ore 17:00"


def test_giornata_maiuscola_senza_ordinale():
    """Nelle intestazioni in maiuscolo «6ª GIORNATA» diventa «ROUND 6», non «ROUND 6th»."""
    L.imposta("en")
    try:
        assert L.traduci("REPORT POST-PARTITA · 6ª GIORNATA · 08/12/2026") == "POST-GAME REPORT · ROUND 6 · 08/12/2026"
        assert L.traduci("6ª giornata") == "6th round"
    finally:
        L.imposta(None)
