"""Giochi disegnati sulla lavagna: disegno delle fasi per i report PDF.

Un gioco è salvato come JSON dalla lavagna della dashboard (dashboard/lavagna/lavagna.html):
    {"id", "nome", "tipo": "nostro"|"avversaria", "difesa": bool,
     "fasi": [{"giocatori": [{"id", "tipo": "o"|"x", "n", "x", "y"}],
               "linee": [{"id", "tipo": "movimento"|"passaggio"|"consegnato"|"palleggio"|"blocco",
                          "da", "a", "punti": [[x, y], ...]}],
               "forme": [{"id", "forma": "triangolo"|"rettangolo"|"cerchio",
                          "colore": "giallo"|"verde"|"rosso"|"blu", "punti": [[x, y], ...]}],
               "palla": id del portatore, "nota": testo}]}
Coordinate in decimetri sulla metà campo FIBA (15 × 14 m): x 0-150, y 0-140, canestro in alto.
Il disegno qui riproduce quello della lavagna, così le fasi si leggono anche su carta.
"""

import math

from reportlab.graphics.shapes import Circle, Drawing, Line, Path, PolyLine, Polygon, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from . import lingua

RIGHE = colors.HexColor("#2b3a52")
INCHIOSTRO = colors.HexColor("#1d2b44")
ATTACCO = colors.HexColor("#1f5fbf")
DIFESA = colors.HexColor("#c4501a")
PALLA = colors.HexColor("#e8701a")
FONDO = colors.HexColor("#fbfbf7")
COLORI_FORMA = {"giallo": "#f2c81b", "verde": "#3fb950", "rosso": "#e5484d", "blu": "#3e8ef7"}
DI_PALLA = ("passaggio", "consegnato")      # portano la palla a un compagno
RAGGIO = 4.2
X0, Y0, LARG, ALT = -4, -4, 158, 148      # area visibile, come il viewBox della lavagna


def _font(bold: bool = False) -> str:
    nomi = pdfmetrics.getRegisteredFontNames()
    if bold and "Sans-Semi" in nomi:      # registrato da report_pdf._fonts()
        return "Sans-Semi"
    if "Sans" in nomi:
        return "Sans"
    return "Helvetica-Bold" if bold else "Helvetica"


# ------------------------------------------------------------------ geometria

def _catmull(punti: list) -> list:
    """Segmenti di Bézier (p1, c1, c2, p2) della curva morbida per i punti, come nella
    lavagna (Catmull-Rom)."""
    seg = []
    for i in range(len(punti) - 1):
        p0 = punti[i - 1] if i > 0 else punti[i]
        p1, p2 = punti[i], punti[i + 1]
        p3 = punti[i + 2] if i + 2 < len(punti) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        seg.append((tuple(p1), c1, c2, tuple(p2)))
    return seg


