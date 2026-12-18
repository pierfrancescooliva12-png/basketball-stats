"""Le situazioni segnalate sul video nei report PDF, in forma da leggere al volo, per l'attacco e per la difesa:
- «Da notare»: la situazione più frequente e quelle che portano più e meno punti;
- «Le più usate»: barre con la quota di ogni situazione sul totale;
- «Uso ed efficacia»: ogni situazione è un punto, più a destra se usata più spesso, più in alto se porta più punti;
- la tabella con i numeri: situazioni, quota, punti, punti ogni 100, % al tiro, palle perse; poi le zone del tiro.

I dati si preparano con dati() (dizionario JSON, così il PDF si mette in cache) e si disegnano con flowables().
Solo numeri, senza confronti con medie che non abbiamo e senza istruzioni tattiche.
"""

import pandas as pd

from . import lingua
from . import situazioni as SI

POCHE = 5                  # sotto: dato indicativo
MAX_RIGHE = 8


def _righe(sit: pd.DataFrame, per: str, attacco: str) -> list[dict]:
    t = SI.riepilogo(sit, [per], attacco)
    tot = int(t["situazioni"].sum()) if not t.empty else 0
    return [{"nome": str(getattr(r, per)), "n": int(r.situazioni), "quota": round(100 * r.situazioni / tot) if tot else 0,
             "punti": int(r.punti), "p100": round(100 * float(r.punti_per_situazione)),
             "can": int(r.canestri), "tiri": int(r.tiri),
             "pct": round(100 * r.canestri / r.tiri) if r.tiri else None, "perse": int(r.perse)}
            for r in t.itertuples()][:MAX_RIGHE]


def dati(sit: pd.DataFrame, media_att: float | None = None, media_dif: float | None = None, nostri: bool = False) -> dict:
    """nostri=True: la squadra del report è la propria (noi in attacco = «il nostro attacco»); False: l'avversaria.
    media_att e media_dif restano per compatibilità: non si usano."""
    if sit is None or sit.empty:
        return {}
    blocchi = []
    for lato, titolo in (("noi", "Il nostro attacco" if nostri else "Il loro attacco"),
                         ("loro", "La nostra difesa · cosa concediamo" if nostri else "La loro difesa · cosa concedono")):
        azioni, schemi, zone = _righe(sit, "azione", lato), _righe(sit, "schema", lato), _righe(sit, "zona", lato)
        if azioni or schemi or zone:
            blocchi.append({"lato": lato, "titolo": titolo, "azioni": azioni, "schemi": schemi, "zone": zone})
    contate = sit[sit["attacco"].notna()]
    return {"n": int(len(contate)), "partite": int(contate["partita_id"].nunique()), "blocchi": blocchi,
            "staff": int((sit["fonte"] == "staff").sum())} if blocchi else {}


def frasi(d: dict, minimo: int = POCHE) -> list[str]:
    """Per attacco e difesa: la situazione più frequente e quelle che portano più e meno punti, solo con almeno
    POCHE situazioni."""
    out = []
    for b in d.get("blocchi", []):
        attacco = b["lato"] == "noi"
        lato = b["titolo"].split(" · ")[0]
        righe = [r for r in b["azioni"] + b["schemi"] if r["n"] >= minimo]
        if not righe:
            continue
        u = max(righe, key=lambda r: r["n"])
        if lingua.inglese():
            out += _frasi_en(lato, attacco, u, righe)
            continue
        conc = "" if attacco else " concessi"
        out.append(f"{lato}, la più frequente: {u['nome']} ({u['n']} situazioni, {u['quota']}% del totale, "
                   f"{u['punti']} punti{conc}" + (f", {u['pct']}% al tiro" if u["pct"] is not None else "") + ")")
        if len(righe) >= 2:
            alta, bassa = max(righe, key=lambda r: r["p100"]), min(righe, key=lambda r: r["p100"])
            if alta["p100"] != bassa["p100"]:
                cosa = "punti" if attacco else "punti concessi"
                out.append(f"{lato}, più {cosa} per situazione: {alta['nome']} ({alta['punti']} {cosa} in {alta['n']} "
                           f"situazioni, {alta['p100']} ogni 100); meno: {bassa['nome']} ({bassa['punti']} in "
                           f"{bassa['n']}, {bassa['p100']} ogni 100)")
    return out


_LATI_EN = {"Il nostro attacco": "Our offense", "Il loro attacco": "Their offense",
            "La nostra difesa": "Our defense", "La loro difesa": "Their defense"}


def _frasi_en(lato: str, attacco: bool, u: dict, righe: list[dict]) -> list[str]:
    """Le stesse frasi di frasi() in inglese (i nomi delle situazioni sono dello staff e restano com'è)."""
    lato = _LATI_EN.get(lato, lato)
    cosa = "points" if attacco else "points allowed"
    out = [f"{lato}, most frequent: {u['nome']} ({u['n']} situations, {u['quota']}% of the total, "
           f"{u['punti']} {cosa}" + (f", {u['pct']}% shooting" if u["pct"] is not None else "") + ")"]
    if len(righe) >= 2:
        alta, bassa = max(righe, key=lambda r: r["p100"]), min(righe, key=lambda r: r["p100"])
        if alta["p100"] != bassa["p100"]:
            out.append(f"{lato}, most {cosa} per situation: {alta['nome']} ({alta['punti']} {cosa} in {alta['n']} "
                       f"situations, {alta['p100']} per 100); fewest: {bassa['nome']} ({bassa['punti']} in "
                       f"{bassa['n']}, {bassa['p100']} per 100)")
    return out


