"""Tiro per fase dell'azione in tre blocchi di 8 secondi, come sul cronometro dei 24 (24-16, 15-8, 7-0), e dopo un
rimbalzo offensivo, per una squadra rispetto al campionato (i suoi tiri e quelli concessi).

I secondi si contano dall'inizio del possesso ricostruito dalla cronaca, tolta la rimessa dopo un
canestro (vedi pbp.RITARDO_RIMESSA), e i tiri oltre i 24 secondi stimati non si classificano (il cronometro dei 24"
non è registrato): i valori assoluti sono una stima, il confronto con la media del campionato
nella stessa fase è la lettura più solida.
"""

import pandas as pd

from .pbp import FASI_TIRO

ORDINE = [f for f, _, _ in FASI_TIRO]
NOMI = {f: n for f, n, _ in FASI_TIRO}
SOTTO = {f: s for f, _, s in FASI_TIRO}


def _it(v, d=1) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def tabella(ctx, sid: int, camp: str) -> pd.DataFrame:
    """Una riga per fase: tiri a partita, quota, eFG%, punti per tiro della squadra; le stesse voci
    del campionato e quelle concesse agli avversari. Vuota se mancano i dati."""
    f = ctx.fasi_tiro
    if not f or f["attacco"].empty:
        return pd.DataFrame()
    a = f["attacco"][(f["attacco"]["squadra_id"] == sid) & (f["attacco"]["campionato_id"] == camp)]
    if a.empty:
        return pd.DataFrame()
    d = f["difesa"][(f["difesa"]["squadra_id"] == sid) & (f["difesa"]["campionato_id"] == camp)]
    lg = f["lega"][f["lega"]["campionato_id"] == camp]
    partite = max(int(a["partite"].max()), 1)
    out = pd.DataFrame({"fase": ORDINE})
    out["nome"] = out["fase"].map(NOMI)
    out["sotto"] = out["fase"].map(SOTTO)
    a, d, lg = (x.set_index("fase") for x in (a, d, lg))
    for pre, x in (("", a), ("conc_", d), ("lega_", lg)):
        for c in ("fga", "quota", "efg", "punti_tiro", "quota_3"):
            out[pre + c] = out["fase"].map(x[c]) if not x.empty else float("nan")
    out["tiri_pg"] = out["fga"] / partite
    out["partite"] = partite
    return out


def tabella_secondi(ctx, sid: int, camp: str, concessi: bool = False) -> pd.DataFrame:
    """Vista secondo per secondo della prima occasione (solo piattaforma): una riga per secondo 0..24 con
    tiri a partita, quota, canestri, % dal campo, punti per tiro (anche media mobile su 3 secondi, più
    stabile con pochi tiri) e le stesse voci del campionato. Vuota se mancano i dati."""
    f = ctx.fasi_tiro
    chiave = "sec_difesa" if concessi else "sec_attacco"
    if not f or chiave not in f or f[chiave].empty:
        return pd.DataFrame()
    a = f[chiave][(f[chiave]["squadra_id"] == sid) & (f[chiave]["campionato_id"] == camp)]
    if a.empty:
        return pd.DataFrame()
    lg = f["sec_lega"][f["sec_lega"]["campionato_id"] == camp].set_index("secondo")
    base = f["attacco"] if not concessi else f["difesa"]
    partite = max(int(base[(base["squadra_id"] == sid) & (base["campionato_id"] == camp)]["partite"].max()), 1)
    out = pd.DataFrame({"secondo": range(0, 25)})
    a = a.set_index("secondo")
    for c in ("fga", "fgm", "fg3a", "fg3m", "quota", "fg_pct", "punti_tiro"):
        out[c] = out["secondo"].map(a[c])
    for c in ("fga", "fgm", "fg3a", "fg3m"):
        out[c] = out[c].fillna(0).astype(int)
    out["quota"] = out["quota"].fillna(0.0)
    out["tiri_pg"] = out["fga"] / partite
    finestra = out[["fga", "fgm", "fg3m"]].rolling(3, center=True, min_periods=1).sum()
    out["punti_tiro_3s"] = ((2 * finestra["fgm"] + finestra["fg3m"]) / finestra["fga"]).where(finestra["fga"] > 0)
    for c in ("quota", "fg_pct", "punti_tiro"):
        out["lega_" + c] = out["secondo"].map(lg[c]) if not lg.empty else float("nan")
    lf = lg.reindex(range(0, 25))[["fga", "fgm", "fg3m"]].fillna(0).rolling(3, center=True, min_periods=1).sum()
    out["lega_punti_tiro_3s"] = ((2 * lf["fgm"] + lf["fg3m"]) / lf["fga"]).where(lf["fga"] > 0).values
    out["cronometro"] = 24 - out["secondo"]
    out["fase"] = pd.cut(out["secondo"], [-1, 7, 15, 99], labels=["0-8", "8-16", "16-24"]).astype(str)
    out["partite"] = partite
    return out


def frasi(t: pd.DataFrame, nome: str, propria: bool = False) -> list[str]:
    """Le differenze più marcate dal campionato, in parole (indicazioni, non istruzioni).
    propria=True: rivolte alla propria squadra («tirate», «concedete»)."""
    if t.empty:
        return []
    cand = []
    for r in t.itertuples():
        if pd.isna(r.quota) or pd.isna(r.lega_quota):
            continue
        dq, dp = r.quota - r.lega_quota, r.punti_tiro - r.lega_punti_tiro
        if abs(dq) >= 4 or abs(dp) >= 0.08:
            chi = "tirate" if propria else f"{nome} tira"
            cand.append((abs(dq) / 4 + abs(dp) / 0.08,
                         f"{r.nome} ({r.sotto}): {chi} il {_it(r.quota, 0)}% dei tiri (media {_it(r.lega_quota, 0)}%), "
                         f"con {_it(r.punti_tiro, 2)} punti per tiro (media {_it(r.lega_punti_tiro, 2)})"))
        if pd.notna(r.conc_punti_tiro):
            dc = r.conc_punti_tiro - r.lega_punti_tiro
            if abs(dc) >= 0.1:
                chi = "concedete" if propria else "concede"
                cand.append((0.8 * abs(dc) / 0.1,
                             f"{r.nome} ({r.sotto}): {chi} {_it(r.conc_punti_tiro, 2)} punti per tiro agli "
                             f"avversari (media {_it(r.lega_punti_tiro, 2)})"))
    return [x for _, x in sorted(cand, reverse=True)[:3]]


