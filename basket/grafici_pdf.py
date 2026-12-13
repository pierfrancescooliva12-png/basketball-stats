"""Grafici per i report PDF (reportlab), nello stile dei report ASSIST.

- andamento_partita: il vantaggio minuto per minuto (sopra lo zero avanti, sotto indietro)
- quarti: punti fatti e subiti in ogni periodo, barre affiancate
- composizione_punti: da dove arrivano i punti (da 2, da 3, liberi), barre al 100%
- margini: il margine di ogni partita, barre sopra e sotto lo zero
- confronto_squadre: le due squadre a specchio voce per voce (post-partita)
- ciambelle: punti da seconda occasione, contropiede, palle perse, in area (post-partita)
- fasi_partita: il tiro nelle fasi dell'azione, partita contro media stagionale
- percentili: la partita rispetto a tutte le partite del campionato (0-100), squadra e avversario
Colori: squadra blu, avversari grigio; margine positivo blu, negativo arancio-rosso.
Ogni grafico ha etichette di testo: il colore non è mai l'unica informazione.
"""

import math

from reportlab.graphics.shapes import (
    Circle,
    Drawing,
    Line,
    Polygon,
    PolyLine,
    Rect,
    String,
)
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth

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
    picco = max(abs(m) for _, m in punti) if punti else 0
    passo_y = 5 if picco <= 20 else 10                  # tacche a passo tondo
    mx = max(10, passo_y * math.ceil((picco + 1) / passo_y))
    X = lambda t: sx + (dx - sx) * t / fine  # noqa: E731
    Y = lambda m: bot + (top - bot) * (m + mx) / (2 * mx)  # noqa: E731
    y0 = Y(0)
    for v in range(-mx, mx + 1, passo_y if mx <= 20 else 2 * passo_y):     # griglia leggera
        if v:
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
    off = sx + 7 + stringWidth(nome, "Sans", 6.5) + 4 * mm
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
            if v and w > 5.5 * mm:
                _testo(dw, x + w / 2, y + 1.9 * mm, f"{_it(100 * v / tot)}%", 6.5 if w > 9 * mm else 5.6,
                       testo_col, "Sans-Semi", "middle")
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
            if punti and punti[-1][0] == t_max:         # più canestri nello stesso istante: conta l'ultimo
                punti.pop()
            if not punti or punti[-1][1] != v:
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


# ------------------------------------------------------------------ post-partita: confronto di squadra

MEDIA_CHIARA = colors.HexColor("#9dbfea")      # la media stagionale accanto al blu della partita


def confronto_squadre(righe: list[tuple[str, float, float, str, str]], larghezza, nome: str, avversario: str,
                      riga_h=5.6 * mm):
    """Le due squadre a specchio, una voce per riga: [(voce, valore squadra, valore avversario, testo
    squadra, testo avversario)]. Le voci in % (nome che finisce con «%») hanno la stessa scala 0-100,
    le altre la loro scala (la barra più lunga arriva in fondo): si confrontano le due squadre voce per voce. Squadra a sinistra in blu, avversario a destra in grigio."""
    alto = 7 * mm + len(righe) * riga_h
    dw = Drawing(larghezza, alto)
    centro = 24 * mm                                    # colonna delle voci
    cx = larghezza / 2
    testo_w = 19 * mm                                   # spazio per i numeri fuori dalle barre
    mezza = cx - centro / 2 - testo_w
    _testo(dw, cx - centro / 2 - 1.5 * mm, alto - 5, nome, 8, ST.BLU, "Sans-Semi", "end")
    _testo(dw, cx + centro / 2 + 1.5 * mm, alto - 5, avversario, 8, GRIGIO_T, "Sans-Semi")
    for i, (voce, a, b, ta, tb) in enumerate(righe):
        y = alto - 7 * mm - (i + 1) * riga_h + 0.8 * mm
        h = riga_h - 1.6 * mm
        mx = 100 if voce.endswith("%") else (max(a or 0, b or 0) or 1)
        wa, wb = mezza * (a or 0) / mx, mezza * (b or 0) / mx
        xa = cx - centro / 2 - 1.5 * mm
        xb = cx + centro / 2 + 1.5 * mm
        dw.add(Rect(xa - max(0.6, wa), y, max(0.6, wa), h, rx=1, ry=1, fillColor=ST.BLU, strokeColor=None))
        dw.add(Rect(xb, y, max(0.6, wb), h, rx=1, ry=1, fillColor=AVV, strokeColor=None))
        _testo(dw, xa - max(0.6, wa) - 1.5, y + h / 2 - 2.3, ta, 7, ST.BLU, "Sans-Semi", "end")
        _testo(dw, xb + max(0.6, wb) + 1.5, y + h / 2 - 2.3, tb, 7, ST.INK, "Sans-Semi")
        _testo(dw, cx, y + h / 2 - 2.3, voce, 6.8, GRIGIO_T, ancora="middle")
    return dw


