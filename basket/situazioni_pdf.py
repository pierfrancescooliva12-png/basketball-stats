"""Le situazioni segnalate sul video nei report PDF, in forma da leggere al volo: le frasi «Da notare» (la
situazione più frequente, quelle che rendono di più e di meno), un grafico a barre dei punti ogni 100 situazioni e
una tabella compatta, per l'attacco e per la difesa, più le zone del tiro quando lo staff le ha segnate.

I dati si preparano con dati() (dizionario JSON, così il PDF si mette in cache) e si disegnano con flowables().
Solo numeri, senza confronti con medie che non abbiamo e senza istruzioni tattiche.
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


def frasi(d: dict) -> list[str]:
    """Per attacco e difesa: la situazione più frequente e quelle che rendono di più e di meno, solo con almeno
    POCHE situazioni (senza confronti con medie che non abbiamo)."""
    out = []
    for b in d.get("blocchi", []):
        attacco = b["lato"] == "noi"
        lato = b["titolo"].split(" · ")[0]
        righe = [r for r in b["azioni"] + b["schemi"] if r["n"] >= POCHE]
        if not righe:
            continue
        usata = max(righe, key=lambda r: r["n"])
        out.append(f"{lato}, la più frequente: {usata['nome']} ({usata['n']} situazioni, {usata['p100']} punti"
                   f"{'' if attacco else ' concessi'} ogni 100)")
        if len(righe) >= 2:
            alta, bassa = max(righe, key=lambda r: r["p100"]), min(righe, key=lambda r: r["p100"])
            if alta["p100"] != bassa["p100"]:
                out.append(f"{lato}, {'più punti' if attacco else 'più punti concessi'}: {alta['nome']} ({alta['p100']} "
                           f"ogni 100); {'meno punti' if attacco else 'meno punti concessi'}: {bassa['nome']} "
                           f"({bassa['p100']} ogni 100)")
    return out


def _grafico(righe: list[dict], larghezza, alto_riga):
    """Barre orizzontali dei punti ogni 100 situazioni per voce."""
    from reportlab.graphics.shapes import Drawing, Rect, String

    from . import pdf_stile as ST
    etich = larghezza * 0.36
    area = larghezza - etich - 90
    mx = max([r["p100"] for r in righe] + [100]) * 1.05
    alto = alto_riga * len(righe) + 4
    dw = Drawing(larghezza, alto)
    for i, r in enumerate(righe):
        y = alto - (i + 1) * alto_riga + 3
        w = max(1.0, area * r["p100"] / mx)
        dw.add(String(etich - 6, y + alto_riga * 0.25, r["nome"][:34], fontName="Sans-Semi", fontSize=7.4,
                      textAnchor="end", fillColor=ST.INK))
        dw.add(Rect(etich, y, w, alto_riga * 0.62, rx=1.5, ry=1.5, fillColor=ST.BLU, strokeColor=None))
        dw.add(String(etich + w + 4, y + alto_riga * 0.18, f"{r['p100']}  ·  {r['n']} situazioni" + ("*" if r["n"] < POCHE else ""),
                      fontName="Sans", fontSize=7, fillColor=ST.INK))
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
                    "tipo di azione: quante volte è stata segnata e quanti punti ha portato quel possesso ogni 100 "
                    f"situazioni. * = meno di {POCHE} situazioni, dato indicativo."
                    + (f" {d['staff']} esiti scritti dallo staff (senza la cronaca)." if d.get("staff") else ""), S["small"])]
    voci = frasi(d)
    if voci:
        el.append(Paragraph("<b>Da notare</b>", S["body"]))
        el += [Paragraph(f"• {v}.", S["body"]) for v in voci]
    for b in d["blocchi"]:
        principali = b["azioni"] or b["schemi"] or b["zone"]
        livello = "Tipo di azione" if b["azioni"] else "Schema" if b["schemi"] else "Zona del tiro"
        blocco = [Spacer(1, 4), Paragraph(f"{b['titolo']} · per {livello.lower()}", S["h3"]),
                  _grafico(principali, W, 5.2 * mm)]
        tab = [["Situazione", "Livello", "Situazioni", "Punti ogni 100", "Canestri / tiri", "Palle perse"]]
        for lab, lista in (("Azione", b["azioni"]), ("Schema", b["schemi"])):
            for r in lista:
                tab.append([r["nome"] + (" *" if r["n"] < POCHE else ""), lab, str(r["n"]), str(r["p100"]),
                            f"{r['can']}/{r['tiri']}", str(r["perse"])])
        if len(tab) > 1:
            blocco.append(_table(tab, [W - 4 * 25 * mm - 18 * mm, 18 * mm] + [25 * mm] * 4, align_left=(0, 1)))
        zone = sorted(b["zone"], key=lambda r: -r["n"])[:6]
        if zone and principali is not b["zone"]:
            zt = [["Zona del tiro", "Situazioni", "Punti ogni 100", "Canestri / tiri"]] + [
                [r["nome"] + (" *" if r["n"] < POCHE else ""), str(r["n"]), str(r["p100"]), f"{r['can']}/{r['tiri']}"]
                for r in zone]
            blocco += [Spacer(1, 4), _table(zt, [W - 3 * 28 * mm] + [28 * mm] * 3, align_left=(0,))]
        el.append(KeepTogether(blocco))
    return el
