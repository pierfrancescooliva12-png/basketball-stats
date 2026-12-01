"""Grafici per i report PDF (reportlab), nello stile dei report ASSIST.

- andamento_partita: il vantaggio minuto per minuto (sopra lo zero avanti, sotto indietro)
- quarti: punti fatti e subiti in ogni periodo, barre affiancate
- composizione_punti: da dove arrivano i punti (da 2, da 3, liberi), barre al 100%
- margini: il margine di ogni partita, barre sopra e sotto lo zero
Colori: squadra blu, avversari grigio; margine positivo blu, negativo arancio-rosso.
Ogni grafico ha etichette di testo: il colore non è mai l'unica informazione.
"""

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm

from . import pdf_stile as ST

GRIGIO_T = colors.HexColor("#6f6d66")
AVV = colors.HexColor("#b9b4a7")
BLU_CHIARO = colors.HexColor("#cfe0f5")
ROSSO_CHIARO = colors.HexColor("#f6d5c8")


def _it(v, d=0) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def _testo(dw, x, y, s, size=6.8, colore=None, font="Sans", ancora="start"):
    dw.add(String(x, y, s, fontName=font, fontSize=size, fillColor=colore or ST.INK, textAnchor=ancora))


def andamento_partita(punti: list[tuple[float, int]], periodi: int, larghezza, altezza=48 * mm,
                      nome="", avversario=""):
    """punti: [(secondi di gioco, vantaggio della squadra)] in ordine; periodi: quanti (4 o più)."""
    dw = Drawing(larghezza, altezza)
    sx, dx, top, bot = 12 * mm, larghezza - 4 * mm, altezza - 8 * mm, 7 * mm
    fine = 2400 + 300 * max(0, periodi - 4)
    mx = max(8, max(abs(m) for _, m in punti) if punti else 8)
    mx = (int(mx / 5) + 1) * 5
    X = lambda t: sx + (dx - sx) * t / fine  # noqa: E731
    Y = lambda m: bot + (top - bot) * (m + mx) / (2 * mx)  # noqa: E731
    y0 = Y(0)
    for v in (mx, mx // 2, -mx // 2, -mx):              # griglia leggera
        dw.add(Line(sx, Y(v), dx, Y(v), strokeColor=ST.LINEA, strokeWidth=0.3))
        _testo(dw, sx - 2 * mm, Y(v) - 2, f"{'+' if v > 0 else ''}{v}", 6, GRIGIO_T, ancora="end")
    for k in range(1, periodi):                         # separatori dei periodi
        t = 600 * k if k <= 4 else 2400 + 300 * (k - 4)
        dw.add(Line(X(t), bot, X(t), top, strokeColor=ST.LINEA_2, strokeWidth=0.5, strokeDashArray=[2, 2]))
    for k in range(periodi):
        t0 = 600 * k if k < 4 else 2400 + 300 * (k - 4)
        t1 = t0 + (600 if k < 4 else 300)
        _testo(dw, X((t0 + t1) / 2), bot - 5 * mm, f"Q{k + 1}" if k < 4 else f"S{k - 3}", 6.5, GRIGIO_T,
               ancora="middle")
    pts = [(0.0, 0)] + list(punti) + [(fine, punti[-1][1] if punti else 0)]
    gradini = []                                        # il vantaggio cambia a scatti: linea a gradini
    for (t, m), (t2, _) in zip(pts, pts[1:]):
        gradini += [(X(t), Y(m)), (X(t2), Y(m))]
    # aree: sopra lo zero blu chiaro, sotto rosso chiaro (con la linea sopra)
    for segno, colore in ((1, BLU_CHIARO), (-1, ROSSO_CHIARO)):
        poli = [(gradini[0][0], y0)]
        for x, y in gradini:
            poli.append((x, max(y, y0) if segno > 0 else min(y, y0)))
        poli.append((gradini[-1][0], y0))
        dw.add(Polygon([c for p in poli for c in p], fillColor=colore, strokeColor=None))
    dw.add(Line(sx, y0, dx, y0, strokeColor=ST.INK, strokeWidth=0.6))
    dw.add(PolyLine([c for p in gradini for c in p], strokeColor=ST.INK, strokeWidth=0.9))
    if punti:                                           # massimo vantaggio e svantaggio
        alto = max(punti, key=lambda p: p[1])
        basso = min(punti, key=lambda p: p[1])
        if alto[1] > 0:
            _testo(dw, X(alto[0]), Y(alto[1]) + 2, f"+{alto[1]}", 6.5, ST.BLU, "Sans-Semi", "middle")
        if basso[1] < 0:
            _testo(dw, X(basso[0]), Y(basso[1]) - 7, str(basso[1]), 6.5, ST.ROSSO, "Sans-Semi", "middle")
    _testo(dw, sx, altezza - 4, f"sopra lo zero: avanti {nome}".strip(), 6.5, ST.BLU)
    _testo(dw, dx, altezza - 4, f"sotto lo zero: avanti {avversario}".strip(), 6.5, ST.ROSSO, ancora="end")
    return dw


def quarti(righe: list[tuple[str, float, float]], larghezza, altezza=40 * mm, nome="Squadra",
           avversario="Avversari", decimali=0):
    """righe: [(periodo, fatti, subiti)]: due barre affiancate per periodo con il valore sopra."""
    dw = Drawing(larghezza, altezza)
    if not righe:
        return dw
    sx, dx, top, bot = 2 * mm, larghezza - 2 * mm, altezza - 9 * mm, 6 * mm
    mx = max(max(f, s) for _, f, s in righe) * 1.15 or 1
    n = len(righe)
    passo = (dx - sx) / n
    bw = min(9 * mm, passo * 0.32)
    dw.add(Line(sx, bot, dx, bot, strokeColor=ST.INK, strokeWidth=0.6))
    for i, (q, f, s) in enumerate(righe):
        cx = sx + passo * (i + 0.5)
        for k, (v, col) in enumerate(((f, ST.BLU), (s, AVV))):
            x = cx - bw - 0.6 + k * (bw + 1.2)
            h = (top - bot) * v / mx
            dw.add(Rect(x, bot, bw, max(0.5, h), rx=1, ry=1, fillColor=col, strokeColor=None))
            _testo(dw, x + bw / 2, bot + h + 1.5, _it(v, decimali), 6.5, ST.INK, "Sans-Semi", "middle")
        _testo(dw, cx, bot - 4.5 * mm, q, 6.5, GRIGIO_T, ancora="middle")
    dw.add(Rect(sx, altezza - 5, 5, 5, fillColor=ST.BLU, strokeColor=None))
    _testo(dw, sx + 7, altezza - 4.6, nome, 6.5)
    off = sx + 12 + len(nome) * 3.4
    dw.add(Rect(off, altezza - 5, 5, 5, fillColor=AVV, strokeColor=None))
    _testo(dw, off + 7, altezza - 4.6, avversario, 6.5)
    return dw


def composizione_punti(righe: list[tuple[str, float, float, float]], larghezza, altezza=None):
    """righe: [(etichetta, punti da 2, da 3, dai liberi)]: una barra al 100% per riga con le quote."""
    alto = altezza or (8 * mm + len(righe) * 9 * mm)
    dw = Drawing(larghezza, alto)
    etich, dx = min(42 * mm, larghezza * 0.28), larghezza - 2 * mm
    colori = [(ST.BLU, colors.white, "da 2"), (colors.HexColor("#7fa9e3"), ST.INK, "da 3"),
              (AVV, ST.INK, "liberi")]
    for k, (col, _, nome) in enumerate(colori):        # legenda
        x = etich + k * 24 * mm
        dw.add(Rect(x, alto - 5, 5, 5, fillColor=col, strokeColor=None))
        _testo(dw, x + 7, alto - 4.6, f"punti {nome}", 6.5)
    for i, (lab, p2, p3, tl) in enumerate(righe):
        y = alto - 12 * mm - i * 9 * mm
        tot = (p2 + p3 + tl) or 1
        _testo(dw, 0, y + 1.8 * mm, lab, 7, ST.INK, "Sans-Semi")
        x = etich
        for (col, testo_col, _), v in zip(colori, (p2, p3, tl)):
            w = (dx - etich) * v / tot
            dw.add(Rect(x, y, max(0.3, w - 1), 5.5 * mm, fillColor=col, strokeColor=None))
            if w > 9 * mm:
                _testo(dw, x + w / 2, y + 1.9 * mm, f"{_it(100 * v / tot)}%", 6.5, testo_col, "Sans-Semi", "middle")
            x += w
    return dw


def margini(righe: list[tuple[str, int]], larghezza, altezza=38 * mm):
    """righe: [(etichetta, margine)]: barre sopra (vinta, blu) e sotto lo zero (persa, arancio)."""
    dw = Drawing(larghezza, altezza)
    if not righe:
        return dw
    sx, dx, top, bot = 2 * mm, larghezza - 2 * mm, altezza - 4 * mm, 9 * mm
    mx = max(abs(m) for _, m in righe) or 1
    y0 = (top + bot) / 2
    passo = (dx - sx) / len(righe)
    bw = min(8 * mm, passo * 0.6)
    dw.add(Line(sx, y0, dx, y0, strokeColor=ST.INK, strokeWidth=0.6))
    for i, (lab, m) in enumerate(righe):
        cx = sx + passo * (i + 0.5)
        h = (top - y0 - 4) * abs(m) / mx
        col = ST.BLU if m > 0 else ST.ROSSO
        dw.add(Rect(cx - bw / 2, y0 if m > 0 else y0 - h, bw, max(0.5, h), rx=1, ry=1, fillColor=col, strokeColor=None))
        _testo(dw, cx, (y0 + h + 1.5) if m > 0 else (y0 - h - 6.5), f"{'+' if m > 0 else ''}{m}", 6.5, ST.INK,
               "Sans-Semi", "middle")
        _testo(dw, cx, 1.5 * mm, lab, 5.8, GRIGIO_T, ancora="middle")
    return dw


# ------------------------------------------------------------------ dai dati del contesto

def dati_andamento(ctx, sid: int, pid: str) -> tuple[list[tuple[float, int]], int]:
    """Il vantaggio della squadra dopo ogni canestro della partita e il numero di periodi."""
    ev = ctx.ev
    if ev is None or ev.empty:
        return [], 4
    e = ev[ev["partita_id"] == pid]
    if e.empty:
        return [], 4
    e = e.sort_values("n")
    casa = int(e["squadra_casa_id"].iloc[0]) == int(sid)
    # il punteggio c'è solo su alcuni eventi: si porta avanti l'ultimo noto (mai a zero per un vuoto)
    pc, po = e["punti_casa"].ffill().fillna(0), e["punti_ospite"].ffill().fillna(0)
    m = (pc - po) * (1 if casa else -1)
    punti, ultimo, t_max = [], 0, 0.0
    for t, v in zip(e["secondi"].fillna(0), m):
        t_max = max(t_max, float(t))                    # qualche evento ha il tempo fuori ordine
        v = int(v)
        if v != ultimo:
            punti.append((t_max, v))
            ultimo = v
    return punti, max(4, int(e["periodo"].max()))


def pdf_andamento(ctx, sid: int, pid: str, S, W, nome: str, avversario: str) -> list:
    from reportlab.platypus import Paragraph, Spacer
    punti, periodi = dati_andamento(ctx, sid, pid)
    if len(punti) < 5:
        return []
    return [Paragraph("L'andamento della partita · il vantaggio minuto per minuto", S["h2"]),
            andamento_partita(punti, periodi, W, nome=nome, avversario=avversario), Spacer(1, 4)]


def _punti(r, pre="") -> tuple[float, float, float]:
    return 2 * r[f"{pre}t2m"], 3 * r[f"{pre}t3m"], r[f"{pre}tlm"]


def pdf_squadra(ctx, sid: int, camp: str, S, W, nome: str, periodi=None) -> list:
    """Per lo scouting e il report della squadra: margini delle ultime partite, quarti medi e
    composizione dei punti (fatti, concessi, campionato)."""
    from reportlab.platypus import KeepTogether, Paragraph, Spacer
    bs = ctx.bs
    mie = bs[bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if mie.empty:
        return []
    from .nomi import nome_breve
    ult = mie.tail(10)
    marg = [(f"G{int(r.giornata)} {nome_breve(r.avversario)[:9]}", int(r.punti - r.punti_subiti))
            for r in ult.itertuples()]
    el = [KeepTogether([Paragraph("In grafici", S["h2"]),
                        Paragraph(f"Il margine delle ultime {len(marg)} partite", S["small"]), margini(marg, W)]),
          Spacer(1, 4)]
    lega = bs[bs["campionato_id"] == camp]
    m, l = mie.mean(numeric_only=True), lega.mean(numeric_only=True)
    el += [KeepTogether([Paragraph("Da dove arrivano i punti · medie a partita", S["small"]), Spacer(1, 3),
                         composizione_punti([(f"{nome} · fatti", *_punti(m)), (f"{nome} · concessi", *_punti(m, "opp_")),
                                             ("Media del campionato", *_punti(l))], W)]), Spacer(1, 4)]
    if periodi is not None and len(periodi):
        el += [KeepTogether([Paragraph("Punti medi per quarto, fatti e subiti", S["small"]),
                             quarti([(str(r.Periodo), float(r.Fatti), float(r.Subiti)) for r in periodi.itertuples()],
                                    W * 0.7, nome=nome, avversario="avversari", decimali=1)])]
    return el + [Spacer(1, 6)]
