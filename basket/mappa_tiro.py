"""Mappa di tiro: da dove tira una squadra (o le sue avversarie) e con che rendimento, zona per zona,
rispetto alla media del campionato. Per la singola partita anche i tiri uno per uno.

Servono le coordinate dei tiri, che oggi ci sono solo nei campionati femminili (cronaca FIBA). Le
coordinate sono in percentuale del campo (x lungo i 28 metri, y lungo i 15): i tiri verso il canestro
lontano si ruotano di 180° così che tutti finiscano nella stessa metà campo, con il canestro in basso.
"""

import math

import numpy as np
import pandas as pd
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm

from . import pdf_stile as ST

LUNGO, LARGO = 28.0, 15.0           # metri
CANESTRO = (1.575, 7.5)             # centro del ferro: X dalla linea di fondo, Y dalla linea laterale
R_TRE, ANGOLO_Y, ANGOLO_X = 6.75, 0.9, 2.99   # arco da 3, distanza della linea dell'angolo, fine dell'angolo
AREA_X, AREA_Y = 5.8, 2.45          # area dei tre secondi: profondità e metà larghezza
R_FERRO = 1.8                       # tiri «al ferro»
VISTA_X = 11.0                      # profondità disegnata (metri dalla linea di fondo)

ZONE = [("ferro", "Al ferro"), ("area", "Resto dell'area"), ("media", "Media distanza"),
        ("angolo", "Tre dall'angolo"), ("tre", "Tre centrale")]
NOMI_ZONE = dict(ZONE)
MIN_TIRI = 8                        # sotto questi tiri la zona resta grigia (troppo pochi per un confronto)


# ------------------------------------------------------------------ dati

def tiri(ev: pd.DataFrame) -> pd.DataFrame:
    """I tiri con coordinate, in metri nella metà campo (X dalla linea di fondo, Y dalla laterale),
    distanza dal ferro, zona, segnato e punti."""
    if ev is None or ev.empty or "x" not in ev.columns:
        return pd.DataFrame()
    t = ev[ev["tipo"].str.startswith(("tiro2", "tiro3")) & ev["x"].notna() & ev["y"].notna()].copy()
    if t.empty:
        return t
    x, y = t["x"].astype(float), t["y"].astype(float)
    lontano = x > 50
    t["X"] = np.where(lontano, 100 - x, x) / 100 * LUNGO
    t["Y"] = np.where(lontano, 100 - y, y) / 100 * LARGO
    t["dist"] = np.hypot(t["X"] - CANESTRO[0], t["Y"] - CANESTRO[1])
    t["da3"] = t["tipo"].str.startswith("tiro3")
    t["segnato"] = t["tipo"].str.endswith("fatto")
    t["punti_tiro"] = np.where(t["segnato"], np.where(t["da3"], 3, 2), 0)
    t["zona_tiro"] = _zona(t["X"].to_numpy(), t["Y"].to_numpy(), t["da3"].to_numpy())
    return t


def _zona(X, Y, da3) -> np.ndarray:
    d = np.hypot(X - CANESTRO[0], Y - CANESTRO[1])
    in_area = (X <= AREA_X) & (np.abs(Y - CANESTRO[1]) <= AREA_Y)
    return np.select([da3 & (X <= ANGOLO_X), da3, d <= R_FERRO, in_area],
                     ["angolo", "tre", "ferro", "area"], "media")


def _oltre_arco(X, Y) -> np.ndarray:
    """Il punto è oltre la linea da tre (per colorare il campo)."""
    d = np.hypot(X - CANESTRO[0], Y - CANESTRO[1])
    return np.where(X <= ANGOLO_X, np.abs(Y - CANESTRO[1]) >= CANESTRO[1] - ANGOLO_Y, d >= R_TRE)


