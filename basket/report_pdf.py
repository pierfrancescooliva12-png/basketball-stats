"""Report di scouting in PDF su una squadra (pensato per la riunione tecnica).

    python -m basket.report_pdf "Forlì"                 # reports/pdf/scouting_<squadra>.pdf
    python -m basket.report_pdf --tutte --out cartella   # un PDF per ogni squadra
"""

import argparse
import io
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepInFrame, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from . import approfondimenti as X
from . import lavagna as L
from . import config, lingua, scouting
from . import genere
from . import pdf_stile as ST
from .contesto import Contesto, open_readonly
from .nomi import nome_breve

FONT_DIR = config.ROOT / "assets" / "fonts"
# stile editoriale, come la piattaforma: carta crema, inchiostro, arancio solo come accento
NAVY = ST.INK                       # nome storico: il colore "scuro" dei report
ARANCIO = ST.ARANCIO
BLU = ST.BLU
ROSSO = ST.ROSSO
INK = ST.INK
GRIGIO = ST.GRIGIO
RIGA = ST.CARTA
BORDO = ST.LINEA


def _fonts():
    """Instrument Sans per i testi e Newsreader per titoli e numeri grandi (licenza OFL)."""
    if "Sans" in pdfmetrics.getRegisteredFontNames():
        return
    for name, file in (("Sans", "InstrumentSans-Regular.ttf"), ("Sans-Medium", "InstrumentSans-Medium.ttf"),
                       ("Sans-Semi", "InstrumentSans-SemiBold.ttf"), ("Serif", "Newsreader-Regular.ttf"),
                       ("Serif-Medium", "Newsreader-Medium.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / file)))
    # <b> nei paragrafi: il semibold della stessa famiglia
    pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Semi", italic="Sans", boldItalic="Sans-Semi")
    pdfmetrics.registerFontFamily("Sans-Medium", normal="Sans-Medium", bold="Sans-Semi", italic="Sans-Medium",
                                  boldItalic="Sans-Semi")
    pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Medium", italic="Serif",
                                  boldItalic="Serif-Medium")


def _styles():
    return {
        "h1": ParagraphStyle("h1", fontName="Serif", fontSize=26, leading=29, textColor=INK),
        "eyebrow": ParagraphStyle("eb", fontName="Sans-Semi", fontSize=7.5, leading=10, textColor=GRIGIO),
        "meta": ParagraphStyle("meta", fontName="Sans", fontSize=9, leading=12, textColor=GRIGIO),
        "h2": ParagraphStyle("h2", fontName="Serif-Medium", fontSize=14.5, leading=17,
                             textColor=INK, spaceBefore=12, spaceAfter=5),
        "h3": ParagraphStyle("h3", fontName="Sans-Semi", fontSize=9.5, leading=12,
                             textColor=INK, spaceBefore=6, spaceAfter=3),
        "body": ParagraphStyle("body", fontName="Sans", fontSize=8.5, leading=11.6,
                               textColor=INK, alignment=TA_LEFT),
        "small": ParagraphStyle("small", fontName="Sans", fontSize=7.3, leading=9.6,
                                textColor=GRIGIO),
        "cell": ParagraphStyle("cell", fontName="Sans", fontSize=7.8, leading=9.6, textColor=INK),
        "kpi_l": ParagraphStyle("kl", fontName="Sans-Semi", fontSize=6.3, leading=8,
                                textColor=GRIGIO),
        "kpi_v": ParagraphStyle("kv", fontName="Serif", fontSize=19, leading=21,
                                textColor=INK),
        "kpi_s": ParagraphStyle("ks", fontName="Sans", fontSize=6.5, leading=8,
                                textColor=GRIGIO),
    }


class Capitoli:
    """Apre i capitoli di un report numerandoli nell'ordine in cui compaiono nel sommario."""

    def __init__(self, titoli: list[str], W):
        self.titoli, self.W = titoli, W

    def __call__(self, titolo: str, descrizione: str = "") -> list:
        n = self.titoli.index(titolo) + 1 if titolo in self.titoli else len(self.titoli) + 1
        return [ST.Capitolo(self.W, n, titolo, descrizione), Spacer(1, 8)]


def _fmt(v, d=1, signed=False):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "–"
    if isinstance(v, (int,)) and not isinstance(v, bool):
        return f"{v:+d}" if signed else str(v)
    try:
        s = f"{float(v):+.{d}f}" if signed else f"{float(v):.{d}f}"
    except (TypeError, ValueError):
        return str(v)
    return s.replace(".", ",")      # decimali all'italiana


def _table(rows, widths, header=True, align_right_from=1, zebra=True, align_left=()):
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), "Sans"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.8),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 1 if header else 0), (-1, -1), 0.35, BORDO),
    ] + [("ALIGN", (c, 0), (c, -1), "LEFT") for c in align_left]
    if header:
        style += [("FONTNAME", (0, 0), (-1, 0), "Sans-Medium"),
                  ("FONTSIZE", (0, 0), (-1, 0), 6.8),
                  ("TEXTCOLOR", (0, 0), (-1, 0), GRIGIO),
                  ("LINEBELOW", (0, 0), (-1, 0), 0.7, INK)]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), ST.CARTA_CHIARA))
    t.setStyle(TableStyle(style))
    return t


def larghezze(rows, W, prima=None, corpo=7.8, testa=6.8, pad=5.0, minimo=7 * mm):
    """Larghezze di colonna che stanno in W senza sovrapporsi: ogni colonna larga almeno quanto il suo
    testo più lungo (intestazione compresa, già tradotta nella lingua del report), lo spazio che avanza
    diviso tra le colonne. prima: larghezza fissa della prima colonna (nomi); None = naturale."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    def larg(testo, font, size):
        t = str(testo or "")
        if lingua.inglese():
            t = str(lingua.traduci(t))
        return stringWidth(t, font, size)
    n = max(len(r) for r in rows)
    nat = []
    for c in range(n):
        celle = [r[c] for r in rows if c < len(r) and isinstance(r[c], (str, int, float))]
        w = max([larg(rows[0][c], "Sans-Medium", testa)] + [larg(x, "Sans-Semi", corpo) for x in celle[1:]],
                default=0)
        nat.append(max(w + pad, minimo))
    if prima is not None:
        nat[0] = prima
    resto = W - nat[0]
    altre = sum(nat[1:])
    if altre <= 0:
        return nat
    if altre <= resto:                               # avanza spazio: diviso in parti uguali
        extra = (resto - altre) / (n - 1)
        return [nat[0]] + [x + extra for x in nat[1:]]
    if prima is None:                                # non ci sta: si stringe prima la colonna dei nomi
        nat[0] = max(W - altre, 24 * mm)
        resto = W - nat[0]
    k = resto / altre
    return [nat[0]] + [x * k for x in nat[1:]]


def _kpis(items, S, width):
    cells = [[Paragraph(l.upper(), S["kpi_l"]), Paragraph(v, S["kpi_v"]),
              Paragraph(s, S["kpi_s"])] for l, v, s in items]
    t = Table([[_box(c) for c in cells]], colWidths=[width / len(items)] * len(items))
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _box(content):
    t = Table([[content[0]], [content[1]], [content[2]]], cornerRadii=[5, 5, 5, 5])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ST.CARTA),
                           ("TOPPADDING", (0, 0), (0, 0), 6), ("TOPPADDING", (0, 1), (-1, -1), 1.5),
                           ("BOTTOMPADDING", (0, 0), (-1, -2), 1.5), ("BOTTOMPADDING", (0, -1), (-1, -1), 6),
                           ("LEFTPADDING", (0, 0), (-1, -1), 7)]))
    return t


def _bar_rows(df, width_bar=38 * mm, naz=None):
    """Tabella Four Factors con barra squadra vs media. naz (nazionale.ranghi, leghe a conference):
    una colonna in più con la posizione su tutta la lega."""
    rows = [["Metrica", "Squadra", "Media", "Pos."] + ([naz["nome"].split(" ")[0]] if naz else []) + [""]]   # «NCAA»
    for _, r in df.iterrows():
        d = 2 if "FT rate" in r["Metrica"] else 1
        v, m = _fmt(r["Valore"], d), _fmt(r["Media campionato"], d)
        # palle perse e rimbalzi: la percentuale con il numero a partita tra parentesi
        if pd.notna(r.get("A partita")):
            v += f"% ({_fmt(r['A partita'])})"
        if pd.notna(r.get("Media a partita")):
            m += f"% ({_fmt(r['Media a partita'])})"
        nz = [f"{naz['metriche'][r['Metrica']]}/{naz['squadre']}" if r["Metrica"] in naz["metriche"] else "–"] \
            if naz else []
        rows.append([r["Metrica"], v, m, r["Posizione"]] + nz + [_bar(r["Posizione"], width_bar)])
    return rows


def _bar(pos, width):
    """La posizione in classifica come barra che parte da metà campionato: a destra (blu) nella metà alta,
    a sinistra (arancio) nella metà bassa; più è lunga, più la squadra è vicina al primo o all'ultimo posto."""
    from reportlab.graphics.shapes import Drawing, Line, Rect
    d = Drawing(width, 8)
    try:
        p, n = (int(x) for x in str(pos).split("/"))
    except ValueError:
        return d
    if n < 2:
        return d
    s = ((n + 1) / 2 - p) / ((n - 1) / 2)          # +1 primo posto, -1 ultimo
    cx = width / 2
    a, b = sorted((cx, cx + s * width / 2))
    d.add(Rect(a, 1.5, max(b - a, 0.6), 5, fillColor=BLU if s >= 0 else colors.HexColor("#d9622b"), strokeColor=None))
    d.add(Line(cx, 0, cx, 8, strokeColor=INK, strokeWidth=0.8))
    return d


def _header(r, prossima, S, width, stagione_label=config.STAGIONE_LABEL):
    meta = f"report del {date.today().strftime('%d/%m/%Y')}"
    if prossima:
        d = prossima.get("data")
        quando = f"{d[8:10]}/{d[5:7]} {prossima.get('ora') or ''}" if d else "data da definire"
        meta = (f"{prossima['giornata']}ª giornata · {quando} · {prossima['casa']} – {prossima['ospite']}")
        pv = prossima.get("previsione")
        if pv:
            p_team = pv["prob_casa"] if prossima["casa"] == r.squadra else 1 - pv["prob_casa"]
            meta += f" · vittoria {nome_breve(r.squadra)} {100 * p_team:.0f}%"
    return ST.Intestazione(width, 12 * mm, 12 * mm,
                           f"Scouting report · {r.campionato} {stagione_label}", r.squadra,
                           chips=[r.record, f"{r.posizione}° posto"] if r.posizione else [r.record],
                           meta=meta, marchio=config.BRAND)


