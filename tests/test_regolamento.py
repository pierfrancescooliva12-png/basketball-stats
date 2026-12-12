"""Regole che cambiano con il campionato: cronometro di tiro dei 30 secondi e due tempi (NCAA maschile)."""

import pandas as pd

from basket import config, lingua
from basket import pbp as P
from basket import regolamento as R
from basket import situazioni as SI

NCAAM = next(c for c in config.CAMPIONATI_GENIUS if c.startswith("ncaam_"))
NCAAW = next(c for c in config.CAMPIONATI_GENIUS if c.startswith("ncaaw_"))


def _ev(righe, camp, periodo=1):
    out = []
    for t, sq, tipo, *punti in righe:
        out.append({"campionato_id": camp, "partita_id": "p", "periodo": periodo, "secondi": t, "squadra_id": sq,
                    "avversario_id": 2 if sq == 1 else 1, "tipo": tipo, "punti": punti[0] if punti else 0})
    return pd.DataFrame(out)


def test_regole_solo_per_la_ncaa_maschile():
    r = R.di_campionato(NCAAM)
    assert (r.cronometro, r.riparte, r.fermo, r.tempi) == (30, 20, 60, 2)
    assert r.fasce() == ["30–20", "19–10", "9–0"] and r.fasce("-") == ["30-20", "19-10", "9-0"]
    assert R.di_campionato(NCAAW) == R.FIBA and R.di_campionato("a2") == R.FIBA
    assert R.FIBA.fasce() == ["24–16", "15–8", "7–0"]
    assert not R.diverse()
    with R.con(r):
        assert R.diverse() and R.attive() == r
    assert not R.diverse()


def test_fasi_di_tiro_su_30_secondi():
    righe = [(100, 1, "rimb_dif"), (107, 1, "tiro2_sbagliato"),        # 7": prima fascia in tutti e due
             (110, 2, "rimb_dif"), (129, 2, "tiro2_sbagliato"),        # 19": terza fascia sui 24, seconda sui 30
             (130, 1, "rimb_dif"), (156, 1, "tiro2_sbagliato"),        # 26": fuori dai 24, terza fascia sui 30
             (157, 2, "rimb_dif"), (189, 2, "tiro2_sbagliato")]        # 32": non classificato
    ncaa = P.tiri_per_fase(_ev(righe, NCAAM))
    fiba = P.tiri_per_fase(_ev(righe, "a2"))
    donne = P.tiri_per_fase(_ev(righe, NCAAW))
    assert list(ncaa["secondi_azione"]) == [7, 19, 26, 32]
    assert list(ncaa["fase"].fillna("–")) == ["0-8", "8-16", "16-24", "–"]
    assert list(fiba["fase"].fillna("–")) == ["0-8", "16-24", "–", "–"]
    assert list(donne["fase"].fillna("–")) == list(fiba["fase"].fillna("–"))


def test_cronometro_dopo_canestro_solo_nell_ultimo_minuto():
    """Nella NCAA maschile il cronometro di gioco si ferma dopo un canestro solo nell'ultimo minuto."""
    def secondi(camp, mancano):
        fine = 2400
        ev = _ev([(fine - mancano, 1, "tiro2_fatto", 2), (fine - mancano + 10, 2, "tiro2_sbagliato")], camp, periodo=4)
        return P.tiri_per_fase(ev)["secondi_azione"].iloc[1]
    assert secondi("a2", 90) == 10                                   # FIBA: fermo negli ultimi 2'
    assert secondi(NCAAM, 90) == 10 - P.RITARDO_RIMESSA              # NCAA maschile: a 1'30" corre ancora
    assert secondi(NCAAM, 50) == 10                                  # ultimo minuto: fermo


def test_testi_del_cronometro_e_dei_periodi():
    r = R.di_campionato(NCAAM)
    nota = "Tre blocchi di 8 secondi del cronometro dei 24 (24-16, 15-8, 7-0)."
    assert R.prima(nota) == nota                                     # fuori dal contesto non cambia nulla
    with R.con(r):
        assert R.prima(nota) == "Tre blocchi di 10 secondi del cronometro dei 30 (30-20, 19-10, 9-0)."
        assert R.prima("Inizio azione · 24–16\"") == "Inizio azione · 30–20\""
        assert R.prima("Syracuse 24–16 Duke") == "Syracuse 24–16 Duke"          # un punteggio resta com'è
        assert R.prima("Quarto per quarto") == "Periodo per periodo"
        assert R.prima("Q1") == "1T 20–10" and R.prima("Q4") == "2T 10–0"
        assert R.prima("Ultimi 5' del 4° quarto") == "Ultimi 5' del 2° tempo"
        assert R.prima("nel quarto peggiore del campionato") == "nel quarto peggiore del campionato"
        assert R.dopo("Quarter by quarter") == "Period by period"
        assert R.dopo("Q3") == "H2 20–10" and R.dopo("Quarters") == "Periods"
        assert R.dopo("the level of the best quarter of teams") == "the level of the best quarter of teams"


def test_traduzione_con_le_regole_ncaa():
    r = R.di_campionato(NCAAM)
    with lingua.in_lingua("en"):
        assert lingua.traduci("Quarto per quarto") == "Quarter by quarter"
        assert lingua.esatto("Quarti") == "Quarters"
        with R.con(r):
            assert lingua.traduci("Quarto per quarto") == "Period by period"
            assert lingua.esatto("Quarti") == "Periods"
            voci = lingua.voci_componenti()
            assert not [v for v in voci.values() if "uarter" in v]


def test_fasce_del_tag_sul_video():
    assert {"24-16", "15-8", "7-0", "30-20", "19-10", "9-0"} <= SI.FASCE_CRONOMETRO
    ev = _ev([(90, 1, "rimb_dif"), (128, 1, "tiro2_fatto", 2)], NCAAM)
    ev["n"] = range(len(ev))
    assert SI.esito(ev, 1, 101) is not None                           # entro 30 secondi
    assert SI.esito(ev.assign(campionato_id="a2"), 1, 101) is None    # oltre i 24