def per_zona(t: pd.DataFrame, rif: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per zona: tiri, segnati, %, punti per tiro, quota dei tiri e (con rif) gli stessi valori del
    campionato e la differenza nei punti per tiro."""
    righe = []
    n_tot = max(len(t), 1)
    for z, nome in ZONE:
        g = t[t["zona_tiro"] == z] if not t.empty else t
        r = {"zona": z, "Zona": nome, "tiri": len(g), "segnati": int(g["segnato"].sum()) if len(g) else 0,
             "pct": 100 * g["segnato"].mean() if len(g) else np.nan,
             "ppt": g["punti_tiro"].mean() if len(g) else np.nan, "quota": 100 * len(g) / n_tot}
        if rif is not None and not rif.empty:
            gr = rif[rif["zona_tiro"] == z]
            r["pct_lega"] = 100 * gr["segnato"].mean() if len(gr) else np.nan
            r["ppt_lega"] = gr["punti_tiro"].mean() if len(gr) else np.nan
            r["quota_lega"] = 100 * len(gr) / max(len(rif), 1)
            r["diff_ppt"] = r["ppt"] - r["ppt_lega"]
        righe.append(r)
    return pd.DataFrame(righe)


def stagione(ctx, sid: int, concessi: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tiri della squadra, o delle avversarie se concessi; tiri di tutto il campionato)."""
    ev = ctx.ev
    if ev.empty or "x" not in ev.columns:
        return pd.DataFrame(), pd.DataFrame()
    camp = ev.loc[(ev["squadra_id"] == sid), "campionato_id"]
    if camp.empty:
        return pd.DataFrame(), pd.DataFrame()
    lega = tiri(ev[ev["campionato_id"] == camp.iloc[0]])
    if lega.empty:
        return lega, lega
    sel = lega["avversario_id"] == sid if concessi else lega["squadra_id"] == sid
    return lega[sel], lega


def partita(ctx, pid: str) -> pd.DataFrame:
    ev = ctx.ev
    if ev.empty or "x" not in ev.columns:
        return pd.DataFrame()
    return tiri(ev[ev["partita_id"] == pid])


def disponibile(ctx, sid: int) -> bool:
    t, _ = stagione(ctx, sid)
    return len(t) >= 30


# ------------------------------------------------------------------ disegno

def _colore(diff: float, n: int, meglio_alto: bool = True):
    """Blu se la zona rende più della media (o, per i tiri concessi, se concede meno), arancio se il
    contrario; più intenso quanto più è lontana. Grigio con pochi tiri."""
    if n < MIN_TIRI or diff is None or (isinstance(diff, float) and math.isnan(diff)):
        return colors.HexColor("#ebe8df")
    v = diff if meglio_alto else -diff
    k = min(abs(v) / 0.25, 1.0)
    base = ST.BLU if v > 0 else ST.ARANCIO
    chiaro = colors.HexColor("#f4f2eb")
    return colors.Color(chiaro.red + (base.red - chiaro.red) * (0.15 + 0.6 * k),
                        chiaro.green + (base.green - chiaro.green) * (0.15 + 0.6 * k),
                        chiaro.blue + (base.blue - chiaro.blue) * (0.15 + 0.6 * k))


def campo(larghezza: float, zone: pd.DataFrame | None = None, punti: pd.DataFrame | None = None,
          titolo: str = "", meglio_alto: bool = True, colore_punti=None) -> Drawing:
    """Metà campo con il canestro in basso: zone colorate rispetto al campionato (zone da per_zona
    con diff_ppt), etichette «% · tiri» per zona, e i tiri uno per uno (punti: segnati pieni, sbagliati
    vuoti)."""
    scala = larghezza / LARGO
    alt_campo = VISTA_X * scala
    testa = 5 * mm if titolo else 0
    dw = Drawing(larghezza, alt_campo + testa)
    P = lambda X, Y: (Y * scala, X * scala)  # noqa: E731  (metri -> punti del disegno)

    # zone colorate, a strisce orizzontali di 10 cm (ogni striscia divisa nei tratti della stessa zona)
    if zone is not None and not zone.empty and "diff_ppt" in zone.columns:
        col = {r.zona: _colore(r.diff_ppt, r.tiri, meglio_alto) for r in zone.itertuples()}
        passo = 0.1
        for X in np.arange(0, VISTA_X, passo):
            Ys = np.arange(0, LARGO, passo) + passo / 2
            Xs = np.full_like(Ys, X + passo / 2)
            oltre = _oltre_arco(Xs, Ys)
            z = _zona(Xs, Ys, oltre)
            inizio = 0
            for i in range(1, len(Ys) + 1):
                if i == len(Ys) or z[i] != z[inizio]:
                    x0, y0 = P(X, inizio * passo)
                    dw.add(Rect(x0, y0, (i - inizio) * passo * scala + 0.2, passo * scala + 0.2,
                                fillColor=col.get(z[inizio]), strokeColor=None))
                    inizio = i

    linea = dict(strokeColor=ST.INK, strokeWidth=0.7)
    dw.add(Rect(0, 0, LARGO * scala, alt_campo, fillColor=None, **linea))
    # area dei tre secondi e lunetta
    x0, y0 = P(0, CANESTRO[1] - AREA_Y)
    dw.add(Rect(x0, y0, 2 * AREA_Y * scala, AREA_X * scala, fillColor=None, **linea))
    cx, cy = P(AREA_X, CANESTRO[1])
    dw.add(Circle(cx, cy, 1.8 * scala, fillColor=None, **linea))
    # linea da tre: tratti diritti negli angoli, poi l'arco
    for lato in (ANGOLO_Y, LARGO - ANGOLO_Y):
        dw.add(Line(*P(0, lato), *P(ANGOLO_X, lato), **linea))
    a0 = math.asin((CANESTRO[1] - ANGOLO_Y) / R_TRE)
    pts = []
    for k in range(41):
        a = -a0 + 2 * a0 * k / 40
        pts += list(P(CANESTRO[0] + R_TRE * math.cos(a), CANESTRO[1] + R_TRE * math.sin(a)))
    dw.add(PolyLine(pts, **linea))
    # ferro e tabellone
    fx, fy = P(*CANESTRO)
    dw.add(Circle(fx, fy, 0.225 * scala, fillColor=None, strokeColor=ST.INK, strokeWidth=0.9))
    dw.add(Line(*P(1.2, CANESTRO[1] - 0.9), *P(1.2, CANESTRO[1] + 0.9), strokeColor=ST.INK, strokeWidth=1.2))

    if punti is not None and not punti.empty:
        c = colore_punti or ST.INK      # pieno e scuro: si legge su ogni colore di zona
        for r in punti[punti["X"] <= VISTA_X].itertuples():
            x, y = P(r.X, r.Y)
            if r.segnato:
                dw.add(Circle(x, y, 1.6, fillColor=c, strokeColor=colors.white, strokeWidth=0.4))
            else:
                dw.add(Circle(x, y, 1.5, fillColor=colors.white, strokeColor=ST.INK, strokeWidth=0.5))

    if zone is not None and not zone.empty:
        posizioni = {"ferro": (0.6, 7.5), "area": (4.3, 7.5), "media": (4.5, 2.6), "angolo": (1.3, 0.25),
                     "tre": (9.0, 7.5)}
        for r in zone.itertuples():
            if r.zona not in posizioni or not r.tiri:
                continue
            X, Y = posizioni[r.zona]
            x, y = P(X, Y)
            ancora = "start" if r.zona == "angolo" else "middle"
            pct = f"{r.pct:.0f}%".replace(".", ",")
            dw.add(String(x, y + 1, pct, fontName="Sans-Semi", fontSize=7.5, fillColor=ST.INK, textAnchor=ancora))
            dw.add(String(x, y - 6, f"{r.tiri} tiri", fontName="Sans", fontSize=5.8, fillColor=ST.GRIGIO,
                          textAnchor=ancora))
    if titolo:
        dw.add(String(0, alt_campo + 1.5 * mm, titolo, fontName="Sans-Semi", fontSize=8.5, fillColor=ST.INK))
    return dw


# ------------------------------------------------------------------ PDF

def _tabella(zone: pd.DataFrame, S, W, meglio_alto: bool = True):
    from reportlab.platypus import Table, TableStyle

    from .report_pdf import _table

    def f(v, d=0, suf=""):
        return "–" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{d}f}{suf}".replace(".", ",")
    righe = [["Zona", "Tiri", "Quota", "Media", "%", "Media", "Punti/tiro", "Media"]]
    for r in zone.itertuples():
        righe.append([r.Zona, str(r.tiri), f(r.quota, 0, "%"), f(getattr(r, "quota_lega", np.nan), 0, "%"),
                      f(r.pct, 0, "%"), f(getattr(r, "pct_lega", np.nan), 0, "%"), f(r.ppt, 2),
                      f(getattr(r, "ppt_lega", np.nan), 2)])
    t = _table(righe, [W * 0.28] + [W * 0.72 / 7] * 7)
    stile = []
    for i, r in enumerate(zone.itertuples(), start=1):
        if r.tiri >= MIN_TIRI and not math.isnan(getattr(r, "diff_ppt", np.nan)):
            v = r.diff_ppt if meglio_alto else -r.diff_ppt
            if abs(v) >= 0.08:
                stile.append(("TEXTCOLOR", (6, i), (6, i), ST.BLU if v > 0 else ST.ROSSO))
    if stile:
        t.setStyle(TableStyle(stile))
    return t if isinstance(t, Table) else t


