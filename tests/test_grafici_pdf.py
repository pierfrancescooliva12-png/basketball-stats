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
