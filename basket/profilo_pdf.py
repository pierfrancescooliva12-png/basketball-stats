"""Le pagine a grafici del report individuale: «Il gioco in grafici» (dove si distingue dal ruolo,
come segna, tra i pari ruolo, i giocatori più simili) e «Partita per partita» (valutazione con la media
mobile, costanza, più o meno palloni, vittorie e sconfitte, casa e trasferta, tutte le partite).

I dati arrivano da basket.profilo. Regole dei grafici, come nel resto dei report: blu sopra il
riferimento, arancione sotto, grigio in mezzo; il riferimento è sempre scritto."""

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    Flowable,
    KeepInFrame,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from . import config, lingua
from . import figurine as FG
from . import pdf_stile as ST
from . import profilo as P

INK, BLU, ARANCIO, GRIGIO = ST.INK, ST.BLU, ST.ARANCIO, ST.GRIGIO
BORDO = colors.HexColor("#e3e0d4")
NEUTRO = colors.HexColor("#b9b5a8")
PUNTO = colors.HexColor("#cfccc2")           # i pari ruolo nei grafici a punti
PUNTO_SCURO = colors.HexColor("#a8a497")     # le singole partite nei grafici dell'andamento
BLU_CHIARO, ARANCIO_CHIARO = colors.HexColor("#cfe0f5"), colors.HexColor("#f6d5c8")
BLU_MEDIO = colors.HexColor("#7fa9e3")
ALTO, BASSO = 70, 30                         # percentile oltre cui una voce si colora
RIDUZIONE_MASSIMA = 1.15                     # «Partita per partita» si riduce per stare in pagina fino a questo eccesso


def _it(v, d=1, suf="") -> str:
    return P._it(v, d, suf)


def _colore(pct):
    return NEUTRO if pct is None else (BLU if pct >= ALTO else (ARANCIO if pct <= BASSO else NEUTRO))


def _taglia(testo: str, font: str, corpo: float, largo: float) -> str:
    t = lingua.t(str(testo))
    if stringWidth(t, font, corpo) <= largo:
        return testo
    while len(t) > 3 and stringWidth(t + "…", font, corpo) > largo:
        t = t[:-1]
    return t + "…"


# ------------------------------------------------------------------ dove si distingue

class Distingue(Flowable):
    """Una barra per voce che parte dalla mediana del ruolo (la linea al centro): verso destra quando
    è sopra il ruolo, verso sinistra quando è sotto. La lunghezza è la distanza in percentile."""

    def __init__(self, larghezza, righe: list[dict], riga=6.2 * mm):
        super().__init__()
        self.w, self.righe, self.riga = larghezza, righe, riga
        self.h = 7 * mm + riga * len(righe)

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c = self.canv
        x0, x1 = self.w * 0.44, self.w * 0.76             # la zona delle barre
        xm = (x0 + x1) / 2
        top = self.h - 6.5 * mm
        c.setFont("Sans", 6)
        c.setFillColor(GRIGIO)
        c.drawRightString(xm - 3, self.h - 3.2 * mm, "‹ sotto il ruolo")
        c.drawString(xm + 3, self.h - 3.2 * mm, "sopra il ruolo ›")
        c.drawRightString(self.w, self.h - 3.2 * mm, "lui (ruolo)")
        for i, r in enumerate(self.righe):
            y = top - (i + 1) * self.riga
            mezzo = y + self.riga / 2
            c.setFillColor(INK)
            c.setFont("Sans", 7)
            c.drawString(0, mezzo - 2.4, _taglia(r["voce"], "Sans", 7, x0 - 4))
            c.setFillColor(ST.SEGMENTO)
            c.roundRect(x0, mezzo - 1.6, x1 - x0, 3.2, 1.6, stroke=0, fill=1)
            lung = (x1 - xm) * (r["pct"] - 50) / 50
            c.setFillColor(_colore(r["pct"]))
            if abs(lung) >= 0.8:
                c.roundRect(min(xm, xm + lung), mezzo - 2.6, abs(lung), 5.2, 1.6, stroke=0, fill=1)
            c.setFillColor(INK)
            c.setFont("Sans-Semi", 7)
            medi = f" · {r['testo_mediana']}"
            c.setFont("Sans", 6.5)
            wm = stringWidth(medi, "Sans", 6.5)
            c.setFillColor(GRIGIO)
            c.drawRightString(self.w, mezzo - 2.4, medi)
            c.setFillColor(INK)
            c.setFont("Sans-Semi", 7.4)
            c.drawRightString(self.w - wm, mezzo - 2.4, r["testo"])
        c.setStrokeColor(INK)
        c.setLineWidth(0.7)
        c.line(xm, top - len(self.righe) * self.riga, xm, top + 1)


# ------------------------------------------------------------------ come segna

class ComeSegna(Flowable):
    """Da dove arrivano i punti (due barre al 100%: lui e il ruolo) e la dieta di tiro: per ogni
    zona o tipo di tiro la quota dei suoi tiri (barra, con la tacca del riferimento) e i punti per tiro."""

    COLORI = [(BLU, colors.white, "da 2"), (BLU_MEDIO, INK, "da 3"), (NEUTRO, INK, "liberi")]

    def __init__(self, larghezza, dati: dict, riferimento: str):
        super().__init__()
        self.w, self.d, self.rif = larghezza, dati, riferimento
        self.h = 42 * mm + 7.2 * mm * len(dati["dieta"]) + (7 * mm if dati["dieta"] else 0)

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c, d = self.canv, self.d
        lib = d["liberi"]
        numeri = [("Punti per tiro", _it(d["pps"], 2), f"ruolo {_it(d['pps_rif'], 2)}", d["pps"] - d["pps_rif"], 0.05),
                  ("Tiri da 3 sul totale", _it(d["quota3"], 0, "%"), f"ruolo {_it(d['quota3_rif'], 0, '%')}", None, 0),
                  ("Liberi ogni 100 tiri", _it(lib["ogni100"], 0), f"ruolo {_it(lib['ogni100_rif'], 0)}",
                   lib["ogni100"] - lib["ogni100_rif"], 6)]
        for k, (etichetta, valore, rif, diff, soglia) in enumerate(numeri):
            x = k * self.w / 3
            c.setFillColor(GRIGIO)
            c.setFont("Sans-Medium", 6)
            c.drawString(x, self.h - 3 * mm, lingua.t(etichetta).upper())
            col = INK if diff is None or pd.isna(diff) or abs(diff) < soglia else (BLU if diff > 0 else ARANCIO)
            c.setFillColor(col)
            c.setFont("Serif", 15)
            c.drawString(x, self.h - 9.5 * mm, valore)
            c.setFillColor(GRIGIO)
            c.setFont("Sans", 6.5)
            c.drawString(x, self.h - 12.6 * mm, rif)
        y = self.h - 18.5 * mm
        x = 0
        for col, _, nome in self.COLORI:                   # legenda
            c.setFillColor(col)
            c.rect(x, y - 1, 5, 5, stroke=0, fill=1)
            c.setFillColor(GRIGIO)
            c.setFont("Sans", 6.5)
            t = lingua.t(f"punti {nome}")
            c.drawString(x + 7, y - 0.6, t)
            x += 7 + stringWidth(t, "Sans", 6.5) + 10
        etich = 16 * mm
        for k, (lab, chi) in enumerate((("Lui", "io"), ("Ruolo", "ruolo"))):
            yy = y - 9 * mm - k * 8 * mm
            c.setFillColor(INK)
            c.setFont("Sans-Semi", 7)
            c.drawString(0, yy + 1.9 * mm, lab)
            xx = etich
            for (col, tc, _), key in zip(self.COLORI, ("da2", "da3", "liberi"), strict=True):
                v = d["dna"][chi].get(key)
                v = 0 if v is None or pd.isna(v) else float(v)
                w = (self.w - etich) * v / 100
                if w > 0.3:
                    c.setFillColor(col)
                    c.rect(xx, yy, max(0.3, w - 1), 5.5 * mm, stroke=0, fill=1)
                if w > 6 * mm:
                    c.setFillColor(tc)
                    c.setFont("Sans-Semi", 6.5)
                    c.drawCentredString(xx + w / 2, yy + 1.9 * mm, f"{_it(v, 0)}%")
                xx += w
        if not d["dieta"]:
            return
        y0 = y - 24 * mm
        c.setFillColor(GRIGIO)
        c.setFont("Sans", 6)
        x0, x1 = self.w * 0.34, self.w * 0.66
        c.drawString(x0, y0 + 1.2 * mm, "quota dei tiri (tacca = rif.)")
        c.drawRightString(self.w, y0 + 1.2 * mm, "punti a tiro (rif.)")
        massimo = max(60.0, max(max(r["quota"], r["quota_rif"]) for r in d["dieta"]) * 1.08)
        for i, r in enumerate(d["dieta"]):
            mezzo = y0 - (i + 0.5) * 7.2 * mm
            c.setFillColor(INK)
            c.setFont("Sans", 7)
            c.drawString(0, mezzo - 2.4, _taglia(r["zona"], "Sans", 7, x0 - 4))
            c.setFillColor(ST.SEGMENTO)
            c.roundRect(x0, mezzo - 2.6, x1 - x0, 5.2, 1.6, stroke=0, fill=1)
            diff = r["ppt"] - r["ppt_rif"] if pd.notna(r["ppt"]) and pd.notna(r["ppt_rif"]) else np.nan
            col = NEUTRO if pd.isna(diff) or abs(diff) < 0.08 or r["tiri"] < 8 else (BLU if diff > 0 else ARANCIO)
            w = (x1 - x0) * min(r["quota"], massimo) / massimo
            if w > 0.8:
                c.setFillColor(col)
                c.roundRect(x0, mezzo - 2.6, w, 5.2, 1.6, stroke=0, fill=1)
            xt = x0 + (x1 - x0) * min(r["quota_rif"], massimo) / massimo
            c.setStrokeColor(INK)
            c.setLineWidth(0.9)
            c.line(xt, mezzo - 3.6, xt, mezzo + 3.6)
            c.setFillColor(GRIGIO)
            c.setFont("Sans", 6.5)
            c.drawString(x1 + 3, mezzo - 2.3, f"{_it(r['quota'], 0)}%")
            rif = f" · {_it(r['ppt_rif'], 2)}"
            wr = stringWidth(rif, "Sans", 6.5)
            c.drawRightString(self.w, mezzo - 2.4, rif)
            c.setFillColor(INK if col == NEUTRO else col)
            c.setFont("Sans-Semi", 7.4)
            c.drawRightString(self.w - wr, mezzo - 2.4, _it(r["ppt"], 2))


