"""Grafici dei report: si costruiscono sui dati veri e finiscono nei PDF."""

from basket import config, db
from basket import grafici_pdf as GR


def test_grafici_semplici():
    from reportlab.lib.units import mm

    from basket import report_pdf
    report_pdf._fonts()                      # i grafici usano i caratteri dei report
    assert GR.margini([("G1", 5), ("G2", -3)], 100 * mm).width == 100 * mm
    assert GR.quarti([("Q1", 20, 18), ("Q2", 15, 22)], 100 * mm).width == 100 * mm
    assert GR.composizione_punti([("A", 40, 30, 10)], 100 * mm).width == 100 * mm
    assert GR.andamento_partita([(30, 2), (90, -3), (2300, 4)], 4, 100 * mm).width == 100 * mm


def test_andamento_sui_dati_veri():
    from basket.contesto import Contesto
    if not config.DB_PATH.exists():
        return
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    r = ctx.bs[ctx.bs["affidabile"]].iloc[-1]
    punti, periodi = GR.dati_andamento(ctx, int(r.squadra_id), r.partita_id)
    assert periodi >= 4 and len(punti) > 10
    assert [t for t, _ in punti] == sorted(t for t, _ in punti)          # il tempo avanza sempre
    assert punti[-1][1] == int(r.punti - r.punti_subiti)                 # il vantaggio finale è il risultato


def test_ciambelle_titoli_dentro_la_cella():
    """Titoli lunghi (inglese, celle strette su due colonne) vanno a capo o rimpiccioliscono, senza
    finire sopra la ciambella."""
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from basket import report_pdf
    report_pdf._fonts()
    largo = 180 * mm * 0.38 / 2 - 3 * mm
    for titolo in ("POINTS IN THE PAINT", "SECOND CHANCE", "PUNTI DA PALLE PERSE", "OFF TURNOVERS"):
        righe, corpo = GR._a_capo(titolo, largo, "Sans-Semi", 6.3)
        assert 1 <= len(righe) <= 2
        assert all(stringWidth(r, "Sans-Semi", corpo) <= largo for r in righe)
    voci = [("Points in the paint", 24, 26), ("Second chance", 18, 1), ("Fast break", 0, 0)]
    assert GR.ciambelle(voci, 180 * mm * 0.38, "Dukes", "Colonials", colonne=2, cella_h=20 * mm).width > 0


def test_foto_leggera():
    """Le foto PNG con trasparenza diventano JPEG più piccoli, al massimo 480 pixel di lato."""
    import io
    import os

    from PIL import Image

    from basket.pdf_stile import foto_leggera
    im = Image.frombytes("RGBA", (600, 436), os.urandom(600 * 436 * 4))   # rumore: come una foto, poco comprimibile
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = foto_leggera(buf.getvalue())
    ridotta = Image.open(io.BytesIO(out))
    assert ridotta.format == "JPEG" and max(ridotta.size) <= 480
    assert len(out) < len(buf.getvalue())
    assert foto_leggera(b"non un'immagine") == b"non un'immagine"
