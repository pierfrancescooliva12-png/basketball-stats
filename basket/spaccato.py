"""Spaccato della squadra: le statistiche chiave per momento della partita (quarti, supplementari, clutch) e
per quintetto, dalla cronaca, con chi le produce tra i giocatori. Il campione è la stagione intera o le
ultime 3 / 5 partite di ogni squadra.

Serve a vedere da dove nasce un numero di squadra (non solo «tirano molto da 3», ma in quale quarto, con
quale quintetto e con quali giocatori). Solo numeri con media e posizione in campionato: nessun giudizio.
"""

from typing import NamedTuple

import pandas as pd

from . import analysis as A
from . import lingua
from . import numeri as N

TIRI = {"tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato"}

# chiave, etichetta, decimali, suffisso, colonna di team_summary, ordine della posizione
# (True: 1° chi ha il valore più alto; False: 1° chi ha il più basso; None: 1° il più alto, senza verso)
VOCI = [
    ("ortg", "Offensive rating", 1, "", "ortg", True),
    ("drtg", "Defensive rating", 1, "", "drtg", False),
    ("net", "Net rating", 1, "", "net_rtg", True),
    ("pace", "Pace", 1, "", "pace", None),
    ("efg", "eFG%", 1, "%", "efg_pct", True),
    ("t3_rate", "3PA rate (% tiri da 3)", 1, "%", "t3_rate", None),
    ("t3_pct", "3P%", 1, "%", "t3_pct", True),
    ("tov", "TOV%", 1, "%", "tov_pct", False),
    ("orb", "OREB%", 1, "%", "orb_pct", True),
    ("ft_rate", "FT rate", 2, "", "ft_rate", True),
    ("opp_efg", "Opp. eFG%", 1, "%", "opp_efg_pct", False),
    ("opp_tov", "Opp. TOV%", 1, "%", "opp_tov_pct", True),
    ("drb", "DREB%", 1, "%", "drb_pct", True),
]
V = {v[0]: v for v in VOCI}
# voci della tabella dei momenti e dei quintetti (le più leggibili in poco spazio)
COLONNE = ["ortg", "drtg", "net", "efg", "t3_rate", "t3_pct", "tov", "orb", "ft_rate", "opp_efg", "opp_tov"]
MOMENTI = ["1° quarto", "2° quarto", "3° quarto", "4° quarto", "Supplementari", "Clutch"]


def testo(chiave: str, v) -> str:
    _, _, d, suf, _, _ = V[chiave]
    if v is None or pd.isna(v):
        return "–"
    return (f"{v:+.{d}f}" if chiave == "net" else f"{v:.{d}f}").replace(".", ",") + suf


# ------------------------------------------------------------------ campione di partite

class Campione(NamedTuple):
    """Il campione di partite di ogni squadra: le ultime ``ultime`` (None = tutte) tra quelle giocate in
    casa o in trasferta (``luogo``) e vinte o perse (``esito``). Dove il codice accetta ``n`` vale sia un
    numero (le ultime n, come prima) sia un Campione."""
    ultime: int | None = None
    luogo: str | None = None        # "casa" | "trasferta"
    esito: str | None = None        # "vinte" | "perse"


def campione(n) -> Campione:
    if isinstance(n, Campione):
        return n
    if isinstance(n, (tuple, list)):
        return Campione(*n)
    return Campione(int(n) if n else None)


def tutte(n) -> bool:
    """Il campione è la stagione intera (nessun filtro)."""
    c = campione(n)
    return not (c.ultime or c.luogo or c.esito)


def etichetta(n) -> str:
    """Il campione a parole: «tutte le partite», «ultime 5 partite», «ultime 3 vittorie in casa»."""
    c = campione(n)
    cosa = {"vinte": "vittorie", "perse": "sconfitte"}.get(c.esito, "partite")
    dove = {"casa": " in casa", "trasferta": " in trasferta"}.get(c.luogo, "")
    if c.ultime:
        return f"ultime {c.ultime} {cosa}{dove}"
    return f"tutte le {cosa}{dove}"