def _ordine(righe: list[dict]) -> list[dict]:
    """Le situazioni dalla più usata: il numero di ognuna è lo stesso nei due grafici."""
    return sorted(righe, key=lambda r: (-r["n"], r["nome"]))


def _barre_uso(righe: list[dict], larghezza, alto_riga):
    """«Le più usate»: quota di ogni situazione sul totale, numerate come i punti del grafico accanto."""
    from reportlab.graphics.shapes import Circle, Drawing, Rect, String
    from reportlab.lib import colors

    from . import pdf_stile as ST
    righe = _ordine(righe)
    etich = larghezza * 0.46
    area = larghezza - etich - 52
    mx = max([r["quota"] for r in righe] + [1])
    alto = alto_riga * len(righe) + 16
    dw = Drawing(larghezza, alto)
    dw.add(String(0, alto - 8, "LE PIÙ USATE · quota sul totale e situazioni", fontName="Sans-Semi", fontSize=6.6,
                  fillColor=ST.GRIGIO))
    for i, r in enumerate(righe, 1):
        y = alto - 14 - i * alto_riga + 3
        w = max(1.0, area * r["quota"] / mx)
        dw.add(Circle(6, y + alto_riga * 0.3, 5, fillColor=ST.INK, strokeColor=None))
        dw.add(String(6, y + alto_riga * 0.3 - 2.3, str(i), fontName="Sans-Semi", fontSize=6.4, textAnchor="middle",
                      fillColor=colors.white))
        dw.add(String(14, y + alto_riga * 0.22, r["nome"][:28], fontName="Sans-Semi", fontSize=7, fillColor=ST.INK))
        dw.add(Rect(etich, y, w, alto_riga * 0.6, rx=1.5, ry=1.5, fillColor=ST.BLU, strokeColor=None))
        dw.add(String(etich + w + 3, y + alto_riga * 0.16, f"{r['quota']}% · {r['n']}", fontName="Sans", fontSize=6.8,
                      fillColor=ST.INK))
    return dw


def _uso_efficacia(righe: list[dict], larghezza, altezza, attacco: bool, poche: int = POCHE):
    """«Uso ed efficacia»: un punto per situazione (numero come nelle barre), x = situazioni, y = punti ogni 100."""
    from reportlab.graphics.shapes import Circle, Drawing, Line, String
    from reportlab.lib import colors

    from . import pdf_stile as ST
    righe = _ordine(righe)
    dw = Drawing(larghezza, altezza)
    sx, sy, dx, dy = 26, 18, larghezza - 40, altezza - 46     # area del grafico
    xmax = max(r["n"] for r in righe) * 1.12
    ymax = max(max(r["p100"] for r in righe) * 1.12, 100)
    X = lambda v: sx + dx * v / xmax                            # noqa: E731
    Y = lambda v: sy + dy * v / ymax                            # noqa: E731
    dw.add(String(0, altezza - 8, "USO ED EFFICACIA · più a destra = usata di più, più in alto = "
                  + ("più punti" if attacco else "più punti concessi"), fontName="Sans-Semi", fontSize=6.6, fillColor=ST.GRIGIO))
    dw.add(String(0, altezza - 19, "↑ punti ogni 100 situazioni", fontName="Sans", fontSize=6, fillColor=ST.GRIGIO))
    for k in range(0, 5):                                       # griglia leggera dei punti ogni 100
        v = ymax * k / 4
        dw.add(Line(sx, Y(v), sx + dx, Y(v), strokeColor=ST.LINEA, strokeWidth=0.5))
        dw.add(String(sx - 3, Y(v) - 2.2, f"{v:.0f}", fontName="Sans", fontSize=6, textAnchor="end", fillColor=ST.GRIGIO))
    dw.add(Line(sx, sy, sx + dx, sy, strokeColor=ST.GRIGIO, strokeWidth=0.6))
    dw.add(String(sx + dx, sy - 10, "situazioni →", fontName="Sans", fontSize=6, textAnchor="end", fillColor=ST.GRIGIO))
    dw.add(String(sx, sy - 10, "0", fontName="Sans", fontSize=6, fillColor=ST.GRIGIO))
    chiaro = colors.HexColor("#9fb6d8")
    messi = []
    for i, r in enumerate(righe, 1):
        x, y = X(r["n"]), Y(r["p100"])
        while any(abs(x - a) < 10 and abs(y - b) < 10 for a, b in messi):
            x += 10                                             # due situazioni nello stesso punto: affiancate
        messi.append((x, y))
        dw.add(Circle(x, y, 5.2, fillColor=ST.BLU if r["n"] >= poche else chiaro, strokeColor=colors.white, strokeWidth=0.8))
        dw.add(String(x, y - 2.3, str(i), fontName="Sans-Semi", fontSize=6.4, textAnchor="middle", fillColor=colors.white))
    return dw