# ------------------------------------------------------------------ tra i pari ruolo

class Dispersione(Flowable):
    """I pari ruolo come punti grigi, i più simili in scuro, il giocatore in arancione; le linee
    tratteggiate sono le mediane del ruolo e i quattro angoli dicono come leggere ogni zona. Con
    y_inverso l'asse verticale cresce verso il basso, così «in alto a destra» resta la zona migliore."""

    def __init__(self, larghezza, altezza, punti: pd.DataFrame, x: str, y: str, mediane: dict, asse_x: str,
                 asse_y: str, angoli: tuple[str, str, str, str], y_inverso: bool = False, nome: str = ""):
        super().__init__()
        self.w, self.h, self.p, self.x, self.y = larghezza, altezza, punti, x, y
        self.med, self.ax, self.ay, self.angoli, self.inv, self.nome = mediane, asse_x, asse_y, angoli, y_inverso, nome

    def wrap(self, aw, ah):
        return self.w, self.h

    def _riferimenti(self, d, px, py, area, mediana, occupati):
        """I nomi di riferimento: il giocatore più vicino a ciascun angolo e quello più vicino all'incrocio
        delle mediane. Un nome si scrive solo dove non copre altre scritte."""
        c = self.canv
        sx, dx, giu, su = area
        altri = d[~d["io"]]
        if len(altri) < 6:
            return
        u = altri[self.x].map(px).sub(sx).div(dx - sx)
        v = altri[self.y].map(py).sub(giu).div(su - giu)
        mu, mv = (mediana[0] - sx) / (dx - sx), (mediana[1] - giu) / (su - giu)
        scelti = []
        for punteggio in (u + v, v - u, u - v, -(u + v), -((u - mu) ** 2 + (v - mv) ** 2)):
            for k in punteggio.sort_values(ascending=False).index:
                if k not in scelti:
                    scelti.append(k)
                    break
        tutti_x, tutti_y = d[self.x].map(px), d[self.y].map(py)
        for k in scelti:
            c.setFont("Sans", 5.8)
            r = altri.loc[k]
            nome = FG.maiuscole(str(r["giocatore"])).split()
            t = nome[-1] if nome else ""
            if not t:
                continue
            cx, cy = px(r[self.x]), py(r[self.y])
            wt = stringWidth(t, "Sans", 5.8)
            libere = []
            for tx, ty in ((cx + 4, cy - 2), (cx - 4 - wt, cy - 2), (cx - wt / 2, cy + 4), (cx - wt / 2, cy - 9)):
                riq = (tx - 1, ty - 1.5, tx + wt + 1, ty + 6.5)
                if riq[0] < sx + 1 or riq[2] > dx - 1 or riq[1] < giu + 1 or riq[3] > su - 1:
                    continue
                if any(riq[0] < o[2] and riq[2] > o[0] and riq[1] < o[3] and riq[3] > o[1] for o in occupati):
                    continue
                coperti = int(((tutti_x > riq[0] - 2) & (tutti_x < riq[2] + 2) & (tutti_y > riq[1] - 2)
                               & (tutti_y < riq[3] + 2)).sum())
                libere.append((coperti, tx, ty, riq))
            if not libere:
                continue
            _, tx, ty, riq = min(libere, key=lambda z: z[0])
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.82))
            c.roundRect(riq[0], riq[1], riq[2] - riq[0], riq[3] - riq[1], 1.5, stroke=0, fill=1)
            c.setFillColor(colors.HexColor("#8f8b7e"))
            c.circle(cx, cy, 2, stroke=0, fill=1)
            c.setFillColor(colors.HexColor("#55524a"))
            c.drawString(tx, ty, t)
            occupati += [riq, (cx - 3, cy - 3, cx + 3, cy + 3)]

    def draw(self):
        c = self.canv
        d = self.p.dropna(subset=[self.x, self.y])
        if d.empty:
            return
        sx, dx, giu, su = 9 * mm, self.w - 2 * mm, 9 * mm, self.h - 2 * mm

        def limiti(s):
            a, b = float(s.quantile(0.02)), float(s.quantile(0.98))
            io = d.loc[d["io"], s.name]
            if len(io):
                a, b = min(a, float(io.iloc[0])), max(b, float(io.iloc[0]))
            m = (b - a) * 0.08 or 1
            return (0.0 if 0 <= a < m else a - m), b + m   # una quota non scende sotto zero
        (xa, xb), (ya, yb) = limiti(d[self.x]), limiti(d[self.y])
        px = lambda v: sx + (dx - sx) * (min(max(v, xa), xb) - xa) / (xb - xa)
        if self.inv:
            py = lambda v: su - (su - giu) * (min(max(v, ya), yb) - ya) / (yb - ya)
        else:
            py = lambda v: giu + (su - giu) * (min(max(v, ya), yb) - ya) / (yb - ya)
        c.setFillColor(colors.white)
        c.setStrokeColor(BORDO)
        c.setLineWidth(0.5)
        c.roundRect(sx, giu, dx - sx, su - giu, 3, stroke=1, fill=1)
        c.setStrokeColor(GRIGIO)
        c.setDash(2, 2)
        c.setLineWidth(0.6)
        mx, my = px(self.med[self.x]), py(self.med[self.y])
        c.line(mx, giu, mx, su)
        c.line(sx, my, dx, my)
        c.setDash()
        c.setFont("Sans", 5.8)
        c.setFillColor(GRIGIO)
        c.drawString(sx + 3, su - 7, self.angoli[0])
        c.drawRightString(dx - 3, su - 7, self.angoli[1])
        c.drawString(sx + 3, giu + 3, self.angoli[2])
        c.drawRightString(dx - 3, giu + 3, self.angoli[3])
        for gruppo, raggio, colore in (((~d["io"]) & (~d["simile"]), 1.7, PUNTO), (d["simile"], 2.3, GRIGIO)):
            c.setFillColor(colore)
            for r in d[gruppo].itertuples():
                c.circle(px(getattr(r, self.x)), py(getattr(r, self.y)), raggio, stroke=0, fill=1)
        # le scritte già sul grafico: i quattro angoli; un nome non ci passa sopra
        occupati = []
        for k, t in enumerate(self.angoli):
            wt = stringWidth(lingua.t(t), "Sans", 5.8)
            x0 = sx + 3 if k % 2 == 0 else dx - 3 - wt
            y0 = su - 8 if k < 2 else giu + 2
            occupati.append((x0 - 1, y0 - 1, x0 + wt + 1, y0 + 7))
        io = d[d["io"]]
        if len(io):
            r = io.iloc[0]
            cx, cy = px(r[self.x]), py(r[self.y])
            c.setFillColor(ARANCIO)
            c.setStrokeColor(colors.white)
            c.setLineWidth(1.2)
            c.circle(cx, cy, 4, stroke=1, fill=1)
            c.setFillColor(INK)
            c.setFont("Sans-Semi", 7)
            t = self.nome
            wt = stringWidth(t, "Sans-Semi", 7)
            posti = [(tx, ty) for tx in (cx + 6, cx - 6 - wt) for ty in (cy + 4, cy - 9)
                     if tx > sx + 2 and tx + wt < dx - 2 and ty > giu + 2 and ty + 8 < su]
            liberi = [(tx, ty) for tx, ty in posti
                      if not any(tx - 1 < o[2] and tx + wt + 1 > o[0] and ty - 2 < o[3] and ty + 7 > o[1] for o in occupati)]
            tx, ty = (liberi or posti or [(cx + 6 if cx + 6 + wt < dx - 2 else cx - 6 - wt,
                                           cy + 4 if cy + 12 < su else cy - 9)])[0]
            c.setFillColor(colors.Color(1, 1, 1, alpha=0.82))
            c.roundRect(tx - 1.5, ty - 2, wt + 3, 9, 1.5, stroke=0, fill=1)
            c.setFillColor(INK)
            c.drawString(tx, ty, t)
            occupati += [(tx - 1, ty - 2, tx + wt + 1, ty + 7), (cx - 5, cy - 5, cx + 5, cy + 5)]
        self._riferimenti(d, px, py, (sx, dx, giu, su), (mx, my), occupati)
        c.setFillColor(GRIGIO)
        c.setFont("Sans", 6)
        for v in (xa + (xb - xa) * k / 4 for k in range(5)):
            c.drawCentredString(px(v), giu - 7, _it(v, 0))
        for v in (ya + (yb - ya) * k / 4 for k in range(5)):
            c.drawRightString(sx - 2, py(v) - 2, _it(v, 0))
        c.setFont("Sans-Medium", 6.5)
        c.drawCentredString((sx + dx) / 2, 1, self.ax)
        c.saveState()
        c.translate(5, (giu + su) / 2)
        c.rotate(90)
        c.drawCentredString(0, 0, self.ay)
        c.restoreState()


