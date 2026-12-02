"""Le situazioni punto a punto in tutta la partita (scarto entro 5 punti in qualsiasi momento), oltre ai
finali: come attacca e difende la squadra quando la partita è in equilibrio, rispetto al resto delle sue
partite e al campionato nelle stesse situazioni, e chi si prende i tiri.

Lo scarto è quello prima di ogni azione, dalla cronaca. Sono numeri che possono confermare (o no) una
sensazione dello staff, non giudizi.
"""

import pandas as pd

from .pbp import FT, TIRI

MARGINE = 5
CONTI = {"fga": TIRI, "fgm": {"tiro2_fatto", "tiro3_fatto"}, "fg3a": {"tiro3_fatto", "tiro3_sbagliato"},
         "fg3m": {"tiro3_fatto"}, "fta": {"tl_fatto", "tl_sbagliato"}, "ftm": {"tl_fatto"}, "perse": {"persa"},
         "rimb_off": {"rimb_off"}, "assist": {"assist"}}


def _eventi(ctx) -> pd.DataFrame:
    if "_pap_ev" in ctx.__dict__:
        return ctx.__dict__["_pap_ev"]
    ev = ctx.ev
    if ev.empty:
        ctx.__dict__["_pap_ev"] = pd.DataFrame()
        return ctx.__dict__["_pap_ev"]
    e = ev[ev["squadra_id"].notna() & ev["tipo"].isin(set().union(*CONTI.values()))][
        ["campionato_id", "partita_id", "squadra_id", "avversario_id", "giocatore_id", "tipo", "punti",
         "margine_prima"]].copy()
    e["vicino"] = e["margine_prima"].abs() <= MARGINE
    for k, tipi in CONTI.items():
        e[k] = e["tipo"].isin(tipi).astype(int)
    ctx.__dict__["_pap_ev"] = e
    return e


def _fattori(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["poss"] = (d["fga"] + FT * d["fta"] + d["perse"] - d["rimb_off"]).clip(lower=1)
    d["punti_100"] = 100 * d["punti"] / d["poss"]
    d["efg"] = 100 * (d["fgm"] + 0.5 * d["fg3m"]) / d["fga"].where(d["fga"] > 0)
    d["pct_3"] = 100 * d["fg3m"] / d["fg3a"].where(d["fg3a"] > 0)
    d["quota_3"] = 100 * d["fg3a"] / d["fga"].where(d["fga"] > 0)
    d["tl_tiro"] = d["fta"] / d["fga"].where(d["fga"] > 0)
    d["perse_100"] = 100 * d["perse"] / d["poss"]
    d["tl_pct"] = 100 * d["ftm"] / d["fta"].where(d["fta"] > 0)
    return d


def _somme(e: pd.DataFrame, chi: str) -> pd.DataFrame:
    g = e.groupby(["campionato_id", chi, "vicino"])[["punti"] + list(CONTI)].sum().reset_index()
    return _fattori(g.rename(columns={chi: "squadra_id"}))


VOCI = [("punti_100", "Punti per 100 possessi", "{:.1f}", True), ("efg", "eFG%", "{:.1f}%", True),
        ("quota_3", "Quota di tiri da 3", "{:.0f}%", None), ("pct_3", "% da 3", "{:.1f}%", True),
        ("tl_tiro", "Tiri liberi per tiro dal campo", "{:.2f}", True), ("tl_pct", "% ai liberi", "{:.0f}%", True),
        ("perse_100", "Palle perse per 100 possessi", "{:.1f}", False)]


def squadra(ctx, sid: int, camp: str) -> dict | None:
    """{attacco, difesa: DataFrame (voce, punto a punto, resto, campionato), quota_possessi, partite} o None."""
    e = _eventi(ctx)
    if e.empty:
        return None
    e = e[e["campionato_id"] == camp]
    att, dif = _somme(e, "squadra_id"), _somme(e, "avversario_id")
    lega = _fattori(e.groupby("vicino")[["punti"] + list(CONTI)].sum().reset_index())
    a, d = att[att["squadra_id"] == sid].set_index("vicino"), dif[dif["squadra_id"] == sid].set_index("vicino")
    if True not in a.index or False not in a.index:
        return None
    lg = lega.set_index("vicino")
    out = {}
    for lato, x in (("attacco", a), ("difesa", d)):
        righe = []
        for k, nome, fmt, alto in VOCI:
            v, r, m = x.loc[True, k], x.loc[False, k], lg.loc[True, k]
            righe.append({"chiave": k, "Voce": nome, "Punto a punto": v, "Resto della partita": r,
                          "Campionato punto a punto": m, "fmt": fmt, "alto": alto})
        out[lato] = pd.DataFrame(righe)
    out["quota_possessi"] = 100 * a.loc[True, "poss"] / (a.loc[True, "poss"] + a.loc[False, "poss"])
    out["possessi"] = float(a.loc[True, "poss"])
    out["partite"] = int(e[(e["squadra_id"] == sid) & e["vicino"]]["partita_id"].nunique())
    return out


def giocatori(ctx, sid: int, camp: str, nomi: dict | None = None) -> pd.DataFrame:
    """Chi si prende i tiri punto a punto: punti, tiri, % dal campo, tiro reale, quota dei tiri della
    squadra punto a punto e nel resto della partita."""
    e = _eventi(ctx)
    if e.empty:
        return pd.DataFrame()
    e = e[(e["campionato_id"] == camp) & (e["squadra_id"] == sid) & e["giocatore_id"].notna()]
    if e.empty:
        return pd.DataFrame()
    g = e.groupby(["giocatore_id", "vicino"])[["punti"] + list(CONTI)].sum().unstack("vicino", fill_value=0)
    out = pd.DataFrame(index=g.index)
    for k in ("punti", "fga", "fgm", "fta", "ftm", "fg3a", "fg3m", "perse", "assist"):
        out[k] = g[(k, True)] if (k, True) in g.columns else 0
    uso = lambda v: g[("fga", v)] + FT * g[("fta", v)] if ("fga", v) in g.columns else 0   # noqa: E731
    out["quota_tiri"] = 100 * uso(True) / uso(True).sum()
    out["quota_resto"] = 100 * uso(False) / uso(False).sum()
    out["fg_pct"] = 100 * out["fgm"] / out["fga"].where(out["fga"] > 0)
    out["ts_pct"] = 100 * out["punti"] / (2 * (out["fga"] + FT * out["fta"])).where(out["fga"] + out["fta"] > 0)
    out = out.reset_index()
    out["giocatore"] = out["giocatore_id"].map(nomi or {}).fillna(out["giocatore_id"])
    return out[out["fga"] + out["fta"] > 0].sort_values("quota_tiri", ascending=False)


def testo(v, fmt: str) -> str:
    return "–" if v is None or pd.isna(v) else fmt.format(v).replace(".", ",")


SOGLIE = {"punti_100": 1.0, "efg": 1.0, "pct_3": 1.0, "tl_tiro": 0.02, "tl_pct": 1.0, "perse_100": 0.5}


def confronta(chiave: str, v, rif, alto, difesa: bool) -> str:
    """«meglio», «peggio» o «simile» (differenza piccola) rispetto al riferimento; «–» se non ha verso."""
    if alto is None or pd.isna(v) or pd.isna(rif):
        return "–"
    if abs(v - rif) < SOGLIE.get(chiave, 0):
        return "simile"
    m = v > rif if alto else v < rif
    return "meglio" if m != difesa else "peggio"

