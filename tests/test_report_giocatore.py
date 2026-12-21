"""Report individuale del giocatore: scritto in terza persona, PDF completo."""

import re

import pytest

from basket import config
from basket import report_giocatore as RG

# il report parla del giocatore in terza persona: nessuna di queste forme deve comparire
SECONDA_PERSONA = re.compile(r"\b(IL TUO|LA TUA|I TUOI|LE TUE|TI DISTINGUI|CHI SEI|COME SEGNI|SEI IN CAMPO)\b")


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
    pagine = [p.extract_text().upper() for p in PdfReader(io.BytesIO(pdf)).pages]
    # la scheda resta su una pagina; poi il gioco in grafici, partita per partita, l'andamento nella stagione,
    # le statistiche avanzate e tutte le statistiche per categoria (solo quelle che la lega permette di calcolare).
    # Le pagine si cercano dal titolo: con una stagione lunga le tabelle continuano sulla pagina dopo, e dove
    # ci sono le coordinate dei tiri c'è in più la mappa.
    assert pdf[:4] == b"%PDF" and len(pagine) >= 6

    def dopo(da: int, *chiavi: str) -> int:
        return next(i for i in range(da, len(pagine)) if all(k in pagine[i] for k in chiavi))

    prima = pagine[0]
    # la prima pagina: chi è, profilo, dove si distingue, come segna e la stagione partita per partita
    # (niente obiettivi, note e tabella delle ultime partite)
    assert "DOVE SI DISTINGUE" in prima and "COME SEGNA" in prima and "LA STAGIONE, PARTITA PER PARTITA" in prima
    assert not any(x in prima for x in ("KEY STATS", "OBIETTIVI", "NOTE DELLO STAFF", "ALTRE VOCI",
                                        "E LA MEDIA DELLA STAGIONE"))
    assert "GIOCO IN GRAFICI" in pagine[1] and "DOVE SI DISTINGUE" not in pagine[1]
    # tutte le partite: il tabellino, poi l'andamento nella stagione con le statistiche avanzate
    assert "PARTITA PER PARTITA" in pagine[2] and "TABELLINO" in pagine[2]
    andamento = dopo(3, "ANDAMENTO NELLA STAGIONE", "ULTIME 5")
    assert "TUTTE LE PARTITE" in " ".join(pagine[andamento:andamento + 2])
    assert "USG%" in pagine[andamento] and "PPP" in " ".join(pagine[andamento:andamento + 2])
    # tutto il report è in terza persona
    for testo in pagine:
        assert not SECONDA_PERSONA.search(testo), SECONDA_PERSONA.search(testo)
    avanzate = dopo(andamento + 1, "STATISTICHE AVANZATE", "PIE", "USG%")
    tutte = pagine[dopo(avanzate + 1, "TUTTE LE STATISTICHE", "PERC")]
    assert "N/A" not in tutte and "NAN" not in tutte