def pdf_stagione(ctx, sid: int, S, W, nome: str) -> list:
    """Scouting: da dove tirano e da dove concedono, zona per zona, rispetto al campionato."""
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
    noi, lega = stagione(ctx, sid)
    loro, _ = stagione(ctx, sid, concessi=True)
    if len(noi) < 30:
        return []
    zn, zl = per_zona(noi, lega), per_zona(loro, lega)
    w = (W - 8 * mm) / 2
    disegni = Table([[campo(w, zn, titolo=f"I tiri di {nome}"),
                      campo(w, zl, titolo="I tiri concessi alle avversarie", meglio_alto=False)]],
                    colWidths=[w + 4 * mm, w + 4 * mm])
    disegni.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [KeepTogether([
        Paragraph("Mappa di tiro · da dove tirano e da dove concedono", S["h2"]),
        disegni, Spacer(1, 3),
        Paragraph(f"I tiri di {nome}", S["h3"]) if "h3" in S else Spacer(1, 1),
        _tabella(zn, S, W),
        Spacer(1, 3),
        Paragraph("I tiri concessi", S["h3"]) if "h3" in S else Spacer(1, 1),
        _tabella(zl, S, W, meglio_alto=False),
        Paragraph(f"Su ogni zona la % realizzata e i tiri tentati, in {len(noi)} tiri con la posizione registrata. "
                  "Colore rispetto ai punti per tiro della media del campionato nella stessa zona: blu se la "
                  "squadra rende di più (nei tiri concessi: se concede di meno), arancio se il contrario; grigio "
                  f"con meno di {MIN_TIRI} tiri. Quota: quanti dei tiri arrivano da quella zona. «Al ferro» entro "
                  "1,8 m dal canestro.", S["small"]), Spacer(1, 4)])]


