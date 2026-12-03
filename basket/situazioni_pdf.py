"""Le situazioni segnalate sul video nei report PDF, in forma da leggere al volo: due o tre frasi con le
differenze più marcate, un grafico a barre (punti ogni 100 situazioni rispetto alla media della squadra) e una
tabella compatta, per l'attacco e per la difesa, più le zone del tiro quando lo staff le ha segnate.

I dati si preparano con dati() (dizionario JSON, così il PDF si mette in cache) e si disegnano con flowables().
Solo numeri e confronti con la media: nessuna istruzione tattica.
"""

import pandas as pd

from . import situazioni as SI

POCHE = 5                  # sotto: dato indicativo
MAX_RIGHE = 8


def _righe(sit: pd.DataFrame, per: str, attacco: str) -> list[dict]:
    t = SI.riepilogo(sit, [per], attacco)
    return [{"nome": str(getattr(r, per)), "n": int(r.situazioni), "p100": round(100 * float(r.punti_per_situazione)),
             "can": int(r.canestri), "tiri": int(r.tiri), "perse": int(r.perse)}
            for r in t.itertuples()][:MAX_RIGHE]


def dati(sit: pd.DataFrame, media_att: float | None, media_dif: float | None, nostri: bool) -> dict:
    """nostri=True: la squadra del report è la propria (noi in attacco = «il nostro attacco»); False: l'avversaria."""
    if sit is None or sit.empty:
        return {}
    blocchi = []
    for lato, media, titolo in (("noi", media_att, "Il nostro attacco" if nostri else "Il loro attacco"),
                                ("loro", media_dif, "La nostra difesa · cosa concediamo" if nostri
                                 else "La loro difesa · cosa concedono")):
        azioni, schemi, zone = _righe(sit, "azione", lato), _righe(sit, "schema", lato), _righe(sit, "zona", lato)
        if azioni or schemi or zone:
            blocchi.append({"lato": lato, "titolo": titolo, "media": None if media is None or pd.isna(media) else
                            round(float(media), 1), "azioni": azioni, "schemi": schemi, "zone": zone})
    contate = sit[sit["attacco"].notna()]
    return {"n": int(len(contate)), "partite": int(contate["partita_id"].nunique()), "blocchi": blocchi,
            "staff": int((sit["fonte"] == "staff").sum())} if blocchi else {}


def frasi(d: dict, quante: int = 3) -> list[str]:
    """Le differenze più marcate dalla media, con almeno POCHE situazioni."""
    cand = []
    for b in d.get("blocchi", []):
        if b["media"] is None:
            continue
        attacco = b["lato"] == "noi"
        for livello in ("azioni", "schemi", "zone"):
            for r in b[livello]:
                if r["n"] < POCHE:
                    continue
                diff = r["p100"] - b["media"]
                if abs(diff) >= 10:
                    verso = "più" if diff > 0 else "meno"
                    fatti = "punti" if attacco else "punti concessi"
                    cand.append((abs(diff) * r["n"] ** .5, f"{b['titolo'].split(' · ')[0]}, {r['nome']}: {r['p100']} {fatti} "
                                 f"ogni 100 situazioni ({r['n']}), {abs(diff):.0f} in {verso} della media di "
                                 f"{b['media']:.0f}"))
    return [x for _, x in sorted(cand, reverse=True)[:quante]]


