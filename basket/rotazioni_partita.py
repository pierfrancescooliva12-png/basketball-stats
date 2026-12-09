"""Rotazioni e andamento: chi era in campo minuto per minuto, il vantaggio della squadra e il più/meno.

- turni(ctx, sid, pid): i giocatori della squadra in una partita, con gli intervalli in campo,
  i minuti, il più/meno e se erano in quintetto;
- vantaggio_medio(ctx, sid): il vantaggio medio della squadra alla fine di ogni minuto, sulla stagione;
- piu_meno_stagione(ctx, sid): il più/meno di ogni giocatore sulla stagione, totale e a partita.
Dai quintetti ricostruiti (solo partite con i quintetti verificati) e dalla cronaca.
"""

import numpy as np
import pandas as pd


def stints_partita(ctx, pid: str) -> pd.DataFrame:
    """I quintetti della partita (anche non verificati, con lo scarto dichiarato nei report)."""
    f = getattr(ctx, "stints_partita", None)
    if f is not None:
        return f(pid)
    st = ctx.stints
    return st[st["partita_id"] == pid] if st is not None and not st.empty else pd.DataFrame()


def nota_scarto(ctx, pid: str) -> str:
    """La frase da aggiungere sotto grafici e tabelle quando i quintetti della partita non sono verificati."""
    f = getattr(ctx, "scarto_quintetti", None)
    e = f(pid) if f is not None else None
    if e is None:
        return ""
    if e < 1:
        return " In questa partita i quintetti ricostruiti non sono verificati: i valori sono indicativi."
    return (f" In questa partita i quintetti ricostruiti si discostano fino a {e:.0f}' dai minuti del tabellino "
            "per almeno un giocatore: i valori sono indicativi.")


def _fine(periodi: int) -> int:
    return 2400 + 300 * max(0, periodi - 4)


def turni(ctx, sid: int, pid: str) -> list[dict]:
    """[{giocatore_id, giocatore, intervalli [(inizio, fine) in secondi], minuti, piu_meno, titolare}]:
    prima il quintetto iniziale, poi gli altri nell'ordine in cui entrano."""
    st = stints_partita(ctx, pid)
    if st is None or st.empty:
        return []
    s = st[(st["squadra_id"] == sid) & (st["partita_id"] == pid)].sort_values("inizio")
    if s.empty:
        return []
    per: dict[str, dict] = {}
    for x in s.itertuples():
        a, b = float(x.inizio), float(x.fine)
        if b <= a:
            continue
        diff = int(x.punti_fatti) - int(x.punti_subiti)
        for g in str(x.quintetto).split(","):
            d = per.setdefault(g, {"intervalli": [], "segmenti": [], "piu_meno": 0})
            iv, sg = d["intervalli"], d["segmenti"]
            if iv and abs(iv[-1][1] - a) < 0.5:          # stesso turno in campo: si allunga
                iv[-1] = (iv[-1][0], b)
                sg[-1] = (sg[-1][0], b, sg[-1][2] + diff)
            else:
                iv.append((a, b))
                sg.append((a, b, diff))
            d["piu_meno"] += diff
    inizio = float(s["inizio"].min())
    totale = int(s["punti_fatti"].sum() - s["punti_subiti"].sum())
    nomi = ctx.nomi_giocatori
    out = []
    for g, d in per.items():
        iv = d["intervalli"]
        off = totale - d["piu_meno"]
        out.append({"giocatore_id": g, "giocatore": nomi.get(g, g), "intervalli": iv, "segmenti": d["segmenti"],
                    "minuti": sum(b - a for a, b in iv) / 60, "piu_meno": d["piu_meno"], "off": off,
                    "net": d["piu_meno"] - off, "titolare": iv[0][0] <= inizio + 0.5})
    out.sort(key=lambda d: (not d["titolare"], -d["minuti"] if d["titolare"] else d["intervalli"][0][0]))
    return out


def segmenti_squadra(ctx, sid: int, pid: str) -> list[tuple[float, float, int]]:
    """I tratti della squadra con lo stesso quintetto in campo: (inizio, fine, più/meno)."""
    st = stints_partita(ctx, pid)
    if st is None or st.empty:
        return []
    s = st[(st["squadra_id"] == sid) & (st["partita_id"] == pid)].sort_values("inizio")
    out, prima = [], None
    for x in s.itertuples():
        a, b, d = float(x.inizio), float(x.fine), int(x.punti_fatti) - int(x.punti_subiti)
        if b <= a:
            continue
        if out and prima == x.quintetto and abs(out[-1][1] - a) < 0.5:
            out[-1] = (out[-1][0], b, out[-1][2] + d)
        else:
            out.append((a, b, d))
        prima = x.quintetto
    return out


def _vantaggio_ai_minuti(punti: list[tuple[float, int]], minuti: np.ndarray) -> np.ndarray:
    if not punti:
        return np.zeros(len(minuti))
    t = np.array([p[0] for p in punti], dtype=float)
    v = np.array([p[1] for p in punti], dtype=float)
    k = np.searchsorted(t, 60 * minuti, side="right")
    return np.where(k > 0, v[np.maximum(k - 1, 0)], 0.0)


def vantaggio_medio(ctx, sid: int) -> tuple[pd.DataFrame, int]:
    """(minuto 0-40 e vantaggio medio della squadra alla fine del minuto, partite)."""
    from .grafici_pdf import dati_andamento
    ev = ctx.ev
    if ev is None or ev.empty:
        return pd.DataFrame(), 0
    pids = ev.loc[ev["squadra_id"] == sid, "partita_id"].unique()
    minuti = np.arange(41)
    righe = []
    for pid in pids:
        punti, _ = dati_andamento(ctx, sid, pid)
        if len(punti) >= 5:
            righe.append(_vantaggio_ai_minuti(punti, minuti))
    if not righe:
        return pd.DataFrame(), 0
    m = np.vstack(righe)
    return pd.DataFrame({"minuto": minuti, "vantaggio": m.mean(axis=0),
                         "avanti": 100 * (m > 0).mean(axis=0)}), len(righe)


def piu_meno_stagione(ctx, sid: int) -> pd.DataFrame:
    """giocatore_id, piu_meno (totale), partite, piu_meno_pg: dai quintetti verificati."""
    st = ctx.stints
    if st is None or st.empty:
        return pd.DataFrame(columns=["giocatore_id", "piu_meno", "partite", "piu_meno_pg"])
    s = st[st["squadra_id"] == sid].assign(diff=lambda d: d["punti_fatti"] - d["punti_subiti"],
                                          giocatore_id=lambda d: d["quintetto"].astype(str).str.split(","))
    s = s.explode("giocatore_id")
    g = s.groupby("giocatore_id").agg(piu_meno=("diff", "sum"), partite=("partita_id", "nunique")).reset_index()
    g["piu_meno_pg"] = g["piu_meno"] / g["partite"]
    return g