def _simili(dati: dict, S, larghezza) -> Table:
    """Il giocatore e i pari ruolo più simili: una riga a testa, le celle colorate per percentile nel ruolo."""
    cell = ParagraphStyle("pf_c", parent=S["cell"], fontSize=7.4, leading=9)
    rows = [["Giocatore", "Squadra", "Simile"] + dati["voci"]]
    stile = []
    for i, s in enumerate(dati["simili"], 1):
        chi = ST_esc(FG.maiuscole(s["giocatore"]))
        nome = f"<b>{chi}</b>" if s["io"] else chi
        rows.append([Paragraph(nome, cell), Paragraph(ST_esc(s["squadra"]), cell),
                     "–" if s["somiglianza"] is None else f"{int(s['somiglianza'])}%"] + [x["testo"] for x in s["celle"]])
        for j, x in enumerate(s["celle"], 3):
            if x["pct"] is not None and x["pct"] >= ALTO:
                stile.append(("BACKGROUND", (j, i), (j, i), BLU_CHIARO))
            elif x["pct"] is not None and x["pct"] <= BASSO:
                stile.append(("BACKGROUND", (j, i), (j, i), ARANCIO_CHIARO))
    n = len(dati["voci"])
    num = 12.2 * mm
    larg = [0, 0, 12 * mm] + [num] * n
    resto = larghezza - sum(larg)
    larg[0], larg[1] = resto * 0.5, resto * 0.5
    t = Table(rows, colWidths=larg, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Sans"), ("FONTSIZE", (0, 0), (-1, -1), 7.4), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6), ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, BORDO), ("FONTNAME", (0, 0), (-1, 0), "Sans-Medium"),
        ("FONTSIZE", (0, 0), (-1, 0), 6.4), ("TEXTCOLOR", (0, 0), (-1, 0), GRIGIO),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK), ("LINEBELOW", (0, 1), (-1, 1), 0.7, INK),
        ("FONTNAME", (2, 1), (-1, 1), "Sans-Semi"), ("LEFTPADDING", (0, 0), (0, -1), 0)] + stile))
    return t


def ST_esc(testo) -> str:
    from .report_pdf import _esc
    return _esc(str(testo))


# ------------------------------------------------------------------ partita per partita

class Contributo(Flowable):
    """La valutazione di ogni partita come scostamento dalla media della stagione: sopra la linea in blu,
    sotto in arancione; punto pieno nelle vittorie, vuoto nelle sconfitte; la linea scura è la media mobile."""

    def __init__(self, larghezza, log: pd.DataFrame, altezza=42 * mm):
        super().__init__()
        self.w, self.h, self.log = larghezza, altezza, log

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c, log = self.canv, self.log
        n = len(log)
        if not n:
            return
        from .nomi import nome_breve
        val = log["valutazione"].astype(float)
        media = float(val.mean())
        giu, su = 11 * mm, self.h - 6 * mm
        lo, hi = min(float(val.min()), media), max(float(val.max()), media)
        if hi - lo < 8:                              # stagione piatta: la scala non si gonfia
            lo, hi = lo - (8 - (hi - lo)) / 2, hi + (8 - (hi - lo)) / 2
        sotto, sopra = 15, 12                        # punti riservati ai numeri sotto e sopra i pallini
        py = lambda v: giu + sotto + (su - giu - sotto - sopra) * (v - lo) / (hi - lo)
        sx = 6 * mm
        passo = (self.w - sx) / n
        px = lambda i: sx + (i + 0.5) * passo
        ym = py(media)
        c.setStrokeColor(GRIGIO)
        c.setDash(3, 2)
        c.setLineWidth(0.7)
        c.line(sx, ym, self.w, ym)
        c.setDash()
        c.setFillColor(GRIGIO)
        c.setFont("Sans", 6)
        c.drawRightString(sx - 2, ym - 2, _it(media))
        raggio = min(3.2, max(1.8, passo * 0.22))
        for i, r in enumerate(log.itertuples()):
            x, y = px(i), py(float(r.valutazione))
            col = BLU if r.valutazione >= media else ARANCIO
            c.setStrokeColor(col)
            c.setLineWidth(1.3)
            c.line(x, ym, x, y)
            vinta = r.vinta if pd.notna(r.vinta) else None
            c.setFillColor(col if vinta else colors.white)
            c.circle(x, y, raggio, stroke=1, fill=1)
            if passo >= 12:
                c.setFillColor(INK)
                c.setFont("Serif", 8)
                c.drawCentredString(x, y + raggio + 2 if r.valutazione >= media else y - raggio - 8,
                                    str(int(round(r.valutazione))))
            if passo >= 12 or i % 2 == 0:
                c.setFillColor(GRIGIO)
                c.setFont("Sans", 5.6)
                etichetta = nome_breve(str(r.avversario))
                while len(etichetta) > 3 and stringWidth(etichetta, "Sans", 5.6) > max(passo, 12) * (1 if passo >= 12 else 2) - 2:
                    etichetta = etichetta[:-1]
                c.drawCentredString(x, giu - 12, etichetta)
            if vinta is not None:
                c.setFillColor(INK if vinta else GRIGIO)
                c.setFont("Sans-Semi" if vinta else "Sans", 6)
                c.drawCentredString(x, giu - 5.5, P.sigla_esito(vinta))
        mm_ = log["val_mm"]
        punti = [(px(i), py(float(v))) for i, v in enumerate(mm_) if pd.notna(v)]
        if len(punti) >= 2:
            c.setStrokeColor(INK)
            c.setLineWidth(1.1)
            p = c.beginPath()
            p.moveTo(*punti[0])
            for q in punti[1:]:
                p.lineTo(*q)
            c.drawPath(p, stroke=1, fill=0)
        c.setStrokeColor(BORDO)
        c.setLineWidth(0.5)
        c.line(sx, giu, self.w, giu)
        # legenda
        y = self.h - 2.2 * mm
        c.setFont("Sans", 6.2)
        x = sx
        for disegna, testo in ((("punto", BLU, True), "sopra la sua media"), (("punto", ARANCIO, True), "sotto la sua media"),
                               (("punto", GRIGIO, False), "punto vuoto = sconfitta"),
                               (("linea", INK, True), f"media delle ultime {P.MEDIA_MOBILE} partite"),
                               (("tratto", GRIGIO, True), "media della stagione")):
            tipo, col, pieno = disegna
            c.setStrokeColor(col)
            c.setFillColor(col if pieno else colors.white)
            if tipo == "punto":
                c.setLineWidth(1.1)
                c.circle(x + 2.5, y + 2, 2.2, stroke=1, fill=1)
            else:
                c.setLineWidth(1.1)
                if tipo == "tratto":
                    c.setDash(3, 2)
                c.line(x - 1, y + 2, x + 7, y + 2)
                c.setDash()
            c.setFillColor(GRIGIO)
            t = lingua.t(testo)
            c.drawString(x + 9, y, t)
            x += 9 + stringWidth(t, "Sans", 6.2) + 12


