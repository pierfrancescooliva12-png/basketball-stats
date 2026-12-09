"""Il rendimento dei giocatori di una squadra in una situazione scelta dallo staff: scarto nel punteggio,
quarti, minuti della partita e compagni in campo (con o senza). Dalla cronaca e dai quintetti
ricostruiti (solo le partite con i quintetti verificati).

La partita è divisa in tratti in cui non cambiano né il quintetto né il punteggio: ogni tratto ha lo
scarto della squadra, il quarto e i giocatori in campo; ogni evento della cronaca va al tratto in cui
avviene (lo scarto è quello prima dell'evento). Il filtro tiene i tratti che rispettano tutte le
condizioni; i minuti si tagliano sull'intervallo di minuti scelto.
"""

import numpy as np
import pandas as pd

SCARTI = {"Tutte le situazioni": None, "Punto a punto (scarto entro 5)": (-5, 5),
          "Avanti di 6 o più": (6, 999), "Indietro di 6 o più": (-999, -6),
          "Avanti di 10 o più": (10, 999), "Indietro di 10 o più": (-999, -10)}
QUARTI = {"1° quarto": 1, "2° quarto": 2, "3° quarto": 3, "4° quarto": 4, "Supplementari": 5}
FINE_REGOLAMENTARE = 2400


