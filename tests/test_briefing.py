"""Briefing di una pagina: scelta delle tendenze, tipo di giocatore, PDF in italiano e in inglese."""

import io
from types import SimpleNamespace

import pandas as pd
import pytest

from basket import briefing as B
from basket import config


def _v(peso, debole=False, titolo="x"):
    return B._voce(peso, titolo, ["riga", ""], debole=debole)


def test_scelta_due_punti_forti_e_un_punto_debole():
    """Le due voci più marcate; poi il punto debole più marcato anche se meno marcato di altre voci."""
    voci = [_v(2.5, titolo="a"), _v(2.2, titolo="b"), _v(2.0, titolo="c"), _v(0.9, True, "debole"), _v(0.3, True, "piccola")]
    assert [t["titolo"] for t in B._scegli(voci)] == ["a", "b", "debole"]
    # se tra le prime due c'è già un punto debole, la terza entra solo se molto marcata
    voci = [_v(2.5, True, "a"), _v(2.2, titolo="b"), _v(1.6, titolo="c")]
    assert [t["titolo"] for t in B._scegli(voci)] == ["a", "b", "c"]
    voci = [_v(2.5, True, "a"), _v(2.2, titolo="b"), _v(1.2, titolo="c")]
    assert [t["titolo"] for t in B._scegli(voci)] == ["a", "b"]
    # sotto la soglia non è una tendenza; le righe vuote non si scrivono
    assert B._scegli([_v(B.SOGLIA - 0.1)]) == [] and _v(1)["righe"] == ["riga"]


def test_tipo_di_giocatore_dai_numeri():
    g = lambda **k: SimpleNamespace(**{"fga": 100, "t3a": 60, "t3a_pg": 5.0, "t3_pct": 40.0, "assist_pg": 1.0,  # noqa: E731
                                       "partite": 10, **k})
    assert B._tipo(g(), {}, {"assistiti_3": 90.0, "assistiti_2": 50.0}) == "Tiratore sugli scarichi"
    assert B._tipo(g(), {}, {"assistiti_3": 60.0, "assistiti_2": 50.0}) == "Tiratore dal palleggio"
    assert B._tipo(g(), {}, None) == "Tiratore"
    assert B._tipo(g(t3_pct=25.0), {}, None) == "Tira molto da 3"          # tanti tiri da 3, pochi canestri
    assert B._tipo(g(t3a=20, assist_pg=5.0), {}, None) == "Creatore di gioco"
    assert B._tipo(g(t3a=5), {"ferro": {"quota": 70.0}}, None) == "Finalizzatore al ferro"
    assert B._tipo(g(t3a=20), {}, {"assistiti_3": 90.0, "assistiti_2": 20.0}) == "Si crea il tiro"
    assert B._tipo(g(t3a=5), {}, None) == "Gioca vicino a canestro"
    assert B._tipo(g(t3a=30), {}, None) == "Dentro e fuori"


def test_zone_dalle_fasce_della_mappa():
    fasce = pd.DataFrame({"fascia": ["ferro", "area", "media_c", "tre_c", "angolo_sx"], "tiri": [50, 10, 10, 20, 10],
                          "segnati": [30, 4, 3, 8, 5], "pct_lega": [60.0, 40.0, 38.0, 34.0, 36.0],
                          "quota_lega": [35.0, 15.0, 3.0, 9.0, 4.0]})
    z = B._zone(fasce)
    assert z["ferro"]["pct"] == 60 and z["ferro"]["quota"] == 50
    assert z["tre"]["tiri"] == 30 and round(z["tre"]["pct"], 1) == 43.3 and z["tre"]["quota_lega"] == 13
    assert round(z["tre"]["pct_lega"], 2) == round((34 * 9 + 36 * 4) / 13, 2)          # media pesata con la quota
    assert B._zone(None) == {} and B._testo(10.0) == "10" and B._testo(float("nan")) is None


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_pdf_di_una_pagina_in_italiano_e_in_inglese():
    PdfReader = pytest.importorskip("pypdf").PdfReader
    from basket import controllo_inglese as CI
    from basket import db, lingua
    from basket.contesto import Contesto
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    sid = int(ctx.profile.sort_values("partite", ascending=False)["squadra_id"].iloc[0])
    t = B.tendenze(ctx, sid)
    assert len(t["attacco"]) <= B.PER_LATO + 1 and len(t["difesa"]) <= B.PER_LATO + 1
    assert all(x["peso"] >= B.SOGLIA and x["titolo"] and x["righe"] for x in t["attacco"] + t["difesa"])
    gg = B.giocatori(ctx, sid)
    assert 5 <= len(gg) <= B.GIOCATORI and all(g["tipo"] and len(g["righe"]) >= 3 for g in gg)
    assert [x[0] for x in B.finali(ctx, sid)] == ["Finali punto a punto", "Ai tiri liberi", "Rotazione"]

    pdf = B.build_briefing(ctx, sid)
    pagine = PdfReader(io.BytesIO(pdf)).pages
    testo = pagine[0].extract_text().upper()
    assert len(pagine) == 1                                                  # sempre una pagina
    assert all(x in testo for x in ("BRIEFING", "IL LORO ATTACCO", "LA LORO DIFESA", "FINALI PUNTO A PUNTO",
                                    "AI TIRI LIBERI", "ROTAZIONE"))
    with lingua.raccogli():
        en = B.build_briefing(ctx, sid, lingua="en")
        # nomi di squadre ({s}) e di campionati (in maiuscolo nell'occhiello) non si traducono
        mancanti = [m for m in lingua.mancanti() if "{s}" not in m and m.replace("{n}", "") != m.upper().replace("{N}", "")]
    assert not mancanti, mancanti                                            # ogni frase ha la sua traduzione
    pagine = PdfReader(io.BytesIO(en)).pages
    assert len(pagine) == 1 and "THEIR OFFENSE" in pagine[0].extract_text().upper()
    nomi = CI._nomi_da_togliere(ctx.conn)
    assert not [p for riga in CI.testo_pdf(en) for p in CI.parole_italiane(riga, nomi)]