class Costanza(Flowable):
    """I punti di ogni partita su una riga: un punto per partita (pieno = vittoria), la fascia chiara
    è quella in cui cade la metà centrale delle partite, la tacca è la partita tipica (mediana)."""

    def __init__(self, larghezza, dati: dict, altezza=19 * mm):
        super().__init__()
        self.w, self.h, self.d = larghezza, altezza, dati

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c, d = self.canv, self.d
        massimo = max(20.0, d["massimo"] * 1.08)
        asse = 6 * mm
        px = lambda v: 4 + (self.w - 8) * v / massimo
        c.setFillColor(BLU_CHIARO)
        c.roundRect(px(d["basso"]), asse, max(2, px(d["alto"]) - px(d["basso"])), self.h - asse - 2, 2, stroke=0, fill=1)
        c.setStrokeColor(BORDO)
        c.setLineWidth(0.6)
        c.line(0, asse, self.w, asse)
        c.setFillColor(GRIGIO)
        c.setFont("Sans", 6)
        passo = 5 if massimo <= 32 else 10
        for v in range(0, int(massimo) + 1, passo):
            c.drawCentredString(px(v), asse - 8, str(v))
        pile: dict[int, int] = {}
        for punti, vinta in zip(d["punti"], d["vinte"], strict=True):
            k = int(round(punti))
            livello = pile.get(k, 0)
            pile[k] = livello + 1
            c.setStrokeColor(INK)
            c.setLineWidth(0.9)
            c.setFillColor(INK if vinta else colors.white)
            c.circle(px(punti), asse + 4.5 + livello * 5.6, 2.3, stroke=1, fill=1)
        xm = px(d["mediana"])
        c.setStrokeColor(ARANCIO)
        c.setLineWidth(1.4)
        c.line(xm, asse, xm, self.h - 2)


class Andamento(Flowable):
    """Una statistica partita per partita in un grafico piccolo: un punto per partita, la linea scura è la
    media delle ultime 5, la tratteggiata il valore della stagione. In alto il nome e i due numeri
    (stagione e ultime 5, colorato quando le ultime 5 si staccano dalla stagione)."""

    def __init__(self, larghezza, altezza, titolo: str, valori, stagione: float, dec: int = 0, suf: str = "",
                 verso: int = 1, segno: bool = False, soglia: float = 0.0):
        super().__init__()
        self.w, self.h, self.titolo = larghezza, altezza, titolo
        self.v = [float(x) if pd.notna(x) else np.nan for x in valori]
        self.stagione, self.dec, self.suf, self.verso, self.segno, self.soglia = stagione, dec, suf, verso, segno, soglia

    def wrap(self, aw, ah):
        return self.w, self.h

    def _testo(self, v) -> str:
        if pd.isna(v):
            return "–"
        v = round(float(v), self.dec) + 0.0          # niente «−0»
        t = f"{v:+.{self.dec}f}" if self.segno and v else f"{v:.{self.dec}f}"
        return t.replace(".", ",").replace("-", "−") + self.suf

    def draw(self):
        c, v = self.canv, self.v
        validi = [x for x in v if not np.isnan(x)]
        c.setFillColor(INK)
        c.setFont("Sans-Semi", 7.4)
        c.drawString(0, self.h - 8, lingua.t(self.titolo))
        ultime = [x for x in v[-5:] if not np.isnan(x)]
        recente = float(np.mean(ultime)) if len(ultime) >= 3 else np.nan
        c.setFont("Sans", 6.2)
        c.setFillColor(GRIGIO)
        riga = lingua.t("stagione") + " " + self._testo(self.stagione)
        c.drawString(0, self.h - 17, riga)
        if not np.isnan(recente):
            x0 = stringWidth(riga, "Sans", 6.2) + 5
            etichetta = "· " + lingua.t("ultime 5") + " "
            c.drawString(x0, self.h - 17, etichetta)
            diff = (recente - self.stagione) * self.verso if pd.notna(self.stagione) else 0.0
            c.setFillColor(BLU if diff >= self.soglia else ARANCIO if diff <= -self.soglia else INK)
            c.setFont("Sans-Semi", 6.2)
            c.drawString(x0 + stringWidth(etichetta, "Sans", 6.2), self.h - 17, self._testo(recente))
        if len(validi) < 2:
            return
        giu, su, sx, dx = 9.0, self.h - 23, 2.0, self.w - 2.0
        rif = self.stagione if pd.notna(self.stagione) else float(np.mean(validi))
        lo, hi = min(*validi, rif), max(*validi, rif)
        if hi - lo < 1e-9:
            lo, hi = lo - 1, hi + 1
        n = len(v)
        px = lambda i: sx + (dx - sx) * (i + 0.5) / n
        py = lambda y: giu + 3 + (su - giu - 6) * (y - lo) / (hi - lo)
        c.setStrokeColor(BORDO)
        c.setLineWidth(0.6)
        c.line(sx, giu, dx, giu)
        c.setStrokeColor(GRIGIO)
        c.setLineWidth(0.6)
        c.setDash(2.5, 2)
        c.line(sx, py(rif), dx, py(rif))
        c.setDash()
        c.setFillColor(PUNTO_SCURO)
        for i, y in enumerate(v):
            if not np.isnan(y):
                c.circle(px(i), py(y), 1.5, stroke=0, fill=1)
        mobile = pd.Series(v).rolling(5, min_periods=3).mean()
        punti = [(px(i), py(float(y))) for i, y in enumerate(mobile) if pd.notna(y)]
        if len(punti) >= 2:
            c.setStrokeColor(INK)
            c.setLineWidth(1.1)
            tr = c.beginPath()
            tr.moveTo(*punti[0])
            for q in punti[1:]:
                tr.lineTo(*q)
            c.drawPath(tr, stroke=1, fill=0)
        c.setFillColor(GRIGIO)
        c.setFont("Sans", 5.4)
        c.drawString(sx, 1.5, "1")
        c.drawRightString(dx, 1.5, str(n))
        c.drawRightString(dx, py(hi) + 2.5 if py(hi) + 9 < self.h - 18 else py(hi) - 6, self._testo(hi))
        c.drawRightString(dx, py(lo) - 6 if py(lo) - 6 > giu else py(lo) + 2.5, self._testo(lo))


# (titolo, colonna partita per partita, chiave della stagione, decimali, suffisso, verso, segno, soglia per il colore)
ANDAMENTI = [
    ("Azioni chiuse (USG%)", "usg", "usg_pct", 0, "%", 1, False, 3.0),
    ("Resa al tiro (TS%)", "ts", "ts_pct", 0, "%", 1, False, 4.0),
    ("Punti per azione (PPP)", "ppa", "ppp", 2, "", 1, False, 0.06),
    ("Assist ai compagni (AST%)", "ast_pct", "ast_pct", 0, "%", 1, False, 3.0),
    ("Palle perse (TOV%)", "tov_pct", "tov_pct", 0, "%", -1, False, 3.0),
    ("Saldo di squadra con lui in campo (NET RTG)", "net_on", "net_on", 0, "", 1, True, 5.0),
    ("Rimbalzi difensivi (DRB%)", "drb_pct", "drb_pct", 1, "%", 1, False, 2.0),
    ("Rimbalzi d'attacco (ORB%)", "orb_pct", "orb_pct", 1, "%", 1, False, 1.5),
]