def _a_capo(testo: str, largo: float, font: str, corpo: float, minimo: float = 5.2):
    """Il testo diviso in al più due righe larghe ``largo``; se una parola da sola non ci sta, corpo
    più piccolo (fino a ``minimo``). Restituisce (righe, corpo)."""
    while True:
        righe, riga = [], ""
        for parola in testo.split():
            prova = f"{riga} {parola}".strip()
            if riga and stringWidth(prova, font, corpo) > largo:
                righe.append(riga)
                riga = parola
            else:
                riga = prova
        righe.append(riga)
        if (len(righe) <= 2 and all(stringWidth(x, font, corpo) <= largo for x in righe)) or corpo <= minimo:
            return righe[:2], corpo
        corpo -= 0.3


def ciambelle(voci: list[tuple[str, float, float]], larghezza, nome: str, avversario: str, colonne: int = 1,
              cella_h=24 * mm):
    """Una ciambella per voce [(titolo, squadra, avversario)]: le due parti della stessa voce, con il
    titolo sopra e il punteggio a sinistra. Squadra in blu (da ore 12 verso sinistra), avversario in grigio.
    In alto la legenda delle due squadre."""
    from reportlab.graphics.shapes import Wedge
    righe = (len(voci) + colonne - 1) // colonne
    legenda = 7 * mm
    dw = Drawing(larghezza, righe * cella_h + legenda)
    cw = larghezza / colonne
    # titolo in alto su tutta la cella, sotto a sinistra il punteggio (squadra in blu, avversario in
    # grigio) e a destra la ciambella: niente si sovrappone, anche nelle celle strette
    r = max(4 * mm, min((cella_h - 8 * mm) / 2, cw * 0.22, (cw - 17 * mm) / 2))
    r1 = r * 0.6
    y_leg = dw.height - 5
    dw.add(Rect(larghezza / 2 - 30 * mm, y_leg - 0.5, 5, 5, fillColor=ST.BLU, strokeColor=None))
    _testo(dw, larghezza / 2 - 30 * mm + 7, y_leg, nome, 6.8, ST.BLU, "Sans-Semi")
    dw.add(Rect(larghezza / 2 + 4 * mm, y_leg - 0.5, 5, 5, fillColor=AVV, strokeColor=None))
    _testo(dw, larghezza / 2 + 4 * mm + 7, y_leg, avversario, 6.8, GRIGIO_T, "Sans-Semi")
    for k, (titolo, a, b) in enumerate(voci):
        col, rig = k % colonne, k // colonne
        x0, y0 = col * cw, (righe - rig - 1) * cella_h
        righe_t, corpo = _a_capo(titolo.upper(), cw - 3 * mm, "Sans-Semi", 6.3)
        alto_t = len(righe_t) * (corpo + 1.2)
        for i, riga_t in enumerate(righe_t):
            _testo(dw, x0 + 2 * mm, y0 + cella_h - corpo - 1 - i * (corpo + 1.2), riga_t, corpo, ST.INK,
                   "Sans-Semi")
        cx = x0 + cw - r - 1 * mm
        cy = y0 + (cella_h - alto_t - 1.5 * mm) / 2
        pezzi = ((_it(a), ST.BLU), (" – ", ST.INK), (_it(b), GRIGIO_T))
        corpo_p = 9
        while corpo_p > 6 and sum(stringWidth(t, "Sans-Semi", corpo_p) for t, _ in pezzi) > cx - r - x0 - 3.5 * mm:
            corpo_p -= 0.5
        xp = x0 + 2 * mm
        for t, colore in pezzi:
            _testo(dw, xp, cy - corpo_p / 3, t, corpo_p, colore, "Sans-Semi")
            xp += stringWidth(t, "Sans-Semi", corpo_p)
        tot = (a or 0) + (b or 0)
        if tot <= 0:
            dw.add(Wedge(cx, cy, r, 0, 360, radius1=r1, fillColor=ST.LINEA, strokeColor=None))
            continue
        quota_a = 360 * a / tot
        if a > 0:
            dw.add(Wedge(cx, cy, r, 90, 90 + quota_a, radius1=r1, fillColor=ST.BLU, strokeColor=ST.SFONDO,
                         strokeWidth=0.8))
        if b > 0:
            dw.add(Wedge(cx, cy, r, 90 + quota_a, 450, radius1=r1, fillColor=AVV, strokeColor=ST.SFONDO,
                         strokeWidth=0.8))
    return dw


