"""Report individuale di sviluppo, da consegnare (o inoltrare) al singolo giocatore.

Prima pagina nello stile dei report: chi è e i suoi numeri, il profilo rispetto ai giocatori dello
stesso ruolo del campionato (sei barre e il valore di impatto), dove si distingue dal ruolo, come segna e
le ultime partite. Poi il confronto con i pari ruolo, partita per partita, le statistiche avanzate e
tutte le statistiche per categoria.

Il tono è rivolto al giocatore: niente confronti con i compagni, solo con il ruolo."""

import io
from datetime import date

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    KeepInFrame,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import config, genere, lingua
from . import confronto as CF
from . import figurine as FG
from . import pdf_stile as ST
from . import profilo as PF
from . import sviluppo as SV
from .report_pdf import _carta, _esc, _fmt, _fonts, _styles, _table

NAVY, BLU, ROSSO, ARANCIO = ST.NAVY, ST.BLU, ST.ROSSO, ST.ARANCIO
INK, GRIGIO, SEGMENTO = ST.INK, ST.GRIGIO, ST.SEGMENTO
BORDO = colors.HexColor("#e3e0d4")


class Barre(Flowable):
    """Profilo rispetto al ruolo: una barra per dimensione (percentile 0-100)."""

    def __init__(self, larghezza, barre: dict, riga=7.2 * mm):
        super().__init__()
        self.w, self.barre, self.riga = larghezza, barre, riga
        self.h = riga * len(barre)

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c, et = self.canv, 34 * mm
        bw = self.w - et - 12 * mm
        for i, (k, v) in enumerate(self.barre.items()):
            y = self.h - (i + 1) * self.riga + 2.2 * mm
            c.setFillColor(INK)
            c.setFont("Sans-Semi", 8)
            c.drawString(0, y, lingua.t(k).upper())
            c.setFillColor(SEGMENTO)
            c.roundRect(et, y - 0.2 * mm, bw, 2.6 * mm, 1.3 * mm, stroke=0, fill=1)
            ok = v is not None and not pd.isna(v)
            if ok:
                tinta = BLU if v >= 70 else (ROSSO if v < 35 else colors.HexColor("#b9b5a8"))
                c.setFillColor(tinta)
                c.roundRect(et, y - 0.2 * mm, max(2.6 * mm, bw * v / 100), 2.6 * mm, 1.3 * mm, stroke=0, fill=1)
            c.setFillColor(GRIGIO)                     # tacca della mediana del ruolo
            c.rect(et + bw / 2 - 0.3, y - 1 * mm, 0.6, 4.2 * mm, stroke=0, fill=1)
            c.setFillColor(INK)
            c.setFont("Serif", 11)
            c.drawRightString(self.w, y - 0.3 * mm, str(int(round(v))) if ok else "–")


class Posizione(Flowable):
    """Barra della posizione nel campionato (0-100, tacca a metà): blu nel 30% più alto, arancione nel 30% più
    basso (per le voci in cui conta il verso), grigia per le altre."""

    def __init__(self, larghezza, pct, verso: int, altezza=3.2 * mm):
        super().__init__()
        self.w, self.pct, self.verso, self.h = larghezza, pct, verso, altezza

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c, y, sp = self.canv, 0.4 * mm, 2.4 * mm
        c.setFillColor(SEGMENTO)
        c.roundRect(0, y, self.w, sp, sp / 2, stroke=0, fill=1)
        if self.pct is not None:
            neutro = colors.HexColor("#b9b5a8")
            tinta = neutro if self.verso == 0 else BLU if self.pct >= 70 else ROSSO if self.pct < 30 else neutro
            c.setFillColor(tinta)
            c.roundRect(0, y, max(sp, self.w * self.pct / 100), sp, sp / 2, stroke=0, fill=1)
        c.setFillColor(GRIGIO)
        c.rect(self.w / 2 - 0.3, y - 0.6 * mm, 0.6, sp + 1.2 * mm, stroke=0, fill=1)