def pdf_partita(ctx, pid: str, sid: int, avv: int, S, W, nome: str, avversario: str) -> list:
    """Post-partita: i tiri delle due squadre uno per uno, con la % per zona."""
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
    t = partita(ctx, pid)
    if len(t) < 20:
        return []
    _, lega = stagione(ctx, sid)
    w = (W - 8 * mm) / 2
    celle = []
    for s, n in ((sid, nome), (avv, avversario)):
        ts = t[t["squadra_id"] == s]
        celle.append(campo(w, per_zona(ts, lega), punti=ts, titolo=f"{n} · {int(ts['segnato'].sum())}/{len(ts)}"))
    disegni = Table([celle], colWidths=[w + 4 * mm, w + 4 * mm])
    disegni.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [KeepTogether([
        Paragraph("Mappa di tiro · i tiri della partita", S["h2"]), disegni,
        Paragraph("Ogni punto è un tiro dal campo: pieno se segnato, vuoto se sbagliato. Su ogni zona la % "
                  "realizzata e i tiri tentati; il colore della zona confronta i punti per tiro della partita "
                  "con la media del campionato nella stessa zona (blu meglio, arancio peggio, grigio con meno di "
                  f"{MIN_TIRI} tiri).", S["small"]), Spacer(1, 4)])]


def svg(drawing: Drawing) -> str:
    """Il disegno come SVG da inserire nella pagina della piattaforma (lo stesso del PDF): senza
    intestazione XML, largo quanto la colonna, con i caratteri della pagina."""
    import re

    from reportlab.graphics import renderSVG
    s = renderSVG.drawToString(drawing)
    s = s[s.index("<svg"):]
    s = re.sub(r'<svg width="[^"]*" height="[^"]*"', '<svg width="100%" style="height:auto"', s, count=1)
    s = s.replace("font-family: Sans-Semi", "font-family: sans-serif; font-weight: 600")
    return s.replace("font-family: Sans", "font-family: sans-serif")