def fasi_partita(righe: list[tuple[str, str, float, float]], larghezza, titolo: str, decimali=0, suffisso="",
                 altezza=40 * mm):
    """Partita contro media stagionale per fase dell'azione: [(fase, sotto, partita, media)], due barre
    affiancate per fase (partita in blu, media in azzurro chiaro) con il valore sopra."""
    dw = Drawing(larghezza, altezza)
    sx, dx, top, bot = 2 * mm, larghezza - 2 * mm, altezza - 13 * mm, 9 * mm
    vals = [v for _, _, p, m in righe for v in (p, m) if v is not None and v == v]
    mx = (max(vals) if vals else 1) * 1.15 or 1
    n = max(len(righe), 1)
    passo = (dx - sx) / n
    bw = min(8 * mm, passo * 0.3)
    _testo(dw, sx, altezza - 4, titolo, 7.2, ST.INK, "Sans-Semi")
    dw.add(Rect(sx, altezza - 10.5, 5, 5, fillColor=ST.BLU, strokeColor=None))
    _testo(dw, sx + 7, altezza - 10, "partita", 6.5)
    dw.add(Rect(sx + 32, altezza - 10.5, 5, 5, fillColor=MEDIA_CHIARA, strokeColor=None))
    _testo(dw, sx + 39, altezza - 10, "media stagionale", 6.5)
    dw.add(Line(sx, bot, dx, bot, strokeColor=ST.INK, strokeWidth=0.6))
    for i, (fase, sotto, p, m) in enumerate(righe):
        cx = sx + passo * (i + 0.5)
        for k, (v, col) in enumerate(((p, ST.BLU), (m, MEDIA_CHIARA))):
            x = cx - bw - 0.6 + k * (bw + 1.2)
            if v is None or v != v:
                _testo(dw, x + bw / 2, bot + 1.5, "–", 6.5, GRIGIO_T, ancora="middle")
                continue
            h = (top - bot) * v / mx
            dw.add(Rect(x, bot, bw, max(0.5, h), rx=1, ry=1, fillColor=col, strokeColor=None))
            _testo(dw, x + bw / 2, bot + h + 1.5, _it(v, decimali) + suffisso, 6.3,
                   ST.INK if k == 0 else GRIGIO_T, "Sans-Semi" if k == 0 else "Sans", "middle")
        _testo(dw, cx, bot - 3.6 * mm, fase, 6.5, ST.INK, "Sans-Semi", "middle")
        _testo(dw, cx, bot - 6.8 * mm, sotto, 5.8, GRIGIO_T, ancora="middle")
    return dw


