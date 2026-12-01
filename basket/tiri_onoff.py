"""Come tira la squadra con un giocatore in campo e senza di lui: distribuzione ed efficienza dei tiri dal
campo (fasi dell'azione, tiri da 3, punti per tiro) e gli stessi numeri per i tiri concessi agli avversari.

Ogni tiro va al quintetto in campo in quell'istante, ricostruito dalla cronaca (solo partite con i
quintetti verificati). Sono numeri da affiancare a quello che lo staff vede in partita, non giudizi.
"""

import numpy as np
import pandas as pd

from .pbp import FASI_TIRO

MIN_TIRI_SENZA = 40          # sotto: pochi tiri senza di lui per un confronto affidabile
FASI = [(f, n, s) for f, n, s in FASI_TIRO]


def tiri_in_campo(ctx) -> pd.DataFrame:
    """I tiri dal campo con il quintetto in campo della squadra che tira («q_att») e di quella che
    difende («q_dif»). Calcolati una volta per contesto."""
    if "_tiri_onoff" in ctx.__dict__:
        return ctx.__dict__["_tiri_onoff"]
    f = ctx.fasi_tiro
    t = f.get("tiri") if f else None
    if t is None or t.empty or ctx.stints.empty:
        ctx.__dict__["_tiri_onoff"] = pd.DataFrame()
        return ctx.__dict__["_tiri_onoff"]
    t = t.reset_index(drop=True).assign(_i=lambda d: np.arange(len(d)), secondi=lambda d: d["secondi"].astype(float))
    chiavi = ctx.stints[["partita_id", "squadra_id", "inizio", "quintetto"]].copy()
    chiavi["inizio"] = chiavi["inizio"].astype(float)
    chiavi["squadra_id"] = chiavi["squadra_id"].astype(int)
    chiavi = chiavi.sort_values("inizio")
    out = t.copy()
    for col, chi in (("q_att", "squadra_id"), ("q_dif", "avversario_id")):
        x = t[["_i", "partita_id", "secondi", chi]].rename(columns={chi: "squadra_id"})
        x["squadra_id"] = x["squadra_id"].astype(int)
        m = pd.merge_asof(x.sort_values("secondi"), chiavi, left_on="secondi", right_on="inizio",
                          by=["partita_id", "squadra_id"], direction="backward")
        out[col] = out["_i"].map(m.set_index("_i")["quintetto"])
    out = out[out["q_att"].notna() & out["q_dif"].notna()].drop(columns="_i")
    ctx.__dict__["_tiri_onoff"] = out
    return out


def _voci(t: pd.DataFrame) -> dict:
    n = len(t)
    if not n:
        return {"tiri": 0}
    fgm, tre = t["segnato"].sum(), t["tre"].sum()
    tre_m = (t["tre"] & t["segnato"]).sum()
    v = {"tiri": n, "quota_3": 100 * tre / n, "efg": 100 * (fgm + 0.5 * tre_m) / n,
         "punti_tiro": (2 * fgm + tre_m) / n, "pct_3": 100 * tre_m / tre if tre else np.nan}
    classificati = t[t["fase"].notna()]
    for f, _, _ in FASI:
        v["fase_" + f] = 100 * (classificati["fase"] == f).sum() / len(classificati) if len(classificati) else np.nan
    return v


def confronto(ctx, sid: int, gid: str) -> dict | None:
    """{attacco: {con, senza}, difesa: {con, senza}, quota_sua, tiri_senza, pochi_senza} per il giocatore
    gid della squadra sid; None se non ci sono tiri con lui in campo."""
    t = tiri_in_campo(ctx)
    if t.empty:
        return None
    att = t[t["squadra_id"] == sid]
    dif = t[t["avversario_id"] == sid]
    con_a = att["q_att"].str.split(",").map(lambda q: gid in q)
    con_d = dif["q_dif"].str.split(",").map(lambda q: gid in q)
    if not con_a.any():
        return None
    sua = att[con_a]
    quota_sua = 100 * (sua["giocatore_id"].astype(str) == str(gid)).sum() / len(sua)
    return {"attacco": {"con": _voci(att[con_a]), "senza": _voci(att[~con_a])},
            "difesa": {"con": _voci(dif[con_d]), "senza": _voci(dif[~con_d])},
            "quota_sua": quota_sua, "tiri_senza": int((~con_a).sum()),
            "pochi_senza": int((~con_a).sum()) < MIN_TIRI_SENZA}


def righe(c: dict) -> list[dict]:
    """Le righe della tabella: voce, con lui, senza di lui, differenza (testi pronti)."""
    def pct(v):
        return "–" if v is None or pd.isna(v) else f"{v:.0f}%".replace(".", ",")

    def num(v):
        return "–" if v is None or pd.isna(v) else f"{v:.2f}".replace(".", ",")

    def diff(a, b, fmt):
        if a is None or b is None or pd.isna(a) or pd.isna(b):
            return "–"
        d = round(a - b, 0 if fmt is pct else 2) + 0.0      # niente «-0»
        return ("+" if d > 0 else "") + (f"{d:.0f} punti %" if fmt is pct else f"{d:.2f}").replace(".", ",")
    out = []
    for lato, titolo in (("attacco", "Tiri della squadra"), ("difesa", "Tiri concessi agli avversari")):
        con, senza = c[lato]["con"], c[lato]["senza"]
        voci = [("Tiri dal campo", "tiri", lambda v: "–" if v is None else str(int(v))),
                ("Punti per tiro", "punti_tiro", num), ("eFG%", "efg", pct), ("Quota di tiri da 3", "quota_3", pct),
                ("% da 3", "pct_3", pct)]
        voci += [(f"Quota: {n.lower()} ({s.replace(' sul cronometro', '')})", "fase_" + f, pct) for f, n, s in FASI]
        for nome, k, fmt in voci:
            a, b = con.get(k), senza.get(k)
            out.append({"Lato": titolo, "Voce": nome, "Con lui": fmt(a), "Senza di lui": fmt(b),
                        "Differenza": "–" if k == "tiri" else diff(a, b, fmt)})
    return out