def partite_campione(bs: pd.DataFrame, n) -> pd.DataFrame:
    """Le partite del campione di ogni squadra (squadra_id, partita_id)."""
    c = campione(n)
    t = bs.sort_values(["data", "partita_id"])
    if c.luogo:
        t = t[t["casa"].astype(bool) == (c.luogo == "casa")]
    if c.esito:
        t = t[t["vinta"].astype(bool) == (c.esito == "vinte")]
    t = t[["squadra_id", "partita_id"]]
    return t if not c.ultime else t.groupby("squadra_id").tail(c.ultime)


def bs_campione(bs: pd.DataFrame, n) -> pd.DataFrame:
    return bs if tutte(n) else bs.merge(partite_campione(bs, n), on=["squadra_id", "partita_id"])


def bg_campione(bg: pd.DataFrame, bs: pd.DataFrame, n) -> pd.DataFrame:
    return bg if tutte(n) else bg.merge(partite_campione(bs, n), on=["squadra_id", "partita_id"])


def riepilogo(bs: pd.DataFrame, n: int | None) -> pd.DataFrame:
    """team_summary del campione per tutte le squadre, con la quota di tiri da 3."""
    t = A.team_summary(bs_campione(bs, n))
    t["t3_rate"] = 100 * t["t3a"] / (t["t2a"] + t["t3a"]).where(lambda x: x > 0)
    return t


# ------------------------------------------------------------------ conteggi dalla cronaca

def _conteggi(ev: pd.DataFrame) -> pd.DataFrame:
    t = ev["tipo"]
    return pd.DataFrame({
        "fga": t.isin(TIRI), "fgm": t.isin(["tiro2_fatto", "tiro3_fatto"]),
        "t3a": t.isin(["tiro3_fatto", "tiro3_sbagliato"]), "t3m": t == "tiro3_fatto",
        "fta": t.isin(["tl_fatto", "tl_sbagliato"]), "ftm": t == "tl_fatto",
        "tov": t == "persa", "orb": t == "rimb_off", "drb": t == "rimb_dif",
        "pts": ev["punti"].fillna(0)}, index=ev.index).astype(float)


def _lati(ev: pd.DataFrame, chiavi: list[str]) -> pd.DataFrame:
    """Conteggi in attacco (della squadra) e in difesa (dell'avversario, prefisso opp_) per squadra,
    partita e chiavi."""
    c = _conteggi(ev)
    att = pd.concat([ev[["squadra_id", "partita_id"] + chiavi], c], axis=1)
    att = att[att["squadra_id"].notna()].groupby(["squadra_id", "partita_id"] + chiavi).sum()
    dif = pd.concat([ev[["avversario_id", "partita_id"] + chiavi].rename(columns={"avversario_id": "squadra_id"}),
                     c.add_prefix("opp_")], axis=1)
    dif = dif[dif["squadra_id"].notna()].groupby(["squadra_id", "partita_id"] + chiavi).sum()
    out = att.join(dif, how="outer").fillna(0).reset_index()
    out["squadra_id"] = out["squadra_id"].astype(int)
    return out


def _metriche(t: pd.DataFrame) -> pd.DataFrame:
    def div(a, b):
        return a / b.where(b > 0)
    poss = t["fga"] - t["orb"] + t["tov"] + 0.44 * t["fta"]
    opp_poss = t["opp_fga"] - t["opp_orb"] + t["opp_tov"] + 0.44 * t["opp_fta"]
    out = pd.DataFrame(index=t.index)
    out["ortg"] = 100 * div(t["pts"], poss)
    out["drtg"] = 100 * div(t["opp_pts"], opp_poss)
    out["net"] = out["ortg"] - out["drtg"]
    out["efg"] = 100 * div(t["fgm"] + 0.5 * t["t3m"], t["fga"])
    out["t3_rate"] = 100 * div(t["t3a"], t["fga"])
    out["t3_pct"] = 100 * div(t["t3m"], t["t3a"])
    out["tov"] = 100 * div(t["tov"], t["fga"] + 0.44 * t["fta"] + t["tov"])
    out["orb"] = 100 * div(t["orb"], t["orb"] + t["opp_drb"])
    out["drb"] = 100 * div(t["drb"], t["drb"] + t["opp_orb"])
    out["ft_rate"] = div(t["ftm"], t["fga"])
    out["opp_efg"] = 100 * div(t["opp_fgm"] + 0.5 * t["opp_t3m"], t["opp_fga"])
    out["opp_tov"] = 100 * div(t["opp_tov"], t["opp_fga"] + 0.44 * t["opp_fta"] + t["opp_tov"])
    out["possessi"] = (poss + opp_poss) / 2
    return out