def _periodo(secondi: np.ndarray) -> np.ndarray:
    return np.where(secondi < FINE_REGOLAMENTARE, secondi // 600 + 1, 5).astype(int)


def tratti(ctx, sid: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tratti, eventi). Tratti: partita, inizio, fine (secondi di gioco), periodo, scarto della squadra,
    quintetto (insieme di id). Eventi: la cronaca delle partite della squadra con il tratto a cui
    appartengono (indice «tratto») e lo scarto prima dell'evento."""
    chiave = f"_rendimento_{sid}"
    if chiave in ctx.__dict__:
        return ctx.__dict__[chiave]
    vuoto = (pd.DataFrame(), pd.DataFrame())
    st, ev = ctx.stints, ctx.ev
    if st is None or st.empty or ev is None or ev.empty:
        ctx.__dict__[chiave] = vuoto
        return vuoto
    st = st[st["squadra_id"] == sid]
    ev = ev[ev["partita_id"].isin(set(st["partita_id"]))]
    righe = []
    for pid, s in st.groupby("partita_id", sort=False):
        e = ev[ev["partita_id"] == pid]
        if e.empty:
            continue
        segno = 1 if int(e["squadra_casa_id"].iloc[0]) == sid else -1
        pt = e[e["punti"] > 0][["secondi", "punti_casa", "punti_ospite"]]
        tempi = pt["secondi"].to_numpy(dtype=float)
        scarti = segno * (pt["punti_casa"] - pt["punti_ospite"]).to_numpy()
        for x in s.itertuples():
            a, b = float(x.inizio), float(x.fine)
            if b <= a:
                continue
            tagli = [a] + sorted({t for t in tempi if a < t < b}) + [b]
            tagli += [p for p in (600, 1200, 1800, 2400) if a < p < b]
            tagli = sorted(set(tagli))
            q = frozenset(str(x.quintetto).split(","))
            for t0, t1 in zip(tagli[:-1], tagli[1:], strict=True):
                k = np.searchsorted(tempi, t0, side="right")       # punteggio dopo i canestri fino a t0
                righe.append((pid, t0, t1, int(scarti[k - 1]) if k else 0, q))
    if not righe:
        ctx.__dict__[chiave] = vuoto
        return vuoto
    tr = pd.DataFrame(righe, columns=["partita_id", "inizio", "fine", "scarto", "quintetto"])
    tr["periodo"] = _periodo(tr["inizio"].to_numpy())
    tr = tr.sort_values(["partita_id", "inizio"]).reset_index(drop=True)
    tr["tratto"] = np.arange(len(tr))
    e = ev.assign(secondi=ev["secondi"].astype(float)).reset_index(drop=True)
    e["_i"] = np.arange(len(e))
    m = pd.merge_asof(e.sort_values("secondi")[["_i", "partita_id", "secondi"]],
                      tr[["partita_id", "inizio", "tratto"]].sort_values("inizio"), left_on="secondi",
                      right_on="inizio", by="partita_id", direction="backward", allow_exact_matches=False)
    e["tratto"] = e["_i"].map(m.set_index("_i")["tratto"])
    primo = tr.groupby("partita_id")["tratto"].min()                 # eventi all'istante 0: primo tratto
    e["tratto"] = e["tratto"].fillna(e["partita_id"].map(primo))
    e = e[e["tratto"].notna()].copy()
    e["tratto"] = e["tratto"].astype(int)
    ctx.__dict__[chiave] = (tr, e)
    return tr, e


def filtra(tr: pd.DataFrame, scarto=None, quarti=None, minuti=(0, 40), con=(), senza=()) -> pd.DataFrame:
    """I tratti che rispettano le condizioni, con «durata» in secondi tagliata sull'intervallo di minuti."""
    t = tr
    if scarto is not None:
        lo, hi = SCARTI[scarto] if isinstance(scarto, str) else scarto
        t = t[(t["scarto"] >= lo) & (t["scarto"] <= hi)]
    if quarti:
        t = t[t["periodo"].isin([QUARTI.get(q, q) for q in quarti])]
    con, senza = set(con or ()), set(senza or ())
    if con:
        t = t[t["quintetto"].map(lambda q: con <= q)]
    if senza:
        t = t[t["quintetto"].map(lambda q: not (senza & q))]
    m0, m1 = minuti if minuti else (0, 40)
    if (m0, m1) != (0, 40):
        a = t["inizio"].clip(lower=60 * m0, upper=60 * m1)
        b = t["fine"].clip(lower=60 * m0, upper=60 * m1)
        t = t.assign(inizio_f=a, fine_f=b)
    else:
        t = t.assign(inizio_f=t["inizio"], fine_f=t["fine"])
    t = t.assign(durata=t["fine_f"] - t["inizio_f"])
    return t[t["durata"] > 0]


def _conta(e: pd.DataFrame, tipo) -> pd.Series:
    x = e[e["tipo"].isin([tipo] if isinstance(tipo, str) else tipo)]
    return x.groupby("giocatore_id").size()


def rendimento(ctx, sid: int, scarto=None, quarti=None, minuti=(0, 40), con=(), senza=(),
               minuti_min: float = 1.0) -> tuple[pd.DataFrame, dict]:
    """(una riga per giocatore della squadra con almeno minuti_min minuti nella situazione, riepilogo).
    Per giocatore: minuti, punti, tiri da 2/3 e liberi segnati e tentati, rimbalzi, assist, palle perse,
    recuperi, stoppate, falli, punti per 40', più/meno e net rating della squadra con lui in campo.
    Riepilogo: minuti e partite della situazione, punti fatti e subiti, net rating della squadra."""
    tr, ev = tratti(ctx, sid)
    if tr.empty:
        return pd.DataFrame(), {}
    t = filtra(tr, scarto, quarti, minuti, con, senza)
    if t.empty:
        return pd.DataFrame(), {"minuti": 0.0, "partite": 0}
    tenuti = t.set_index("tratto")
    e = ev[ev["tratto"].isin(tenuti.index)]
    if minuti and tuple(minuti) != (0, 40):                   # solo gli eventi dentro l'intervallo di minuti
        e = e[(e["secondi"] > e["tratto"].map(tenuti["inizio_f"])) & (e["secondi"] <= e["tratto"].map(tenuti["fine_f"]))]
    mie, loro = e[e["squadra_id"] == sid], e[e["squadra_id"] != sid]

    def poss(x):
        fga = x["tipo"].isin(["tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato"]).sum()
        fta = x["tipo"].isin(["tl_fatto", "tl_sbagliato"]).sum()
        return fga - (x["tipo"] == "rimb_off").sum() + (x["tipo"] == "persa").sum() + 0.44 * fta

    # per tratto: punti e possessi di squadra e avversaria
    pt_noi = mie.groupby("tratto")["punti"].sum()
    pt_loro = loro.groupby("tratto")["punti"].sum()
    giocatori = sorted(set().union(*t["quintetto"]))
    righe = []
    g = mie[mie["giocatore_id"].notna()]
    stat = {"t2m": _conta(g, "tiro2_fatto"), "t2s": _conta(g, "tiro2_sbagliato"), "t3m": _conta(g, "tiro3_fatto"),
            "t3s": _conta(g, "tiro3_sbagliato"), "tlm": _conta(g, "tl_fatto"), "tls": _conta(g, "tl_sbagliato"),
            "rimb": _conta(g, ["rimb_off", "rimb_dif"]), "rimb_off": _conta(g, "rimb_off"),
            "assist": _conta(g, "assist"), "perse": _conta(g, "persa"), "recuperi": _conta(g, "recupero"),
            "stoppate": _conta(g, "stoppata"), "falli": _conta(g, "fallo")}
    for gid in giocatori:
        on = t[t["quintetto"].map(lambda q, gid=gid: gid in q)]
        secondi = float(on["durata"].sum())
        if secondi < 60 * minuti_min:
            continue
        ids = set(on["tratto"])
        x_noi, x_loro = mie[mie["tratto"].isin(ids)], loro[loro["tratto"].isin(ids)]
        pf, ps = float(pt_noi.reindex(list(ids)).sum()), float(pt_loro.reindex(list(ids)).sum())
        pos = (poss(x_noi) + poss(x_loro)) / 2
        v = {k: int(s.get(gid, 0)) for k, s in stat.items()}
        punti = 2 * v["t2m"] + 3 * v["t3m"] + v["tlm"]
        righe.append({"giocatore_id": gid, "giocatore": ctx.nomi_giocatori.get(gid, gid), "minuti": secondi / 60,
                      "punti": punti, "t2": f"{v['t2m']}/{v['t2m'] + v['t2s']}", "t3": f"{v['t3m']}/{v['t3m'] + v['t3s']}",
                      "tl": f"{v['tlm']}/{v['tlm'] + v['tls']}",
                      "t2_pct": 100 * v["t2m"] / (v["t2m"] + v["t2s"]) if v["t2m"] + v["t2s"] else None,
                      "t3_pct": 100 * v["t3m"] / (v["t3m"] + v["t3s"]) if v["t3m"] + v["t3s"] else None,
                      "rimbalzi": v["rimb"], "assist": v["assist"], "perse": v["perse"], "recuperi": v["recuperi"],
                      "stoppate": v["stoppate"], "falli": v["falli"],
                      "punti_40": 2400 * punti / secondi if secondi else None, "piu_meno": int(pf - ps),
                      "net": 100 * (pf - ps) / pos if pos > 0 else None, "possessi": pos})
    out = pd.DataFrame(righe)
    if not out.empty:
        out = out.sort_values("minuti", ascending=False).reset_index(drop=True)
    pf, ps = float(mie["punti"].sum()), float(loro["punti"].sum())
    pos = (poss(mie) + poss(loro)) / 2
    riep = {"minuti": float(t["durata"].sum()) / 60, "partite": int(t["partita_id"].nunique()),
            "punti_fatti": int(pf), "punti_subiti": int(ps), "net": 100 * (pf - ps) / pos if pos > 0 else None,
            "possessi": pos}
    return out, riep