def _grafico(righe: list[dict], media: float | None, attacco: bool, larghezza, alto_riga):
    """Barre orizzontali dei punti ogni 100 per voce, con la linea della media della squadra."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors

    from . import pdf_stile as ST
    etich = larghezza * 0.36
    area = larghezza - etich - 60
    mx = max([r["p100"] for r in righe] + [media or 0, 100]) * 1.12
    alto = alto_riga * len(righe) + 16
    dw = Drawing(larghezza, alto)
    chiaro = colors.HexColor("#9fb6d8")
    for i, r in enumerate(righe):
        y = alto - 14 - (i + 1) * alto_riga + 3
        w = max(1.0, area * r["p100"] / mx)
        meglio = None if media is None else (r["p100"] >= media if attacco else r["p100"] <= media)
        colore = ST.BLU if meglio is None or meglio else chiaro
        dw.add(String(etich - 6, y + alto_riga * 0.25, r["nome"][:34], fontName="Sans-Semi", fontSize=7.4,
                      textAnchor="end", fillColor=ST.INK))
        dw.add(Rect(etich, y, w, alto_riga * 0.62, rx=1.5, ry=1.5, fillColor=colore, strokeColor=None))
        xl = etich + max(w, area * (media or 0) / mx if media is not None else 0) + 4
        dw.add(String(xl, y + alto_riga * 0.18, f"{r['p100']}  ·  {r['n']} situazioni" + ("*" if r["n"] < POCHE else ""),
                      fontName="Sans", fontSize=7, fillColor=ST.INK))
    if media is not None:
        xm = etich + area * media / mx
        dw.add(Line(xm, 2, xm, alto - 10, strokeColor=ST.INK, strokeWidth=1, strokeDashArray=[3, 2]))
        dw.add(String(xm, alto - 8, f"media {media:.0f}", fontName="Sans", fontSize=6.6, textAnchor="middle",
                      fillColor=ST.GRIGIO))
    return dw


def flowables(d: dict, S, W, nome: str, nostri: bool) -> list:
    """Titolo, frasi chiave, grafico e tabella per attacco e difesa; lista vuota senza situazioni."""
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    from .report_pdf import _table
    if not d or not d.get("blocchi"):
        return []
    chi = "dello staff" if nostri else f"dello staff sulle partite di {nome}"
    el = [Paragraph("Le situazioni segnalate sul video", S["h2"]),
          Paragraph(f"{d['n']} situazioni segnate nella Lavagna sul video {chi}, in {d['partite']} partite. Per ogni "
                    "tipo di azione: punti segnati in quel possesso ogni 100 situazioni, da confrontare con il rating "
                    "della squadra (la linea tratteggiata); «vs media» è la differenza. Barre chiare: peggio della media. * = meno di "
                    f"{POCHE} situazioni, dato indicativo." + (f" {d['staff']} esiti scritti dallo staff (senza la "
                                                               "cronaca)." if d.get("staff") else ""), S["small"])]
    voci = frasi(d)
    if voci:
        el.append(Paragraph("<b>Da notare</b>", S["body"]))
        el += [Paragraph(f"• {v}.", S["body"]) for v in voci]
    for b in d["blocchi"]:
        attacco = b["lato"] == "noi"
        principali = b["azioni"] or b["schemi"] or b["zone"]
        livello = "Tipo di azione" if b["azioni"] else "Schema" if b["schemi"] else "Zona del tiro"
        blocco = [Spacer(1, 4), Paragraph(f"{b['titolo']} · per {livello.lower()}", S["h3"]),
                  _grafico(principali, b["media"], attacco, W, 5.2 * mm)]
        def vs(r):
            if b["media"] is None:
                return "–"
            dd = round(r["p100"] - b["media"])
            return f"{dd:+d}" if dd else "0"
        tab = [["Situazione", "Livello", "Situazioni", "Punti /100", "vs media", "Canestri / tiri", "Palle perse"]]
        for lab, lista in (("Azione", b["azioni"]), ("Schema", b["schemi"])):
            for r in lista:
                tab.append([r["nome"] + (" *" if r["n"] < POCHE else ""), lab, str(r["n"]), str(r["p100"]), vs(r),
                            f"{r['can']}/{r['tiri']}", str(r["perse"])])
        if len(tab) > 1:
            blocco.append(_table(tab, [W - 5 * 21 * mm - 18 * mm, 18 * mm] + [21 * mm] * 5, align_left=(0, 1)))
        zone = sorted(b["zone"], key=lambda r: -r["n"])[:6]
        if zone and principali is not b["zone"]:
            zt = [["Zona del tiro", "Situazioni", "Punti /100", "vs media", "Canestri / tiri"]] + [
                [r["nome"] + (" *" if r["n"] < POCHE else ""), str(r["n"]), str(r["p100"]), vs(r), f"{r['can']}/{r['tiri']}"]
                for r in zone]
            blocco += [Spacer(1, 4), _table(zt, [W - 4 * 26 * mm] + [26 * mm] * 4, align_left=(0,))]
        el.append(KeepTogether(blocco))
    return el