def _momento(ev: pd.DataFrame) -> pd.Series:
    p = ev["periodo"]
    return p.map({1: "1° quarto", 2: "2° quarto", 3: "3° quarto", 4: "4° quarto"}).fillna("Supplementari")


def conteggi_momenti(ev: pd.DataFrame) -> pd.DataFrame:
    """I conteggi di ogni squadra per partita e momento (quarti, supplementari, clutch), in attacco e in
    difesa: la base di momenti_lega."""
    e = ev.assign(momento=_momento(ev))
    per = _lati(e, ["momento"])
    cl = _lati(e[e["clutch"].fillna(False).astype(bool)].assign(momento="Clutch"), ["momento"])
    return pd.concat([per, cl], ignore_index=True)


def momenti_lega(ev: pd.DataFrame, bs: pd.DataFrame, n: int | None, per: pd.DataFrame | None = None) -> pd.DataFrame:
    """Statistiche chiave per squadra e momento (quarti, supplementari, clutch) sul campione di ogni
    squadra, con media del campionato e posizione. Con ``per`` (momenti_lega.di_contesto: i conteggi di
    tutta una lega a conference) anche la posizione su tutta la lega (``<voce>_naz`` e ``<voce>_naz_n``)."""
    if per is None and (ev is None or ev.empty):
        return pd.DataFrame()
    tutta = per is not None
    per = per if tutta else conteggi_momenti(ev)
    per = per.merge(partite_campione(bs, n), on=["squadra_id", "partita_id"])
    camp = bs.drop_duplicates("squadra_id").set_index("squadra_id")["campionato_id"]
    g = per.groupby(["squadra_id", "momento"])
    somme = g.sum(numeric_only=True).drop(columns=["partita_id"], errors="ignore")
    out = _metriche(somme)
    out["partite"] = g["partita_id"].nunique()
    out["punti_pg"] = somme["pts"] / out["partite"]
    out["subiti_pg"] = somme["opp_pts"] / out["partite"]
    out = out.reset_index()
    out["campionato_id"] = out["squadra_id"].map(camp)
    for k, *_, ordine in VOCI:
        if k not in out or k == "pace":
            continue
        grp = out.groupby(["campionato_id", "momento"])[k]
        out[f"{k}_media"] = grp.transform("mean")
        out[f"{k}_pos"] = grp.rank(ascending=ordine is False, method="min")
        out[f"{k}_n"] = grp.transform("count")
        if tutta:
            grp = out.groupby("momento")[k]
            out[f"{k}_naz"] = grp.rank(ascending=ordine is False, method="min")
            out[f"{k}_naz_n"] = grp.transform("count")
    return out


def momenti(ev: pd.DataFrame, bs: pd.DataFrame, sid: int, n: int | None = None, lega: pd.DataFrame | None = None
            ) -> pd.DataFrame:
    """Le righe dei momenti della squadra, nell'ordine dei MOMENTI."""
    lega = momenti_lega(ev, bs, n) if lega is None else lega
    if lega.empty:
        return lega
    m = lega[lega["squadra_id"] == sid].set_index("momento")
    return m.reindex([x for x in MOMENTI if x in m.index]).reset_index()


# ------------------------------------------------------------------ quintetti

