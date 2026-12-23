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

# Fasce disegnate sul campo (più fini delle zone delle tabelle): ferro, resto dell'area, cinque settori di
# media distanza e cinque da tre. Sinistra/destra come si vede il campo nel disegno (canestro in basso).
FASCE = [("ferro", "Al ferro"), ("area", "Resto dell'area"),
         ("media_fsx", "Media · fondo sinistra"), ("media_sx", "Media · 45° sinistra"), ("media_c", "Media · centro"),
         ("media_dx", "Media · 45° destra"), ("media_fdx", "Media · fondo destra"),
         ("angolo_sx", "Tre · angolo sinistro"), ("tre_sx", "Tre · 45° sinistra"), ("tre_c", "Tre · centrale"),
         ("tre_dx", "Tre · 45° destra"), ("angolo_dx", "Tre · angolo destro")]
NOTA_FASCE = ("Fasce: al ferro (entro 1,8 m dal canestro), resto dell'area, cinque settori di media distanza e "
              "cinque da tre (centro entro 22,5° dall'asse del canestro, fondo oltre 60°). Su ogni fascia: "
              "segnati/tentati e %, quota dei tiri da quella fascia e quota media del campionato.")
A_CENTRO, A_FONDO = 22.5, 60.0      # gradi dall'asse del canestro: centro entro 22,5°, fondo oltre 60°
SOGLIE = (2.5, 7.5)                 # punti di % rispetto alla media: grigio entro 2,5, colore pieno oltre 7,5
# dove scrivere le statistiche di ogni fascia (metri: X dalla linea di fondo, Y dalla laterale)
POS_FASCE = {"ferro": (2.25, 7.5), "area": (4.65, 7.5), "media_c": (7.15, 7.5), "tre_c": (9.75, 7.5),
             "media_sx": (5.3, 4.1), "media_dx": (5.3, 10.9), "media_fsx": (2.75, 3.0), "media_fdx": (2.75, 12.0),
             "tre_sx": (7.6, 1.75), "tre_dx": (7.6, 13.25), "angolo_sx": (1.45, 1.3), "angolo_dx": (1.45, 13.7)}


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
    t["fascia"] = _fascia(t["X"].to_numpy(), t["Y"].to_numpy(), t["da3"].to_numpy())
    return t


def _fascia(X, Y, da3) -> np.ndarray:
    zona = _zona(X, Y, da3)
    ang = np.degrees(np.arctan2(np.abs(Y - CANESTRO[1]), X - CANESTRO[0]))   # 0 = di fronte, 90 = sul fondo
    lato = np.where(Y < CANESTRO[1], "sx", "dx")
    media = np.where(ang <= A_CENTRO, "media_c",
                     np.char.add(np.where(ang >= A_FONDO, "media_f", "media_"), lato))
    tre = np.where(ang <= A_CENTRO, "tre_c", np.char.add("tre_", lato))
    return np.select([zona == "ferro", zona == "area", zona == "media", zona == "angolo"],
                     [zona, zona, media, np.char.add("angolo_", lato)], tre)


def _zona(X, Y, da3) -> np.ndarray:
    d = np.hypot(X - CANESTRO[0], Y - CANESTRO[1])
    in_area = (X <= AREA_X) & (np.abs(Y - CANESTRO[1]) <= AREA_Y)
    return np.select([da3 & (X <= ANGOLO_X), da3, d <= R_FERRO, in_area],
                     ["angolo", "tre", "ferro", "area"], "media")


def _oltre_arco(X, Y) -> np.ndarray:
    """Il punto è oltre la linea da tre (per colorare il campo)."""
    d = np.hypot(X - CANESTRO[0], Y - CANESTRO[1])
    return np.where(X <= ANGOLO_X, np.abs(Y - CANESTRO[1]) >= CANESTRO[1] - ANGOLO_Y, d >= R_TRE)


def _media(g: pd.DataFrame, col: str) -> float:
    """Media della colonna; con la colonna «peso» (riferimento di più leghe) media pesata."""
    if not len(g):
        return np.nan
    if "peso" not in g.columns:
        return float(g[col].mean())
    return float((g[col].astype(float) * g["peso"]).sum() / g["peso"].sum())