def percentili(righe: list[tuple[str, float | None, float | None, str, str]], larghezza, nome: str,
               avversario: str, riga_h=6.2 * mm):
    """righe: [(voce, percentile squadra, percentile avversario, valore squadra, valore avversario)]:
    dove si colloca la partita tra tutte quelle del campionato (0 = la più bassa, 100 = la più alta),
    due barre sottili per voce su una scala comune 0-100 con le tacche a 25, 50 e 75."""
    alto = 12 * mm + len(righe) * riga_h
    dw = Drawing(larghezza, alto)
    etich, val_w = 30 * mm, 30 * mm
    sx, dx = etich, larghezza - val_w
    top, bot = alto - 9 * mm, 4 * mm
    def X(p):
        return sx + (dx - sx) * p / 100
    dw.add(Rect(sx, alto - 5, 5, 5, fillColor=ST.BLU, strokeColor=None))
    _testo(dw, sx + 7, alto - 4.6, nome, 6.5)
    off = sx + 7 + stringWidth(nome, "Sans", 6.5) + 4 * mm
    dw.add(Rect(off, alto - 5, 5, 5, fillColor=AVV, strokeColor=None))
    _testo(dw, off + 7, alto - 4.6, avversario, 6.5)
    _testo(dw, dx + 2 * mm, alto - 4.6, "percentile · valore", 6.2, GRIGIO_T)
    for p in (0, 25, 50, 75, 100):
        dw.add(Line(X(p), bot, X(p), top, strokeColor=ST.INK if p == 50 else ST.LINEA,
                    strokeWidth=0.6 if p == 50 else 0.3, strokeDashArray=None if p in (0, 50) else [1.5, 1.5]))
        _testo(dw, X(p), bot - 3.2 * mm, f"{p}°" if p else "0", 5.8, GRIGIO_T, ancora="middle")
    h = (riga_h - 2 * mm) / 2
    for i, (voce, pa, pb, ta, tb) in enumerate(righe):
        y = top - (i + 1) * riga_h + 1 * mm
        _testo(dw, 0, y + h - 1.8, voce, 6.8, ST.INK)
        for k, (p, col, t) in enumerate(((pa, ST.BLU, ta), (pb, AVV, tb))):
            yy = y + h - k * (h + 0.6)
            if p is None or math.isnan(p):
                _testo(dw, sx + 1, yy + 0.4, "–", 6, GRIGIO_T)
                continue
            dw.add(Rect(sx, yy, max(0.6, X(p) - sx), h, rx=1, ry=1, fillColor=col, strokeColor=None))
            _testo(dw, dx + 2 * mm, yy + 0.4, f"{int(round(p))}° · {t}", 6.2, ST.BLU if k == 0 else GRIGIO_T,
                   "Sans-Semi" if k == 0 else "Sans")
    return dw


# ------------------------------------------------------------------ scouting: ritmo e rotazione

def ritmo_partite(righe: list[tuple], media: float, larghezza, nome: str, altezza=46 * mm):
    """righe: [(etichetta partita, ritmo della partita, ritmo medio dell'avversaria[, risultato, vinta])]: sotto
    l'etichetta il risultato (es. «V 85-80»), blu se vinta e arancio se persa. Per ogni partita un
    punto blu (la partita) e uno grigio (il ritmo abituale dell'avversaria) uniti da un segmento; la linea
    tratteggiata è il ritmo medio della squadra. Scala comune in possessi per 40', tacche a passo tondo."""
    dw = Drawing(larghezza, altezza)
    if not righe:
        return dw
    sx, dx, top, bot = 10 * mm, larghezza - 2 * mm, altezza - 9 * mm, 12 * mm
    vals = [v for r in righe for v in (r[1], r[2]) if v is not None] + [media]
    passo_y = 2 if max(vals) - min(vals) <= 12 else 5
    lo = passo_y * math.floor((min(vals) - 1) / passo_y)
    hi = passo_y * math.ceil((max(vals) + 1) / passo_y)

    def Y(v):
        return bot + (top - bot) * (v - lo) / ((hi - lo) or 1)
    for v in range(int(lo), int(hi) + 1, passo_y):
        dw.add(Line(sx, Y(v), dx, Y(v), strokeColor=ST.LINEA, strokeWidth=0.3))
        _testo(dw, sx - 1.5 * mm, Y(v) - 2, str(v), 6, GRIGIO_T, ancora="end")
    dw.add(Line(sx, Y(media), dx, Y(media), strokeColor=ST.BLU, strokeWidth=0.7, strokeDashArray=[2, 2]))
    passo = (dx - sx) / len(righe)
    for i, (lab, p, o, *esito) in enumerate(righe):
        cx = sx + passo * (i + 0.5)
        if esito:
            _testo(dw, cx, bot - 7 * mm, esito[0], 5.8, ST.BLU if esito[1] else ST.ROSSO, font="Sans-Semi",
                   ancora="middle")
        if o is not None:
            dw.add(Line(cx, Y(o), cx, Y(p), strokeColor=GRIGIO_T, strokeWidth=0.5))
            dw.add(Circle(cx, Y(o), 1.6, fillColor=AVV, strokeColor=colors.white, strokeWidth=0.5))
        dw.add(Circle(cx, Y(p), 2.1, fillColor=ST.BLU, strokeColor=colors.white, strokeWidth=0.6))
        _testo(dw, cx, bot - 3.6 * mm, lab, 5.6, GRIGIO_T, ancora="middle")
    dw.add(Circle(sx + 2, altezza - 3, 2.1, fillColor=ST.BLU, strokeColor=None))
    _testo(dw, sx + 6, altezza - 5, "ritmo della partita", 6.4)
    x2 = sx + 6 + stringWidth("ritmo della partita", "Sans", 6.4) + 5 * mm
    dw.add(Circle(x2, altezza - 3, 1.6, fillColor=AVV, strokeColor=None))
    _testo(dw, x2 + 4, altezza - 5, "ritmo abituale dell'avversaria", 6.4)
    x3 = x2 + 4 + stringWidth("ritmo abituale dell'avversaria", "Sans", 6.4) + 5 * mm
    dw.add(Line(x3, altezza - 3, x3 + 6 * mm, altezza - 3, strokeColor=ST.BLU, strokeWidth=0.7,
                strokeDashArray=[2, 2]))
    _testo(dw, x3 + 7 * mm, altezza - 5, f"media {nome} ({_it(media, 1)})", 6.4)
    return dw