def quintetti(ev: pd.DataFrame, stints: pd.DataFrame, bs: pd.DataFrame, sid: int, n: int | None = None,
              nomi: dict | None = None, quanti: int = 6) -> pd.DataFrame:
    """I quintetti più usati nel campione con minuti, rating e le statistiche chiave mentre sono in campo
    (gli eventi della cronaca assegnati al quintetto in campo in quel momento)."""
    if ev is None or ev.empty or stints is None or stints.empty:
        return pd.DataFrame()
    pids = set(partite_campione(bs, n).query("squadra_id == @sid")["partita_id"])
    st = stints[(stints["squadra_id"] == sid) & stints["partita_id"].isin(pids) & (stints["secondi"] > 0)]
    if st.empty:
        return pd.DataFrame()
    e = ev[ev["partita_id"].isin(set(st["partita_id"])) & ((ev["squadra_id"] == sid) | (ev["avversario_id"] == sid))]
    e = e.sort_values("secondi")
    s = st.sort_values("inizio")[["partita_id", "inizio", "fine", "quintetto"]]
    e = pd.merge_asof(e, s, left_on="secondi", right_on="inizio", by="partita_id", direction="backward")
    e = e[e["quintetto"].notna() & (e["secondi"] <= e["fine"])]
    lati = _lati(e, ["quintetto"])          # attacco: eventi della squadra; difesa: quelli degli avversari
    lati = lati[lati["squadra_id"] == sid].groupby("quintetto").sum(numeric_only=True)
    g = st.groupby("quintetto").agg(sec=("secondi", "sum"), pf=("punti_fatti", "sum"), ps=("punti_subiti", "sum"),
                                     poss_f=("poss_fatti", "sum"), poss_s=("poss_subiti", "sum"),
                                     partite=("partita_id", "nunique"))
    g["minuti"] = g["sec"] / 60
    soglia = 8.0 if tutte(n) else 3.0
    g = g[g["minuti"] >= soglia].sort_values("minuti", ascending=False).head(quanti)
    if g.empty:
        return pd.DataFrame()
    met = _metriche(lati.reindex(g.index).fillna(0))
    # rating dai possessi dei quintetti (come nel resto della piattaforma)
    met["ortg"] = 100 * g["pf"] / g["poss_f"].where(g["poss_f"] > 0)
    met["drtg"] = 100 * g["ps"] / g["poss_s"].where(g["poss_s"] > 0)
    met["net"] = met["ortg"] - met["drtg"]
    met["minuti"], met["partite"], met["plus_minus"] = g["minuti"], g["partite"], g["pf"] - g["ps"]
    out = met.reset_index()
    if nomi is not None:
        from .pbp import name_lineup
        out["giocatori"] = out["quintetto"].map(lambda q: name_lineup(q, nomi))
    else:
        out["giocatori"] = out["quintetto"]
    return out


# ------------------------------------------------------------------ dove spiccano

# chi produce il numero tra i giocatori: (colonna del box score, etichetta, quota sul totale di squadra)
CONTRIBUTI = {
    "ortg": ("punti", "punti"), "t3_rate": ("t3a", "tiri da 3"), "t3_pct": ("t3a", "tiri da 3"),
    "efg": ("fga", "tiri dal campo"), "tov": ("perse", "palle perse"), "orb": ("rimb_off", "rimbalzi offensivi"),
    "drb": ("rimb_dif", "rimbalzi difensivi"), "ft_rate": ("tla", "liberi tentati"),
    "opp_tov": ("recuperate", "recuperi"),
}


_MOMENTI_EN = {"1° quarto": "1st quarter", "2° quarto": "2nd quarter", "3° quarto": "3rd quarter",
               "4° quarto": "4th quarter", "Supplementari": "overtime"}
_QUOTA_EN = {
    "punti": "share of points", "tiri da 3": "share of three-point attempts",
    "tiri dal campo": "share of field goal attempts", "palle perse": "turnover share",
    "rimbalzi offensivi": "offensive rebound share", "rimbalzi difensivi": "defensive rebound share",
    "liberi tentati": "free throw attempt share", "recuperi": "steal share",
}