def _alla_pari(a: list, b: list | None, w: float) -> list:
    """Due riquadri affiancati alti uguali: al contenuto più corto si aggiunge lo spazio che manca."""
    ca = _carta(a, w, pad=8)
    if b is None:
        return [ca, ""]
    cb = _carta(b, w, pad=8)
    ha, hb = ca.wrap(w, 5000)[1], cb.wrap(w, 5000)[1]
    if abs(ha - hb) > 0.5:
        if ha < hb:
            ca = _carta([*a, Spacer(1, hb - ha)], w, pad=8)
        else:
            cb = _carta([*b, Spacer(1, ha - hb)], w, pad=8)
    return [ca, cb]


def pagina_avanzate(ctx, sid: int, gid: str, S, W, nome: str, squadra: str, stagione: str) -> list:
    """Le statistiche avanzate in cinque famiglie su due colonne, con la posizione nel campionato e una
    lettura in parole; sotto, la squadra con lui in campo e senza. Lista vuota se il giocatore non ha dati."""
    from . import avanzate as AV
    sch = AV.scheda(ctx, sid, gid)
    if sch is None:
        return []
    tit = lambda t, c=NAVY: Paragraph(t, ParagraphStyle(  # noqa: E731
        "ra_t", parent=S["h3"], fontSize=10, leading=12, textColor=c, spaceBefore=0, spaceAfter=1))
    piccolo = ParagraphStyle("ra_s", parent=S["small"], fontSize=7, leading=8.8)
    nome_v = ParagraphStyle("ra_n", parent=S["body"], fontSize=8.5, leading=10)
    valore = ParagraphStyle("ra_v", parent=S["kpi_v"], fontSize=12, leading=13, alignment=0)
    liv = ParagraphStyle("ra_l", parent=S["body"], fontSize=7, leading=8.6)
    el = [ST.Intestazione(W, 12 * mm, 12 * mm, f"Statistiche avanzate · stagione {stagione}", nome,
                          meta=squadra, marchio=config.BRAND, grande=False), Spacer(1, 4)]
    sp = 6                                               # spazio tra le due colonne
    wc = (W - 4 - sp) / 2                                # larghezza di un riquadro
    wi = wc - 16                                         # larghezza utile dentro il riquadro
    guida = (f"Ogni barra dice quanti dei {sch['confronto']} giocatori del campionato con minuti sufficienti "
             "hanno un valore più basso del suo in quella voce (tacca = metà del gruppo). Blu: nel 30% più alto. "
             "Arancione: nel 30% più basso. Grigio: in mezzo, o voce che descrive il modo di giocare. Accanto, "
             "la quota di giocatori del campionato che ha davanti e la posizione tra i compagni di squadra.")
    if sch["pochi_dati"]:
        guida += " Ha giocato poco: valori da confermare."
    # primo riquadro: le voci da guardare e come si leggono le barre
    primo = []
    if sch["forti"] or sch["deboli"]:
        primo.append(tit("Statistiche a cui prestare attenzione"))
        for x in sch["forti"] + sch["deboli"]:
            primo.append(Paragraph('<b>•</b>&nbsp;&nbsp;' + _esc(x[:1].upper() + x[1:]), nome_v))
        primo.append(Spacer(1, 6))
    note = ("Rating con lui in campo: dalla cronaca, solo partite con i quintetti verificati. Pace: "
            "possessi ogni 40 minuti (campionati FIBA). PIE: la parte del giocatore su punti, canestri, "
            "rimbalzi, assist, recuperi, stoppate, errori al tiro, falli e palle perse delle due squadre "
            "nelle partite giocate. Le percentuali di rimbalzo e di assist tengono conto dei minuti "
            "in campo.")
    primo += [tit("Come si legge"), Paragraph(guida, piccolo), Spacer(1, 3), Paragraph(note, piccolo)]
    wd = round(0.42 * wi)                                # a destra: valore, barra e lettura
    cw = [wi - wd, wd]
    wv = 42                                              # larghezza del valore
    riquadri = [primo]
    for g in sch["gruppi"]:
        rows = []
        for r in g["righe"]:
            # la frase in parole sulle voci estreme è già in «Statistiche a cui prestare attenzione»
            pct = "" if r["pct"] is None else f" · davanti al {int(round(r['pct']))}%"
            if r["verso"] == 0 and r["pct"] is not None:
                pct = f" · più alto del {int(round(r['pct']))}%"
            lettura = f"<b>{_esc(r['livello'].capitalize())}</b>{pct}" if r["livello"] else "dato non disponibile"
            if r.get("in_squadra"):
                lettura += f" · <b>{r['in_squadra']['testo']}</b> in squadra"
            misura = Table([[Paragraph(_esc(r["testo"]), valore), Posizione(wd - wv, r["pct"], r["verso"])]],
                           colWidths=[wv, wd - wv])
            misura.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                        ("RIGHTPADDING", (0, 0), (0, 0), 5), ("RIGHTPADDING", (1, 0), (1, 0), 0),
                                        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
            rows.append([[Paragraph(f"<b>{_esc(r['nome'])}</b> <font color=\"#6f6d66\" size=\"6.5\">{r['sigla']}</font>",
                                    nome_v), Paragraph(_esc(r["cosa"]), piccolo)],
                         [misura, Paragraph(lettura, liv)]])
        t = Table(rows, colWidths=cw)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (0, -1), 8), ("RIGHTPADDING", (1, 0), (1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                               ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDO)]))
        riquadri.append([tit(g["titolo"]), Paragraph(_esc(g["sotto"].capitalize()), piccolo), Spacer(1, 2), t])
    righe = [_alla_pari(riquadri[k], riquadri[k + 1] if k + 1 < len(riquadri) else None, wc)
             for k in range(0, len(riquadri), 2)]
    griglia = Table(righe, colWidths=[wc + sp, wc])
    griglia.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (0, -1), sp), ("RIGHTPADDING", (1, 0), (1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    el.append(griglia)
    el += _con_senza_pdf(sch, W, tit, piccolo, nome_v)
    return el


def _con_senza_pdf(sch: dict, W, tit, piccolo, nome_v) -> list:
    """La squadra con lui in campo e senza di lui: il confronto che non dipende dalla forza della squadra."""
    cs = sch.get("con_senza")
    if not cs:
        return []
    cella = ParagraphStyle("cs_c", parent=nome_v, alignment=2)
    rows = [[Paragraph("<b>La squadra…</b>", piccolo), Paragraph("<b>con lui</b>", ParagraphStyle("h", parent=piccolo, alignment=2)),
             Paragraph("<b>senza di lui</b>", ParagraphStyle("h2", parent=piccolo, alignment=2)),
             Paragraph("<b>differenza</b>", ParagraphStyle("h3", parent=piccolo, alignment=2))]]
    for r in cs["righe"]:
        colore = "#2a78d6" if r["meglio"] is True else "#d95926" if r["meglio"] is False else "#6f6d66"
        rows.append([Paragraph(f"{_esc(r['nome'])} <font color=\"#6f6d66\" size=\"6.5\">{r['sigla']}</font>", nome_v),
                     Paragraph(_esc(r["testo_con"]), cella), Paragraph(_esc(r["testo_senza"]), cella),
                     Paragraph(f'<font color="{colore}"><b>{_esc(r["testo_diff"])}</b></font>', cella)])
    cw = [W - 4 - 16 - 3 * 30 * mm, 30 * mm, 30 * mm, 30 * mm]
    t = Table(rows, colWidths=cw)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 0.6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6), ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDO)]))
    sotto = ("Le stesse misure della squadra quando è in campo e quando è in panchina: un confronto dentro la "
             "sua squadra, che non dipende da quanto è forte o debole la squadra in classifica. "
             "Blu: con lui la squadra va meglio. Rosso: va peggio.")
    if cs["pct_net"] is not None:
        sotto += (f" Il suo saldo con/senza è migliore di quello del {int(round(cs['pct_net']))}% dei giocatori "
                  "del campionato.")
    if cs["pochi_senza"]:
        sotto += " Gioca quasi sempre: pochi minuti senza di lui per un confronto affidabile."
    return [_carta([tit("Con lui in campo e senza di lui"), Paragraph(_esc(sotto), piccolo), Spacer(1, 2), t],
                   W - 4, pad=8)]