def _tabella_split(s: dict, S, larghezza) -> Table:
    from .report_pdf import _table
    rows = [["", f"{s['a']} ({s['na']})", f"{s['b']} ({s['nb']})"]]
    stile = []
    for i, r in enumerate(s["righe"], 1):
        rows.append([r["voce"], r["testo_a"], r["testo_b"]])
        if pd.notna(r["diff"]) and r["chiave"] != "minuti":
            soglia = {"ts": 4, "pm": 3, "valutazione": 2}.get(r["chiave"], 1)
            if abs(r["diff"]) >= soglia:
                meglio_a = (r["diff"] > 0) != (r["chiave"] == "perse")
                stile.append(("FONTNAME", (1 if meglio_a else 2, i), (1 if meglio_a else 2, i), "Sans-Semi"))
                stile.append(("TEXTCOLOR", (1 if meglio_a else 2, i), (1 if meglio_a else 2, i), BLU))
    num = 24 * mm
    t = _table(rows, [larghezza - 2 * num, num, num], align_right_from=1, zebra=False)
    t.setStyle(TableStyle(stile + [("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 1), (-1, -1), 2),
                                   ("BOTTOMPADDING", (0, 1), (-1, -1), 2), ("LEADING", (0, 1), (-1, -1), 9.6)]))
    return t


def _tutte_le_partite(log: pd.DataFrame, S, larghezza) -> Table:
    from .report_pdf import _fmt, _table
    cron = log["pm"].notna().any()
    testa = ["G.", "Data", "Avversario", "", "Ris.", "Min", "Pt", "2P", "3P", "TL", "Rim", "Ass", "Perse", "Rec", "Sto",
             "Val", "TS%"] + (["+/-"] if cron else [])
    rows = [testa]
    stile = []
    cell = ParagraphStyle("pf_l", parent=S["cell"], fontSize=7.2, leading=8.6)
    larg = [6.5 * mm, 9.5 * mm, 0, 4.5 * mm, 15.5 * mm, 7.5 * mm, 7 * mm, 11.5 * mm, 11.5 * mm, 11.5 * mm, 7.5 * mm,
            7.5 * mm, 9 * mm, 7.5 * mm, 7.5 * mm, 7.5 * mm, 8.5 * mm] + ([8.5 * mm] if cron else [])
    larg[2] = larghezza - sum(larg)
    largo_avv = larg[2] - 8
    for i, r in enumerate(log.itertuples(), 1):
        data = pd.Timestamp(str(r.data)[:10]).strftime("%d/%m") if pd.notna(r.data) else "–"
        riga = [str(int(r.giornata)) if pd.notna(r.giornata) else "", data, _taglia(r.avversario, "Sans", 7.2, largo_avv),
                P.sigla_campo(r.casa), r.risultato, _fmt(r.minuti, 0), str(int(r.punti)),
                f"{int(r.t2m)}/{int(r.t2a)}", f"{int(r.t3m)}/{int(r.t3a)}", f"{int(r.tlm)}/{int(r.tla)}",
                str(int(r.rimb_tot)), str(int(r.assist)), str(int(r.perse)), str(int(r.recuperate)),
                str(int(r.stoppate)), str(int(r.valutazione)), _it(r.ts, 0) if pd.notna(r.ts) else "–"]
        if cron:
            riga.append("–" if pd.isna(r.pm) else f"{int(r.pm):+d}")
        rows.append(riga)
        if pd.notna(r.vinta):
            stile.append(("TEXTCOLOR", (4, i), (4, i), INK if r.vinta else GRIGIO))
            if r.vinta:
                stile.append(("FONTNAME", (4, i), (4, i), "Sans-Semi"))
    m = log.mean(numeric_only=True)
    tiri = log["tiri"].sum()
    d1 = lambda v: _it(v, 1)
    riga = ["", "", Paragraph(f"<b>Media stagione</b> ({len(log)} partite)", cell), "", "", d1(m["minuti"]),
            d1(m["punti"]), f"{d1(m['t2m'])}/{d1(m['t2a'])}", f"{d1(m['t3m'])}/{d1(m['t3a'])}",
            f"{d1(m['tlm'])}/{d1(m['tla'])}", d1(m["rimb_tot"]), d1(m["assist"]), d1(m["perse"]),
            d1(m["recuperate"]), d1(m["stoppate"]), d1(m["valutazione"]),
            _it(100 * log["punti"].sum() / (2 * tiri), 0) if tiri else "–"]
    if cron:
        riga.append("–" if pd.isna(m.get("pm")) else f"{m['pm']:+.1f}".replace(".", ","))
    rows.append(riga)
    t = _table(rows, larg, align_right_from=5, align_left=(2,))
    t.setStyle(TableStyle(stile + [("FONTSIZE", (0, 1), (-1, -1), 7.2), ("LEADING", (0, 1), (-1, -1), 8.8),
                                   ("TOPPADDING", (0, 1), (-1, -1), 1.8),
                                   ("BOTTOMPADDING", (0, 1), (-1, -1), 1.8), ("ALIGN", (4, 0), (4, -1), "LEFT"),
                                   ("LINEABOVE", (0, -1), (-1, -1), 0.7, INK),
                                   ("FONTNAME", (5, -1), (-1, -1), "Sans-Semi")]))
    return t


# ------------------------------------------------------------------ le pagine

def _stili(S):
    tit = lambda t, c=INK: Paragraph(t, ParagraphStyle(
        "pf_t", parent=S["h3"], fontSize=10, leading=12, textColor=c, spaceBefore=0, spaceAfter=2))
    piccolo = ParagraphStyle("pf_s", parent=S["small"], fontSize=7, leading=8.8)
    corpo = ParagraphStyle("pf_b", parent=S["body"], fontSize=8, leading=10)
    return tit, piccolo, corpo


def _affianca(sx, dx, W, sp=6):
    t = Table([[sx, dx]], colWidths=[W / 2, W / 2])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (0, 0), 3), ("LEFTPADDING", (1, 0), (1, 0), 3),
                           ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), sp)]))
    return t


def _ruolo(gruppo, n) -> str:
    """«99 esterni del campionato» / «174 giocatori di rotazione del campionato»."""
    return f"{n} {P.nome_gruppo(gruppo)} del campionato"


def _alti_uguali(sx: list, dx: list, HW: float) -> tuple:
    """Due riquadri affiancati alti uguali: al contenuto più corto si aggiunge lo spazio che manca."""
    from .report_pdf import _carta
    a, b = _carta(sx, HW, pad=8), _carta(dx, HW, pad=8)
    ha, hb = a.wrap(HW, 5000)[1], b.wrap(HW, 5000)[1]
    if ha + 0.5 < hb:
        a = _carta([*sx, Spacer(1, hb - ha)], HW, pad=8)
    elif hb + 0.5 < ha:
        b = _carta([*dx, Spacer(1, ha - hb)], HW, pad=8)
    return a, b


def carte_gioco(prof: dict, S, W) -> list:
    """«Dove si distingue dal ruolo» e «Come segna», affiancate: stanno sulla prima pagina del report.
    Lista vuota se non c'è niente da mostrare."""
    from .report_pdf import _carta
    tit, piccolo, _corpo = _stili(S)
    HW = W / 2 - 3
    dis, seg = prof.get("distingue"), prof.get("come_segna")
    sx = dx = None
    if dis:
        sx = [tit("Dove si distingue dal ruolo"),
              Paragraph(f"Ogni voce rispetto a {_ruolo(dis['gruppo'], dis['n'])}: la linea al centro è il valore "
                        "tipico del ruolo (mediana). Blu: tra il 30% migliore del ruolo. Arancione: tra il 30% più "
                        "basso.", piccolo),
              Spacer(1, 2), Distingue(HW - 16, dis["righe"])]
    if seg:
        rif = "il campionato" if seg["zone"] else "il ruolo"
        dx = [tit("Come segna"),
              Paragraph("Da dove arrivano i suoi punti rispetto al ruolo e, sotto, che tiri prende: la barra è la "
                        f"quota dei suoi tiri, il numero i punti che rende ogni tiro (riferimento: {rif}).", piccolo),
              Spacer(1, 3), ComeSegna(HW - 16, seg, rif)]
        lib = seg["liberi"]
        if lib["tentati"]:
            dx.append(Paragraph(f"Ai liberi: {_it(lib['pct'], 0)}% ({lib['segnati']}/{lib['tentati']}), ruolo "
                                f"{_it(lib['pct_rif'], 0)}%.", piccolo))
    if sx and dx:
        return [_affianca(*_alti_uguali(sx, dx, HW), W)]
    if sx or dx:
        return [_carta(sx or dx, W - 4, pad=8), Spacer(1, 6)]
    return []