def contributi(bg: pd.DataFrame, sid: int, chiave: str, quanti: int = 3) -> list[dict]:
    """I giocatori che producono di più la voce (quota sul totale di squadra), con la loro percentuale
    quando conta (3P%, eFG%)."""
    if chiave not in CONTRIBUTI:
        return []
    col, _ = CONTRIBUTI[chiave]
    b = bg[(bg["squadra_id"] == sid) & bg["giocata"]]
    if b.empty:
        return []
    g = b.groupby("giocatore")[["punti", "t2a", "t2m", "t3a", "t3m", "tla", "perse", "rimb_off", "rimb_dif",
                                "recuperate"]].sum()
    g["fga"] = g["t2a"] + g["t3a"]
    tot = g[col].sum()
    if not tot:
        return []
    g["quota"] = 100 * g[col] / tot
    out = []
    for nome, x in g.sort_values(col, ascending=False).head(quanti).iterrows():
        d = {"giocatore": nome, "valore": float(x[col]), "quota": float(x["quota"])}
        if chiave == "t3_pct" and x["t3a"]:
            d["pct"] = 100 * x["t3m"] / x["t3a"]
        if chiave == "efg" and x["fga"]:
            d["pct"] = 100 * (x["t2m"] + 1.5 * x["t3m"]) / x["fga"]
        out.append(d)
    return out


def _posizione(serie: pd.Series, sid: int, ordine) -> tuple[int | None, int]:
    r = serie.rank(ascending=ordine is False, method="min")
    return (int(r[sid]) if sid in r.index and pd.notna(r[sid]) else None), int(serie.notna().sum())


def dove_spiccano(bs: pd.DataFrame, bg: pd.DataFrame, ev: pd.DataFrame, stints: pd.DataFrame, sid: int,
                  n: int | None = None, quante: int = 4, nomi: dict | None = None,
                  lega_momenti: pd.DataFrame | None = None, naz: dict | None = None) -> list[dict]:
    """Le voci in cui la squadra è tra le prime o le ultime tre del campionato (sul campione), con lo
    spaccato: per momento della partita, per quintetto, per giocatore. naz (nazionale.sul_campione): anche
    la posizione su tutta la lega a conference."""
    from .nazionale import testo as testo_naz
    tot = riepilogo(bs, n)
    camp = tot.loc[tot["squadra_id"] == sid, "campionato_id"]
    if camp.empty:
        return []
    t = tot[tot["campionato_id"] == camp.iloc[0]].set_index("squadra_id")
    cand = []
    for k, etichetta, _, _, col, ordine in VOCI:
        if col not in t or k == "net":
            continue
        pos, tot_n = _posizione(t[col], sid, ordine)
        if pos is None or tot_n < 6:
            continue
        estremo = min(pos, tot_n + 1 - pos)
        if estremo <= 3:
            cand.append((estremo, k, pos, tot_n))
    cand.sort()
    mom = momenti(ev, bs, sid, n, lega_momenti) if ev is not None and not ev.empty else pd.DataFrame()
    qu = quintetti(ev, stints, bs, sid, n, nomi)
    bgc = bg_campione(bg, bs, n)
    out = []
    for _, k, pos, tot_n in cand[:quante]:
        _, etichetta, _, _, col, ordine = V[k]
        voce = {"chiave": k, "etichetta": etichetta, "valore": float(t.loc[sid, col]),
                "media": float(t[col].mean()), "posizione": pos, "squadre": tot_n,
                "testo": testo(k, t.loc[sid, col]), "testo_media": testo(k, t[col].mean()),
                "naz": testo_naz(naz, col),
                "momenti": [], "quintetti": [], "giocatori": contributi(bgc, sid, k)}
        if not mom.empty and k in mom:
            for x in mom.itertuples():
                v = getattr(x, k)
                if pd.isna(v):
                    continue
                voce["momenti"].append({"momento": x.momento, "valore": float(v), "testo": testo(k, v),
                                        "media": float(getattr(x, f"{k}_media")),
                                        "posizione": int(getattr(x, f"{k}_pos")),
                                        "squadre": int(getattr(x, f"{k}_n")), "partite": int(x.partite)})
        if not qu.empty and k in qu and k != "pace":
            q = qu.dropna(subset=[k])
            for x in q.itertuples():
                voce["quintetti"].append({"giocatori": x.giocatori, "minuti": float(x.minuti),
                                          "valore": float(getattr(x, k)), "testo": testo(k, getattr(x, k))})
        out.append(voce)
    return out