# ------------------------------------------------------------------ grafico per i PDF

def grafico_pdf(t: pd.DataFrame, larghezza, altezza=None):
    """Due pannelli affiancati (stesso asse delle fasi, scale separate): a sinistra la quota dei tiri
    per fase, a destra i punti per tiro; barre della squadra e tacca scura per la media del campionato."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    from . import pdf_stile as ST

    righe = [r for r in t.itertuples() if pd.notna(r.quota)]
    n = len(righe)
    alto = altezza or (14 * mm + n * 9.5 * mm)
    dw = Drawing(larghezza, alto)
    etich = 40 * mm
    gap = 8 * mm
    pw = (larghezza - etich - gap) / 2
    top = alto - 9 * mm
    passo = (top - 2 * mm) / max(n, 1)
    bh = min(5.5 * mm, passo * 0.55)
    grigio_t = colors.HexColor("#6f6d66")
    pannelli = [("Quota dei tiri", "quota", "lega_quota", max(50.0, max(max(r.quota, r.lega_quota) for r in righe) * 1.15),
                 lambda v: f"{_it(v, 0)}%"),
                ("Punti per tiro", "punti_tiro", "lega_punti_tiro",
                 max(1.4, max(max(r.punti_tiro, r.lega_punti_tiro) for r in righe) * 1.15), lambda v: _it(v, 2))]
    for k, (tit, col, rif, mx, fmt) in enumerate(pannelli):
        x0 = etich + k * (pw + gap)
        dw.add(String(x0, alto - 4 * mm, tit.upper(), fontName="Sans-Semi", fontSize=6.8, fillColor=grigio_t))
        dw.add(Line(x0, 1 * mm, x0, top + 1 * mm, strokeColor=ST.LINEA, strokeWidth=0.6))
        for i, r in enumerate(righe):
            y = top - (i + 0.5) * passo - bh / 2
            v, m = getattr(r, col), getattr(r, rif)
            w = max(0.5, (pw - 14 * mm) * v / mx)
            meglio = v >= m if col == "punti_tiro" else None
            colore = ST.BLU if meglio is None or meglio else colors.HexColor("#9fb6d8")
            dw.add(Rect(x0, y, w, bh, rx=1.2, ry=1.2, fillColor=colore, strokeColor=None))
            xm = x0 + (pw - 14 * mm) * m / mx
            dw.add(Line(xm, y - 1.2 * mm, xm, y + bh + 1.2 * mm, strokeColor=ST.INK, strokeWidth=1.4))
            dw.add(String(max(x0 + w, xm) + 2 * mm, y + bh / 2 - 2.4, fmt(v), fontName="Sans-Semi", fontSize=7.5,
                          fillColor=ST.INK))
            if k == 0:
                dw.add(String(0, y + bh / 2 + 0.4, r.nome, fontName="Sans-Semi", fontSize=7.5, fillColor=ST.INK))
                dw.add(String(0, y + bh / 2 - 7.2, r.sotto, fontName="Sans", fontSize=6.3, fillColor=grigio_t))
    return dw


# ------------------------------------------------------------------ post-partita: tre fasce con i «di cui»

FASCE = [("0-8", "Inizio azione", "24–16\""), ("8-16", "Metà azione", "15–8\""), ("16-24", "Fine azione", "7–0\"")]


def _voci_fasce(t: pd.DataFrame, partite: int) -> dict:
    out = {}
    tot = max(len(t), 1)
    for f, _, _ in FASCE:
        x = t[t["fascia"] == f]
        n = len(x)
        punti = 2 * int(x["segnato"].sum()) + int((x["segnato"] & x["tre"]).sum())
        out[f] = {"tiri": n / partite, "quota": 100 * n / tot, "punti_tiro": punti / n if n else None,
                  "seconda": int(x["seconda"].sum()) / partite, "ultimi": int(x["ultimi"].sum()) / partite}
    return out


def fasce_partita(ctx, sid: int, pid: str, minimo: int = 10) -> list[dict] | None:
    """Il tiro della squadra nella partita in tre blocchi di 8 secondi (le seconde occasioni contate nel
    blocco dei secondi dal rimbalzo offensivo), con i «di cui» dopo rimbalzo offensivo e negli ultimi
    secondi del cronometro; accanto le medie stagionali a partita. None se mancano i dati."""
    f = ctx.fasi_tiro
    if not f or f["tiri"].empty or "fascia" not in f["tiri"].columns:
        return None
    t = f["tiri"][(f["tiri"]["squadra_id"] == sid) & f["tiri"]["fascia"].notna()]
    g = t[t["partita_id"] == pid]
    if len(g) < minimo:
        return None
    s = t[t["campionato_id"] == g["campionato_id"].iloc[0]]
    partita, media = _voci_fasce(g, 1), _voci_fasce(s, max(s["partita_id"].nunique(), 1))
    return [{"fascia": fa, "nome": nome, "sotto": sotto, "partita": partita[fa], "media": media[fa]}
            for fa, nome, sotto in FASCE]