def pagina_gioco(prof: dict, S, W, nome: str, squadra: str, stagione: str, in_prima: bool = False) -> list:
    """«Il gioco in grafici»: [testata, corpo]; lista vuota se non c'è niente da mostrare.
    in_prima: «Dove si distingue» e «Come segna» sono già sulla prima pagina del report; qui restano i
    grafici tra i pari ruolo (con i nomi di riferimento) e i giocatori più simili."""
    from .report_pdf import _carta
    tit, piccolo, _corpo = _stili(S)
    HW = W / 2 - 3
    pari = prof.get("pari")
    el = [] if in_prima else carte_gioco(prof, S, W)
    if not el and not pari:
        return []
    testata = ST.Intestazione(W, 12 * mm, 12 * mm, f"Il gioco in grafici · stagione {stagione}", nome,
                              meta=squadra, marchio=config.BRAND, grande=False)
    _, h = testata.wrap(W, A4[1])
    spazio = A4[1] - 12 * mm - 14 * mm - 12 - h
    note = Paragraph("PT/40: punti per 40 minuti. TS%: resa al tiro, liberi compresi. USG%: azioni della squadra che "
                     "chiude mentre è in campo. AST%: canestri dei compagni che nascono da un suo assist. PERSE%: palle "
                     "perse ogni 100 azioni che chiude. RIM%, REC%, STOP%: quota di rimbalzi, recuperi e stoppate "
                     "disponibili mentre è in campo. Simile: 100% = stesso stile.", piccolo)
    if pari:
        simili = []
        if len(pari["simili"]) > 1:
            simili = [_carta([tit("I giocatori del campionato più simili a lui"),
                              Paragraph(f"Tra {_ruolo(pari['gruppo'], pari['n'])}, chi in altre squadre ha lo stile più "
                                        "vicino al suo (i punti scuri nei grafici): quanto tirano, da dove, quanto creano, "
                                        "rimbalzi e difesa. Celle blu: tra il 30% migliore del ruolo. Celle arancioni: tra "
                                        "il 30% più basso.", piccolo), Spacer(1, 2), _simili(pari, S, W - 4 - 16)],
                             W - 4, pad=8), Spacer(1, 5)]
        breve = nome.split()[-1] if nome.split() else nome
        pt = pari["punti"]
        grafici = [g for g in GRAFICI_PARI if pt[[g[0], g[1]]].dropna().shape[0] >= 8
                   and pt.loc[pt["io"], [g[0], g[1]]].notna().all(axis=None)]
        n_righe = (len(grafici) + 1) // 2
        hs = 58 * mm
        if in_prima and n_righe:                     # i grafici si dividono lo spazio che resta sulla pagina
            occupato = sum(x.wrap(W, 5000)[1] for x in [*simili, note]) + 4 + n_righe * (6 + 48)
            hs = min(HW - 16, max(40 * mm, (spazio - occupato - 6) / n_righe))
        carte = [[tit(titolo), Paragraph(GRAFICI_SOTTO[x], piccolo), Spacer(1, 2),
                  Dispersione(HW - 16, hs, pt, x, y, pari["mediane"], asse_x, asse_y, angoli, y_inverso=inverso,
                              nome=breve)]
                 for x, y, titolo, asse_x, asse_y, angoli, inverso in grafici]
        for k in range(0, len(carte), 2):
            if k + 1 < len(carte):
                el.append(_affianca(*_alti_uguali(carte[k], carte[k + 1], HW), W))
            else:
                el += [_carta(carte[k], HW, pad=8), Spacer(1, 6)]
        el += simili
    el.append(note)
    return [testata, KeepInFrame(W, spazio, [Spacer(1, 4), *el], mode="shrink")]


# i grafici tra i pari ruolo: (x, y, titolo, asse x, asse y, i quattro angoli, asse y rovesciato)
GRAFICI_PARI = [
    ("usg_pct", "ts_pct", "Quanto gioco passa da lui e quanto rende", "Azioni chiuse (USG%)", "Resa al tiro (TS%)",
     ("poche azioni, alta resa", "tante azioni, alta resa", "poche azioni, bassa resa", "tante azioni, bassa resa"),
     False),
    ("ast_pct", "tov_pct", "Quanto crea e quanto perde", "Canestri dei compagni assistiti (AST%)",
     "Palle perse % (in alto = meno)",
     ("crea poco, perde poco", "crea tanto, perde poco", "crea poco, perde tanto", "crea tanto, perde tanto"), True),
    ("t3a_rate", "t3_pct_graf", "Quanto tira da 3 e con che precisione", "Quota dei tiri presi da 3 (%)",
     "Percentuale da 3",
     ("poche triple, alta %", "tante triple, alta %", "poche triple, bassa %", "tante triple, bassa %"), False),
    ("orb_pct", "drb_pct", "A rimbalzo, in attacco e in difesa", "Rimbalzi d'attacco catturati (ORB%)",
     "Rimbalzi difensivi catturati (DRB%)",
     ("poco in attacco, tanto in difesa", "tanto in attacco e in difesa", "poco in attacco e in difesa",
      "tanto in attacco, poco in difesa"), False),
]
GRAFICI_SOTTO = {
    "usg_pct": "Ogni punto è un giocatore del suo ruolo. In arancione c'è lui. I nomi indicano i giocatori agli "
               "estremi e quello più vicino alla media.",
    "ast_pct": "In alto chi perde meno palloni, a destra chi assiste di più.",
    "t3a_rate": "A destra chi tira di più da 3, in alto chi è più preciso (almeno 10 triple tentate).",
    "orb_pct": "A destra chi prende più rimbalzi in attacco, in alto chi ne prende di più in difesa.",
}


def carta_stagione(prof: dict, S, W) -> list:
    """«La stagione, partita per partita»: la valutazione di ogni partita rispetto alla sua media, con la
    lettura dell'andamento. Sta sulla prima pagina del report. Lista vuota con meno di 3 partite."""
    from .report_pdf import _carta, _esc
    tit, piccolo, corpo = _stili(S)
    log = prof.get("partite")
    if log is None or len(log) < 3:
        return []
    carta = [tit("La stagione, partita per partita"),
             Paragraph("La valutazione di ogni partita rispetto alla sua media: riassume in un numero punti, rimbalzi, "
                       "assist, recuperi ed errori.", piccolo), Spacer(1, 3), Contributo(W - 4 - 16, log)]
    if prof.get("andamento"):
        carta += [Spacer(1, 2), Paragraph(_esc(prof["andamento"]), corpo)]
    return [_carta(carta, W - 4, pad=8), Spacer(1, 6)]