def riga_spaccato(v: dict) -> dict:
    """Testi brevi dello spaccato di una voce: momento più alto e più basso, quintetti, giocatori."""
    m = v["momenti"]
    quarti = [x for x in m if x["momento"] != "Clutch" and x["partite"] >= 2]
    righe = {}
    if quarti:
        alto = max(quarti, key=lambda x: x["valore"])
        basso = min(quarti, key=lambda x: x["valore"])
        righe["momenti"] = " · ".join(f"{x['momento']} {x['testo']}" for x in quarti if x["momento"] != "Supplementari")
        if alto is not basso and lingua.inglese():   # con i supplementari il catalogo non ha la frase
            righe["estremi"] = (f"highest: {_MOMENTI_EN[alto['momento']]} ({lingua.numero(alto['testo'])}); "
                                f"lowest: {_MOMENTI_EN[basso['momento']]} ({lingua.numero(basso['testo'])})")
        elif alto is not basso:
            righe["estremi"] = f"più alto: {alto['momento']} ({alto['testo']}); più basso: {basso['momento']} ({basso['testo']})"
    cl = next((x for x in m if x["momento"] == "Clutch" and x["partite"] >= 2), None)
    if cl:
        righe["clutch"] = (f"Clutch {cl['testo']} (media {testo(v['chiave'], cl['media'])}, "
                           f"{cl['posizione']}ª su {cl['squadre']}, {cl['partite']} partite)")
    if len(v["quintetti"]) >= 2:
        q = sorted(v["quintetti"], key=lambda x: x["valore"])
        if lingua.inglese():      # i nomi separati da « · » spezzano la frase: il catalogo non la ricompone
            righe["quintetti"] = (f"among the most used lineups from {lingua.numero(q[-1]['testo'])} "
                                  f"({q[-1]['giocatori']}, {N.it(q[-1]['minuti'], 0)}') to "
                                  f"{lingua.numero(q[0]['testo'])} ({q[0]['giocatori']}, {N.it(q[0]['minuti'], 0)}')")
        else:
            righe["quintetti"] = (f"tra i quintetti più usati da {q[-1]['testo']} ({q[-1]['giocatori']}, "
                                  f"{N.it(q[-1]['minuti'], 0)}') a {q[0]['testo']} ({q[0]['giocatori']}, "
                                  f"{N.it(q[0]['minuti'], 0)}')")
    if v["giocatori"]:
        _, cosa = CONTRIBUTI[v["chiave"]]
        parti = []
        for g in v["giocatori"]:
            p = f"{g['giocatore']} {N.it(g['quota'], 0)}%"
            if "pct" in g:
                p += f" ({N.it(g['pct'], 0)}%)"
            parti.append(p)
        if lingua.inglese():      # con uno o due giocatori, o con la percentuale, il catalogo non ha la frase
            righe["giocatori"] = f"{_QUOTA_EN.get(cosa, cosa)}: " + ", ".join(parti)
        else:
            righe["giocatori"] = f"quota dei {cosa}: " + ", ".join(parti)
    return righe


def titolo_voce(v: dict) -> str:
    """«eFG% 55,4% · 1ª su 18 · media 48,9%» (leghe a conference: anche «· 12° su 365 in NCAA MBB»)."""
    return (f"{v['etichetta']} {v['testo']} · {v['posizione']}ª su {v['squadre']}"
            + (f" · {v['naz']}" if v.get("naz") else "") + f" · media {v['testo_media']}")


def righe_voce(v: dict) -> list[tuple[str, str]]:
    """Lo spaccato di una voce come righe (titolo breve, testo) per il PDF."""
    r = riga_spaccato(v)
    out = []
    for chiave, titolo in (("momenti", "Per quarto"), ("estremi", ""), ("clutch", ""), ("quintetti", "Quintetti"),
                           ("giocatori", "Giocatori")):
        if chiave in r:
            out.append((titolo, r[chiave]))
    return out


# ------------------------------------------------------------------ tabelle sul campione

def profilo(bs: pd.DataFrame, sid: int, n: int | None = None):
    """Profilo della squadra sul campione (come scouting.profilo_squadra): ogni metrica con media e
    posizione tra le squadre del campionato, ciascuna sulle sue ultime n partite."""
    from .scouting import profilo_squadra
    tot = riepilogo(bs, n)
    camp = tot.loc[tot["squadra_id"] == sid, "campionato_id"]
    if camp.empty:
        return pd.DataFrame(), [], []
    return profilo_squadra(tot[tot["campionato_id"] == camp.iloc[0]], sid)