def rotazione(righe: list[tuple[str, list[float]]], larghezza, riga_h=4.6 * mm):
    """righe: [(giocatore, [quota delle partite in campo per ciascuno dei 40 minuti])]: una mappa di
    calore, più il blu è pieno più spesso il giocatore è in campo in quel minuto. Linee tra i quarti."""
    etich = 34 * mm
    alto = 10 * mm + len(righe) * riga_h
    dw = Drawing(larghezza, alto)
    sx, dx = etich, larghezza - 1 * mm
    cw = (dx - sx) / 40
    top = alto - 6 * mm
    carta, blu = colors.HexColor("#f1efe7"), ST.BLU

    def mix(q):
        q = max(0.0, min(1.0, q / 100))
        return colors.Color(carta.red + (blu.red - carta.red) * q, carta.green + (blu.green - carta.green) * q,
                            carta.blue + (blu.blue - carta.blue) * q)
    for i, (nome, quote) in enumerate(righe):
        y = top - (i + 1) * riga_h
        _testo(dw, 0, y + riga_h / 2 - 2.2, nome, 6.6)
        for m, q in enumerate(quote[:40]):
            dw.add(Rect(sx + m * cw + 0.25, y + 0.4, cw - 0.5, riga_h - 0.8, fillColor=mix(q), strokeColor=None))
    for q in (10, 20, 30):
        dw.add(Line(sx + q * cw, top - len(righe) * riga_h, sx + q * cw, top, strokeColor=ST.INK, strokeWidth=0.6))
    for m in (1, 5, 10, 15, 20, 25, 30, 35, 40):
        _testo(dw, sx + (m - 0.5) * cw, top - len(righe) * riga_h - 3.2 * mm, f"{m}'", 5.6, GRIGIO_T, ancora="middle")
    for k, q in enumerate((0, 25, 50, 75, 100)):              # legenda
        x = sx + k * 13 * mm
        dw.add(Rect(x, alto - 4.2, 5, 4, fillColor=mix(q), strokeColor=None))
        _testo(dw, x + 6.5, alto - 4, f"{q}%", 5.8, GRIGIO_T)
    _testo(dw, sx + 5 * 13 * mm, alto - 4, "delle partite in campo in quel minuto", 5.8, GRIGIO_T)
    return dw


def _colore_pm(pm: int):
    return ST.BLU if pm > 0 else ST.ROSSO if pm < 0 else AVV