@genere.report
def build_pdf(ctx: Contesto, squadra_id: int, mia: int | None = None,
              giochi: list[dict] | None = None, note: list[dict] | None = None,
              foto: bool = True, situazioni: dict | list | None = None,
              personalizza: dict | None = None) -> bytes:
    """Report prepartita su squadra_id. Si apre con la visione di squadra (una pagina da
    spogliatoio) e lo scouting breve dei giocatori di rotazione (con le foto del sito se foto è
    True), poi il piano partita: con mia (la squadra dello staff) probabilità, chiavi per
    vincere e consigli; senza, i consigli ricavati dai dati. Seguono tutte le sezioni della
    pagina Scouting. Con giochi (disegnati sulla lavagna) aggiunge i suoi giochi fase per fase;
    con note quelle dello staff; con situazioni (righe di situazioni.righe_report) le situazioni del loro
    attacco segnalate dallo staff sul video."""
    from . import scheda_giocatori as SG
    from . import sintesi as SI
    _fonts()
    S = _styles()
    r = scouting.build_report(ctx.conn, squadra_id, ctx.stagione)
    prof = ctx.profile.set_index("squadra_id")
    pf = prof.loc[squadra_id]
    camp = pf["campionato_id"]
    lega = ctx.profile[ctx.profile["campionato_id"] == camp]
    buf = io.BytesIO()
    W = A4[0] - 24 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"Scouting {r.squadra}", author=config.BRAND)
    prossima = ctx.next_game(squadra_id)
    giocatori = SG.schede(ctx, squadra_id, foto=foto)
    if giocatori:
        from . import spaccato as SP
        andamento = SP.andamento_giocatori(ctx.bg, ctx.bs, squadra_id, [g["giocatore_id"] for g in giocatori])
        for g in giocatori:
            g["andamento"] = SP.tabella_andamento(andamento, g["giocatore_id"]).to_dict("records")
    # i capitoli del report, nell'ordine: la prima pagina li elenca
    capitoli = (["La squadra"] + (["I giocatori"] if giocatori else []) + ["I punti della partita", "I numeri"]
                + (["I giochi"] if giochi else []))
    cap = Capitoli(capitoli, W)
    el = [_header(r, prossima, S, W, config.STAGIONI.get(ctx.stagione, ctx.stagione)),
          ST.Sommario(W, capitoli), Spacer(1, 8)]
    if ctx.aggiunta and ctx.aggiunta[0] == squadra_id:
        # avversaria fuori conference (NCAA): ha tutta la sua stagione, confrontata con la conference di chi la studia
        el[-1:] = [Spacer(1, 3), Paragraph(
            f"Avversaria di un'altra conference: le posizioni sono nella sua conference ("
            f"{config.conferenza(ctx.aggiunta[1])}) e in tutta la lega; grafici e analisi dalla cronaca la confrontano con "
            f"le squadre della {config.conferenza(camp)}.", S["small"]),
            Spacer(1, 5)]

    # ---- 1. la squadra: la visione di squadra sta sempre in una pagina (si riduce se i testi sono lunghi)
    libera = A4[1] - 26 * mm - sum(x.wrap(W, A4[1])[1] for x in el) - 2
    sint = SI.squadra(ctx, squadra_id, mia, r)
    naz = sint.get("naz")                            # leghe a conference: posizioni su tutta la lega
    el.append(KeepInFrame(W, libera, _sintesi(sint, r, S, W), mode="shrink"))
    confronto = confronto_pdf(ctx, squadra_id, S, W, dove=sint.get("dove"))
    if confronto:
        el += [PageBreak(), KeepInFrame(W, A4[1] - 30 * mm, confronto, mode="shrink")]
    # ---- 2. i giocatori
    from . import impatto as I
    try:
        obiettivi = I.obiettivi(ctx, squadra_id)
    except Exception:
        obiettivi = []
    if giocatori:
        el += [PageBreak()] + cap("I giocatori", "Giocatori di rotazione (almeno 10 minuti a partita), in ordine di "
                                  "minuti, con le statistiche che spostano il risultato.") \
            + _schede(giocatori, r.squadra, S, W, obiettivi)
    # ---- 3. il piano partita
    el += [PageBreak()] + cap("I punti della partita", "I numeri chiave, i punti di attenzione sul loro attacco e "
                              "sulla loro difesa, le chiavi della partita.")

    el.append(_kpis([
        ("Net rating", _fmt(pf["net_rtg"], signed=True), f"ORtg {_fmt(pf['ortg'])} · "
                                                         f"DRtg {_fmt(pf['drtg'])}"),
        ("Pace", _fmt(pf["pace"]), "possessi per 40'"),
        ("Punto a punto", str(pf["record_pp"]), "margine fino a 5"),
        ("Vittorie vs attese", _fmt(pf["fortuna"], signed=True), f"vittorie attese {_fmt(pf['vinte_attese'])}"),
        ("Panchina", f"{_fmt(pf['quota_punti_panchina'], 0)}%", "dei punti"),
        ("Top 2", f"{_fmt(pf['quota_top2'], 0)}%", "dei punti"),
    ], S, W))


    piano, dettaglio = _piano(ctx, squadra_id, mia, S, W)
    el += piano
    if dettaglio:
        el += [PageBreak()] + dettaglio

    # ---- 4. i numeri: le tabelle per approfondire
    el += [PageBreak()] + cap("I numeri", "Statistiche di base, statistiche a cui prestare attenzione, Four Factors, giocatori, "
                              "tiro, finali, quintetti, origine dei punti, risultati e profilo completo.")
    from . import statistiche_base as SB
    el += SB.pdf_squadra(ctx, squadra_id, camp, S, W)
    from . import ultime as UL
    el += UL.pdf_squadra(ctx.bs, squadra_id, S, W)
    from . import grafici_pdf as GR
    el += GR.pdf_squadra(ctx, squadra_id, camp, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")), r.periodi)

    from .nazionale import con_posizione

    def lista(items, colore):
        if not items:
            return [Paragraph("Nessuno marcato (servono più partite).", S["small"])]
        return [Paragraph(f'<font color="{colore}"><b>•</b></font>&nbsp;&nbsp;{con_posizione(x, naz)}', S["body"])
                for x in items]
    fd = Table([[Paragraph("Statistiche a cui prestare attenzione", S["h2"]), ""],
                [lista(r.punti_forza, "#141413"), lista(r.punti_deboli, "#141413")]],
               colWidths=[W / 2, W / 2])
    fd.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    el += [fd]

    ff = r.profilo[r.profilo["Metrica"].isin([
        "eFG%", "TOV%", "OREB%",
        "FT rate", "Opp. eFG%", "Opp. TOV%",
        "DREB%", "Opp. FT rate"])]
    q = r.periodi
    qrows = [["Periodo", "Fatti", "Subiti", "Diff"]] + [
        [x.Periodo, _fmt(x.Fatti), _fmt(x.Subiti), _fmt(x.Diff, signed=True)]
        for x in q.itertuples()]
    blocco = Table([[
        [Paragraph("Four Factors", S["h2"]),
         _table(_bar_rows(ff, 11 * mm if naz else 20 * mm, naz),
                [28 * mm, 21 * mm, 21 * mm, 12 * mm, 17 * mm, 15 * mm] if naz
                else [30 * mm, 24 * mm, 24 * mm, 14 * mm, 22 * mm])],
        [Paragraph("Quarto per quarto", S["h2"]),
         _table(qrows, [16 * mm, 14 * mm, 14 * mm, 14 * mm]),
         Spacer(1, 4),
         Paragraph("Four Factors, barra: la posizione in classifica rispetto a metà campionato (linea). "
                   "A destra in blu nella metà alta, a sinistra in arancio nella metà bassa; più è lunga, "
                   "più è vicina al primo o all'ultimo posto. Per le voci in cui conta meno (palle perse, tiro "
                   "concesso) la classifica è già al contrario. Diff = punti medi fatti − subiti nel periodo.",
                   S["small"])]]],
        colWidths=[W * 0.66, W * 0.34])
    blocco.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    el.append(blocco)
    from . import analisi_gioco as AG
    el += AG.pdf_partita(ctx, squadra_id, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")))
    el += momenti_pdf(ctx, squadra_id, S, W)

    # Giocatori: prima il tabellino classico, poi le statistiche avanzate
    el += SB.pdf_giocatori(ctx, squadra_id, S, W, n=12)
    el += avanzate_giocatori_pdf(ctx, squadra_id, S, W)
    from . import confronto_ruolo as CR
    el += CR.pdf(ctx, squadra_id, S, W)
    el += AG.pdf_quando_segna(ctx, squadra_id, S, W)

    sh = ctx.shots
    if sh is not None and not sh.empty and squadra_id in set(sh["squadra_id"]):
        s = sh[sh["squadra_id"] == squadra_id].sort_values("tiri", ascending=False).head(10)
        zone = s["tiri2_zona"].sum() > 0
        head = ["Giocatore", "Tiri", "Da 3", "3P%"] + (
            ["In area", "Area %", "Media dist.", "Media %"] if zone else []) + ["Schiacciate"]
        rows = [head]
        for x in s.itertuples():
            row = [x.giocatore, str(int(x.tiri)), str(int(x.tre_t)), _fmt(x.tre_pct, 0)]
            if zone:
                row += [str(int(x.area_t)), _fmt(x.area_pct, 0), str(int(x.media_t)),
                        _fmt(x.media_pct, 0)]
            rows.append(row + [str(int(x.schiacciate_r))])
        el += [Paragraph("Profilo di tiro", S["h2"]),
               _table(rows, [44 * mm] + [(W - 44 * mm) / (len(head) - 1)] * (len(head) - 1))]

    f = ctx.fouls
    if f is not None and not f.empty:
        mine = f[(f["squadra_id"] == squadra_id) & (f["partite_problemi"] > 0)].sort_values(
            "partite_problemi", ascending=False).head(6)
        if not mine.empty:
            rows = [["Giocatore", "Partite con problemi", "Uscito per 5 falli", "Falli totali"]]
            rows += [[x.giocatore, str(int(x.partite_problemi)), str(int(x.uscite_5_falli)),
                      str(int(x.falli))] for x in mine.itertuples()]
            el += [Paragraph("Falli · partite con 2+ falli nel 1° quarto o 3+ all'intervallo", S["h2"]),
                   _table(rows, [60 * mm] + [(W - 60 * mm) / 3] * 3)]

    # ---- 3. come gioca: finali, quintetti, punti
    el.append(Paragraph("Finali punto a punto · ultimi 5' con scarto entro 5", S["h2"]))
    ct = ctx.clutch_teams
    cp = ctx.clutch_players
    if ct is not None and not ct.empty and squadra_id in set(ct["squadra_id"]):
        c = ct.set_index("squadra_id").loc[squadra_id]
        el.append(Paragraph(f"Partite con finale punto a punto: {int(c['partite_clutch'])} · "
                            f"record {c['record_clutch']} · punti nei finali "
                            f"{int(c['punti_fatti'])}-{int(c['punti_subiti'])}", S["body"]))
        mine = cp[cp["squadra_id"] == squadra_id].head(6)
        if not mine.empty:
            rows = [["Giocatore", "Punti", "Tiri", "% campo", "TL", "Perse", "Quota tiri"]]
            for x in mine.itertuples():
                rows.append([x.giocatore, str(int(x.punti)), f"{int(x.fgm)}/{int(x.fga)}",
                             _fmt(x.fg_pct, 0), f"{int(x.ftm)}/{int(x.fta)}", str(int(x.perse)),
                             f"{_fmt(x.quota_tiri, 0)}%"])
            el.append(_table(rows, [50 * mm] + [(W - 50 * mm) / 6] * 6))
    else:
        el.append(Paragraph("Nessun finale punto a punto finora (o cronaca non disponibile).",
                            S["small"]))

    el += AG.pdf_coppie(ctx, squadra_id, S, W)     # i quintetti più usati sono già nei momenti della partita

    from . import miglioramento as M
    migliori, peggiori, soglia = M.quintetti_estremi(ctx.lineups, squadra_id)
    if not migliori.empty or not peggiori.empty:
        el.append(Paragraph(f"Quintetti migliori e peggiori · almeno {_fmt(soglia, 0)} minuti "
                            "insieme", S["h2"]))
        for df, testo in ((migliori, "Migliori per saldo"),
                          (peggiori, "Peggiori per saldo")):
            if df.empty:
                continue
            rows = [[testo, "Min", "+/-", "ORtg", "DRtg", "Net"]] + [
                [Paragraph(x.giocatori, S["cell"]), _fmt(x.minuti, 0), _fmt(x.plus_minus, 0, True),
                 _fmt(x.ortg), _fmt(x.drtg), _fmt(x.net_rtg, signed=True)]
                for x in df.itertuples()]
            el.append(_table(rows, [W - 70 * mm] + [14 * mm] * 5))

    oc = ctx.origini_concesse
    if oc is not None and not oc.empty and squadra_id in set(oc["squadra_id"]) and \
            "punti_da_perse_pg" in prof.columns:
        o = oc.set_index("squadra_id").loc[squadra_id]
        lega_oc = oc[oc["campionato_id"] == camp]
        rows = [["Origine", "Fatti", "Media", "Concessi", "Media"]]
        for lab, fc, cc in (("Da palle perse", "punti_da_perse_pg", "concessi_da_perse_pg"),
                            ("Seconde occasioni", "punti_seconda_occasione_pg",
                             "concessi_seconda_occasione_pg"),
                            ("Contropiede (stima)", "punti_contropiede_pg",
                             "concessi_contropiede_pg")):
            rows.append([lab, _fmt(pf[fc]), _fmt(lega[fc].mean()), _fmt(o[cc]),
                         _fmt(lega_oc[cc].mean())])
        el += [Paragraph("Origine dei punti fatti e concessi · a partita", S["h2"]),
               _table(rows, [60 * mm] + [(W - 60 * mm) / 4] * 4)]
    el += fasi_tiro_pdf(ctx, squadra_id, camp, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")))
    from . import mappa_tiro as MT
    el += MT.pdf_stagione(ctx, squadra_id, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")))
    from . import azioni_report as AR
    el += AR.pdf_scouting(ctx, squadra_id, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")))
    from . import competizioni as CO
    el += CO.pdf(ctx, squadra_id, S, W)

    righe = [["Voce", "Squadra", "Media campionato"]]

    def voce(label, col, d=1, suffix=""):
        if col in prof.columns and pd.notna(pf.get(col)):
            righe.append([label, _fmt(pf[col], d) + suffix, _fmt(lega[col].mean(), d) + suffix])

    voce("Break da 8-0 piazzati (a partita)", "break_fatti_pg", 2)
    voce("Break da 8-0 subiti (a partita)", "break_subiti_pg", 2)
    voce("Periodi in cui va in bonus falli (%)", "quota_periodi_bonus", 0, "%")
    voce("Minuto medio del 5° fallo di squadra", "minuto_medio_bonus")
    voce("Differenza punti nei 2' prima di un proprio timeout", "diff_prima")
    voce("Differenza punti nei 2' dopo un proprio timeout", "diff_dopo")
    voce("% canestri assistiti", "ast_su_canestri", 0, "%")
    voce("% punti da 2", "quota_punti_2", 0, "%")
    voce("% punti da 3", "quota_punti_3", 0, "%")
    voce("% punti dai liberi", "quota_punti_tl", 0, "%")
    voce("% punti dalla panchina", "quota_punti_panchina", 0, "%")
    if len(righe) > 1:
        el += [Paragraph("Come fa punti · parziali, falli e timeout", S["h2"]),
               _table(righe, [100 * mm, 30 * mm, 40 * mm])]

    el += _approfondimenti(ctx, squadra_id, prossima, S, W)

    # ---- 4. risultati e profilo completo
    ct_ = r.casa_trasferta
    if ct_ is not None and not ct_.empty:
        el += [Paragraph("Casa e trasferta", S["h2"]),
               _table([list(ct_.columns)] + [[_fmt(v, 1) if isinstance(v, float) else str(v)
                                              for v in row] for row in ct_.values],
                      [W / len(ct_.columns)] * len(ct_.columns))]
    el += [Paragraph("Ultime partite", S["h2"]),
           _table([list(r.ultime.columns)] + [[_fmt(v, 1) if isinstance(v, float) else str(v)
                                               for v in row] for row in r.ultime.values],
                  [18 * mm, 10 * mm, 50 * mm, 18 * mm, 22 * mm, 14 * mm, 14 * mm, 14 * mm,
                   26 * mm], align_left=(2, 3, 8))]
    prof_c = scouting.profilo_leggibile(r.profilo)
    rows = [["Metrica", "Valore", "Media campionato", "Posizione"] + ([naz["nome"]] if naz else [])]
    for x in prof_c.values.tolist():
        rows.append(x + ([f"{naz['metriche'][x[0]]}/{naz['squadre']}" if x[0] in naz["metriche"] else "–"]
                         if naz else []))
    el += [Paragraph("Profilo completo · posizione nel campionato"
                     + (f" e in tutta la {naz['nome']}" if naz else ""), S["h2"]),
           _table(rows, [80 * mm] + [(W - 80 * mm) / (len(rows[0]) - 1)] * (len(rows[0]) - 1))]

    al = ctx.alerts
    if al is not None and not al.empty:
        mine = al[al["squadra_id"] == squadra_id]
        if not mine.empty:
            el.append(Paragraph("Avvisi", S["h2"]))
            for x in mine.itertuples():
                chi = f"<b>{x.giocatore}</b>: " if isinstance(x.giocatore, str) else ""
                el.append(Paragraph(f"• {chi}{x.testo}", S["body"]))
    if isinstance(situazioni, dict) and situazioni:
        from . import situazioni_pdf as SP
        el += SP.flowables(situazioni, S, W, nome_breve(ctx.nomi_squadre.get(squadra_id, "")), nostri=False)
    elif situazioni:            # formato di prima (righe già pronte): resta valido per i PDF in cache
        media = pf.get("ortg")
        el += [Paragraph("Situazioni segnalate sul video", S["h2"]),
               Paragraph("Il loro attacco nelle situazioni segnate dallo staff nel video tagging: come è finito "
                         "il possesso secondo la cronaca. Punti ogni 100 situazioni, da confrontare con il loro rating "
                         f"offensivo ({_fmt(media, 1)}). Con meno di 5 situazioni il dato è indicativo.", S["body"]),
               _table([["", "Situazione", "Situazioni", "Punti ogni 100", "Canestri / tiri", "Palle perse"]]
                      + situazioni, [18 * mm, W - 18 * mm - 4 * 26 * mm] + [26 * mm] * 4, align_left=(0, 1))]
    if note:
        el.append(Paragraph("Note dello staff", S["h2"]))
        for n in note:
            el.append(Paragraph(f"• {_esc(n.get('testo', ''))} "
                                f"<font color='#6f6d66'>({_esc(n.get('autore', ''))}, "
                                f"{str(n.get('creata_il', ''))[:10]})</font>", S["body"]))

    if giochi:
        el += [PageBreak()] + cap("I giochi", "Disegnati dallo staff sulla lavagna, fase per fase.") \
            + L.flowables(giochi, S, W, f"Giochi di {r.squadra} · disegnati dallo staff, fase per fase")[1:]

    footer = ST.piede(f"Scouting · {r.squadra}")
    from . import personalizza as PZ
    doc.build(unisci_titoli(PZ.applica(el, personalizza, S, W), W), onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


VERDE_FORTE = colors.HexColor("#2a78d6")      # punto di forza (stesso blu dei punti di forza)
DEBOLE = colors.HexColor("#d95926")


def _semaforo(profilo: pd.DataFrame, S, W, riga=None, naz=None):
    """Otto voci chiave con la posizione in campionato: tessere con barra della posizione (con naz,
    leghe a conference, anche la posizione su tutta la lega)."""
    from . import sintesi as SI
    w = W / 4 - 4
    voci = SI.semaforo(profilo, riga, naz)
    alta = any(v.get("naz") for v in voci)
    celle = [ST.Tessera(w, v, _fmt(v["valore"]), altezza=(27 if alta else 24) * mm) for v in voci]
    if not celle:
        return Spacer(1, 1)
    righe = [celle[i:i + 4] + [""] * (4 - len(celle[i:i + 4])) for i in range(0, len(celle), 4)]
    g = Table(righe, colWidths=[W / 4] * 4)
    g.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return g


def _carta(contenuto, w, bordo=None, sfondo=None, pad=8):
    """Riquadro arrotondato: carta chiara o, se sfondo è l'inchiostro, scura. bordo resta per
    compatibilità: nello stile editoriale i riquadri non hanno filetti colorati."""
    sfondo = ST.SUPERFICIE if sfondo is None or sfondo == colors.white else sfondo
    t = Table([[contenuto]], colWidths=[w], cornerRadii=[6, 6, 6, 6])
    stile = [("BACKGROUND", (0, 0), (-1, -1), sfondo), ("LEFTPADDING", (0, 0), (-1, -1), pad),
             ("RIGHTPADDING", (0, 0), (-1, -1), pad), ("TOPPADDING", (0, 0), (-1, -1), pad - 1),
             ("BOTTOMPADDING", (0, 0), (-1, -1), pad - 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    t.setStyle(TableStyle(stile))
    return t


def _dove_spiccano(dove: list[dict], S, W, sez, titolo="Dove spiccano · le voci tra le prime o le ultime tre "
                   "del campionato, per quarto, quintetto e giocatore") -> list:
    """Le voci in cui la squadra spicca (spaccato.dove_spiccano), due per riga, con lo spaccato."""
    from . import spaccato as SP
    if not dove:
        return []
    testa = ParagraphStyle("dvt", parent=S["h3"], fontSize=10.5, leading=12.5, textColor=NAVY, spaceBefore=0,
                           spaceAfter=3)
    riga = ParagraphStyle("dvr", parent=S["body"], fontSize=7.6, leading=9.6, spaceAfter=1.5)
    w = W / 2 - 4
    carte = []
    for v in dove[:4]:
        corpo = [Paragraph(_esc(SP.titolo_voce(v)), testa)]
        corpo += [Paragraph((f"<b>{_esc(t)}</b> · " if t else "") + _esc(x), riga) for t, x in SP.righe_voce(v)]
        carte.append(_carta(corpo, w, pad=7))
    righe = [carte[i:i + 2] + [""] * (2 - len(carte[i:i + 2])) for i in range(0, len(carte), 2)]
    t = Table(righe, colWidths=[W / 2] * 2)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return [Paragraph(titolo, sez), t,
            Paragraph("Per quarto: la statistica sui soli possessi di quel quarto (cronaca). Clutch: ultimi 5' con "
                      "scarto entro 5. Quintetti: i più usati (almeno 8 minuti). Giocatori: quota sul totale di "
                      "squadra, tra parentesi la loro percentuale.", S["small"])]


def _sintesi(s: dict, r, S, W) -> list:
    """Prima pagina, visione di squadra: record, dove spiccano (con lo spaccato per quarto, quintetto e
    giocatore), come sono posizionati in campionato, i punti di attenzione su attacco e difesa."""
    sez = ParagraphStyle("smd", parent=S["h2"], fontSize=13, leading=15, textColor=NAVY,
                         spaceBefore=8, spaceAfter=4)
    grande = ParagraphStyle("grande", parent=S["body"], fontSize=10.5, leading=14)
    voce = ParagraphStyle("voce", parent=S["body"], fontSize=8.6, leading=11.2, spaceAfter=4)
    el = [Paragraph(_esc(s.get("sintesi", "")), grande)]
    el += _dove_spiccano(s.get("dove") or [], S, W, sez)
    el += [Paragraph("Come sono posizionati in campionato", sez),
           _semaforo(r.profilo, S, W, s.get("riga"), s.get("naz"))]
    if s.get("naz"):                                 # lega a conference: sotto la barra, la posizione su tutta la lega
        el.append(Paragraph(f"Sopra la barra la posizione nella conference, sotto quella in tutta la "
                            f"{s['naz']['nome']} ({s['naz']['squadre']} squadre, tutte le conference insieme).",
                            ParagraphStyle("naz", parent=S["small"], spaceBefore=2)))

    def colonna(titolo_c, voci, colore, w):
        st_t = ParagraphStyle("ct", parent=S["h3"], fontSize=11, leading=13, textColor=colore,
                              spaceBefore=0, spaceAfter=4)
        corpo = [Paragraph(titolo_c, st_t)]
        corpo += [Paragraph(_esc(v), voce) for v in voci] or [Paragraph("Nessuna voce tra le prime o le ultime tre "
                                                                       "del campionato.", S["small"])]
        return _carta(corpo, w, pad=9)
    w3 = W / 3 - 4
    tre = Table([[colonna("Il loro attacco · statistiche a cui prestare attenzione", s.get("in_difesa", []), BLU, w3),
                  colonna("La loro difesa · statistiche a cui prestare attenzione", s.get("in_attacco", []), ARANCIO, w3),
                  colonna("Pace, saldo e finali", s.get("ritmo", []), NAVY, w3)]],
                colWidths=[W / 3] * 3)
    tre.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    el += [Spacer(1, 6), tre,
           Paragraph("Le voci in cui sono tra le prime o le ultime tre del campionato, con la media del campionato. "
                     "Se nessuna è agli estremi, la voce con la posizione migliore e quella con la peggiore.",
                     S["small"])]
    if False:                   # «Da ricordare» tolto: nei report solo statistiche, senza giudizi
        num = ParagraphStyle("num", parent=S["h1"], fontSize=24, leading=26, textColor=ARANCIO)
        testo = ParagraphStyle("ric", parent=S["body"], fontName="Sans-Semi", fontSize=10,
                               leading=13, textColor=colors.white)
        voci = s["da_ricordare"][:3]
        celle = [_carta([Paragraph(f"<i>{i}</i>", num), Paragraph(_esc(x), testo)], W / 3 - 4,
                        sfondo=NAVY, pad=10) for i, x in enumerate(voci, start=1)]
        celle += [""] * (3 - len(celle))
        box = Table([celle], colWidths=[W / 3] * 3)
        box.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
        el += [Paragraph("Da ricordare", sez), box]
    if s.get("attenzione"):
        el += [Spacer(1, 4), Paragraph(f"<b>Attenzione</b> · {_esc(s['attenzione'])}", S["small"])]
    return el


def _foto(dati: bytes | None, nome: str, w, h):
    """Foto del giocatore o, se manca, un riquadro con le iniziali."""
    if dati:
        try:
            from reportlab.lib.utils import ImageReader
            dati = ST.foto_leggera(dati)
            ImageReader(io.BytesIO(dati)).getSize()
            img = Image(io.BytesIO(dati), w, h, kind="proportional")
            return img
        except Exception:
            pass
    from reportlab.graphics.shapes import Drawing, Rect, String
    iniziali = "".join(x[0] for x in nome.split()[:2]).upper()
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=colors.HexColor("#f0eee6"), strokeColor=None))
    d.add(String(w / 2, h / 2 - 6, iniziali, fontName="Serif", fontSize=18, fillColor=GRIGIO,
                 textAnchor="middle"))
    return d


def _scheda(g: dict, S, w):
    """Scheda di un giocatore: foto con maglia, anagrafica, numeri, cosa fa meglio e peggio."""
    nome = ParagraphStyle("gn", parent=S["h3"], fontSize=12.5, leading=14, spaceBefore=0, spaceAfter=0,
                          textColor=NAVY)
    voce = ParagraphStyle("gv", parent=S["body"], fontSize=8, leading=10.3, leftIndent=8, firstLineIndent=-8)
    meta = [x for x in (g.get("ruolo"), f"{g['altezza']} cm" if g.get("altezza") else None,
                        f"{g['eta']} anni" if g.get("eta") else None, g.get("nazionalita")) if x]
    wd = w - 27 * mm - 16
    numeri = Table([[Paragraph(k, S["kpi_l"]) for k, _ in g["numeri"]],
                    [Paragraph(v, ParagraphStyle("nv", parent=S["kpi_v"], fontSize=14, leading=15, textColor=NAVY))
                     for _, v in g["numeri"]]], colWidths=[wd / len(g["numeri"])] * len(g["numeri"]))
    numeri.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    destra = [Paragraph(_esc(g["nome"]), nome), Paragraph(_esc(" · ".join(map(str, meta))) or "&nbsp;", S["small"]),
              Spacer(1, 3), numeri, Paragraph(_esc(g["tiro"]), S["small"]), Spacer(1, 3)]
    destra += [Paragraph(f'<b>•</b>&nbsp;&nbsp;{_esc(c)}', voce) for c in g["forza"] + g["deboli"]]
    if g.get("obiettivo"):
        destra.append(Paragraph(f'<font color="#141413"><b>Sposta il risultato</b></font> · {_esc(g["obiettivo"]["obiettivo"])}',
                                voce))
    interno = Table([[ST.FotoMaglia(g.get("foto"), g["nome"], g.get("maglia")), destra]],
                    colWidths=[27 * mm, wd])
    interno.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    if g.get("andamento"):
        interno = [interno, Spacer(1, 4), _andamento(g["andamento"], S, w - 16)]
    return _carta(interno, w, pad=8)


def momenti_pdf(ctx: Contesto, squadra_id: int, S, W, n: int | None = None) -> list:
    """Le statistiche chiave per quarto e nel clutch, con la posizione nel campionato, e i quintetti più
    usati con le stesse statistiche mentre sono in campo (spaccato dalla cronaca)."""
    from . import spaccato as SP
    ev = ctx.ev
    if ev is None or ev.empty:
        return []
    el = []
    from . import momenti_lega as ML
    m = SP.momenti(ev, ctx.bs, squadra_id, n, ML.tabella(ctx, n))
    con_naz = "ortg_naz" in m
    cols = ["ortg", "drtg", "net", "efg", "t3_rate", "t3_pct", "tov", "orb", "opp_efg", "opp_tov"]
    corte = {"t3_rate": "3PA rate", "opp_efg": "Opp.<br/>eFG%", "opp_tov": "Opp.<br/>TOV%", "ortg": "ORtg", "drtg": "DRtg",
             "net": "Net"}
    pos = ParagraphStyle("mpos", parent=S["cell"], fontSize=7.2, leading=8.6, alignment=2)
    th = ParagraphStyle("mth", parent=S["cell"], fontName="Sans-Medium", fontSize=6.4, leading=7.4, alignment=2,
                        textColor=GRIGIO)

    def testa(k):
        return Paragraph(corte.get(k, SP.V[k][1]), th)
    if not m.empty:
        rows = [["Momento", "PG", "Fatti", "Subiti"] + [testa(k) for k in cols]]
        for x in m.itertuples():
            r = [x.momento, str(int(x.partite)), _fmt(x.punti_pg), _fmt(x.subiti_pg)]
            for k in cols:
                p_, z_ = getattr(x, f"{k}_pos", None), getattr(x, f"{k}_naz", None)
                r.append(Paragraph(SP.testo(k, getattr(x, k)) + (
                    f"<br/><font size=5.8 color='#6f6d66'>" + (f"{int(p_)} · {int(z_)}" if con_naz else f"{int(p_)}ª") + "</font>"
                    if p_ is not None and pd.notna(p_) else ""), pos))
            rows.append(r)
        resto = (W - 22 * mm - 3 * 11 * mm) / len(cols)
        el += [Paragraph("Momenti della partita · statistiche chiave per quarto e nel clutch", S["h2"]),
               _table(rows, [22 * mm] + [11 * mm] * 3 + [resto] * len(cols)),
               Paragraph(("Sotto il valore la posizione nella conference e quella in tutta la lega in quel momento "
                          "(1ª = valore migliore; per 3PA rate 1ª = chi tira di più da 3)." if con_naz else
                          "Sotto il valore la posizione nel campionato in quel momento (1ª = valore migliore; per 3PA "
                          "rate 1ª = chi tira di più da 3).") + " Clutch: ultimi 5' con scarto entro 5.", S["small"])]
    q = SP.quintetti(ev, ctx.stints, ctx.bs, squadra_id, n, ctx.nomi_giocatori)
    if not q.empty:
        rows = [["Quintetto", "Min", "+/-"] + [testa(k) for k in cols]]
        for x in q.itertuples():
            rows.append([Paragraph(_esc(x.giocatori), S["cell"]), _fmt(x.minuti, 0), _fmt(x.plus_minus, 0, True)]
                        + [SP.testo(k, getattr(x, k)) for k in cols])
        resto = (W - 56 * mm - 2 * 10 * mm) / len(cols)
        el += [Paragraph("Quintetti più usati · le stesse statistiche mentre sono in campo", S["h2"]),
               _table(rows, [56 * mm] + [10 * mm] * 2 + [resto] * len(cols)),
               Paragraph("Rating dai possessi giocati dal quintetto; le altre voci dagli eventi della cronaca. "
                         "Con pochi minuti i valori oscillano molto.", S["small"])]
    return el


def confronto_pdf(ctx: Contesto, squadra_id: int, S, W, n: int = 5, dove: list | None = None) -> list:
    """Pagina di confronto tra tutte le partite e le ultime n: statistiche chiave con la posizione nel
    campionato (ogni squadra sulle sue ultime n), dove spiccano nei due campioni, quarto per quarto."""
    from . import momenti_lega as ML
    from . import nazionale as NZ
    from . import spaccato as SP
    bs = ctx.bs_confronto
    tutte, ultime = SP.riepilogo(bs, None), SP.riepilogo(bs, n)
    naz_t, naz_u = NZ.sul_campione(tutte, squadra_id), NZ.sul_campione(ultime, squadra_id)
    camp = tutte.loc[tutte["squadra_id"] == squadra_id, "campionato_id"]
    if camp.empty:
        return []
    tutte = tutte[tutte["campionato_id"] == camp.iloc[0]].set_index("squadra_id")
    ultime = ultime[ultime["campionato_id"] == camp.iloc[0]].set_index("squadra_id")
    if squadra_id not in ultime.index or int(ultime.loc[squadra_id, "partite"]) < 2:
        return []
    a, b = tutte.loc[squadra_id], ultime.loc[squadra_id]
    sez = ParagraphStyle("csz", parent=S["h2"], fontSize=12, leading=14, textColor=NAVY, spaceBefore=6, spaceAfter=3)

    def cella(t, col, ordine, chiave, naz):
        p_, tot_n = SP._posizione(t[col], squadra_id, ordine)
        z = (naz or {}).get("colonne", {}).get(col)
        return (SP.testo(chiave, t.loc[squadra_id, col]) + (f"  ·  {p_}ª su {tot_n}" if p_ else "")
                + (f"  ·  {z}ª su {naz['squadre']}" if z else ""))
    rows = [["Voce", "Tutte le partite", f"Ultime {n}", "Differenza"],
            ["Record", f"{int(a['vinte'])}-{int(a['perse_partite'])}", f"{int(b['vinte'])}-{int(b['perse_partite'])}", ""],
            ["Punti fatti a partita", _fmt(a["punti_pg"]), _fmt(b["punti_pg"]), _fmt(b["punti_pg"] - a["punti_pg"], signed=True)],
            ["Punti subiti a partita", _fmt(a["punti_subiti_pg"]), _fmt(b["punti_subiti_pg"]),
             _fmt(b["punti_subiti_pg"] - a["punti_subiti_pg"], signed=True)]]
    for k, etichetta, d, suf, col, ordine in SP.VOCI:
        if col not in tutte or pd.isna(a[col]) or pd.isna(b[col]):
            continue
        diff = (f"{b[col] - a[col]:+.{d}f}".replace(".", ",") + (" pt" if suf == "%" else ""))
        rows.append([etichetta, cella(tutte, col, ordine, k, naz_t), cella(ultime, col, ordine, k, naz_u), diff])
    el = [Paragraph(f"Tutte le partite e ultime {n} a confronto · le statistiche chiave con la posizione nel "
                    f"campionato", sez),
          _table(rows, [52 * mm, 46 * mm, 46 * mm, W - 144 * mm], align_left=(0,)),
          *([Paragraph(f"Due posizioni: nella conference ({naz_t['conference']}) e in tutta la {naz_t['nome']}.", S["small"])]
            if naz_t else []),
          Paragraph(f"Posizione: tra tutte le squadre del campionato, ciascuna sulle stesse partite (tutte o le sue "
                    f"ultime {n}); 1ª = valore migliore, per Pace e 3PA rate = valore più alto. Differenza: ultime {n} "
                    "meno tutte le partite (pt = punti percentuali).", S["small"])]

    # dove spiccano nei due campioni, affiancati
    dove_t = dove if dove is not None else SP.dove_spiccano(bs, ctx.bg, ctx.ev, ctx.stints, squadra_id,
                                                             nomi=ctx.nomi_giocatori, lega_momenti=ML.tabella(ctx),
                                                             naz=naz_t)
    dove_u = SP.dove_spiccano(bs, ctx.bg, ctx.ev, ctx.stints, squadra_id, n, nomi=ctx.nomi_giocatori,
                              lega_momenti=ML.tabella(ctx, n), naz=naz_u)
    testa = ParagraphStyle("cdt", parent=S["h3"], fontSize=9.5, leading=11.5, textColor=NAVY, spaceBefore=0,
                           spaceAfter=1)
    riga = ParagraphStyle("cdr", parent=S["body"], fontSize=7.5, leading=9.4, spaceAfter=4)

    def colonna(titolo, voci, w):
        corpo = [Paragraph(f"<b>{_esc(titolo)}</b>", ParagraphStyle("cdc", parent=S["h3"], fontSize=10.5,
                                                                    leading=13, spaceBefore=0, spaceAfter=4))]
        for v in voci:
            r = SP.riga_spaccato(v)
            corpo.append(Paragraph(_esc(SP.titolo_voce(v)), testa))
            extra = "; ".join(x for x in (r.get("estremi"), r.get("clutch")) if x)
            corpo.append(Paragraph(_esc(extra) or "&nbsp;", riga))
        if not voci:
            corpo.append(Paragraph("Nessuna voce tra le prime o le ultime tre del campionato.", S["small"]))
        return _carta(corpo, w, pad=8)
    w2 = W / 2 - 4
    t = Table([[colonna("Dove spiccano · tutte le partite", dove_t, w2),
                colonna(f"Dove spiccano · ultime {n}", dove_u, w2)]], colWidths=[W / 2] * 2)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
    el += [Spacer(1, 6), t]

    # quarto per quarto nei due campioni
    pt, pu = SP.periodi(ctx.quarters, bs, squadra_id), SP.periodi(ctx.quarters, bs, squadra_id, n)
    if not pt.empty and not pu.empty:
        u = pu.set_index("Periodo")
        rows = [["Periodo", "Fatti", "Subiti", "Diff", f"Fatti ult. {n}", f"Subiti ult. {n}", f"Diff ult. {n}"]]
        for x in pt.itertuples():
            y = u.loc[x.Periodo] if x.Periodo in u.index else None
            rows.append([x.Periodo, _fmt(x.Fatti), _fmt(x.Subiti), _fmt(x.Diff, signed=True)]
                        + ([_fmt(y["Fatti"]), _fmt(y["Subiti"]), _fmt(y["Diff"], signed=True)] if y is not None
                           else ["–"] * 3))
        el += [Paragraph(f"Quarto per quarto · punti medi, tutte le partite e ultime {n}", sez),
               _table(rows, [24 * mm] + [(W - 24 * mm) / 6] * 6)]
    return el


def _andamento(righe: list[dict], S, w):
    """Mini tabella del giocatore: stagione, ultime 5 e 3, vittorie e sconfitte."""
    corte = {"Stagione": "Stagione", "Ultime 5": "Ultime 5", "Ultime 3": "Ultime 3", "Nelle vittorie": "Vittorie",
             "Nelle sconfitte": "Sconfitte"}
    voci = ["PG", "Min", "Punti", "TS%", "3P", "Rimb", "Ass", "Perse"]
    rows = [[""] + voci] + [[corte.get(r["Partite"], r["Partite"])] + [str(r[v]) for v in voci] for r in righe]
    t = Table(rows, colWidths=[w * 0.17] + [w * 0.83 / len(voci)] * len(voci))
    st_ = [("FONTNAME", (0, 0), (-1, -1), "Sans"), ("FONTSIZE", (0, 0), (-1, -1), 6.6),
           ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
           ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
           ("LEFTPADDING", (0, 0), (-1, -1), 1.5), ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
           ("FONTNAME", (0, 0), (-1, 0), "Sans-Medium"), ("TEXTCOLOR", (0, 0), (-1, 0), GRIGIO),
           ("LINEBELOW", (0, 0), (-1, 0), 0.5, INK), ("LINEBELOW", (0, 3), (-1, 3), 0.35, BORDO)]
    t.setStyle(TableStyle(st_))
    return t


def _obiettivi_singoli(obiettivi: list[dict], S, W,
                      titolo="Obiettivi sui singoli · le statistiche che spostano il risultato") -> list:
    """Tabella delle statistiche dei singoli che spostano il risultato: soglia, quanto vale e i dati."""
    from . import impatto as I
    if not obiettivi:
        return []
    rows = [["Giocatore", "Statistica e target", "Vale", "I dati"]]
    for o in obiettivi:
        rows.append([Paragraph(f"<b>{_esc(o['giocatore'])}</b>", S["cell"]), Paragraph(_esc(o["obiettivo"]), S["cell"]),
                     Paragraph(_esc(I.testo_vale(o)), S["cell"]), Paragraph(_esc(o["perche"]), S["cell"])])
    t = _table(rows, [32 * mm, 36 * mm, 28 * mm, W - 4 - 16 - 96 * mm], align_left=(1, 2, 3))
    return [_carta([Paragraph(titolo, ParagraphStyle("ost", parent=S["h3"], textColor=NAVY, spaceBefore=0)), t,
                    Paragraph("Margine: punti di differenza nel risultato. Dai dati delle sue partite (questa stagione e "
                              "la precedente) rispetto a quanto la sua squadra rende di solito; con poche partite si usa la "
                              "stima generale del campionato.", S["small"])], W - 4, bordo=NAVY, pad=8), Spacer(1, 6)]


def _schede(giocatori: list[dict], squadra: str, S, W, obiettivi: list[dict] | None = None) -> list:
    el = [Paragraph("Per ogni giocatore le statistiche a cui prestare attenzione: le voci più lontane dalla media dei "
                    "giocatori di rotazione del campionato, con il dato. Sotto, le medie della stagione, delle sue "
                    "ultime 5 e 3 partite giocate e nelle vittorie e nelle sconfitte della squadra.", S["small"]),
          Spacer(1, 5)]
    el += _obiettivi_singoli(obiettivi or [], S, W)
    per_g = {o["giocatore_id"]: o for o in obiettivi or []}
    giocatori = [dict(g, obiettivo=per_g.get(g["giocatore_id"])) for g in giocatori]
    w = W / 2 - 4
    for i in range(0, len(giocatori), 2):
        coppia = [_scheda(g, S, w) for g in giocatori[i:i + 2]] + [""] * (2 - len(giocatori[i:i + 2]))
        t = Table([coppia], colWidths=[W / 2, W / 2])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        el.append(t)
    return el


@genere.report
def build_sviluppo(ctx: Contesto, squadra_id: int, foto: bool = True) -> bytes:
    """Report sullo sviluppo dei giocatori della propria squadra: priorità di lavoro, poi per
    ogni giocatore cosa fa bene, cosa fa male e le aree di miglioramento con l'obiettivo."""
    from . import sviluppo as SV
    _fonts()
    S = _styles()
    nome = ctx.nomi_squadre.get(squadra_id, str(squadra_id))
    giocatori = SV.squadra(ctx, squadra_id, foto=foto)
    buf = io.BytesIO()
    W = A4[0] - 24 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Sviluppo dei giocatori · {nome}", author=config.BRAND)
    el = [ST.Intestazione(W, 12 * mm, 12 * mm,
                          f"Sviluppo dei giocatori · {config.STAGIONI.get(ctx.stagione, ctx.stagione)}", nome,
                          meta=f"report del {date.today().strftime('%d/%m/%Y')}", marchio=config.BRAND),
          Paragraph("Ogni giocatore è confrontato con i giocatori di rotazione del campionato dello stesso "
                    "ruolo (esterni, ali, lunghi). <b>Area di miglioramento</b>: una voce in cui è tra i "
                    "più bassi del ruolo; l'<b>obiettivo</b> è il valore normale del ruolo (la mediana) e, "
                    "quando si può stimare, quanti punti a partita vale raggiungerlo. Rimbalzi, assist, recuperi e falli "
                    "sono a partita con i minuti del giocatore; <b>azione</b> = un tiro, una coppia di liberi o una "
                    "palla persa; <b>punti per tiro</b> = punti segnati per ogni tiro tentato, liberi compresi.", S["small"])]
    from . import impatto as I
    try:
        prest = I.obiettivi(ctx, squadra_id, n=6, avversaria=False)
    except Exception:
        prest = []
    el += sviluppo_flowables(giocatori, S, W, prestazioni=prest)

    pagina = ST.piede(f"Sviluppo dei giocatori · {nome}")
    doc.build(unisci_titoli(el, W), onFirstPage=pagina, onLaterPages=pagina)
    return buf.getvalue()


def sviluppo_flowables(giocatori: list[dict], S, W, titolo: bool = False, sfondo=colors.white,
                       prestazioni: list[dict] | None = None) -> list:
    """Tabella delle priorità di lavoro e schede di sviluppo (tre per pagina)."""
    sez = ParagraphStyle("svs2", parent=S["h2"], fontSize=13, leading=15, textColor=NAVY, spaceBefore=6,
                         spaceAfter=4)
    el = []
    if titolo:
        el += [Paragraph("Sviluppo dei giocatori", sez),
               Paragraph("Ogni giocatore è confrontato con i giocatori di rotazione del campionato dello stesso "
                         "ruolo (esterni, ali, lunghi); l'obiettivo è il valore normale del ruolo. Rimbalzi, "
                         "assist, recuperi e falli sono a partita con i minuti del giocatore; azione = un tiro, "
                         "una coppia di liberi o una palla persa.", S["small"])]
    if not giocatori:
        return el + [Paragraph("Nessun giocatore con almeno 5 minuti a partita.", S["body"])]
    righe = [["Giocatore", "Min", "Priorità di lavoro", "Ora › obiettivo", "Punti in gioco"]]
    for g in giocatori:
        a = g["aree"][0] if g["aree"] else None
        righe.append([g["nome"], g["numeri"][0][1], Paragraph(_esc(a["voce"]) if a else "–", S["cell"]),
                      Paragraph(_esc(f"{a['valore']} › {a['obiettivo']}") if a else "–", S["cell"]),
                      _fmt(a["punti_pg"]) if a and pd.notna(a["punti_pg"]) else "–"])
    el += [Paragraph("Priorità di lavoro · la voce su cui lavorare per prima, per ogni giocatore", S["h2"]),
           _table(righe, [42 * mm, 12 * mm, W - 42 * mm - 12 * mm - 52 * mm - 20 * mm, 52 * mm, 20 * mm],
                  align_left=(2, 3)), Spacer(1, 6)]
    el += _obiettivi_singoli(prestazioni or [], S, W, "Le prestazioni che spostano il risultato")
    # le schede scorrono una dopo l'altra (ognuna intera sulla sua pagina), senza pagine mezze vuote
    mappe = any(g.get("mappa") is not None for g in giocatori)
    el.append(Paragraph("Giocatori · statistiche a cui prestare attenzione e "
                        + ("mappe di tiro" if mappe else "obiettivi"), S["h2"]))
    if mappe:
        el.append(Paragraph("Mappe di tiro: tiri dal campo della stagione con la posizione registrata, per fascia "
                            "(segnati/tentati e %). Colore: % del giocatore rispetto alla media del campionato "
                            "nella stessa fascia (blu meglio, arancio peggio), da 5 tiri in su.", S["small"]))
    for g in giocatori:
        el += [_scheda_sviluppo(g, S, W, sfondo), Spacer(1, 6)]
    return el


def _scheda_sviluppo(g: dict, S, W, sfondo=colors.white):
    """Scheda di sviluppo: foto e numeri, poi le statistiche a cui prestare attenzione e gli obiettivi."""
    nome = ParagraphStyle("sn", parent=S["h3"], fontSize=13, leading=15, spaceBefore=0, spaceAfter=0, textColor=NAVY)
    voce = ParagraphStyle("sv", parent=S["body"], fontSize=8, leading=10.3, leftIndent=8, firstLineIndent=-8)
    tit = lambda t, c: Paragraph(t, ParagraphStyle("st", parent=S["h3"], fontSize=9.5, leading=11, textColor=c,
                                                   spaceBefore=0, spaceAfter=3))  # noqa: E731
    meta = [x for x in (g.get("ruolo"), f"{g['altezza']} cm" if g.get("altezza") else None,
                        f"{g['eta']} anni" if g.get("eta") else None, g.get("nazionalita"),
                        f"{g['partite']} partite") if x]
    wd = W - 27 * mm - 16
    if g.get("mappa") is not None:          # colonna di destra occupata dalla mappa di tiro
        wd = (W - 16) * 2 / 3 - 27 * mm - 7
    numeri = Table([[Paragraph(k, S["kpi_l"]) for k, _ in g["numeri"]],
                    [Paragraph(v, ParagraphStyle("nv2", parent=S["kpi_v"], fontSize=14, leading=15, textColor=NAVY))
                     for _, v in g["numeri"]]], colWidths=[min(22 * mm, wd / len(g["numeri"]))] * len(g["numeri"]),
                   hAlign="LEFT")
    numeri.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    an = g.get("andamento")
    trend = ""
    if an:
        (pu, pm), (mi, mm_) = an["punti"], an["minuti"]
        trend = (f"Ultime {an['ultime']} partite: {_fmt(pu)} punti in {_fmt(mi)} minuti (stagione {_fmt(pm)} in "
                 f"{_fmt(mm_)}) · <b>{an['tendenza']}</b>")
    testa = [Paragraph(_esc(g["nome"]), nome), Paragraph(_esc(" · ".join(map(str, meta))), S["small"]), Spacer(1, 3),
             numeri, Paragraph(_esc(g["tiro"]), S["small"])] + ([Paragraph(trend, S["small"])] if trend else [])
    cw = (W - 16) / 3
    bene = [tit("Statistiche a cui prestare attenzione", NAVY)] + [Paragraph(f'<b>•</b>&nbsp;&nbsp;{_esc(x)}', voce)
                                                                   for x in g["forza"]]
    male = [tit("Altre statistiche da seguire", NAVY)] + ([Paragraph(f'<b>•</b>&nbsp;&nbsp;{_esc(x)}', voce)
                                                         for x in g["deboli"]] or
                                                        [Paragraph("Nessun'altra voce lontana dalla media del campionato.",
                                                                   S["small"])])
    aree = [tit("Obiettivi · la mediana del ruolo", NAVY)]
    for a in g["aree"]:
        punti = f" · circa {_fmt(a['punti_pg'])} punti a partita" if pd.notna(a["punti_pg"]) and a["punti_pg"] >= 0.3 \
            else ""
        aree += [Paragraph(f"<b>{_esc(a['voce'])}</b>", voce),
                 Paragraph(f"{a['valore']} › obiettivo <b>{a['obiettivo']}</b>{punti}", S["small"]),
                 ST.Obiettivo(cw - 16, a["da"], a["a"], a["alto"]), Spacer(1, 3)]
    if len(aree) == 1:
        aree.append(Paragraph("Nessuna voce sotto la mediana del ruolo.", S["small"]))
    if g.get("mappa") is not None:
        return _scheda_con_mappa(g, S, W, sfondo, testa, bene, male, tit)
    tre = Table([[bene, male, aree]], colWidths=[cw] * 3)
    tre.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                             ("LEFTPADDING", (1, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                             ("LINEBEFORE", (1, 0), (-1, 0), 0.5, ST.LINEA_2)]))
    alto_ = Table([[ST.FotoMaglia(g.get("foto"), g["nome"], g.get("maglia")), testa]], colWidths=[27 * mm, wd])
    alto_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return KeepTogether(_carta([alto_, tre], W - 4, sfondo=sfondo, pad=9))


def _scheda_con_mappa(g: dict, S, W, sfondo, testa, bene, male, tit):
    """La mia squadra (Serie A e femminile): la mappa di tiro del giocatore occupa la colonna di destra
    per tutta l'altezza della scheda, al posto degli obiettivi; la scheda resta alta come prima."""
    cw = (W - 16) / 3
    sx = W - 16 - cw
    due = Table([[bene, male]], colWidths=[sx / 2] * 2)
    due.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                             ("LEFTPADDING", (1, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                             ("LINEBEFORE", (1, 0), (-1, 0), 0.5, ST.LINEA_2)]))
    wd = sx - 27 * mm - 7
    alto_ = Table([[ST.FotoMaglia(g.get("foto"), g["nome"], g.get("maglia")), testa]], colWidths=[27 * mm, wd])
    alto_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    destra = [tit("Mappa di tiro · la stagione", NAVY), g["mappa"]]
    tutto = Table([[[alto_, due], destra]], colWidths=[sx, cw])
    tutto.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                               ("LEFTPADDING", (1, 0), (1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                               ("LINEBEFORE", (1, 0), (1, 0), 0.5, ST.LINEA_2)]))
    return KeepTogether(_carta([tutto], W - 4, sfondo=sfondo, pad=9))


def unisci_titoli(el: list, W: float = A4[0] - 24 * mm) -> list:
    """Titoli di sezione con il filo d'inchiostro sopra (pdf_stile.sezione); ogni titolo resta
    sulla stessa pagina del blocco che lo segue."""
    out, i = [], 0
    while i < len(el):
        x = el[i]
        titolo = isinstance(x, Paragraph) and x.style.name in ("h2", "h3")
        if isinstance(x, Paragraph) and x.style.name == "h2":
            x = ST.sezione(x.text, x.style, W)
        if titolo and i + 1 < len(el) and not isinstance(el[i + 1], PageBreak):
            dopo = el[i + 1]
            # un KeepTogether dentro l'altro manda tutto alla pagina dopo: si uniscono i contenuti
            out.append(KeepTogether([x] + (list(dopo._content) if isinstance(dopo, KeepTogether) else [dopo])))
            i += 2
        else:
            out.append(x)
            i += 1
    return out


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_giochi(giochi: list[dict], squadra: str, eyebrow: str = "Giochi disegnati dallo staff",
                 modificabile: bool = False) -> bytes:
    """PDF con i giochi disegnati sulla lavagna (il playbook della squadra), fase per fase.
    modificabile: il PDF porta con sé anche i disegni (basket.playbook), così chi lo riceve e usa
    ASSIST lo carica sulla piattaforma e riapre i giochi sulla lavagna."""
    _fonts()
    S = _styles()
    buf = io.BytesIO()
    W = A4[0] - 24 * mm
    extra = {}
    if modificabile:
        from . import playbook as PB
        extra["keywords"] = PB.codifica(PB.pacchetto(squadra, PB.da_spedire(giochi)))
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"Giochi {squadra}", author=config.BRAND, **extra)
    el = [ST.Intestazione(W, eyebrow=eyebrow, titolo=squadra,
                          meta=f"{len(giochi)} giochi · report del {date.today().strftime('%d/%m/%Y')}",
                          marchio=config.BRAND, grande=False),
          Paragraph("Taglio: freccia piena · passaggio: tratteggio · consegnato: doppia barra · palleggio: zig-zag · blocco: barra finale.",
                    S["small"]), Spacer(1, 4)]
    if modificabile:
        el[-1:-1] = [Paragraph("Chi usa ASSIST può caricare questo PDF nella pagina Lavagna "
                               "(Playbook e condivisione → Ricevuti) e riaprire i giochi per modificarli.",
                               S["small"])]
    el += L.flowables(giochi, S, W, "")[1:]

    footer = ST.piede(f"Giochi · {squadra}")
    doc.build(unisci_titoli(el, W), onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _consigli(ctx: Contesto, avv: int, mia: int | None, rt, S, W) -> list:
    """Le statistiche a cui prestare attenzione dell'avversaria (e, con la propria squadra, anche le vostre):
    voci tra le prime o le ultime tre del campionato, senza giudizi né indicazioni su come giocare."""
    from . import attenzione as AT
    nomi = ctx.nomi_squadre
    gruppi = {}
    a = AT.squadra_ctx(ctx, avv)
    gruppi[f"{nome_breve(nomi.get(avv, ''))} · in attacco"] = a["attacco"]
    gruppi[f"{nome_breve(nomi.get(avv, ''))} · in difesa"] = a["difesa"]
    if mia is not None and mia != avv:
        m = AT.squadra_ctx(ctx, mia)
        gruppi[f"{nome_breve(nomi.get(mia, ''))} · in attacco"] = m["attacco"]
        gruppi[f"{nome_breve(nomi.get(mia, ''))} · in difesa"] = m["difesa"]
    el = [Paragraph("Statistiche a cui prestare attenzione", S["h3"])]
    celle = []
    for g, voci in gruppi.items():
        corpo = [Paragraph(f"<b>{_esc(g)}</b>", S["body"])]
        corpo += [Paragraph(f"• {_esc(v)}", S["body"]) for v in voci] \
            or [Paragraph("Nessuna voce tra le prime o le ultime tre del campionato.", S["small"])]
        celle.append(corpo)
    for k in range(0, len(celle), 2):
        riga = celle[k:k + 2] + [""] * (2 - len(celle[k:k + 2]))
        tab = Table([riga], colWidths=[W / 2, W / 2])
        tab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 3),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        el.append(tab)
    return el


def _piano(ctx: Contesto, avv: int, mia: int | None, S, W) -> tuple[list, list]:
    """(piano partita, dettaglio delle chiavi). Senza la propria squadra (o in un altro
    campionato) il piano contiene solo i consigli ricavati dai dati dell'avversaria."""
    from . import chiavi as C
    from . import validazione as V
    prof = ctx.profile
    camp = prof.set_index("squadra_id").loc[avv, "campionato_id"]
    lega = prof[prof["campionato_id"] == camp]
    nome_avv = ctx.nomi_squadre.get(avv, str(avv))
    g_avv = int(lega.set_index("squadra_id").loc[avv, "partite"])
    if mia is None or mia == avv or mia not in set(lega["squadra_id"]):
        el = [Paragraph(f"{nome_avv} · statistiche a cui prestare attenzione", S["h2"]),
              Paragraph("Le voci della squadra tra le prime o le ultime tre del campionato. "
                        "Con la propria squadra impostata il report aggiunge le probabilità di "
                        "vittoria e le chiavi della partita.", S["small"])]
        return el + _consigli(ctx, avv, None, None, S, W), []
    nome_mia = ctx.nomi_squadre.get(mia, str(mia))
    ng = ctx.next_game(mia)
    casa_mia = ng["casa_id"] == mia if ng and {ng["casa_id"], ng["ospite_id"]} == {mia, avv} \
        else True
    forze, hca = ctx.forze(camp), ctx.hca(camp)
    lv = C.leve(lega, forze, mia, avv, casa_mia, hca)
    rt = C.ritmo(forze, mia, avv, casa_mia, hca)
    m0, _ = C._margine_noi(forze, mia, avv, casa_mia, hca)
    bt = V.carica()
    bt = bt[bt["stagione"] == ctx.stagione] if not bt.empty else bt

    def chiave_giocatori(sid, avversario):
        if bt.empty:
            return pd.DataFrame()
        gc = C.giocatori_chiave(ctx.bg, bt, sid, ctx.nomi_giocatori)
        return C.prob_giocatori(gc[gc["effetto"] >= 0.5], m0, avversario) if not gc.empty \
            else gc
    gc = chiave_giocatori(avv, True)
    comb = C.combinata(lv, gc)
    p0 = lv["prob_ora"].iloc[0]
    top = lv.iloc[0]
    lento, veloce = rt.iloc[0], rt.iloc[-1]
    lento_meglio = lento["prob"] >= veloce["prob"]
    rit = lento if lento_meglio else veloce

    el = [Paragraph(f"I punti della partita · {nome_mia} contro {nome_avv}", S["h2"]),
          _kpis([("Probabilità ora", f"{_fmt(p0, 0)}%",
                  f"{nome_breve(nome_mia)} {'in casa' if casa_mia else 'in trasferta'}"),
                 ("Con tutte le chiavi", f"{_fmt(comb['prob_tutte'], 0)}%",
                  f"scenario migliore · {_fmt(comb['prob_tutte'] - p0, 0, signed=True)} punti"),
                 ("Chiave principale", top["breve"],
                  f"da sola fino a {_fmt(top['prob_obiettivo'], 0)}%"),
                 ("Pace più favorevole", "lento" if lento_meglio else "veloce",
                  f"{_fmt(rit['prob'], 0)}% con {_fmt(rit['possessi'], 0)} possessi")], S, W),
          Spacer(1, 4),
          Paragraph("Le chiavi della partita", S["h3"])]
    for i, frase in enumerate(C.sintesi(lv, gc, nome_breve(nome_avv)), start=1):
        el.append(Paragraph(f"<b>{i}.</b> {_virgole(frase)}".replace(" → ", " · "), S["body"]))
    el.append(Paragraph(f"<b>Tutte insieme:</b> {_virgole(C.frase_combinata(comb))}.",
                        S["body"]))
    if min(g_avv, int(lega.set_index("squadra_id").loc[mia, "partite"])) < 8:
        el.append(Paragraph("<b>Attenzione</b> · Inizio stagione: con meno di 8 partite i valori sono avvicinati "
                            "alla media del campionato e le indicazioni vanno confermate.",
                            S["small"]))
    el.append(Spacer(1, 4))
    el += _consigli(ctx, avv, mia, rt, S, W)
    el.append(Paragraph(f"Le statistiche di {nome_mia} e di {nome_avv} tra le prime o le ultime tre del campionato, "
                        "con la media del campionato. Probabilità dal modello di previsione: sono associazioni "
                        "statistiche, non garanzie. Come leggerle lo decide lo staff.", S["small"]))

    # ---- dettaglio
    det = [Paragraph("Le chiavi in dettaglio · Four Factors della partita", S["h2"])]
    rows = [["Fattore", "Lato", "Atteso", "Media", "Obiettivo", "Situazione", "Prob.",
             "Guadagno"]]
    for _, x in lv.iterrows():
        rows.append([x["fattore"], x["lato"], C.leggibile(x, "atteso"), C.leggibile(x, "media"),
                     C.leggibile(x, "obiettivo"), x["situazione"],
                     f"{_fmt(x['prob_obiettivo'], 0)}%", f"{_fmt(x['guadagno'], 1, signed=True)}"])
    det.append(_table(rows, [42 * mm, 16 * mm] + [21 * mm] * 3 + [25 * mm] + [(W - 146 * mm) / 2]
                      * 2, align_left=(1, 5)))
    det.append(Paragraph("Palle perse, rimbalzi offensivi e liberi: numero a partita sui possessi "
                         "e sui tiri attesi nella partita. Il tiro è la percentuale dal campo con "
                         "le triple che valgono 1,5.", S["small"]))
    for _, x in lv.iterrows():
        det.append(Paragraph(f"• {_virgole(C.frase_leva(x, nome_breve(nome_avv)))}", S["small"]))
    det.append(Paragraph(f"Pace: con {_fmt(lento['possessi'], 0)} possessi "
                         f"{_fmt(lento['prob'], 0)}%, con {_fmt(veloce['possessi'], 0)} possessi "
                         f"{_fmt(veloce['prob'], 0)}%.", S["small"]))

    blocchi = []
    for sid, nome, propria in ((avv, nome_breve(nome_avv), False), (mia, nome_breve(nome_mia), True)):
        qp = C.quando_perdono(ctx.bs, sid, bt)
        t = C.testi_quando(qp, nome, propria)
        corpo = [Paragraph(t["titolo"], S["h3"])]
        if qp.empty:
            corpo.append(Paragraph("Servono almeno 3 vittorie e 3 sconfitte (o 3 partite sopra e 3 "
                                   "sotto il previsto).", S["small"]))
        else:
            rr = [["Voce", t["buona_breve"], t["cattiva_breve"]]]
            for x in qp.head(5).itertuples():
                d = 2 if x.colonna in ("ft_rate", "opp_ft_rate") else 1
                rr.append([x.voce, _fmt(x.vittorie, d), _fmt(x.sconfitte, d)])
            corpo.append(_table(rr, [W / 2 - 40 * mm, 17 * mm, 17 * mm]))
            if t["previsto"]:
                corpo.append(Paragraph(f"{int(qp['vinte'].iloc[0])} partite sopra e "
                                       f"{int(qp['perse'].iloc[0])} sotto il margine previsto "
                                       "(tiene conto della forza dell'avversario).", S["small"]))
        blocchi.append(corpo)
    tq = Table([blocchi], colWidths=[W / 2, W / 2])
    tq.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    det.append(tq)

    for sid, avversario in ((avv, True), (mia, False)):
        g = gc if avversario else chiave_giocatori(mia, False)
        nome = nome_avv if avversario else nome_mia
        det.append(Paragraph(
            f"Giocatori chiave di {nome} · " + (
                "quando restano sotto il target" if avversario else "quando vanno sopra il "
                                                                   "target"), S["h3"]))
        if g.empty:
            det.append(Paragraph("Nessun giocatore con un effetto marcato (servono almeno 4 "
                                 "partite sotto e 4 sopra il target).", S["small"]))
            continue
        rows = [["Giocatore", "Target", "Sotto/sopra", "Scarto sotto", "Scarto sopra",
                 "Probabilità", "Senza di lui"]]
        for x in g.head(5).itertuples():
            senza = f"{_fmt(x.scarto_assente, 1, signed=True)} ({int(x.partite_assente)})" \
                if pd.notna(x.scarto_assente) else "–"
            rows.append([x.giocatore, f"{'meno di ' if avversario else 'almeno '}"
                                      f"{_fmt(x.soglia, 0)} {x.statistica}",
                         f"{x.partite_sotto}/{x.partite_sopra}",
                         _fmt(x.scarto_sotto, 1, signed=True), _fmt(x.scarto_sopra, 1, signed=True),
                         f"{_fmt(x.prob_scenario, 0)}%", senza])
        det.append(_table(rows, [42 * mm, 34 * mm] + [(W - 76 * mm) / 5] * 5, align_left=(1,)))
    det.append(Paragraph("Scarto: punti in più o in meno rispetto al margine previsto prima della "
                         "partita. Senza di lui: scarto medio nelle partite in cui non ha giocato "
                         "(tra parentesi quante).", S["small"]))
    return el, det


def _virgole(testo: str) -> str:
    return re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", r"\1,\2", str(testo))


def _approfondimenti(ctx: Contesto, sid: int, prossima, S, W) -> list:
    """Rotazioni, quintetti per taglia, momenti della partita, riposo e trasferta."""
    el = []
    nomi = ctx.nomi_giocatori
    rot = ctx.rotazioni
    sq = rot["squadre"]
    if not sq.empty and sid in set(sq["squadra_id"]):
        s = sq.set_index("squadra_id").loc[sid]
        gi = rot["giocatori"]
        gi = gi[gi["squadra_id"] == sid].sort_values("secondi", ascending=False).head(10)
        rows = [["Giocatore", "Minuti", "% da titolare", "Entra al minuto", "% negli ultimi 5'"]]
        for x in gi.itertuples():
            rows.append([nomi.get(x.giocatore_id, x.giocatore_id), _fmt(x.minuti_pg),
                         f"{_fmt(x.quota_titolare, 0)}%", _fmt(x.minuto_ingresso),
                         f"{_fmt(x.quota_finale, 0)}%"])
        base = ", ".join(nomi.get(g, g) for g in str(s["quintetto"]).split(","))
        el += [Paragraph("Rotazioni", S["h2"]),
               Paragraph(f"Primo cambio al minuto {_fmt(s['minuto_primo_cambio'])} (mediana) · "
                         f"{_fmt(s['giocatori_rotazione'])} giocatori con almeno 5' · quintetto "
                         f"base ({_fmt(s['quota_quintetto_base'], 0)}% delle partite): {base}.",
                         S["body"]),
               _table(rows, [60 * mm] + [(W - 60 * mm) / 4] * 4)]
    tg = ctx.taglie
    if tg is not None and not tg.empty and sid in set(tg["squadra_id"]):
        t = tg[tg["squadra_id"] == sid]
        rows = [["Quintetto", "% minuti", "Altezza media", "ORtg", "DRtg", "Net rating"]]
        for x in t.itertuples():
            rows.append([str(x.taglia), f"{_fmt(x.quota_minuti, 0)}%", f"{_fmt(x.altezza, 0)} cm",
                         _fmt(x.ortg), _fmt(x.drtg), _fmt(x.net_rtg, signed=True)])
        el += [Paragraph("Quintetti alti e bassi", S["h2"]),
               _table(rows, [40 * mm] + [(W - 40 * mm) / 5] * 5)]
    m = ctx.momenti
    if m is not None and not m.empty and sid in set(m["squadra_id"]):
        rows = [["Momento", "Fatti", "Subiti", "Differenza", "Posizione"]]
        for x in m[m["squadra_id"] == sid].itertuples():
            rows.append([x.etichetta, _fmt(x.fatti_pg), _fmt(x.subiti_pg),
                         _fmt(x.diff_pg, signed=True), f"{x.posizione}° su {x.squadre}"])
        el += [Paragraph("Momenti della partita · punti a partita", S["h2"]),
               _table(rows, [60 * mm] + [(W - 60 * mm) / 4] * 4)]
    if prossima:
        cal = ctx.calendario_fisico
        if cal is not None and not cal.empty:
            casa = cal[cal["casa"] == 1].groupby("squadra_id")["citta_squadra"].agg(
                lambda v: v.value_counts().index[0] if v.notna().any() else None)
            righe = []
            for tid in (prossima["casa_id"], prossima["ospite_id"]):
                info = X.prossima_trasferta(cal[cal["squadra_id"] == tid]["data"].max(),
                                            prossima["data"], casa.get(prossima["casa_id"]),
                                            casa.get(tid), tid == prossima["casa_id"])
                nome = ctx.nomi_squadre.get(tid, str(tid))
                riposo, km = info["giorni_riposo"], info["km"]
                voci = ([f"{riposo} giorni di riposo"] if riposo is not None else []) + (
                    [f"trasferta di circa {_fmt(km, 0)} km"]
                    if tid != prossima["casa_id"] and km is not None and not pd.isna(km) else [])
                if voci:                     # senza partite giocate o senza città note non c'è niente da dire
                    righe.append(f"{nome}: " + ", ".join(voci))
            if righe:
                el += [Paragraph("Riposo e trasferta per la prossima partita", S["h2"]),
                       Paragraph(" · ".join(righe) + ".", S["body"])]
    return el


def avanzate_giocatori_pdf(ctx, squadra_id: int, S, W, n: int = 10) -> list:
    """Le statistiche avanzate dei giocatori più utilizzati (dopo il tabellino classico)."""
    el = []
    try:                                    # statistiche avanzate dei giocatori più utilizzati
        from . import avanzate as AV
        av = AV.tabella_squadra(ctx, squadra_id, n)
    except Exception:  # noqa: BLE001
        av = pd.DataFrame()
    if not av.empty:
        oo = ctx.on_off.set_index(["squadra_id", "giocatore_id"])["on_off"] if not ctx.on_off.empty else None
        head2 = ["Giocatore", "Min", "Saldo", "On-Off", "Azioni %", "Tiro reale %", "Tiro eff. %", "Assist %",
                 "Perse/100", "Rimb. %", "Impatto"]
        rows2 = [head2]
        for p in av.itertuples():
            onoff = oo.get((squadra_id, p.giocatore_id)) if oo is not None else None
            rows2.append([p.giocatore, _fmt(p.minuti_pg), _fmt(p.net_on, signed=True), _fmt(onoff, signed=True),
                          _fmt(p.usg_pct), _fmt(p.ts_pct), _fmt(p.efg_pct), _fmt(p.ast_pct), _fmt(p.to_ratio),
                          _fmt(p.trb_pct), _fmt(p.pie)])
        w2 = larghezze(rows2, W, prima=38 * mm)          # intestazioni lunghe in inglese senza sovrapporsi
        el += [KeepTogether([Paragraph("Giocatori · statistiche avanzate", S["h2"]),
               Paragraph("Saldo: punti di margine della squadra ogni 100 possessi con il giocatore in campo. Azioni: "
                         "quota dei tiri, liberi e palle perse della squadra che passa da lui (USG%). Tiro reale: "
                         "resa di ogni tiro, liberi compresi (TS%); tiro effettivo: dal campo, con più peso ai tiri "
                         "da tre (eFG%). Assist: quota dei canestri dei compagni che assiste. Perse: palle perse "
                         "ogni 100 azioni. Rimbalzi: quota di quelli disponibili. Impatto: la sua parte di tutto "
                         "ciò che accade nelle partite che gioca (PIE).", S["small"]),
               Spacer(1, 3), _table(rows2, w2)])]

    return el


def fasi_tiro_pdf(ctx, sid: int, camp: str, S, W, nome: str = "", propria: bool = False) -> list:
    """Il tiro nelle fasi dell'azione: grafico (quota e punti per tiro rispetto al campionato),
    letture e tabella con i tiri concessi."""
    from . import fasi_tiro as FT
    t = FT.tabella(ctx, sid, camp)
    if t.empty:
        return []
    el = [Paragraph("Il tiro nelle fasi dell'azione · rispetto al campionato", S["h2"]),
          Paragraph("Ogni barra è la distanza della squadra dalla media del campionato (linea scura): verso destra "
                    "più della media, verso sinistra meno. Quota dei tiri in punti percentuali; punti per tiro in blu "
                    "se sopra la media, in arancio se sotto. Accanto, il valore della squadra e la media.", S["small"]), Spacer(1, 3),
          FT.grafico_pdf(t, W), Spacer(1, 3)]
    for v in FT.frasi(t, nome or "la squadra", propria):
        el.append(Paragraph(f"• {v}.", S["body"]))
    rows = [["Fase", "Tiri a part.", "Quota", "Media", "Punti/tiro", "Media", "Conc. quota", "Conc. punti/tiro"]]
    for r in t.itertuples():
        rows.append([f"{r.nome} · {r.sotto.split(',')[0]}", _fmt(r.tiri_pg), _fmt(r.quota, 0) + "%", _fmt(r.lega_quota, 0) + "%",
                     _fmt(r.punti_tiro, 2), _fmt(r.lega_punti_tiro, 2),
                     _fmt(r.conc_quota, 0) + "%" if pd.notna(r.conc_quota) else "–",
                     _fmt(r.conc_punti_tiro, 2) if pd.notna(r.conc_punti_tiro) else "–"])
    el += [Spacer(1, 3), _table(rows, [48 * mm] + [(W - 48 * mm - 24 * mm) / 6] * 6 + [24 * mm]),
           Paragraph("Secondi dall'inizio del possesso stimati dalla cronaca, tolta la rimessa dopo un canestro; "
                     "tiri oltre i 24 secondi stimati esclusi (il cronometro dei 24 secondi non è "
                     "registrato): valori stimati, il confronto con il campionato è la lettura più solida.", S["small"])]
    return [KeepTogether(el)]


def slug(nome: str) -> str:
    import unicodedata
    ascii_ = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_.lower()).strip("_")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Report di scouting in PDF")
    ap.add_argument("squadra", nargs="?", help="nome (anche parziale) della squadra")
    ap.add_argument("--tutte", action="store_true", help="un PDF per ogni squadra")
    ap.add_argument("--out", default=str(config.REPORTS_DIR / "pdf"))
    args = ap.parse_args(argv)
    ctx = open_readonly()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.tutte:
        teams = ctx.bs[["squadra_id", "squadra"]].drop_duplicates().values.tolist()
    else:
        teams = scouting.find_team(ctx.conn, args.squadra or "")
        if len(teams) != 1:
            print("Squadre trovate:", ", ".join(n for _, n in teams) or "nessuna")
            return 1
    for sid, nome in teams:
        path = out / f"scouting_{slug(nome)}.pdf"
        path.write_bytes(build_pdf(ctx, int(sid)))
        print("Scritto", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ------------------------------------------------------------------ report di sintesi (2 pagine)

@genere.report
def build_sintesi(ctx: Contesto, squadra_id: int, mia: int | None = None,
                  personalizza: dict | None = None) -> bytes:
    """Lo scouting essenziale in due pagine: la squadra in una pagina (come l'apertura del report
    completo), poi giocatori da tenere d'occhio con gli obiettivi, statistiche di base e margini."""
    from . import grafici_pdf as GR
    from . import impatto as I
    from . import sintesi as SI
    from . import statistiche_base as SB
    _fonts()
    S = _styles()
    r = scouting.build_report(ctx.conn, squadra_id, ctx.stagione)
    camp = ctx.profile.set_index("squadra_id").loc[squadra_id, "campionato_id"]
    buf = io.BytesIO()
    W = A4[0] - 24 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm,
                            title=f"Scouting in sintesi {r.squadra}", author=config.BRAND)
    prossima = ctx.next_game(squadra_id)
    el = [_header(r, prossima, S, W, config.STAGIONI.get(ctx.stagione, ctx.stagione)), Spacer(1, 6)]
    libera = A4[1] - 26 * mm - sum(x.wrap(W, A4[1])[1] for x in el) - 2
    sint = SI.squadra(ctx, squadra_id, mia, r)
    el.append(KeepInFrame(W, libera, _sintesi(sint, r, S, W), mode="shrink"))
    confronto = confronto_pdf(ctx, squadra_id, S, W, dove=sint.get("dove"))
    if confronto:
        el += [PageBreak(), KeepInFrame(W, A4[1] - 30 * mm, confronto, mode="shrink")]
    # pagina 2: i giocatori e i numeri essenziali, sempre in una pagina
    try:
        obiettivi = I.obiettivi(ctx, squadra_id)
    except Exception:  # noqa: BLE001
        obiettivi = []
    p2 = _obiettivi_singoli(obiettivi, S, W) + SB.pdf_giocatori(ctx, squadra_id, S, W, n=9) \
        + SB.pdf_squadra(ctx, squadra_id, camp, S, W)
    bs = ctx.bs[ctx.bs["squadra_id"] == squadra_id].sort_values(["data", "partita_id"]).tail(10)
    if not bs.empty:
        marg = [(f"G{int(x.giornata)} {nome_breve(x.avversario)[:9]}", int(x.punti - x.punti_subiti))
                for x in bs.itertuples()]
        p2 += [Paragraph(f"Il margine delle ultime {len(marg)} partite", S["h2"]), GR.margini(marg, W, 30 * mm)]
    el += [PageBreak(), KeepInFrame(W, A4[1] - 30 * mm, p2, mode="shrink")]
    footer = ST.piede(f"Scouting in sintesi · {r.squadra}")
    from . import personalizza as PZ
    doc.build(PZ.applica(el, personalizza, S, W), onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