def _quota(g: pd.DataFrame, tutti: pd.DataFrame) -> float:
    if "peso" not in tutti.columns:
        return len(g) / max(len(tutti), 1)
    return float(g["peso"].sum() / tutti["peso"].sum()) if len(tutti) else 0.0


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
            r["pct_lega"] = 100 * _media(gr, "segnato")
            r["ppt_lega"] = _media(gr, "punti_tiro")
            r["quota_lega"] = 100 * _quota(gr, rif)
            r["diff_ppt"] = r["ppt"] - r["ppt_lega"]
        righe.append(r)
    return pd.DataFrame(righe)


def per_fascia(t: pd.DataFrame, rif: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per fascia: tiri, segnati, %, quota dei tiri e (con rif) % e quota del campionato e la differenza
    di % rispetto al campionato (in punti)."""
    righe = []
    n_tot = max(len(t), 1)
    for f, nome in FASCE:
        g = t[t["fascia"] == f] if not t.empty else t
        r = {"fascia": f, "Fascia": nome, "tiri": len(g), "segnati": int(g["segnato"].sum()) if len(g) else 0,
             "pct": 100 * g["segnato"].mean() if len(g) else np.nan, "quota": 100 * len(g) / n_tot}
        if rif is not None and not rif.empty:
            gr = rif[rif["fascia"] == f]
            r["pct_lega"] = 100 * _media(gr, "segnato")
            r["quota_lega"] = 100 * _quota(gr, rif)
            r["diff_pct"] = r["pct"] - r["pct_lega"]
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


def giocatore(ctx, gid: str, sid: int, unisci: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tiri del giocatore, tiri di riferimento). Con unisci il giocatore di un club in campionato e in
    coppa ha i tiri delle due competizioni insieme; il riferimento è la media di ogni lega pesata sui
    suoi tiri in quella lega (colonna «peso»), così ogni tiro si confronta con la sua lega."""
    from . import competizioni as CO
    parti = CO.giocatore_in(ctx, gid, sid) if unisci else [(gid, sid)]
    tiri_g, rif = [], []
    for g, s in parti:
        _, lega = stagione(ctx, s)
        if lega.empty:
            continue
        t = lega[(lega["giocatore_id"] == g) & (lega["squadra_id"] == s)]
        if t.empty:
            continue
        tiri_g.append(t)
        rif.append(lega.assign(peso=len(t) / len(lega)))
    if not tiri_g:
        _, lega = stagione(ctx, sid)
        return lega.iloc[0:0], lega
    if len(tiri_g) == 1:
        return tiri_g[0], rif[0].drop(columns="peso")
    return pd.concat(tiri_g, ignore_index=True), pd.concat(rif, ignore_index=True)


def fonti(t: pd.DataFrame) -> str:
    """Le competizioni dei tiri, se più di una («Serie A + EuroLeague»), altrimenti stringa vuota."""
    from . import competizioni as CO
    if t.empty or "campionato_id" not in t.columns or t["campionato_id"].nunique() < 2:
        return ""
    return " + ".join(dict.fromkeys(CO.nome_competizione(c) for c in t["campionato_id"]))


MIN_TIRI_GIOCATORE = 5              # fasce colorate da 5 tiri in su nella mappa di un giocatore


def disponibile(ctx, sid: int) -> bool:
    t, _ = stagione(ctx, sid)
    return len(t) >= 30


# ------------------------------------------------------------------ disegno

_GRIGIO_ZONA = colors.HexColor("#ebe8df")
_NEUTRO = colors.HexColor("#cfccc2")


def _mescola(base, k: float):
    chiaro = colors.HexColor("#f4f2eb")
    return colors.Color(*(c0 + (c1 - c0) * k for c0, c1 in ((chiaro.red, base.red), (chiaro.green, base.green),
                                                             (chiaro.blue, base.blue))))


# le cinque classi della legenda, da molto peggio a molto meglio della media
CLASSI = [(_mescola(ST.ARANCIO, 0.95), "−7,5 e oltre"), (_mescola(ST.ARANCIO, 0.45), "−5"), (_NEUTRO, "0"),
          (_mescola(ST.BLU, 0.45), "+5"), (_mescola(ST.BLU, 0.95), "+7,5 e oltre")]


def classe(diff: float, meglio_alto: bool = True) -> int:
    """0-4: in quale classe della legenda cade una differenza di % rispetto alla media del campionato."""
    v = diff if meglio_alto else -diff
    if abs(v) < SOGLIE[0]:
        return 2
    forte = abs(v) >= SOGLIE[1]
    return (4 if forte else 3) if v > 0 else (0 if forte else 1)


def _colore(diff, n: int, meglio_alto: bool = True, min_tiri: int = MIN_TIRI):
    """Colore della fascia: blu se la % è sopra la media del campionato nella stessa fascia (nei tiri
    concessi: se è sotto), arancio se il contrario, a due intensità; grigio con troppo pochi tiri."""
    if n < max(min_tiri, 1) or diff is None or (isinstance(diff, float) and math.isnan(diff)):
        return _GRIGIO_ZONA
    return CLASSI[classe(diff, meglio_alto)][0]


def _f(v, suf="%"):
    return "–" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.0f}{suf}"