def _partite_avanzate(log: pd.DataFrame, stagione: dict, S, larghezza) -> Table | None:
    """Una riga per partita con le statistiche avanzate; in fondo i valori della stagione. Una colonna senza
    dati (per esempio il rendimento con lui in campo dove manca la cronaca) non compare."""
    from .report_pdf import _table
    azioni = log["tiri"] + log["perse"]
    # (sigla, serie partita per partita, decimali, segno, chiave della stagione)
    voci = [("POSS", azioni, 1, False, "poss_pg"), ("PPP", log["ppa"], 2, False, "ppp"),
            ("USG%", log["usg"], 0, False, "usg_pct"), ("eFG%", log["efg_pct"], 0, False, "efg_pct"),
            ("TS%", log["ts"], 0, False, "ts_pct"), ("FT\nRATIO", 100 * log["ft_rate"], 0, False, "ft_ratio"),
            ("TOV%", log["tov_pct"], 0, False, "tov_pct"), ("AST%", log["ast_pct"], 0, False, "ast_pct"),
            ("ORB%", log["orb_pct"], 1, False, "orb_pct"), ("DRB%", log["drb_pct"], 1, False, "drb_pct"),
            ("ST%", log["stl_pct"], 1, False, "stl_pct"), ("BLK%", log["blk_pct"], 1, False, "blk_pct"),
            ("OFF\nRTG", log["ortg_on"], 0, False, "ortg_on"), ("DEF\nRTG", log["drtg_on"], 0, False, "drtg_on"),
            ("NET\nRTG", log["net_on"], 0, True, "net_on")]
    voci = [v for v in voci if pd.to_numeric(v[1], errors="coerce").notna().any()]
    if not voci:
        return None

    def testo(v, dec, segno):
        if pd.isna(v):
            return "–"
        v = round(float(v), dec) + 0.0               # niente «−0»
        t = f"{v:+.{dec}f}" if segno and v else f"{v:.{dec}f}"
        return t.replace(".", ",").replace("-", "−")
    cell = ParagraphStyle("pf_la", parent=S["cell"], fontSize=7.2, leading=8.6)
    larg = [6.5 * mm, 0, 4.5 * mm, 15.5 * mm] + [0.0] * len(voci)
    lv = min(10 * mm, (larghezza - sum(larg) - 35 * mm) / len(voci))
    larg[4:] = [lv] * len(voci)
    larg[1] = larghezza - sum(larg)
    rows, stile = [["G.", "Avversario", "", "Ris.", *[v[0] for v in voci]]], []
    for i, r in enumerate(log.itertuples(), 1):
        rows.append([str(int(r.giornata)) if pd.notna(r.giornata) else "",
                     _taglia(r.avversario, "Sans", 7.2, larg[1] - 8), P.sigla_campo(r.casa), r.risultato,
                     *[testo(pd.to_numeric(v[1], errors="coerce").iloc[i - 1], v[2], v[3]) for v in voci]])
        if pd.notna(r.vinta):
            stile.append(("TEXTCOLOR", (3, i), (3, i), INK if r.vinta else GRIGIO))
            if r.vinta:
                stile.append(("FONTNAME", (3, i), (3, i), "Sans-Semi"))
    rows.append(["", Paragraph("<b>Stagione</b>", cell), "", "",
                 *[testo(stagione.get(v[4], np.nan), v[2], v[3]) for v in voci]])
    t = _table(rows, larg, align_right_from=4, align_left=(1,))
    t.setStyle(TableStyle([*stile, ("FONTSIZE", (0, 1), (-1, -1), 7.2), ("LEADING", (0, 1), (-1, -1), 8.8),
                           ("FONTSIZE", (4, 0), (-1, 0), 6.2), ("LEADING", (0, 0), (-1, 0), 7),
                           ("VALIGN", (0, 0), (-1, 0), "BOTTOM"), ("LEFTPADDING", (4, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (4, 0), (-1, -1), 3),
                           ("TOPPADDING", (0, 1), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 1), (-1, -1), 1.8),
                           ("ALIGN", (3, 0), (3, -1), "LEFT"), ("LINEABOVE", (0, -1), (-1, -1), 0.7, INK),
                           ("FONTNAME", (4, -1), (-1, -1), "Sans-Semi")]))
    return t


def pagina_partite(prof: dict, S, W, nome: str, squadra: str, stagione: str, in_prima: bool = False) -> list:
    """«Partita per partita»: la testata, le carte e il tabellino di tutte le partite. Lista vuota con meno
    di 3 partite.
    in_prima: il grafico della stagione è già sulla prima pagina del report.
    Se il contenuto supera di poco la pagina si riduce fino a starci (impaginato più largo, così riempie
    comunque tutta la larghezza); se la supera di molto le tabelle continuano sulla pagina dopo."""
    from .report_pdf import _carta, _esc
    tit, piccolo, corpo = _stili(S)
    log = prof.get("partite")
    if log is None or len(log) < 3:
        return []
    testata = ST.Intestazione(W, 12 * mm, 12 * mm, f"Partita per partita · stagione {stagione}", nome,
                              meta=squadra, marchio=config.BRAND, grande=False)

    def contenuto(W):
        HW = W / 2 - 3
        el = [Spacer(1, 4)]
        if not in_prima:
            el += carta_stagione(prof, S, W)
        cos, uso = prof.get("costanza"), prof.get("uso_resa")
        sp = prof.get("splits") or []
        carte = [[tit(x["titolo"]), _tabella_split(x, S, HW - 16), Spacer(1, 3), Paragraph(_esc(x["frase"]), corpo)]
                 for x in sp]
        larga = bool(cos and uso and len(carte) == 1)   # tre carte: la costanza a tutta larghezza, le altre due sotto
        sx = dx = None
        if cos:
            sx = [tit("Quanto è costante"),
                  Paragraph("I punti di ogni partita (punto pieno = vittoria). Fascia azzurra: dove cade la metà centrale "
                            "delle sue partite. Tacca arancione: la sua partita tipica.", piccolo), Spacer(1, 2),
                  Costanza((W - 4 if larga else HW) - 16, cos), Paragraph(_esc(cos["frase"]), corpo),
                  Paragraph(f"In doppia cifra in {cos['doppia_cifra']} partite su {cos['n']}."
                            + (f" Più regolare del {int(round(cos['pct']))}% dei pari ruolo." if cos["pct"] is not None
                               else ""), piccolo)]
        if uso:
            from .report_pdf import _table
            t = _table([["", "Partite", "Azioni chiuse", "Resa al tiro"],
                        ["Quando chiude più azioni", str(uso["tante"]["n"]), _it(uso["tante"]["usg"], 0, "%"),
                         _it(uso["tante"]["ts"], 0, "%")],
                        ["Quando ne chiude meno", str(uso["poche"]["n"]), _it(uso["poche"]["usg"], 0, "%"),
                         _it(uso["poche"]["ts"], 0, "%")]],
                       [HW - 16 - 62 * mm, 14 * mm, 24 * mm, 24 * mm], align_right_from=1, zebra=False)
            t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (0, -1), 0)]))
            dx = [tit("Più palloni, stessa resa?"),
                  Paragraph("Le sue partite divise a metà: quelle in cui chiude più azioni della squadra (tiri, liberi, "
                            "palle perse) e quelle in cui ne chiude meno.", piccolo), Spacer(1, 2), t, Spacer(1, 3),
                  Paragraph(_esc(uso["frase"]), corpo)]
        if larga:
            el += [_carta(sx, W - 4, pad=8), Spacer(1, 6), _affianca(*_alti_uguali(dx, carte[0], HW), W)]
        else:
            if sx and dx:
                el.append(_affianca(*_alti_uguali(sx, dx, HW), W))
            elif sx or dx:
                el += [_carta(sx or dx, W - 4, pad=8), Spacer(1, 6)]
            if len(carte) == 2:
                el.append(_affianca(*_alti_uguali(carte[0], carte[1], HW), W))
            elif carte:
                el += [_carta(carte[0], W - 4, pad=8), Spacer(1, 6)]
        el += [Spacer(1, 2), tit("Tutte le partite · tabellino"), _tutte_le_partite(log, S, W - 4), Spacer(1, 3),
               Paragraph("Ris.: risultato della squadra (V vittoria, S sconfitta). Val: valutazione. TS%: resa al tiro, "
                         "liberi compresi (con meno di 3 tiri non si calcola). Il +/-: punti segnati meno punti subiti "
                         "dalla squadra mentre è in campo, dalla cronaca.", piccolo)]
        return el

    _, h_testata = testata.wrap(W, A4[1])
    spazio = A4[1] - 12 * mm - 14 * mm - 12 - h_testata
    el = contenuto(W)
    alto = sum(e.wrap(W, A4[1])[1] for e in el)
    if alto <= spazio:
        return [testata, *contenuto(W)]
    if alto <= spazio * RIDUZIONE_MASSIMA:  # poco oltre la pagina: impaginato più largo e ridotto, a tutta larghezza
        return [testata, KeepInFrame(W, spazio, contenuto(W * alto / spazio * 1.01), mode="shrink")]
    return [testata, *contenuto(W)]         # stagione lunga: le tabelle continuano sulla pagina dopo