def _campiona(punti: list, passo: float) -> list:
    """Punti lungo la curva a distanza circa costante."""
    if len(punti) < 2:
        return [tuple(p) for p in punti]
    fitti = []
    for p1, c1, c2, p2 in _catmull(punti):
        for k in range(20):
            t = k / 20
            u = 1 - t
            fitti.append((u ** 3 * p1[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p2[0],
                          u ** 3 * p1[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p2[1]))
    fitti.append(tuple(punti[-1]))
    out, resto = [fitti[0]], 0.0
    for a, b in zip(fitti, fitti[1:]):
        d = math.dist(a, b)
        resto += d
        if resto >= passo:
            out.append(b)
            resto = 0.0
    if out[-1] != fitti[-1]:
        out.append(fitti[-1])
    return out


def _accorcia(punti: list, quanto: float) -> list:
    p = [tuple(x) for x in punti]
    if len(p) < 2:
        return p
    a, b = p[-2], p[-1]
    d = math.dist(a, b) or 1
    k = min(quanto, d * 0.8) / d
    p[-1] = (b[0] - (b[0] - a[0]) * k, b[1] - (b[1] - a[1]) * k)
    return p


# ------------------------------------------------------------------ disegno

class _Tela:
    """Converte le coordinate della lavagna (y in basso) in quelle del PDF (y in alto)."""

    def __init__(self, larghezza: float):
        self.s = larghezza / LARG
        self.d = Drawing(larghezza, ALT * self.s)

    def p(self, x, y):
        return ((x - X0) * self.s, (ALT - (y - Y0)) * self.s)

    def w(self, v):
        return v * self.s

    def linea(self, a, b, colore=RIGHE, spessore=0.6, tratteggio=None):
        (x1, y1), (x2, y2) = self.p(*a), self.p(*b)
        self.d.add(Line(x1, y1, x2, y2, strokeColor=colore, strokeWidth=self.w(spessore),
                        strokeDashArray=tratteggio, strokeLineCap=1))

    def spezzata(self, punti, colore=RIGHE, spessore=0.6, tratteggio=None):
        flat = [c for q in punti for c in self.p(*q)]
        self.d.add(PolyLine(flat, strokeColor=colore, strokeWidth=self.w(spessore),
                            strokeDashArray=tratteggio, strokeLineJoin=1, strokeLineCap=1))

    def arco(self, cx, cy, r, da, a, tratteggio=None):
        pts = [(cx + r * math.cos(math.radians(t)), cy + r * math.sin(math.radians(t)))
               for t in [da + (a - da) * k / 48 for k in range(49)]]
        self.spezzata(pts, tratteggio=tratteggio)

    def curva(self, punti, colore, spessore, tratteggio=None):
        if len(punti) < 3:
            self.spezzata(punti, colore, spessore, tratteggio)
            return
        path = Path(strokeColor=colore, strokeWidth=self.w(spessore), fillColor=None,
                    strokeDashArray=tratteggio, strokeLineCap=1)
        path.moveTo(*self.p(*punti[0]))
        for _, c1, c2, p2 in _catmull(punti):
            path.curveTo(*self.p(*c1), *self.p(*c2), *self.p(*p2))
        self.d.add(path)


def _campo(t: _Tela):
    t.d.add(Polygon([*t.p(-4, -4), *t.p(154, -4), *t.p(154, 144), *t.p(-4, 144)],
                    fillColor=FONDO, strokeColor=None))
    for a, b in (((0, 0), (150, 0)), ((150, 0), (150, 140)), ((150, 140), (0, 140)),
                 ((0, 140), (0, 0)), ((50.5, 0), (50.5, 58)), ((99.5, 0), (99.5, 58)),
                 ((50.5, 58), (99.5, 58)), ((9, 0), (9, 29.9)), ((141, 0), (141, 29.9))):
        t.linea(a, b)
    t.linea((66, 12), (84, 12), spessore=1)                       # tabellone
    t.arco(75, 15.75, 2.25, 0, 360)                                # ferro
    t.arco(75, 58, 18, 0, 180)                                     # lunetta (verso il centro)
    t.arco(75, 58, 18, 180, 360, tratteggio=[t.w(2), t.w(2)])
    a = math.degrees(math.atan2(29.9 - 15.75, 66))
    t.arco(75, 15.75, 67.5, a, 180 - a)                            # tre punti
    t.arco(75, 15.75, 12.5, 0, 180)                                # no-sfondamento
    t.arco(75, 140, 18, 180, 360)                                  # cerchio centrale
    for y in (17.5, 26, 34.5, 43):
        t.linea((49.5, y), (50.5, y))
        t.linea((99.5, y), (100.5, y))


def _punta(t: _Tela, fine, prima, colore):
    ang = math.atan2(fine[1] - prima[1], fine[0] - prima[0])
    a, b = 3.2, 1.7
    p1 = (fine[0] - a * math.cos(ang) + b * math.sin(ang), fine[1] - a * math.sin(ang) - b * math.cos(ang))
    p2 = (fine[0] - a * math.cos(ang) - b * math.sin(ang), fine[1] - a * math.sin(ang) + b * math.cos(ang))
    t.d.add(Polygon([*t.p(*fine), *t.p(*p1), *t.p(*p2)], fillColor=colore, strokeColor=None))


def _linea(t: _Tela, l: dict):
    pts = [tuple(p) for p in l.get("punti", [])]
    if len(pts) < 2:
        return
    if l.get("tipo") in DI_PALLA and l.get("a"):
        pts = _accorcia(pts, RAGGIO + 1)
    tipo = l.get("tipo")
    if tipo == "palleggio":
        c = _campiona(pts, 1.6)
        zig = []
        for i, p in enumerate(c):
            if i == 0 or i >= len(c) - 3:
                zig.append(p)
                continue
            q = c[i + 1]
            dx, dy = q[0] - p[0], q[1] - p[1]
            d = math.hypot(dx, dy) or 1
            s = 1.6 if i % 2 else -1.6
            zig.append((p[0] - dy / d * s, p[1] + dx / d * s))
        t.spezzata(zig, INCHIOSTRO, 0.9)
    else:
        tr = [t.w(2.4), t.w(1.8)] if tipo == "passaggio" else None
        t.curva(pts, INCHIOSTRO, 0.9, tr)
    fine = pts[-1]
    prima = _campiona(pts, 1.0)[-3] if len(pts) > 2 else pts[-2]
    if tipo in ("blocco", "consegnato"):           # consegnato: due barre parallele
        dir_ = math.atan2(fine[1] - prima[1], fine[0] - prima[0])
        dx, dy = math.cos(dir_ + math.pi / 2) * 3.4, math.sin(dir_ + math.pi / 2) * 3.4
        for k in ((0,) if tipo == "blocco" else (0, 1.9)):
            c = (fine[0] - math.cos(dir_) * k, fine[1] - math.sin(dir_) * k)
            t.linea((c[0] - dx, c[1] - dy), (c[0] + dx, c[1] + dy), INCHIOSTRO, 1.4 if tipo == "blocco" else 1.1)
    else:
        _punta(t, fine, prima, INCHIOSTRO)


def _mezzaluna() -> list:
    """Mezzaluna del difensore rivolta verso +y (come MEZZALUNA in lavagna.html)."""
    r_est, sp, su = 6.2, 2.3, -1.7
    pts = [(r_est * math.cos(math.radians(200 + 140 * k / 12)),
            r_est + r_est * math.sin(math.radians(200 + 140 * k / 12))) for k in range(13)]
    w, h = pts[12]
    s = h - sp
    r = (w * w + s * s) / (2 * s)
    cy = sp + r
    a0, a1 = math.atan2(h - cy, w), math.atan2(h - cy, -w)
    pts += [(r * math.cos(a0 + (a1 - a0) * k / 12), cy + r * math.sin(a0 + (a1 - a0) * k / 12)) for k in range(1, 12)]
    return [(x, y + su) for x, y in pts]


MEZZALUNA = _mezzaluna()


def angolo_difensore(p: dict, fase: dict) -> float:
    """Verso dove guarda il difensore: quello salvato dalla lavagna, altrimenti il suo
    attaccante (stesso numero, o il più vicino) tenendo d'occhio la palla."""
    for k in ("rot", "ang"):              # rot: ruotato a mano sulla lavagna
        if p.get(k) is not None:
            return float(p[k])
    att = [q for q in fase.get("giocatori", []) if q.get("tipo") == "o"]
    a = next((q for q in att if q.get("n") == p.get("n")), None) or \
        min(att, key=lambda q: math.hypot(q["x"] - p["x"], q["y"] - p["y"]), default=None)
    palla = next((q for q in att if q.get("id") == fase.get("palla")), None)

    def unit(q):
        if q is None:
            return None
        dx, dy = q["x"] - p["x"], q["y"] - p["y"]
        n = math.hypot(dx, dy)
        return (dx / n, dy / n) if n > 0.3 else None
    vu, vb = unit(a), unit(palla)
    v = vu or vb or (0, 1)
    if vu and vb and a is not palla:
        v = (vu[0] * 0.65 + vb[0] * 0.35, vu[1] * 0.65 + vb[1] * 0.35)
    return math.atan2(v[1], v[0])


def _difensore(t: _Tela, p: dict, ang: float):
    co, si = math.cos(ang - math.pi / 2), math.sin(ang - math.pi / 2)
    punti = [v for x, y in MEZZALUNA for v in t.p(p["x"] + x * co - y * si, p["y"] + x * si + y * co)]
    t.d.add(Polygon(punti, fillColor=DIFESA, strokeColor=DIFESA, strokeWidth=t.w(0.3), strokeLineJoin=1))
    x, y = t.p(p["x"], p["y"])
    t.d.add(Circle(x, y, t.w(2.7), fillColor=FONDO, strokeColor=DIFESA, strokeWidth=t.w(0.6)))
    fs = t.w(3.6)
    t.d.add(String(x, y - fs * 0.35, str(p.get("n", "")), fontName=_font(True), fontSize=fs,
                   fillColor=DIFESA, textAnchor="middle"))


def _giocatore(t: _Tela, p: dict, palla: bool, fase: dict | None = None):
    x, y = t.p(p["x"], p["y"])
    if p.get("tipo") == "x":
        _difensore(t, p, angolo_difensore(p, fase or {}))
        return
    t.d.add(Circle(x, y, t.w(RAGGIO), fillColor=FONDO, strokeColor=ATTACCO,
                   strokeWidth=t.w(0.9)))
    fs = t.w(5.6)
    t.d.add(String(x, y - fs * 0.35, str(p.get("n", "")), fontName=_font(True), fontSize=fs,
                   fillColor=ATTACCO, textAnchor="middle"))
    if palla:
        bx, by = t.p(p["x"] + 3.6, p["y"] - 3.6)
        t.d.add(Circle(bx, by, t.w(1.9), fillColor=PALLA, strokeColor=INCHIOSTRO,
                       strokeWidth=t.w(0.35)))


def _forma(t: _Tela, f: dict):
    """Zona evidenziata: triangolo, rettangolo o cerchio colorato e trasparente."""
    pts = [tuple(q) for q in f.get("punti") or []]
    base = colors.HexColor(COLORI_FORMA.get(f.get("colore"), COLORI_FORMA["giallo"]))
    riempi = colors.Color(base.red, base.green, base.blue, alpha=0.38)
    if f.get("forma") == "cerchio" and len(pts) == 2:
        r = max(1.0, math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]))
        t.d.add(Circle(*t.p(*pts[0]), t.w(r), fillColor=riempi, strokeColor=base, strokeWidth=t.w(0.5)))
    elif len(pts) >= 3:
        t.d.add(Polygon([c for q in pts for c in t.p(*q)], fillColor=riempi, strokeColor=base,
                        strokeWidth=t.w(0.5), strokeLineJoin=1))