def campo(larghezza: float, fasce: pd.DataFrame | None = None, punti: pd.DataFrame | None = None,
          titolo: str = "", meglio_alto: bool = True, colore_punti=None, min_tiri: int = MIN_TIRI,
          compatto: bool = False, etichette: bool | str = True) -> Drawing:
    """Metà campo con il canestro in basso. Le fasce (da per_fascia) sono colorate secondo la % rispetto
    alla media del campionato nella stessa fascia e portano le loro statistiche (segnati/tentati, %, quota
    dei tiri della squadra e quota media del campionato); sopra, i tiri uno per uno (punti: segnati pieni,
    sbagliati vuoti). compatto: nei riquadri solo segnati/tentati e % (mappe piccole); etichette False: solo
    i colori delle fasce; etichette "tiri": in più i tiri tentati nelle fasce da cui arriva almeno l'8% dei tiri
    (mappe molto piccole, accanto a un testo che porta le percentuali)."""
    scala = larghezza / LARGO
    alt_campo = VISTA_X * scala
    testa = 5 * mm if titolo else 0
    dw = Drawing(larghezza, alt_campo + testa)
    P = lambda X, Y: (Y * scala, X * scala)  # noqa: E731  (metri -> punti del disegno)

    # fasce colorate, a strisce orizzontali di 10 cm (ogni striscia divisa nei tratti della stessa fascia)
    if fasce is not None and not fasce.empty:
        col = {r.fascia: _colore(getattr(r, "diff_pct", np.nan), r.tiri, meglio_alto, min_tiri)
               for r in fasce.itertuples()}
        passo = 0.1
        for X in np.arange(0, VISTA_X, passo):
            Ys = np.arange(0, LARGO, passo) + passo / 2
            Xs = np.full_like(Ys, X + passo / 2)
            z = _fascia(Xs, Ys, _oltre_arco(Xs, Ys))
            inizio = 0
            for i in range(1, len(Ys) + 1):
                if i == len(Ys) or z[i] != z[inizio]:
                    x0, y0 = P(X, inizio * passo)
                    dw.add(Rect(x0, y0, (i - inizio) * passo * scala + 0.2, passo * scala + 0.2,
                                fillColor=col.get(z[inizio], _GRIGIO_ZONA), strokeColor=None))
                    inizio = i
        # confini tra le fasce, tratteggiati in bianco
        bordo = {"strokeColor": colors.white, "strokeWidth": 0.6, "strokeDashArray": [1.5, 1.5]}
        for segno in (-1, 1):
            for gradi, fino in ((A_CENTRO, 99.0), (A_FONDO, R_TRE)):
                a = math.radians(gradi)
                dx, dy = math.cos(a), segno * math.sin(a)
                # dal bordo dell'area (fuori dall'area) fino all'arco, o fino al bordo del disegno
                d0 = min((AREA_X - CANESTRO[0]) / dx, AREA_Y / abs(dy))
                d1 = min(fino, (VISTA_X - CANESTRO[0]) / dx, (CANESTRO[1] - ANGOLO_Y + 0.9) / abs(dy))
                dw.add(Line(*P(CANESTRO[0] + d0 * dx, CANESTRO[1] + d0 * dy),
                            *P(CANESTRO[0] + d1 * dx, CANESTRO[1] + d1 * dy), **bordo))
            dw.add(Line(*P(ANGOLO_X, CANESTRO[1] + segno * 7.5), *P(ANGOLO_X, CANESTRO[1] + segno * (7.5 - ANGOLO_Y)),
                        **bordo))
        fx, fy = P(*CANESTRO)
        dw.add(Circle(fx, fy, R_FERRO * scala, fillColor=None, **bordo))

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
        c = colore_punti or ST.INK      # pieno e scuro: si legge su ogni colore di fascia
        for r in punti[punti["X"] <= VISTA_X].itertuples():
            x, y = P(r.X, r.Y)
            if r.segnato:
                dw.add(Circle(x, y, 1.6, fillColor=c, strokeColor=colors.white, strokeWidth=0.4))
            else:
                dw.add(Circle(x, y, 1.5, fillColor=colors.white, strokeColor=ST.INK, strokeWidth=0.5))

    # statistiche di ogni fascia in un riquadro scuro: segnati/tentati e %, quota dei tiri, quota media
    if etichette and fasce is not None and not fasce.empty:
        solo_tiri = etichette == "tiri"
        corpo = 4.6 if solo_tiri else max(4.0, min(5.4, larghezza / 46))
        for r in fasce.itertuples():
            if r.fascia not in POS_FASCE or not r.tiri or (solo_tiri and r.quota < 8):
                continue
            x, y = P(*POS_FASCE[r.fascia])
            righe = [(str(int(r.tiri)) if solo_tiri else f"{r.segnati}/{r.tiri} · {_f(r.pct)}", "Sans-Semi")]
            if not compatto:
                righe.append((f"quota {_f(r.quota)}", "Sans"))
            if not compatto and not math.isnan(getattr(r, "quota_lega", np.nan)):
                righe.append((f"media {_f(r.quota_lega)}", "Sans"))
            lw = corpo * 0.56 * max(len(t) for t, _ in righe) + 3
            lh = corpo * 1.15 * len(righe) + 2
            dw.add(Rect(x - lw / 2, y - lh / 2, lw, lh, rx=1.2, ry=1.2, fillColor=ST.INK, strokeColor=None,
                        fillOpacity=0.82))
            for k, (testo, font) in enumerate(righe):
                yy = y + lh / 2 - 1 - corpo * (k + 0.92) * 1.15 + corpo * 0.2
                dw.add(String(x, yy, testo, fontName=font, fontSize=corpo, fillColor=colors.white,
                              textAnchor="middle"))
    if titolo:
        dw.add(String(0, alt_campo + 1.5 * mm, titolo, fontName="Sans-Semi", fontSize=8.5, fillColor=ST.INK))
    return dw