def pagina_andamento(prof: dict, S, W, nome: str, squadra: str, stagione: str) -> list:
    """«Andamento nella stagione»: le statistiche avanzate partita per partita, prima in grafici piccoli
    (ogni partita, la media delle ultime 5 e il valore della stagione) e poi in tabella, una riga per
    partita. Lista vuota con meno di 3 partite. I grafici senza dati (per esempio il saldo dove manca la
    cronaca) non compaiono; l'altezza dei grafici si adatta allo spazio che la tabella lascia."""
    from .report_pdf import _carta
    tit, piccolo, _ = _stili(S)
    log = prof.get("partite")
    if log is None or len(log) < 3:
        return []
    stag = prof.get("stagione") or {}
    testata = ST.Intestazione(W, 12 * mm, 12 * mm, f"Andamento nella stagione · stagione {stagione}", nome,
                              meta=squadra, marchio=config.BRAND, grande=False)
    _, h_testata = testata.wrap(W, A4[1])
    spazio = A4[1] - 12 * mm - 14 * mm - 12 - h_testata
    nota = Paragraph("POSS: azioni chiuse (tiri, liberi, palle perse). PPP: punti per azione chiusa. USG%: quota "
                     "delle azioni di squadra che chiude. eFG%: tiro effettivo. FT RATIO: liberi tentati ogni 100 "
                     "tiri. TOV%: palle perse ogni 100 azioni che chiude. AST%, ORB%, DRB%, ST%, BLK%: quota di "
                     "canestri dei compagni assistiti, rimbalzi, recuperi e stoppate mentre è in campo. OFF, DEF "
                     "e NET RTG: punti segnati, subiti e saldo della squadra ogni 100 possessi con lui in campo.",
                     piccolo)
    tabella = _partite_avanzate(log, stag, S, W - 4)
    sotto = [] if tabella is None else [Spacer(1, 2), tit("Tutte le partite · statistiche avanzate"), tabella,
                                        Spacer(1, 3), nota]
    alto_sotto = sum(e.wrap(W, A4[1])[1] for e in sotto)
    voci = [a for a in ANDAMENTI if a[1] in log and pd.to_numeric(log[a[1]], errors="coerce").notna().sum() >= 3]
    voci = voci[:6]
    sopra = []
    if voci:
        colonne = 3
        righe = (len(voci) + colonne - 1) // colonne
        interno = W - 4 - 16
        lw = (interno - (colonne - 1) * 12) / colonne
        intro = [tit("Come cambiano i suoi numeri nella stagione"),
                 Paragraph("Un punto per partita. Linea scura: la media delle ultime 5 partite. Tratteggio: il valore "
                           "della stagione. Il numero delle ultime 5 è blu quando è meglio della stagione, arancione "
                           "quando è peggio.", piccolo), Spacer(1, 4)]
        alto_intro = sum(e.wrap(interno, A4[1])[1] for e in intro) + 16 + 6
        hg = min(58 * mm, max(24 * mm, (spazio - 4 - alto_sotto - alto_intro - righe * 8) / righe))
        celle = [Andamento(lw, hg, t, log[col], stag.get(chiave, np.nan), dec, suf, verso, segno, soglia)
                 for t, col, chiave, dec, suf, verso, segno, soglia in voci]
        celle += [""] * (righe * colonne - len(celle))
        griglia = Table([celle[r * colonne:(r + 1) * colonne] for r in range(righe)], colWidths=[lw + 12] * colonne)
        griglia.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                                     ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                     ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        sopra = [_carta([*intro, griglia], W - 4, pad=8), Spacer(1, 6)]
    if not sopra and not sotto:
        return []
    el = [Spacer(1, 4), *sopra, *sotto]
    alto = sum(e.wrap(W, A4[1])[1] for e in el)
    if spazio < alto <= spazio * RIDUZIONE_MASSIMA:
        return [testata, KeepInFrame(W, spazio, el, mode="shrink")]
    return [testata, *el]                   # stagione lunga: la tabella continua sulla pagina dopo


def _sezione_statistiche(sez: dict, S, larghezza) -> Table:
    """Una categoria: titolo e una riga per voce (sigla e descrizione, valore, percentile colorato)."""
    voce = ParagraphStyle("st_v", parent=S["cell"], fontSize=6.6, leading=7.6)
    rows = [[Paragraph(f"<b>{ST_esc(lingua.t(sez['titolo']))}</b>",
                       ParagraphStyle("st_t", parent=S["cell"], fontSize=8, leading=9.5)), "", "PERC"]]
    stile = []
    for i, r in enumerate(sez["righe"], 1):
        rows.append([Paragraph(f"<b>{ST_esc(r['sigla'])}</b> <font size=\"5.6\" color=\"#6f6d66\">"
                               f"{ST_esc(lingua.t(r['nome']))}</font>", voce),
                     r["testo"], "" if r["pct"] is None else str(round(r["pct"]))])
        if r["pct"] is None:
            continue
        if r["verso"] == 0:
            stile.append(("TEXTCOLOR", (2, i), (2, i), GRIGIO))
        elif r["pct"] >= ALTO:
            stile.append(("BACKGROUND", (2, i), (2, i), BLU_CHIARO))
        elif r["pct"] <= BASSO:
            stile.append(("BACKGROUND", (2, i), (2, i), ARANCIO_CHIARO))
    t = Table(rows, colWidths=[larghezza - 21 * mm, 13 * mm, 8 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Sans"), ("FONTSIZE", (0, 0), (-1, -1), 7), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("FONTNAME", (1, 1), (1, -1), "Sans-Semi"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 1.3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.3), ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5), ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, BORDO), ("FONTSIZE", (2, 0), (2, 0), 5.4),
        ("TEXTCOLOR", (2, 0), (2, 0), GRIGIO)] + stile))
    return t


def pagina_statistiche(ctx, sid: int, gid: str, S, W, nome: str, squadra: str, stagione: str) -> list:
    """«Tutte le statistiche»: le categorie in tre colonne, con valore e percentile tra i pari ruolo.
    Ci sono solo le voci che i dati della lega permettono di calcolare."""
    from . import statistiche as STAT
    sch = STAT.scheda(ctx, sid, gid)
    if not sch or not sch["sezioni"]:
        return []
    _tit, piccolo, _corpo = _stili(S)
    testata = ST.Intestazione(W, 12 * mm, 12 * mm, f"Tutte le statistiche · stagione {stagione}", nome,
                              meta=squadra, marchio=config.BRAND, grande=False)
    n_col, sp = 3, 9
    larg = (W - 4 - sp * (n_col - 1)) / n_col
    # le categorie in ordine, a colonne di altezza simile (una categoria non si spezza)
    pesi = [len(z["righe"]) + 2 for z in sch["sezioni"]]
    quota, colonne, corr = sum(pesi) / n_col, [[]], 0
    for z, peso in zip(sch["sezioni"], pesi, strict=True):
        if colonne[-1] and corr + peso / 2 > quota and len(colonne) < n_col:
            colonne.append([])
            corr = 0
        colonne[-1].append(z)
        corr += peso
    celle = []
    for col in colonne:
        pezzi = []
        for z in col:
            pezzi += [_sezione_statistiche(z, S, larg), Spacer(1, 7)]
        celle.append(pezzi)
    celle += [[] for _ in range(n_col - len(celle))]
    griglia = Table([celle], colWidths=[larg + sp] * (n_col - 1) + [larg])
    griglia.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-2, -1), sp), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    nota = (f"PERC: percentile tra {_ruolo(sch['gruppo'], sch['n'])}. Più alto è meglio: per palle perse, falli e voci "
            "concesse agli avversari il percentile è già girato. Blu: tra il 30% migliore. Arancione: tra il 30% più "
            "basso. In grigio le voci che descrivono il modo di giocare, senza giudizio. Le voci «TM» e «OPP» sono "
            "della squadra con lui in campo, dalla cronaca. Compaiono solo le statistiche che i dati del campionato "
            "permettono di calcolare.")
    el = [Spacer(1, 6), Paragraph(nota, piccolo), Spacer(1, 6), griglia]
    _, h = testata.wrap(W, A4[1])
    return [testata, KeepInFrame(W, A4[1] - 12 * mm - 14 * mm - 12 - h, el, mode="shrink")]


def pagine(ctx, sid: int, gid: str, S, W, nome: str, squadra: str, stagione: str,
           prof: dict | None = None, in_prima: bool = False) -> tuple[list, list]:
    """(pagina «Il gioco in grafici», pagine «Partita per partita» e «Andamento nella stagione») per il
    report individuale. prof: il profilo già calcolato; in_prima: le prime carte e il grafico della
    stagione sono già sulla prima pagina."""
    prof = prof if prof is not None else P.profilo(ctx, sid, gid)
    partite = pagina_partite(prof, S, W, nome, squadra, stagione, in_prima=in_prima)
    andamento = pagina_andamento(prof, S, W, nome, squadra, stagione)
    if partite and andamento:
        partite = [*partite, PageBreak(), *andamento]
    return pagina_gioco(prof, S, W, nome, squadra, stagione, in_prima=in_prima), partite or andamento