def disegno_fase(fase: dict, difesa: bool, larghezza: float) -> Drawing:
    t = _Tela(larghezza)
    _campo(t)
    for f in fase.get("forme") or []:
        _forma(t, f)
    for l in fase.get("linee", []):
        _linea(t, l)
    for p in fase.get("giocatori", []):
        if p.get("tipo") == "x" and not difesa:
            continue
        _giocatore(t, p, p.get("id") == fase.get("palla"), fase)
    return t.d


# ------------------------------------------------------------------ flowable per i PDF

DIFESE = {"uomo": "a uomo", "2-3": "zona 2-3", "3-2": "zona 3-2", "1-3-1": "zona 1-3-1",
          "1-2-2": "zona 1-2-2", "box1": "box-and-one", "manuale": "disegnata a mano"}
# difesa a uomo sul pick and roll: (nome, lettura per l'attacco), come nella lavagna
COPERTURE = {
    "sopra": ("passa sopra", "rollare forte o aprirsi (pop): il lungo deve scegliere"),
    "sotto": ("passa sotto", "tiro dal palleggio dietro il blocco o ri-blocco subito"),
    "cambio": ("cambio", "cercare il mismatch: post del lungo sul piccolo, isolamento sul lungo, slip"),
    "show": ("show alto", "short roll o slip del bloccante, 4 contro 3 con gli altri spaziati"),
    "drop": ("contenimento basso", "tiro dal palleggio dalla media o da 3, floater, pop del lungo"),
    "ice": ("fondo (ice)", "blocco più centrale, short corner del lungo, taglio dal lato debole"),
    "raddoppio": ("raddoppio", "palla via presto: short roll e 4 contro 3, angolo debole libero"),
}