def rotazioni_andamento(punti: list[tuple[float, int]], periodi: int, blocchi: list, larghezza,
                        nome="", avversario="", alto_linea=34 * mm, riga_h=4.4 * mm):
    """In alto il vantaggio della squadra minuto per minuto; sotto, per ogni blocco (squadra), chi era in
    campo: una barra per ogni turno, colorata e scritta con il più/meno del turno (blu positivo, rosso
    negativo, grigio pari), e una riga «Squadra» con ogni quintetto. blocchi: [(titolo, [(giocatore,
    [(inizio, fine, più/meno)], minuti, più/meno, più/meno senza di lui, net)], [(inizio, fine, più/meno)]
    della squadra)]. A destra minuti, più/meno in campo (On), senza di lui (Off) e la differenza (Net)."""
    etich, destra = 30 * mm, 31 * mm
    righe = sum(len(b[1]) + 2 for b in blocchi)
    alto = alto_linea + righe * riga_h + 14 * mm
    dw = Drawing(larghezza, alto)
    sx, dx = etich, larghezza - destra
    fine = 2400 + 300 * max(0, periodi - 4)
    X = lambda t: sx + (dx - sx) * min(max(t, 0), fine) / fine  # noqa: E731
    # ---- vantaggio
    top, bot = alto - 6 * mm, alto - 6 * mm - alto_linea + 4 * mm
    picco = max(abs(m) for _, m in punti) if punti else 0
    passo_y = 5 if picco <= 20 else 10
    mx = max(10, passo_y * math.ceil((picco + 1) / passo_y))
    Y = lambda m: bot + (top - bot) * (m + mx) / (2 * mx)  # noqa: E731
    y0 = Y(0)
    for v in range(-mx, mx + 1, passo_y if mx <= 20 else 2 * passo_y):
        if v:
            dw.add(Line(sx, Y(v), dx, Y(v), strokeColor=ST.LINEA, strokeWidth=0.3))
        _testo(dw, sx - 2 * mm, Y(v) - 2, f"{'+' if v > 0 else ''}{v}", 6, GRIGIO_T, ancora="end")
    _testo(dw, 0, (top + bot) / 2 - 2, "Vantaggio", 6.6, ST.INK, "Sans-Semi")
    pts = [(0.0, 0)] + list(punti) + [(fine, punti[-1][1] if punti else 0)]
    gradini = []
    for (t, m), (t2, _) in zip(pts, pts[1:], strict=False):
        gradini += [(X(t), Y(m)), (X(t2), Y(m))]
    for segno, colore in ((1, BLU_CHIARO), (-1, ROSSO_CHIARO)):
        poli = [(gradini[0][0], y0)]
        for x, y in gradini:
            poli.append((x, max(y, y0) if segno > 0 else min(y, y0)))
        poli.append((gradini[-1][0], y0))
        dw.add(Polygon([c for p in poli for c in p], fillColor=colore, strokeColor=None))
    dw.add(Line(sx, y0, dx, y0, strokeColor=ST.INK, strokeWidth=0.6))
    dw.add(PolyLine([c for p in gradini for c in p], strokeColor=ST.INK, strokeWidth=0.9))
    if punti:
        alto_p, basso_p = max(punti, key=lambda p: p[1]), min(punti, key=lambda p: p[1])
        if alto_p[1] > 0:
            _testo(dw, X(alto_p[0]), Y(alto_p[1]) + 2, f"+{alto_p[1]}", 6.5, ST.BLU, "Sans-Semi", "middle")
        if basso_p[1] < 0:
            _testo(dw, X(basso_p[0]), Y(basso_p[1]) - 7, str(basso_p[1]), 6.5, ST.ROSSO, "Sans-Semi", "middle")
        ult = punti[-1][1]
        _testo(dw, dx + 1.5 * mm, Y(ult) - 2, f"{'+' if ult > 0 else ''}{ult}", 6.5,
               ST.BLU if ult > 0 else ST.ROSSO if ult < 0 else GRIGIO_T, "Sans-Semi")
    _testo(dw, sx, alto - 4, f"sopra lo zero: avanti {nome}".strip(), 6.5, ST.BLU)
    _testo(dw, dx, alto - 4, f"sotto lo zero: avanti {avversario}".strip(), 6.5, ST.ROSSO, ancora="end")
    # ---- turni in campo
    y = bot - 4 * mm
    fondo_righe = y - righe * riga_h
    for k in range(periodi):                                   # fasce dei periodi alterne
        t0 = 600 * k if k < 4 else 2400 + 300 * (k - 4)
        t1 = t0 + (600 if k < 4 else 300)
        if k % 2:
            dw.add(Rect(X(t0), fondo_righe, X(t1) - X(t0), top - fondo_righe,
                        fillColor=colors.HexColor("#f3f1ea"), strokeColor=None))
            dw.contents.insert(0, dw.contents.pop())          # sotto a tutto il resto
        _testo(dw, X((t0 + t1) / 2), fondo_righe - 4 * mm, f"{k + 1}° quarto" if k < 4 else f"Supp. {k - 3}",
               6.3, GRIGIO_T, ancora="middle")
    for k in range(1, periodi):
        t = 600 * k if k <= 4 else 2400 + 300 * (k - 4)
        dw.add(Line(X(t), fondo_righe, X(t), top, strokeColor=ST.LINEA_2, strokeWidth=0.5))
    for m in range(0, fine // 60 + 1, 10 if fine <= 2400 else 5):
        _testo(dw, X(60 * m), fondo_righe - 7.6 * mm, f"{m}'", 5.6, GRIGIO_T, ancora="middle")
    colonne = [("Min", 7 * mm), ("On", 14.5 * mm), ("Off", 22 * mm), ("Net", 30 * mm)]

    def barre(segmenti, yy, h):
        for a, b, pm in segmenti:
            w = max(X(b) - X(a) - 0.6, 0.8)
            dw.add(Rect(X(a) + 0.3, yy + 0.6, w, h - 1.2, rx=1.2, ry=1.2, fillColor=_colore_pm(pm),
                        strokeColor=None))
            testo = f"{pm:+d}" if pm else "0"
            if w >= stringWidth(testo, "Sans-Semi", 5.6) + 1.5:
                _testo(dw, X(a) + 0.3 + w / 2, yy + h / 2 - 2, testo, 5.6, colors.white, "Sans-Semi", "middle")

    def segno(v):
        return f"{v:+d}" if v else "0"
    for titolo, gioc, squadra in blocchi:
        y -= riga_h
        _testo(dw, 0, y + riga_h / 2 - 2.2, titolo, 6.8, ST.INK, "Sans-Semi")
        for lab, dxc in colonne:
            _testo(dw, dx + dxc, y + riga_h / 2 - 2.2, lab, 5.8, GRIGIO_T, "Sans-Semi", "end")
        dw.add(Line(0, y + 0.3, larghezza, y + 0.3, strokeColor=ST.LINEA, strokeWidth=0.4))
        for nome_g, segmenti, minuti, pm, off, net in gioc:
            y -= riga_h
            _testo(dw, 2 * mm, y + riga_h / 2 - 2.2, nome_g, 6.4)
            barre(segmenti, y, riga_h)
            for (_, dxc), v in zip(colonne, (None, pm, off, net), strict=True):
                if v is None:
                    _testo(dw, dx + dxc, y + riga_h / 2 - 2.2, _it(minuti), 6.3, GRIGIO_T, ancora="end")
                else:
                    _testo(dw, dx + dxc, y + riga_h / 2 - 2.2, segno(v), 6.3,
                           ST.BLU if v > 0 else ST.ROSSO if v < 0 else GRIGIO_T,
                           "Sans-Semi" if dxc == colonne[-1][1] else "Sans", "end")
        y -= riga_h
        dw.add(Line(sx, y + riga_h, dx, y + riga_h, strokeColor=ST.INK, strokeWidth=0.5))
        _testo(dw, 2 * mm, y + riga_h / 2 - 2.2, "Squadra (quintetti)", 6.4, ST.INK, "Sans-Semi")
        barre(squadra, y, riga_h)
        tot = sum(p for _, _, p in squadra)
        _testo(dw, dx + colonne[1][1], y + riga_h / 2 - 2.2, segno(tot), 6.3,
               ST.BLU if tot > 0 else ST.ROSSO if tot < 0 else GRIGIO_T, "Sans-Semi", "end")
    return dw


def pdf_rotazioni(ctx, sid: int, avv: int, pid: str, S, W, nome: str, avversario: str) -> list:
    """Il vantaggio della partita con sotto i turni in campo di entrambe le squadre; se mancano i quintetti
    verificati, solo il vantaggio."""
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    from . import rotazioni_partita as RP
    punti, periodi = dati_andamento(ctx, sid, pid)
    if len(punti) < 5:
        return []
    noi, loro = RP.turni(ctx, sid, pid), RP.turni(ctx, avv, pid)
    if not noi:
        return pdf_andamento(ctx, sid, pid, S, W, nome, avversario)

    def righe(t):
        return [(x["giocatore"], x["segmenti"], x["minuti"], x["piu_meno"], x["off"], x["net"]) for x in t]
    blocchi = [(nome, righe(noi), RP.segmenti_squadra(ctx, sid, pid))]
    if loro:
        blocchi.append((avversario, righe(loro), RP.segmenti_squadra(ctx, avv, pid)))
    return [KeepTogether([
        Paragraph("Rotazioni e andamento · chi era in campo e il vantaggio minuto per minuto", S["h2"]),
        rotazioni_andamento(punti, periodi, blocchi, W, nome=nome, avversario=avversario),
        Paragraph("Ogni barra è un turno in campo, con il più/meno del turno: blu se la squadra ha segnato più "
                  "punti di quanti ne ha subiti, rosso se meno, grigio in parità. La riga «Squadra» divide la "
                  "partita per quintetto. A destra minuti giocati, più/meno con il giocatore in campo (On), "
                  "della squadra senza di lui (Off) e la differenza tra i due (Net). Dai quintetti ricostruiti "
                  "dalla cronaca." + RP.nota_scarto(ctx, pid), S["small"]), Spacer(1, 4)])]


def punti_attesi(serie: list[tuple[str, object, list[float], list[float], list[float]]], fine: float, larghezza,
                 altezza=62 * mm):
    """Punti reali meno attesi, cumulati nel tempo, per le due squadre: sopra lo zero la squadra sta segnando
    più di quanto segnano in media le squadre del campionato con le stesse occasioni.
    serie: [(nome, colore, secondi, reali, attesi)]."""
    dw = Drawing(larghezza, altezza)
    sx, dx, top, bot = 12 * mm, larghezza - 14 * mm, altezza - 10 * mm, 8 * mm
    diff = [[r - a for r, a in zip(reali, attesi, strict=True)] for _, _, _, reali, attesi in serie]
    picco = max([abs(v) for d in diff for v in d] + [4])
    passo = 2 if picco <= 8 else 5 if picco <= 20 else 10
    my = passo * math.ceil((picco + 0.5) / passo)
    X = lambda t: sx + (dx - sx) * min(max(t, 0), fine) / fine  # noqa: E731
    Y = lambda v: bot + (top - bot) * (v + my) / (2 * my)  # noqa: E731
    dw.add(Rect(sx, Y(0), dx - sx, Y(my) - Y(0), fillColor=colors.HexColor("#eef4fb"), strokeColor=None))
    dw.add(Rect(sx, Y(-my), dx - sx, Y(0) - Y(-my), fillColor=colors.HexColor("#fbf0eb"), strokeColor=None))
    for v in range(-my, my + 1, passo):
        dw.add(Line(sx, Y(v), dx, Y(v), strokeColor=ST.LINEA, strokeWidth=0.3))
        _testo(dw, sx - 2 * mm, Y(v) - 2, f"{'+' if v > 0 else ''}{v}", 6, GRIGIO_T, ancora="end")
    dw.add(Line(sx, Y(0), dx, Y(0), strokeColor=ST.INK, strokeWidth=0.6))
    t = 600
    while t < fine:
        dw.add(Line(X(t), bot, X(t), top, strokeColor=ST.LINEA_2, strokeWidth=0.5))
        t += 600 if t < 2400 else 300
    for m in range(0, int(fine // 60) + 1, 10 if fine <= 2400 else 5):
        _testo(dw, X(60 * m), bot - 4.5 * mm, f"{m}'", 5.8, GRIGIO_T, ancora="middle")
    _testo(dw, dx - 1 * mm, Y(my) - 3.2 * mm, "sopra lo zero: meglio degli attesi", 6, ST.BLU, ancora="end")
    _testo(dw, dx - 1 * mm, Y(-my) + 1.5 * mm, "sotto lo zero: peggio degli attesi", 6, ST.ROSSO, ancora="end")
    x_leg = sx
    for (nome, colore, secondi, _, _), d in zip(serie, diff, strict=True):
        pts = [(X(0), Y(0))]
        for t, v in zip(secondi, d, strict=True):
            pts += [(X(t), pts[-1][1]), (X(t), Y(v))]
        pts.append((X(fine), pts[-1][1]))
        dw.add(PolyLine([c for p in pts for c in p], strokeColor=colore, strokeWidth=1.3))
        if d:
            _testo(dw, dx + 1 * mm, Y(d[-1]) - 2, f"{d[-1]:+.1f}".replace(".", ","), 6.5, colore, "Sans-Semi")
        dw.add(Line(x_leg, altezza - 4, x_leg + 6 * mm, altezza - 4, strokeColor=colore, strokeWidth=1.3))
        _testo(dw, x_leg + 7.5 * mm, altezza - 6, f"{nome}: punti reali − attesi", 6.4, GRIGIO_T)
        x_leg += 9 * mm + stringWidth(f"{nome}: punti reali − attesi", "Sans", 6.4) + 6 * mm
    return dw
