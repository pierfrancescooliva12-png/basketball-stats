"""Dove si colloca un giocatore nel campionato, voce per voce: la curva della distribuzione dei giocatori di
rotazione, il suo valore con un intervallo di incertezza (dalle partite giocate) e se la differenza dalla
mediana è netta o ancora no. Sostituisce numeri isolati come il massimo stagionale.
"""

import numpy as np
import pandas as pd

MINUTI_ROTAZIONE = 10.0
Z80 = 1.2816              # intervallo all'80%: 8 volte su 10 il valore «vero» cade dentro
VOCI = {"punti": "Punti", "rimb_tot": "Rimbalzi", "assist": "Assist", "recuperate": "Recuperi",
        "perse": "Palle perse", "game_score": "Game Score", "minuti": "Minuti"}
BASSO_MEGLIO = {"perse"}


def curva(valori: pd.Series, punti: int = 120) -> tuple[np.ndarray, np.ndarray]:
    """Densità della distribuzione (stima con nuclei gaussiani, larghezza di Scott), senza scipy."""
    v = np.asarray(valori.dropna(), dtype=float)
    if len(v) < 5:
        return np.array([]), np.array([])
    h = max(1.06 * v.std(ddof=1) * len(v) ** -0.2, 1e-6)
    x = np.linspace(max(0.0, v.min() - 2 * h), v.max() + 2 * h, punti)
    y = np.exp(-0.5 * ((x[:, None] - v[None, :]) / h) ** 2).sum(axis=1) / (len(v) * h * np.sqrt(2 * np.pi))
    return x, y


def posizione(players: pd.DataFrame, log: pd.DataFrame, gid, sid, camp: str, voce: str,
              per40: bool = False) -> dict | None:
    """{lega, valore, basso, alto, mediana, percentile, netta, partite} per la voce, a partita o per 40'."""
    col = f"{voce}_p40" if per40 and voce != "minuti" else f"{voce}_pg"
    lega = players[(players["campionato_id"] == camp) & (players["minuti_pg"] >= MINUTI_ROTAZIONE)]
    me = players[(players["giocatore_id"] == gid) & (players["squadra_id"] == sid)]
    if me.empty or col not in players.columns or len(lega) < 10:
        return None
    valore = float(me[col].iloc[0])
    g = log[log["minuti"].fillna(0) > 0]
    if voce == "game_score" and "game_score" not in g.columns:
        return None
    serie = g[voce].astype(float)
    if per40 and voce != "minuti":
        minuti = g["minuti"].astype(float)
        serie = 40 * serie / minuti.where(minuti > 0)
    serie = serie.dropna()
    n = len(serie)
    err = Z80 * serie.std(ddof=1) / np.sqrt(n) if n >= 3 else np.nan
    mediana = float(lega[col].median())
    pct = 100 * float((lega[col] < valore).mean() + 0.5 * (lega[col] == valore).mean())
    if voce in BASSO_MEGLIO:
        pct = 100 - pct
    basso, alto = valore - err, valore + err
    netta = bool(pd.notna(err) and (basso > mediana or alto < mediana))
    return {"lega": lega[col], "valore": valore, "basso": basso, "alto": alto, "mediana": mediana,
            "percentile": pct, "netta": netta, "partite": n, "sopra": valore > mediana}


def frase(nome: str, voce: str, r: dict) -> str:
    """Una riga neutra: posizione e se la differenza dalla mediana è netta con le partite giocate."""
    quota = f"{r['percentile']:.0f}% dei giocatori di rotazione del campionato"
    pos = {"minuti": f"gioca più minuti del {quota}", "perse": f"perde meno palloni del {quota}"}.get(
        voce, f"in {VOCI[voce].lower()} fa meglio del {quota}")
    if r["partite"] < 3 or pd.isna(r["basso"]):
        return f"{nome} {pos}; troppe poche partite per dire quanto è solido il dato."
    verso = "sopra" if r["sopra"] else "sotto"
    if r["netta"]:
        return f"{nome} {pos}: con {r['partite']} partite è nettamente {verso} la mediana."
    return (f"{nome} {pos}, ma con {r['partite']} partite la differenza dalla mediana non è ancora netta "
            "(l'intervallo la comprende).")