def orario(t: float) -> str:
    """Istante del video come nella lavagna: 1:05,3."""
    d = int(t * 10 + 0.5)                     # arrotonda come la lavagna (0,25 → 0,3)
    return f"{d // 600}:{d % 600 // 10:02d},{d % 10}"


DIFESE_EN = {"uomo": "man-to-man", "2-3": "2-3 zone", "3-2": "3-2 zone", "1-3-1": "1-3-1 zone",
             "1-2-2": "1-2-2 zone", "box1": "box-and-one", "manuale": "drawn by hand"}
COPERTURE_EN = {
    "sopra": ("over the screen", "roll hard or pop: the big has to choose"),
    "sotto": ("under the screen", "pull-up behind the screen or an immediate re-screen"),
    "cambio": ("switch", "look for the mismatch: big posts the small, isolate the big, slip"),
    "show": ("hard show", "short roll or slip by the screener, 4 on 3 with the others spaced"),
    "drop": ("drop", "pull-up from mid-range or three, floater, pop by the big"),
    "ice": ("ice", "more central screen, big to the short corner, cut from the weak side"),
    "raddoppio": ("blitz", "move the ball early: short roll and 4 on 3, weak corner open"),
}


def descrizione_difesa(g: dict) -> str:
    """Riga del PDF con la difesa scelta sulla lavagna (vuota se non c'è)."""
    tipo = g.get("difesaTipo") or ("manuale" if g.get("difesa") else None)
    if not tipo or tipo == "nessuna":
        return ""
    if lingua.inglese():
        testo = "Defense: " + DIFESE_EN.get(tipo, tipo)
        if tipo == "box1":
            testo += f" (man on {g.get('difesaSu') or 1})"
        if tipo == "uomo":
            nome, lettura = COPERTURE_EN.get(g.get("copertura") or "sopra", COPERTURE_EN["sopra"])
            testo += f"; on the pick and roll: {nome}. For the offense: {lettura}"
        return testo + "."
    testo = "Difesa " + DIFESE.get(tipo, tipo)
    if tipo == "box1":
        testo += f" (uomo su {g.get('difesaSu') or 1})"
    if tipo == "uomo":
        nome, lettura = COPERTURE.get(g.get("copertura") or "sopra", COPERTURE["sopra"])
        testo += f"; sul pick and roll {nome}. Per l'attacco: {lettura}"
    return testo + "."