def _breve(nome: str) -> str:
    """Città della squadra per le etichette del grafico ("Ruvo di Puglia", "Cento")."""
    from .nomi import nome_breve
    return nome_breve(nome)


# i testi delle schede sono scritti per lo staff ("con lui in campo"): nel report al giocatore
# si passa al "tu"
TU = [("Con lui in campo", "Con te in campo"), ("con lui in campo", "con te in campo"),
      ("senza di lui", "senza di te"), ("Senza di lui", "Senza di te"), ("le sue partite", "le tue partite"),
      ("Le sue partite", "Le tue partite"), ("la sua squadra", "la squadra"), ("La sua squadra", "La squadra"),
      ("la sua media", "la tua media"), ("sua media", "tua media"), ("quando è fuori", "quando sei fuori"),
      ("quando è in campo", "quando sei in campo"), ("ha segnato tra", "hai segnato tra"),
      ("Quando chiude più azioni rende", "Quando chiudi più azioni rendi"),
      ("quando chiude più azioni e quando ne chiude meno", "quando chiudi più azioni e quando ne chiudi meno"),
      ("Quando chiude più azioni la resa", "Quando chiudi più azioni la resa")]


def _maiuscola(testo: str) -> str:
    return testo[:1].upper() + testo[1:]


def tu(testo) -> str:
    """Il testo rivolto al giocatore («le tue partite»); in inglese resta com'è, così si traduce dal catalogo."""
    s = str(testo)
    if lingua.inglese():
        return s
    for a, b in TU:
        s = s.replace(a, b)
    return s


