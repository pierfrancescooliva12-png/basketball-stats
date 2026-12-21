"""Report individuale del giocatore: scritto in terza persona, PDF completo."""

import re

import pytest

from basket import config
from basket import report_giocatore as RG

# il report parla del giocatore in terza persona: nessuna di queste forme deve comparire
SECONDA_PERSONA = re.compile(r"\b(TU|TUO|TUA|TUOI|TUE|TI DISTINGUI|CHI SEI|COME SEGNI|RENDI|CHIUDI|SEI IN CAMPO)\b")


def test_testi_in_terza_persona():
    """I testi fissi delle pagine non danno del tu (i sorgenti non contengono più la conversione)."""
    import inspect

    from basket import profilo_pdf as PP
    assert not hasattr(RG, "tu")
    for modulo in (RG, PP):
        for riga in inspect.getsource(modulo).splitlines():
            if '"' in riga and not riga.lstrip().startswith("#"):
                assert not re.search(r"\b(tuo|tua|tuoi|tue|ti distingui|chi sei|rendi)\b", riga, re.IGNORECASE), riga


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
    # la scheda resta su una pagina; poi il gioco in grafici, partita per partita, l'andamento nella stagione,
    # le statistiche avanzate e tutte le statistiche per categoria (solo quelle che la lega permette di calcolare)
    assert pdf[:4] == b"%PDF" and len(pagine) == 6
    prima = pagine[0].extract_text().upper()
    # la prima pagina: chi è, profilo, dove si distingue, come segna e la stagione partita per partita
    # (niente obiettivi, note e tabella delle ultime partite)
    assert "DOVE SI DISTINGUE" in prima and "COME SEGNA" in prima and "LA STAGIONE, PARTITA PER PARTITA" in prima
    assert not any(x in prima for x in ("KEY STATS", "OBIETTIVI", "NOTE DELLO STAFF", "ALTRE VOCI",
                                        "E LA MEDIA DELLA STAGIONE"))
    assert "GIOCO IN GRAFICI" in pagine[1].extract_text().upper() and "DOVE SI DISTINGUE" not in pagine[1].extract_text().upper()
    partite = pagine[2].extract_text().upper()
    # tutte le partite: il tabellino, poi l'andamento nella stagione con le statistiche avanzate
    assert "PARTITA PER PARTITA" in partite and "TABELLINO" in partite
    andamento = pagine[3].extract_text().upper()
    assert "ANDAMENTO NELLA STAGIONE" in andamento and "TUTTE LE PARTITE" in andamento
    assert "USG%" in andamento and "PPP" in andamento and "ULTIME 5" in andamento
    # tutto il report è in terza persona
    for pagina in pagine:
        assert not SECONDA_PERSONA.search(pagina.extract_text().upper()), SECONDA_PERSONA.search(pagina.extract_text().upper())
    testo = pagine[4].extract_text().upper()
    assert "STATISTICHE AVANZATE" in testo and "PIE" in testo and "USG%" in testo
    tutte = pagine[5].extract_text().upper()
    assert "TUTTE LE STATISTICHE" in tutte and "PERC" in tutte and "N/A" not in tutte and "NAN" not in tutte