def flowables(giochi: list[dict], S: dict, W: float, titolo: str, colonne: int = 2) -> list:
    """Sezione del PDF con i giochi: per ognuno nome e tutte le fasi affiancate con le note.
    S: stili del report (h2, body, small)."""
    if not giochi:
        return []
    el = [Paragraph(titolo, S["h2"])]
    larg = (W - (colonne - 1) * 3 * mm) / colonne
    for g in giochi:
        celle = []
        tempi = (g.get("video") or {}).get("tempi") or []
        for i, f in enumerate(g.get("fasi", []), start=1):
            nota = (f.get("nota") or "").strip()
            quando = (f" ({orario(tempi[i - 1])} {'in the video' if lingua.inglese() else 'nel video'})"
                      if len(tempi) >= i else "")
            celle.append([disegno_fase(f, bool(g.get("difesa")), larg),
                          Paragraph(f"<b>Fase {i}</b>{quando}" + (f" · {_esc(nota)}" if nota else ""),
                                    S["small"])])
        righe = [celle[i:i + colonne] for i in range(0, len(celle), colonne)]
        for r in righe:
            r += [""] * (colonne - len(r))
        tab = Table(righe, colWidths=[larg] * colonne)
        tab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        nome = _esc(g.get("nome") or "Gioco senza nome")
        dif = descrizione_difesa(g)
        testa = [Paragraph(f"<b>{nome}</b> · {len(celle)} fasi", S["body"])]
        if dif:
            testa.append(Paragraph(_esc(dif), S["small"]))
        clip = (g.get("video") or {}).get("nome")
        if clip and tempi:
            testa.append(Paragraph(f"Synced with the clip «{_esc(clip)}»." if lingua.inglese()
                                   else f"Sincronizzato con la clip «{_esc(clip)}».", S["small"]))
        el.append(KeepTogether(testa + [Spacer(1, 2), tab, Spacer(1, 6)]))
    return el


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