def legenda(larghezza: float, meglio_alto: bool = True) -> Drawing:
    """Le cinque classi di colore: % della fascia rispetto alla media del campionato, in punti."""
    dw = Drawing(larghezza, 9.5 * mm)
    testo = ("% della fascia rispetto alla media del campionato, in punti" if meglio_alto else
             "% concessa nella fascia rispetto alla media del campionato, in punti (meno è meglio)")
    dw.add(String(0, 6.6 * mm, testo, fontName="Sans", fontSize=6.3, fillColor=ST.GRIGIO))
    classi = CLASSI if meglio_alto else CLASSI[::-1]
    etichette = [e for _, e in CLASSI]
    passo = min(17 * mm, larghezza / 5)
    for k, (c, _) in enumerate(classi):
        dw.add(Rect(k * passo, 1 * mm, passo - 1 * mm, 4 * mm, rx=1.5, ry=1.5, fillColor=c, strokeColor=None))
        dw.add(String(k * passo + (passo - 1 * mm) / 2, 2.25 * mm, etichette[k], fontName="Sans", fontSize=5.8,
                      fillColor=colors.white if k in (0, 4) else ST.INK, textAnchor="middle"))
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
    disegni = Table([[campo(w, per_fascia(noi, lega), titolo=f"I tiri di {nome}"),
                      campo(w, per_fascia(loro, lega), titolo="I tiri concessi alle avversarie", meglio_alto=False)],
                     [legenda(w), legenda(w, meglio_alto=False)]],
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
        Paragraph(f"{len(noi)} tiri con la posizione registrata. {NOTA_FASCE} Colore della fascia: % rispetto "
                  "alla media del campionato nella stessa fascia, blu se la squadra tira meglio (nei tiri concessi: "
                  f"se concede di meno), arancio se il contrario, grigio con meno di {MIN_TIRI} tiri. Nelle tabelle "
                  "le zone, con i punti per tiro.", S["small"]), Spacer(1, 4)])]


MIN_MINUTI_MAPPA = 10.0             # scouting: mappa per ogni giocatore con più di 10 minuti a partita