def periodi(quarters: pd.DataFrame, bs: pd.DataFrame, sid: int, n: int | None = None) -> pd.DataFrame:
    """Punti medi fatti e subiti per periodo (Q1-Q4, supplementari) sul campione."""
    vuoto = pd.DataFrame(columns=["Periodo", "Fatti", "Subiti", "Diff"])
    if quarters is None or quarters.empty:
        return vuoto
    pids = set(partite_campione(bs, n).query("squadra_id == @sid")["partita_id"])
    q = quarters[(quarters["squadra_id"] == sid) & quarters["partita_id"].isin(pids)]
    if q.empty:
        return vuoto
    q = q.assign(Periodo=q["periodo"].map(lambda p: f"Q{p}" if p <= 4 else f"OT{p - 4}"))
    out = q.groupby(["periodo", "Periodo"])[["fatti", "subiti"]].mean().reset_index()
    out = out.rename(columns={"fatti": "Fatti", "subiti": "Subiti"})[["Periodo", "Fatti", "Subiti"]]
    out["Diff"] = out["Fatti"] - out["Subiti"]
    return out


# ------------------------------------------------------------------ andamento dei giocatori

CAMPIONI_GIOCATORE = ["Stagione", "Ultime 5", "Ultime 3", "Nelle vittorie", "Nelle sconfitte"]
COLONNE_GIOCATORE = [("partite", "PG", 0), ("minuti_pg", "Min", 1), ("punti_pg", "Punti", 1),
                     ("ts_pct", "TS%", 1), ("t3", "3P", None), ("t3_pct", "3P%", 1),
                     ("rimb_tot_pg", "Rimb", 1), ("assist_pg", "Ass", 1), ("perse_pg", "Perse", 1),
                     ("valutazione_pg", "Val", 1)]


def andamento_giocatori(bg: pd.DataFrame, bs: pd.DataFrame, sid: int, ids=None) -> pd.DataFrame:
    """Per ogni giocatore le medie su stagione, sue ultime 5 e 3 partite giocate, vittorie e sconfitte
    della squadra (righe: giocatore × campione)."""
    b = bg[(bg["squadra_id"] == sid) & bg["giocata"]]
    if ids is not None:
        b = b[b["giocatore_id"].isin(list(ids))]
    if b.empty:
        return pd.DataFrame()
    vinta = bs[bs["squadra_id"] == sid].set_index("partita_id")["vinta"]
    b = b.assign(_vinta=b["partita_id"].map(vinta)).sort_values(["data", "partita_id"])
    parti = [b.assign(campione="Stagione")]
    for k in (5, 3):
        parti.append(b.groupby("giocatore_id").tail(k).assign(campione=f"Ultime {k}"))
    parti.append(b[b["_vinta"] == True].assign(campione="Nelle vittorie"))
    parti.append(b[b["_vinta"] == False].assign(campione="Nelle sconfitte"))
    s = A.player_summary(pd.concat(parti, ignore_index=True).drop(columns="_vinta"), bs, by=["campione"])
    s["t3"] = [f"{N.it(m)}/{N.it(a)}" for m, a in zip(s["t3m_pg"], s["t3a_pg"])]
    s["ordine"] = s["campione"].map({c: i for i, c in enumerate(CAMPIONI_GIOCATORE)})
    return s.sort_values(["giocatore_id", "ordine"]).reset_index(drop=True)


def tabella_andamento(and_: pd.DataFrame, gid) -> pd.DataFrame:
    """La tabella di un giocatore: una riga per campione, valori in testo."""
    x = and_[and_["giocatore_id"] == gid] if not and_.empty else and_
    righe = []
    for r in x.itertuples():
        riga = {"Partite": r.campione}
        for col, etich, d in COLONNE_GIOCATORE:
            v = getattr(r, col)
            riga[etich] = v if d is None else ("–" if pd.isna(v) else N.it(v, d))
        righe.append(riga)
    return pd.DataFrame(righe)
