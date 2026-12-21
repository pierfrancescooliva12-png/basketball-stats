"""Report individuale del giocatore: tono rivolto al giocatore e PDF completo."""

import pytest

from basket import config
from basket import report_giocatore as RG


def test_tono_e_nomi():
    assert RG.tu("Con lui in campo la squadra va meglio rispetto a quando è fuori") == \
        "Con te in campo la squadra va meglio rispetto a quando sei fuori"
    assert RG.tu("le sue partite non bastano") == "le tue partite non bastano"
    assert RG._breve("Crifo Wines Ruvo di Puglia") == "Ruvo di Puglia"
    assert RG._breve("Sella Cento") == "Cento"
    assert RG._breve("Halley Campania Avellino Basket") == "Avellino"


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_due_pagine_report_e_statistiche_avanzate():
    import io
    PdfReader = pytest.importorskip("pypdf").PdfReader
    from basket import db, mercato, sviluppo as SV
    from basket.contesto import Contesto
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    sid = list(ctx.profile["squadra_id"])[0]
    g = SV.squadra(ctx, sid, foto=False)[0]
    pdf = RG.build(ctx, sid, g["giocatore_id"], mercato.season_lines(ctx.conn), foto=False)
    pagine = PdfReader(io.BytesIO(pdf)).pages
    # la scheda resta su una pagina; poi il gioco in grafici, partita per partita, le statistiche avanzate e
    # tutte le statistiche per categoria (solo quelle che i dati della lega permettono di calcolare)
    assert pdf[:4] == b"%PDF" and len(pagine) == 5
    prima = pagine[0].extract_text().upper()
    # la prima pagina: chi è, profilo, dove si distingue, come segna e le ultime partite (niente obiettivi e note)
    assert "DOVE TI DISTINGUI" in prima and "COME SEGNI" in prima and "ULTIME" in prima
    assert not any(x in prima for x in ("KEY STATS", "OBIETTIVI", "NOTE DELLO STAFF", "ALTRE VOCI"))
    assert "GIOCO IN GRAFICI" in pagine[1].extract_text().upper() and "DOVE TI DISTINGUI" not in pagine[1].extract_text().upper()
    assert "PARTITA PER PARTITA" in pagine[2].extract_text().upper()
    testo = pagine[3].extract_text().upper()
    assert "STATISTICHE AVANZATE" in testo and "PIE" in testo and "USG%" in testo
    tutte = pagine[4].extract_text().upper()
    assert "TUTTE LE STATISTICHE" in tutte and "PERC" in tutte and "N/A" not in tutte and "NAN" not in tutte