def giocatori_mappa(ctx, sid: int, minuti: float = MIN_MINUTI_MAPPA) -> list[str]:
    """I giocatori della squadra con più di «minuti» minuti a partita e almeno un tiro con la posizione,
    dal più impiegato."""
    noi, _ = stagione(ctx, sid)
    if noi.empty:
        return []
    pl = ctx.players[ctx.players["squadra_id"] == sid].copy()
    pl["mpg"] = pl["minuti"] / pl["partite"].clip(lower=1)
    con_tiri = set(noi["giocatore_id"].dropna())
    pl = pl[(pl["mpg"] > minuti) & pl["giocatore_id"].isin(con_tiri)].sort_values("mpg", ascending=False)
    return list(dict.fromkeys(pl["giocatore_id"]))


def scheda(ctx, sid: int, gid: str, larghezza: float) -> Drawing | None:
    """Mappa a fasce compatta di un giocatore, per la colonna delle schede giocatore (None se la
    cronaca non ha le posizioni dei tiri o il giocatore ha meno di 10 tiri con la posizione)."""
    if not disponibile(ctx, sid):
        return None
    t, lega = giocatore(ctx, gid, sid)
    if len(t) < 10:
        return None
    dove = fonti(t)
    return campo(larghezza, per_fascia(t, lega), punti=None, min_tiri=MIN_TIRI_GIOCATORE, compatto=True,
                 titolo=f"{int(t['segnato'].sum())}/{len(t)} tiri dal campo" + (f" · {dove}" if dove else ""))


def pdf_giocatori(ctx, sid: int, S, W) -> list:
    """Scouting: la mappa a fasce di ogni giocatore con più di 10 minuti a partita, due per riga."""
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
    scelti = giocatori_mappa(ctx, sid)
    if not scelti:
        return []
    unite = False
    w = (W - 8 * mm) / 2
    pl = ctx.players[ctx.players["squadra_id"] == sid].drop_duplicates("giocatore_id").set_index("giocatore_id")
    celle = []
    for g in scelti:
        t, lega = giocatore(ctx, g, sid)
        mpg = pl.loc[g, "minuti"] / max(pl.loc[g, "partite"], 1) if g in pl.index else None
        dettaglio = f" · {mpg:.0f}' a partita".replace(".", ",") if mpg else ""
        dove = fonti(t)
        unite = unite or bool(dove)
        celle.append(campo(w, per_fascia(t, lega), punti=None,
                           titolo=f"{ctx.nomi_giocatori.get(g, g)} · {int(t['segnato'].sum())}/{len(t)}{dettaglio}"
                           + (f" · {dove}" if dove else ""),
                           min_tiri=MIN_TIRI_GIOCATORE))
    if len(celle) % 2:
        celle.append(Spacer(1, 1))
    stile = TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4)])
    righe = []
    for k in range(0, len(celle), 2):
        r = Table([celle[k:k + 2]], colWidths=[w + 4 * mm, w + 4 * mm])
        r.setStyle(stile)
        righe.append(r)
    nota = Paragraph(f"Tutti i giocatori con più di {MIN_MINUTI_MAPPA:.0f} minuti a partita, dal più impiegato; "
                     f"nel titolo canestri/tiri dal campo con la posizione registrata. {NOTA_FASCE} Colore della "
                     "fascia: % del giocatore rispetto alla media del campionato nella stessa fascia (blu meglio, "
                     f"arancio peggio), da {MIN_TIRI_GIOCATORE} tiri in su."
                     + (" Per chi gioca anche l'altra competizione del club i tiri sono quelli di campionato e coppa "
                        "insieme, ognuno confrontato con la media della sua lega." if unite else ""), S["small"])
    return ([KeepTogether([Paragraph("Mappe di tiro dei giocatori", S["h2"]), legenda(w), Spacer(1, 2), righe[0]])]
            + righe[1:] + [nota, Spacer(1, 4)])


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
        celle.append(campo(w, per_fascia(ts, lega), punti=ts, titolo=f"{n} · {int(ts['segnato'].sum())}/{len(ts)}",
                           min_tiri=1))
    disegni = Table([celle, [legenda(w), legenda(w)]], colWidths=[w + 4 * mm, w + 4 * mm])
    disegni.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [KeepTogether([
        Paragraph("Mappa di tiro · i tiri della partita", S["h2"]), disegni,
        Paragraph(f"Ogni punto è un tiro dal campo: pieno se segnato, vuoto se sbagliato. {NOTA_FASCE} Il colore "
                  "confronta la % della partita con la media del campionato nella stessa fascia (blu meglio, "
                  "arancio peggio, grigio senza tiri): con pochi tiri per fascia il colore oscilla molto.",
                  S["small"]), Spacer(1, 4)])]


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