def game_log(ctx, gid: str, sid: int) -> pd.DataFrame:
    bg = ctx.bg
    log = bg[(bg["giocatore_id"] == gid) & (bg["squadra_id"] == sid)].sort_values(["data", "giornata"]).copy()
    log["avv_breve"] = log["avversario"].map(_breve)
    return log


def scheda(ctx, sid: int, gid: str, foto: bool = True) -> dict | None:
    """La scheda di sviluppo del giocatore (come nella pagina Sviluppo)."""
    for g in SV.squadra(ctx, sid, foto=foto):
        if g["giocatore_id"] == gid:
            return g
    return None


@genere.report
def build(ctx, sid: int, gid: str, hist: pd.DataFrame | None = None, foto: bool = True,
          g: dict | None = None) -> bytes:
    """Report individuale: la prima pagina con chi è, il profilo, dove si distingue, come segna e le ultime
    partite; poi i grafici, partita per partita e le statistiche (g: la scheda di sviluppo, se già calcolata)."""
    _fonts()
    S = _styles()
    g = g if g is not None else scheda(ctx, sid, gid, foto=foto)
    if g is None:
        raise ValueError("giocatore senza minuti sufficienti per il report")
    nome = FG.maiuscole(g["nome"])
    squadra = ctx.nomi_squadre.get(sid, str(sid))
    stagione = config.STAGIONI.get(ctx.stagione, ctx.stagione)
    oggi = date.today().strftime("%d/%m/%Y")
    W = A4[0] - 24 * mm
    HW = W / 2 - 3                      # mezza colonna (le carte affiancate)
    tit = lambda t, c=NAVY: Paragraph(t, ParagraphStyle(  # noqa: E731
        "rg_t", parent=S["h3"], fontSize=10, leading=12, textColor=c, spaceBefore=0, spaceAfter=3))
    piccolo = ParagraphStyle("rg_s", parent=S["small"], fontSize=7, leading=8.8)

    def affianca(sx, dx, sp=6):
        t = Table([[sx, dx]], colWidths=[W / 2, W / 2])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (0, 0), 3), ("LEFTPADDING", (1, 0), (1, 0), 3),
                               ("RIGHTPADDING", (1, 0), (1, 0), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), sp)]))
        return t

    testata = ST.Intestazione(W, 12 * mm, 12 * mm, f"Report individuale · stagione {stagione}", nome,
                              meta=f"{squadra} · aggiornato al {oggi}", marchio=config.BRAND, grande=False)
    el = []

    # ---------------------------------------------------------------- chi è | profilo rispetto al ruolo
    meta = [x for x in (g.get("ruolo"), f"{g['altezza']} cm" if g.get("altezza") else None,
                        f"{g['eta']} anni" if g.get("eta") else None, g.get("nazionalita"),
                        f"{g['partite']} partite") if x]
    kv = ParagraphStyle("rg_kv", parent=S["kpi_v"], fontSize=14, leading=15)
    lw = HW - 18 - 25 * mm
    numeri = Table([[Paragraph(k.upper(), S["kpi_l"]) for k, _ in g["numeri"]],
                    [Paragraph(v, kv) for _, v in g["numeri"]]],
                   colWidths=[lw / max(1, len(g["numeri"]))] * len(g["numeri"]), hAlign="LEFT")
    numeri.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    an = g.get("andamento")
    righe = [Paragraph(_esc(" · ".join(map(str, meta))), piccolo), Spacer(1, 3), numeri, Spacer(1, 3),
             Paragraph(_esc(g["tiro"]), piccolo)]
    if an:
        (pu, pm), (mi, mm_) = an["punti"], an["minuti"]
        righe.append(Paragraph(f"Ultime {an['ultime']}: {_fmt(pu)} punti in {_fmt(mi)}' (stagione {_fmt(pm)} in "
                               f"{_fmt(mm_)}') · <b>{_esc(an['tendenza'])}</b>", piccolo))
    testa = Table([[ST.FotoMaglia(g.get("foto"), nome, g.get("maglia"), w=22 * mm, h=28 * mm), righe]],
                  colWidths=[25 * mm, lw])
    testa.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    chi = _carta([tit("Chi sei in campo"), testa], HW, bordo=ARANCIO, pad=8)

    p = CF.scheda(hist, gid, ctx.stagione) if hist is not None else None
    if p is not None:
        barre = {etichetta: p["dimensioni"].get(chiave) for chiave, etichetta in FG.BARRE}
        imp = barre.get("Impatto")
        ruolo = FG.PLURALE_RUOLO.get(p["ruolo"], p["ruolo"].lower())
        imp_txt = "–" if imp is None or pd.isna(imp) else str(int(round(imp)))
        profilo = [tit(f'{lingua.t("Il tuo profilo").upper()} · '
                       f'<font color="#ff7a1a">{lingua.t("Impatto").upper()} {imp_txt}</font>'),
                   Paragraph(lingua.t(f"Confronto con {p['pool']} {ruolo} di {p['scala']}") + ": "
                             + lingua.t("percentuale di giocatori del ruolo che fanno meno di te (tacca = metà del gruppo).")
                             + (" " + lingua.t("Pochi minuti: valori da confermare.") if p.get("pochi_dati") else ""),
                             piccolo),
                   Spacer(1, 3), Barre(HW - 18, barre, riga=5.4 * mm)]
    else:
        profilo = [tit("Il tuo profilo"), Paragraph("Confronto con il ruolo non disponibile.", piccolo)]
    el.append(affianca(chi, _carta(profilo, HW, bordo=NAVY, pad=8)))

    # ---------------------------------------------------------------- dove ti distingui | come segni
    prof, in_prima = None, False
    try:
        from . import profilo as P
        from . import profilo_pdf as PP
        prof = P.profilo(ctx, sid, gid)
        carte = PP.carte_gioco(prof, S, W)
        el += carte
        in_prima = bool(carte)
    except Exception:  # noqa: BLE001  (il report esce comunque con le altre sezioni)
        prof = None

    # ---------------------------------------------------------------- le ultime partite
    log = game_log(ctx, gid, sid)
    if not log.empty:
        ultime = log.tail(6).iloc[::-1]
        rows = [["G.", "Data", "Avversario", "", "Min", "Pt", "2P", "3P", "TL", "Rimb", "Ass", "Perse", "Val"]]
        for r in ultime.itertuples():
            data = pd.Timestamp(str(r.data)[:10]).strftime("%d/%m") if pd.notna(r.data) else "–"
            rows.append([str(int(r.giornata)), data, Paragraph(_esc(r.avversario), S["cell"]),
                         PF.sigla_campo(r.casa), _fmt(r.minuti, 0), str(int(r.punti)),
                         f"{int(r.t2m)}/{int(r.t2a)}", f"{int(r.t3m)}/{int(r.t3a)}", f"{int(r.tlm)}/{int(r.tla)}",
                         str(int(r.rimb_tot)), str(int(r.assist)), str(int(r.perse)), str(int(r.valutazione))])
        m = log.mean(numeric_only=True)                       # la media della stagione, come la Lega
        d1 = lambda v: f"{v:.1f}".replace(".", ",")  # noqa: E731
        rows.append(["", "", Paragraph(f"<b>Media stagione</b> ({len(log)} partite)", S["cell"]), "", d1(m["minuti"]),
                     d1(m["punti"]), f"{d1(m['t2m'])}/{d1(m['t2a'])}", f"{d1(m['t3m'])}/{d1(m['t3a'])}",
                     f"{d1(m['tlm'])}/{d1(m['tla'])}", d1(m["rimb_tot"]), d1(m["assist"]), d1(m["perse"]),
                     d1(m["valutazione"])])
        larg = [8 * mm, 11 * mm, 0, 6 * mm] + [10.5 * mm] * 9
        larg[2] = W - 20 - sum(larg)
        t_ult = _table(rows, larg, align_right_from=4, align_left=(2,))
        t_ult.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 0.7, NAVY), ("FONTNAME", (4, -1), (-1, -1), "Sans-Semi")]))
        ult = [tit(f"Le ultime {len(ultime)} partite e la media della stagione"), t_ult]
        el += [_carta(ult, W - 4, pad=8), Spacer(1, 4)]
    el.append(Paragraph("Rimbalzi, assist, recuperi e falli sono a partita; un'azione è un tiro, una coppia di liberi o "
                        "una palla persa; punti per tiro = punti per ogni tiro tentato, liberi compresi. I numeri si "
                        "aggiornano dopo ogni partita: rivedremo insieme i progressi nel prossimo report.", piccolo))

    # tutto su una pagina: se il contenuto è più lungo si riduce, non va a capo
    _, h_testa = testata.wrap(W, A4[1])
    spazio = A4[1] - 12 * mm - 14 * mm - 12 - h_testa
    corpo = KeepInFrame(W, spazio, el, mode="shrink")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Report individuale · {nome}", author=config.BRAND)

    pagina = ST.piede(f"Report individuale · {nome} · {squadra}")
    storia = [testata, corpo]
    try:                                    # il gioco in grafici e partita per partita
        from . import profilo_pdf as PP
        gioco, partite = PP.pagine(ctx, sid, gid, S, W, nome, squadra, stagione, tu, prof=prof, in_prima=in_prima)
    except Exception:  # noqa: BLE001  (il report esce comunque con le altre pagine)
        gioco, partite = [], []
    if gioco:
        storia += [PageBreak()] + gioco
    if partite:
        storia += [PageBreak()] + partite
    try:                                    # statistiche avanzate
        av = pagina_avanzate(ctx, sid, gid, S, W, nome, squadra, stagione)
    except Exception:  # noqa: BLE001  (il report esce comunque con la prima pagina)
        av = []
    if av:
        _, h2 = av[0].wrap(W, A4[1])
        storia += [PageBreak(), av[0], KeepInFrame(W, A4[1] - 12 * mm - 14 * mm - 12 - h2, av[1:], mode="shrink")]
    try:                                    # tutte le statistiche, per categoria (solo quelle disponibili)
        from . import profilo_pdf as PP
        tutte = PP.pagina_statistiche(ctx, sid, gid, S, W, nome, squadra, stagione)
    except Exception:  # noqa: BLE001
        tutte = []
    if tutte:
        storia += [PageBreak()] + tutte
    try:                                    # terza pagina (Serie A e femminile): mappa di tiro e tiro per tipo
        from . import azioni_report as AR
        tiro = AR.pdf_giocatore(ctx, sid, gid, S, W, nome, squadra, stagione)
    except Exception:  # noqa: BLE001
        tiro = []
    if tiro:
        storia += [PageBreak()] + tiro
    doc.build(storia, onFirstPage=pagina, onLaterPages=pagina)
    return buf.getvalue()


def nome_file(nome: str) -> str:
    from .report_pdf import slug
    return f"report_{slug(FG.maiuscole(nome))}.pdf"