def flowables(d: dict, S, W, nome: str, nostri: bool, partita: bool = False) -> list:
    """Titolo, frasi chiave, grafici e tabelle per attacco e difesa; lista vuota senza situazioni."""
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

    from .report_pdf import _table
    if not d or not d.get("blocchi"):
        return []
    chi = "dello staff" if nostri else f"dello staff sulle partite di {nome}"
    dove = "in questa partita" if partita else f"in {d['partite']} partite"
    poche = 0 if partita else POCHE          # in una partita sola i numeri sono piccoli per forza: niente asterischi
    stella = (lambda r: "") if partita else (lambda r: " *" if r["n"] < POCHE else "")
    if lingua.inglese():
        chi = "by the staff" if nostri else f"by the staff on {nome}'s games"
        dove = "in this game" if partita else f"in {d['partite']} games"
        intro = (f"{d['n']} situations tagged with the video board {chi}, {dove}. For each situation: how many times it "
                 "was tagged and its share of the total, points scored on that possession (in total and per 100 "
                 "situations), shooting % and turnovers. Each situation has the same number in both charts."
                 + ("" if partita else f" * and light dots = fewer than {POCHE} situations, only indicative.")
                 + (f" {d['staff']} outcomes entered by the staff (not in the play-by-play)." if d.get("staff") else ""))
    else:
        intro = None
    el = [Paragraph("Le situazioni segnalate sul video" + (" in questa partita" if partita else ""), S["h2"]),
          Paragraph(intro, S["small"]) if intro else Paragraph(f"{d['n']} situazioni segnate nella Lavagna sul video {chi}, {dove}. Per ogni "
                    "situazione: quante volte è stata segnata e quota sul totale, punti segnati in quel possesso (in "
                    "tutto e ogni 100 situazioni), % al tiro e palle perse. Nei due grafici ogni situazione ha lo "
                    "stesso numero." + ("" if partita else f" * e punti chiari = meno di {POCHE} situazioni, dato indicativo.")
                    + (f" {d['staff']} esiti scritti dallo staff (senza la cronaca)." if d.get("staff") else ""), S["small"])]
    voci = frasi(d, 2 if partita else POCHE)
    if voci:
        el.append(Paragraph("<b>Da notare</b>", S["body"]))
        el += [Paragraph(f"• {v}.", S["body"]) for v in voci]
    meta = (W - 6 * mm) / 2
    for b in d["blocchi"]:
        attacco = b["lato"] == "noi"
        principali = b["azioni"] or b["schemi"] or b["zone"]
        livello = "tipo di azione" if b["azioni"] else "schema" if b["schemi"] else "zona del tiro"
        grafici = Table([[_barre_uso(principali, meta, 5.4 * mm),
                          _uso_efficacia(principali, meta, max(46 * mm, 5.4 * mm * len(principali) + 16), attacco, poche)]],
                        colWidths=[meta + 6 * mm, meta])
        grafici.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                     ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        blocco = [Spacer(1, 4), Paragraph(f"{b['titolo']} · per {livello}", S["h3"]), grafici, Spacer(1, 3)]
        pt = "Punti" if attacco else "Punti concessi"
        tab = [["Situazione", "Livello", "Situazioni", "Quota", pt, "Ogni 100", "% al tiro", "Palle perse"]]
        en = lingua.inglese()       # «Azione» sulla piattaforma è «Possession», «Play» sarebbe il playmaker
        for lab, lista in (("Action" if en else "Azione", b["azioni"]), ("Set play" if en else "Schema", b["schemi"])):
            for r in lista:
                tab.append([r["nome"] + stella(r), lab, str(r["n"]), f"{r['quota']}%",
                            str(r["punti"]), str(r["p100"]),
                            (f"{r['pct']}% ({r['can']}/{r['tiri']})" if r["pct"] is not None else "–"), str(r["perse"])])
        if len(tab) > 1:
            blocco.append(_table(tab, [W - 6 * 18 * mm - 30 * mm, 18 * mm] + [18 * mm] * 4 + [30 * mm, 18 * mm],
                                 align_left=(0, 1)))
        zone = sorted(b["zone"], key=lambda r: -r["n"])[:6]
        if zone and principali is not b["zone"]:
            zt = [["Zona del tiro", "Situazioni", "Quota", pt, "Ogni 100", "% al tiro"]] + [
                [r["nome"] + stella(r), str(r["n"]), f"{r['quota']}%", str(r["punti"]),
                 str(r["p100"]), (f"{r['pct']}% ({r['can']}/{r['tiri']})" if r["pct"] is not None else "–")]
                for r in zone]
            blocco += [Spacer(1, 4), _table(zt, [W - 4 * 20 * mm - 30 * mm] + [20 * mm] * 4 + [30 * mm], align_left=(0,))]
        el.append(KeepTogether(blocco))
    return el
