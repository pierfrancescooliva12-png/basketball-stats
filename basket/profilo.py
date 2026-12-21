"""Il giocatore in grafici: dove si distingue dal suo ruolo, come segna, partita per partita, vittorie
e sconfitte, costanza e confronto con i pari ruolo del campionato.

Sono i dati dietro le pagine a grafici del report individuale e i riquadri «Il giocatore in grafici»
della pagina Sviluppo. Tutto nasce dai tabellini e dai quintetti della cronaca: nessun modello
nascosto. Il gruppo di confronto è lo stesso delle schede di sviluppo (basket.sviluppo): i giocatori
di rotazione dello stesso campionato e dello stesso gruppo di ruolo."""

import contextlib

import numpy as np
import pandas as pd

from . import analysis as A
from . import scheda_giocatori as SG
from . import sviluppo as SV

FT = 0.44
MIN_PARI = 8                 # sotto questi giocatori nel ruolo il confronto è con tutto il campionato
MIN_PARTITE_SPLIT = 2        # partite per lato (vinte/perse, casa/trasferta) per mostrare il confronto
MEDIA_MOBILE = 5
POSS_MIN_PARTITA = 15       # possessi in campo in una partita perché i rating «con lui» abbiano senso
PCT_PARTITA = ["fg_pct", "t2_pct", "t3_pct", "tl_pct", "efg_pct", "ast_pct", "orb_pct", "drb_pct", "stl_pct",
               "blk_pct", "tov_pct", "ft_rate"]

NOMI_GRUPPO = {"esterni": "esterni", "ali": "ali", "lunghi": "lunghi"}


def _it(v, d=1, suf="") -> str:
    if v is None or pd.isna(v) or not np.isfinite(v):
        return "–"
    return f"{v:.{d}f}".replace(".", ",") + suf


def _div(a, b):
    return a / b if b else np.nan


# ------------------------------------------------------------------ il gruppo di confronto

def pari(ctx, sid: int, gid: str) -> dict | None:
    """{"me": riga del giocatore, "pari": giocatori di rotazione dello stesso ruolo nel campionato
    (lui compreso), "gruppo": esterni/ali/lunghi o None, "n": quanti sono}. Una volta per contesto."""
    memo = ctx.__dict__.setdefault("_profilo_pari", {})
    if (sid, gid) in memo:
        return memo[(sid, gid)]
    pl = ctx.players
    mia = pl[(pl["squadra_id"] == sid) & (pl["giocatore_id"] == gid)]
    if mia.empty:
        memo[(sid, gid)] = None
        return None
    camp = mia["campionato_id"].iloc[0]
    if "_profilo_rif" not in ctx.__dict__:
        ctx.__dict__["_profilo_rif"] = {}
    rif_memo = ctx.__dict__["_profilo_rif"]
    if camp not in rif_memo:
        rif = pl[(pl["campionato_id"] == camp) & (pl["minuti_pg"] >= SG.MINUTI_ROTAZIONE)
                 & (pl["partite"] >= 2)].copy()
        ana = SG.anagrafica(ctx.conn)
        rif["gruppo"] = SV._gruppi_lega(rif, ana)
        rif_memo[camp] = (rif, ana)
    rif, ana = rif_memo[camp]
    info = ana.loc[gid] if not ana.empty and gid in ana.index else {}
    g = SV.gruppo(info.get("ruolo") if len(info) else None, info.get("altezza_cm") if len(info) else None)
    stesso = rif[rif["gruppo"] == g] if g else rif.iloc[0:0]
    gruppo_ok = len(stesso) >= MIN_PARI
    p = (stesso if gruppo_ok else rif).copy()
    io = (p["squadra_id"] == sid) & (p["giocatore_id"] == gid)
    if not io.any():                       # pochi minuti: entra comunque nel confronto, segnato
        p = pd.concat([p, mia.assign(gruppo=g)], ignore_index=True)
        io = (p["squadra_id"] == sid) & (p["giocatore_id"] == gid)
    p["io"] = io.values
    out = {"me": p[p["io"]].iloc[0], "pari": p.reset_index(drop=True), "gruppo": g if gruppo_ok else None,
           "n": int((~p["io"]).sum()) + 1, "campionato": camp}
    memo[(sid, gid)] = out
    return out


def nome_gruppo(g: str | None) -> str:
    return NOMI_GRUPPO.get(g, "giocatori di rotazione") if g else "giocatori di rotazione"


# ------------------------------------------------------------------ dove si distingue

# (colonna, etichetta, più alto è meglio, decimali, suffisso, scala, volume minimo(p))
VOCI_DISTINGUE = [
    ("punti_p40", "Punti per 40 minuti", True, 1, "", 1, None),
    ("ts_pct", "Resa al tiro (TS%)", True, 0, "%", 1, lambda p: (p.fga or 0) >= 15),
    ("t3_pct", "Tiro da 3", True, 0, "%", 1, lambda p: (p.t3a or 0) >= 12),
    ("tl_pct", "Tiri liberi", True, 0, "%", 1, lambda p: (p.tla or 0) >= 8),
    ("ft_rate", "Liberi ogni 100 tiri", True, 0, "", 100, lambda p: (p.fga or 0) >= 15),
    ("ast_pct", "Assist ai compagni (AST%)", True, 0, "%", 1, None),
    ("tov_pct", "Palle perse (meno è meglio)", False, 0, "%", 1, lambda p: (p.fga or 0) >= 15),
    ("orb_pct", "Rimbalzo d'attacco", True, 1, "%", 1, None),
    ("drb_pct", "Rimbalzo difensivo", True, 1, "%", 1, None),
    ("stl_pct", "Recuperi", True, 1, "%", 1, None),
    ("blk_pct", "Stoppate", True, 1, "%", 1, None),
    ("falli_commessi_p40", "Falli (meno è meglio)", False, 1, "", 1, None),
]


def distingue(ctx, sid: int, gid: str) -> dict | None:
    """Ogni voce contro la mediana del ruolo: {"righe": [{voce, valore, mediana, testo, testo_mediana,
    pct (0-100: quota di pari ruolo che fa peggio), alto}], "gruppo", "n"}. Le righe sono ordinate dalla
    voce in cui spicca di più a quella in cui è più indietro."""
    x = pari(ctx, sid, gid)
    if x is None:
        return None
    me, p = x["me"], x["pari"]
    righe = []
    for col, voce, alto, dec, suf, scala, volume in VOCI_DISTINGUE:
        v = me.get(col)
        if v is None or pd.isna(v) or col not in p or (volume and not volume(me)):
            continue
        s = p[col].replace([np.inf, -np.inf], np.nan).dropna()
        if len(s) < MIN_PARI:
            continue
        pct = SG._pct(s, v)
        pct = pct if alto else 100 - pct
        med = float(s.median())
        righe.append({"chiave": col, "voce": voce, "valore": float(v) * scala, "mediana": med * scala,
                      "testo": _it(float(v) * scala, dec, suf), "testo_mediana": _it(med * scala, dec, suf),
                      "pct": float(pct), "alto": alto})
    if not righe:
        return None
    righe.sort(key=lambda r: -r["pct"])
    return {"righe": righe, "gruppo": x["gruppo"], "n": x["n"]}


# ------------------------------------------------------------------ come segna

def _dna(t2m, t3m, tlm) -> dict:
    tot = 2 * t2m + 3 * t3m + tlm
    return {"da2": 100 * _div(2 * t2m, tot), "da3": 100 * _div(3 * t3m, tot), "liberi": 100 * _div(tlm, tot)}


def come_segna(ctx, sid: int, gid: str) -> dict | None:
    """Da dove arrivano i punti e che tiri prende. {"dna": {"io": {da2, da3, liberi}, "ruolo": {...}},
    "dieta": [{zona, quota, ppt, quota_rif, ppt_rif, tiri}], "zone": True se dalla mappa di tiro,
    "liberi": {...}, "punti", "gruppo", "n"}. La dieta di tiro usa le zone del campo dove la cronaca
    ha le coordinate; altrove distingue tiri da 2 e da 3. Il riferimento è il ruolo (o il campionato
    per le zone)."""
    x = pari(ctx, sid, gid)
    if x is None:
        return None
    me, p = x["me"], x["pari"]
    altri = p[~p["io"]] if (~p["io"]).sum() >= MIN_PARI else p
    if not (me.get("fga") or 0) and not (me.get("tla") or 0):
        return None
    dna = {"io": _dna(me["t2m"], me["t3m"], me["tlm"]),
           "ruolo": _dna(altri["t2m"].sum(), altri["t3m"].sum(), altri["tlm"].sum())}
    dieta, zone = [], False
    try:
        from . import mappa_tiro as MT
        if MT.disponibile(ctx, sid):
            tiri, rif = MT.giocatore(ctx, gid, sid)
            if len(tiri) >= 15:
                z = MT.per_zona(tiri, rif)
                for r in z.itertuples():
                    if r.tiri or (r.quota_lega or 0) >= 3:
                        dieta.append({"zona": r.Zona, "quota": float(r.quota), "ppt": float(r.ppt) if r.tiri else np.nan,
                                      "quota_rif": float(r.quota_lega), "ppt_rif": float(r.ppt_lega),
                                      "tiri": int(r.tiri)})
                zone = bool(dieta)
    except Exception:
        dieta, zone = [], False
    if not dieta and (me.get("fga") or 0) > 0:
        fga_r = altri["t2a"].sum() + altri["t3a"].sum()
        for nome, m, a, vale in (("Tiri da 2", "t2m", "t2a", 2), ("Tiri da 3", "t3m", "t3a", 3)):
            dieta.append({"zona": nome, "quota": 100 * _div(me[a], me["fga"]),
                          "ppt": vale * _div(me[m], me[a]) if me[a] else np.nan,
                          "quota_rif": 100 * _div(altri[a].sum(), fga_r),
                          "ppt_rif": vale * _div(altri[m].sum(), altri[a].sum()), "tiri": int(me[a])})
    liberi = {"ogni100": 100 * _div(me["tla"], me["fga"]),
              "ogni100_rif": 100 * _div(altri["tla"].sum(), altri["t2a"].sum() + altri["t3a"].sum()),
              "pct": 100 * _div(me["tlm"], me["tla"]) if me["tla"] else np.nan,
              "pct_rif": 100 * _div(altri["tlm"].sum(), altri["tla"].sum()),
              "tentati": int(me["tla"]), "segnati": int(me["tlm"])}
    tiri_tot = me["fga"] + FT * me["tla"]
    return {"dna": dna, "dieta": dieta, "zone": zone, "liberi": liberi, "punti": float(me["punti"]),
            "pps": _div(me["punti"], tiri_tot), "quota3": 100 * _div(me["t3a"], me["fga"]),
            "quota3_rif": 100 * _div(altri["t3a"].sum(), altri["t2a"].sum() + altri["t3a"].sum()),
            "pps_rif": _div(altri["punti"].sum(), altri["fga"].sum() + FT * altri["tla"].sum()),
            "gruppo": x["gruppo"], "n": x["n"]}


# ------------------------------------------------------------------ partita per partita

def sigla_esito(vinta) -> str:
    """V/S (W/L nei report e nelle pagine in inglese)."""
    from . import lingua
    if lingua.inglese():
        return "W" if vinta else "L"
    return "V" if vinta else "S"


def sigla_campo(casa) -> str:
    """C/T: in casa o in trasferta (H/A in inglese)."""
    from . import lingua
    if lingua.inglese():
        return "H" if casa else "A"
    return "C" if casa else "T"


def _pm_partite(ctx) -> pd.DataFrame:
    """+/- di ogni giocatore in ogni partita, dai quintetti della cronaca (una volta per contesto)."""
    if "_profilo_pm" in ctx.__dict__:
        return ctx.__dict__["_profilo_pm"]
    st = ctx.stints
    if st is None or st.empty:
        out = pd.DataFrame(columns=["partita_id", "squadra_id", "giocatore_id", "pm", "ortg_on", "drtg_on", "net_on"])
    else:
        x = st[["partita_id", "squadra_id", "quintetto", "punti_fatti", "punti_subiti", "poss_fatti",
                "poss_subiti"]].copy()
        x["pm"] = x["punti_fatti"] - x["punti_subiti"]
        x = x.assign(giocatore_id=x["quintetto"].str.split(",")).explode("giocatore_id")
        out = x.groupby(["partita_id", "squadra_id", "giocatore_id"], as_index=False)[
            ["pm", "punti_fatti", "punti_subiti", "poss_fatti", "poss_subiti"]].sum()
        # la squadra con lui in campo in quella partita: ogni 100 possessi (con pochi possessi non dice niente)
        ok = (out["poss_fatti"] >= POSS_MIN_PARTITA) & (out["poss_subiti"] >= POSS_MIN_PARTITA)
        out["ortg_on"] = (100 * out["punti_fatti"] / out["poss_fatti"].where(ok)).astype(float)
        out["drtg_on"] = (100 * out["punti_subiti"] / out["poss_subiti"].where(ok)).astype(float)
        out["net_on"] = out["ortg_on"] - out["drtg_on"]
    ctx.__dict__["_profilo_pm"] = out
    return out


def partite(ctx, sid: int, gid: str) -> pd.DataFrame:
    """Una riga per partita giocata, in ordine di data: tabellino, risultato della squadra, resa al
    tiro (ts), quota di azioni chiuse (usg), punti per azione (ppa), +/- in campo (pm, dove c'è la
    cronaca) e la media mobile della valutazione."""
    bg = ctx.bg
    g = bg[(bg["giocatore_id"] == gid) & (bg["squadra_id"] == sid) & (bg["minuti"].fillna(0) > 0)].copy()
    if g.empty:
        return g
    bs = ctx.bs
    sq = bs[bs["squadra_id"] == sid][["partita_id", "vinta", "punti", "punti_subiti", "minuti", "t2a", "t3a",
                                     "tla", "perse"]].rename(
        columns={"punti": "sq_punti", "punti_subiti": "sq_subiti", "minuti": "sq_minuti", "t2a": "sq_t2a",
                 "t3a": "sq_t3a", "tla": "sq_tla", "perse": "sq_perse"})
    g = g.merge(sq, on="partita_id", how="left")
    g = g.merge(_pm_partite(ctx)[lambda d: (d["squadra_id"] == sid) & (d["giocatore_id"] == gid)][
        ["partita_id", "pm", "ortg_on", "drtg_on", "net_on"]], on="partita_id", how="left")
    # le percentuali individuali partita per partita, con le stesse formule della stagione
    with contextlib.suppress(KeyError, ValueError, TypeError):    # lega senza le colonne che servono: niente quote
        av = A._player_summary(g.assign(giocata=True)[list(bg.columns)], bs, by=["partita_id"])
        g = g.merge(av[["partita_id", *PCT_PARTITA]], on="partita_id", how="left")
    for c in PCT_PARTITA:
        if c not in g:
            g[c] = np.nan
    g = g.sort_values(["data", "giornata"]).reset_index(drop=True)
    tiri = g["t2a"] + g["t3a"] + FT * g["tla"]
    azioni = tiri + g["perse"]
    sq_azioni = g["sq_t2a"] + g["sq_t3a"] + FT * g["sq_tla"] + g["sq_perse"]
    sq_min = g["sq_minuti"].where(g["sq_minuti"] > 0, 200.0)
    g["tiri"] = tiri
    g["ts"] = (100 * g["punti"] / (2 * tiri)).where(tiri >= 3)        # con meno di 3 tiri non dice niente
    g["usg"] = (100 * azioni * (sq_min / 5) / (g["minuti"] * sq_azioni)).where((g["minuti"] >= 5) & (sq_azioni > 0))
    g["ppa"] = (g["punti"] / azioni).where(azioni >= 3)
    g["scarto"] = g["sq_punti"] - g["sq_subiti"]
    g["risultato"] = [f"{sigla_esito(v)} {int(a)}-{int(b)}" if pd.notna(a) and pd.notna(b) and pd.notna(v) else "–"
                      for v, a, b in zip(g["vinta"], g["sq_punti"], g["sq_subiti"], strict=True)]
    g["val_mm"] = g["valutazione"].rolling(MEDIA_MOBILE, min_periods=3).mean()
    return g


def lettura_andamento(log: pd.DataFrame) -> str:
    """Una riga su come sta andando: la media delle ultime partite contro quella della stagione."""
    if len(log) < MEDIA_MOBILE + 2:
        return ""
    ult, tutte = log["valutazione"].tail(MEDIA_MOBILE).mean(), log["valutazione"].mean()
    d = ult - tutte
    if abs(d) < max(1.5, 0.15 * abs(tutte)):
        return (f"Nelle ultime {MEDIA_MOBILE} partite la valutazione media è {_it(ult)}, in linea con la "
                f"stagione ({_it(tutte)}).")
    verso = "sopra" if d > 0 else "sotto"
    return (f"Nelle ultime {MEDIA_MOBILE} partite la valutazione media è {_it(ult)}, {verso} la media della "
            f"stagione ({_it(tutte)}).")


def uso_e_resa(log: pd.DataFrame) -> dict | None:
    """Rende di più o di meno quando chiude più azioni? Le partite divise a metà sulla quota di
    azioni chiuse: {"tante": {usg, ts, n}, "poche": {...}, "frase"}; None con meno di 6 partite utili."""
    x = log.dropna(subset=["usg", "ts"])
    if len(x) < 6:
        return None
    soglia = x["usg"].median()
    alte, basse = x[x["usg"] >= soglia], x[x["usg"] < soglia]
    if len(alte) < 3 or len(basse) < 3:
        return None

    def ts(d):
        t = d["tiri"].sum()
        return 100 * d["punti"].sum() / (2 * t) if t else np.nan
    a, b = ts(alte), ts(basse)
    diff = a - b
    if abs(diff) < 4:
        frase = "La resa al tiro resta la stessa quando chiude più azioni e quando ne chiude meno."
    elif diff > 0:
        frase = "Quando chiude più azioni rende anche di più al tiro."
    else:
        frase = "Quando chiude più azioni la resa al tiro scende."
    return {"tante": {"usg": float(alte["usg"].mean()), "ts": float(a), "n": int(len(alte))},
            "poche": {"usg": float(basse["usg"].mean()), "ts": float(b), "n": int(len(basse))},
            "soglia": float(soglia), "media_ts": float(ts(x)), "frase": frase}


# ------------------------------------------------------------------ costanza

def costanza(ctx, sid: int, gid: str, log: pd.DataFrame | None = None) -> dict | None:
    """Quanto è regolare nei punti: {"punti": lista, "vinte": lista, "mediana", "basso", "alto" (la
    fascia in cui cade la metà centrale delle partite), "minimo", "massimo", "doppia_cifra", "n",
    "pct" (quota di pari ruolo meno regolari, None se non si può dire), "frase"}."""
    log = partite(ctx, sid, gid) if log is None else log
    if len(log) < 5:
        return None
    s = log["punti"].astype(float)
    q1, med, q3 = (float(s.quantile(q)) for q in (0.25, 0.5, 0.75))
    dentro = int(((s >= np.floor(q1)) & (s <= np.ceil(q3))).sum())
    pct = None
    x = pari(ctx, sid, gid)
    if x is not None and "punti_cv" in x["pari"] and pd.notna(x["me"].get("punti_cv")):
        cv = x["pari"]["punti_cv"].replace([np.inf, -np.inf], np.nan).dropna()
        if len(cv) >= MIN_PARI:
            pct = float(100 - SG._pct(cv, x["me"]["punti_cv"]))
    frase = (f"In {dentro} partite su {len(s)} ha segnato tra {int(np.floor(q1))} e {int(np.ceil(q3))} punti. "
             f"Il minimo è {int(s.min())}, il massimo {int(s.max())}.")
    return {"punti": s.tolist(), "vinte": [bool(v) if pd.notna(v) else None for v in log["vinta"]],
            "mediana": med, "basso": q1, "alto": q3, "minimo": float(s.min()), "massimo": float(s.max()),
            "doppia_cifra": int((s >= 10).sum()), "n": int(len(s)), "dentro": dentro, "pct": pct, "frase": frase}


# ------------------------------------------------------------------ vittorie e sconfitte, casa e trasferta

VOCI_SPLIT = [("minuti", "Minuti", 1, ""), ("punti", "Punti", 1, ""), ("ts", "Resa al tiro (TS%)", 0, "%"),
              ("rimb_tot", "Rimbalzi", 1, ""), ("assist", "Assist", 1, ""), ("perse", "Palle perse", 1, ""),
              ("valutazione", "Valutazione", 1, ""), ("pm", "+/- in campo", 1, "")]


def _riga_split(d: pd.DataFrame) -> dict:
    tiri = d["tiri"].sum()
    out = {"n": int(len(d))}
    for k, _, _, _ in VOCI_SPLIT:
        if k == "ts":
            out[k] = 100 * d["punti"].sum() / (2 * tiri) if tiri else np.nan
        elif k == "pm":
            out[k] = float(d["pm"].mean()) if d["pm"].notna().any() else np.nan
        else:
            out[k] = float(d[k].mean()) if len(d) else np.nan
    return out


def splits(log: pd.DataFrame) -> list[dict]:
    """Due confronti sulle sue partite: [{"titolo", "a": etichetta, "b": etichetta, "righe": [{voce,
    a, b, testo_a, testo_b, diff}], "na", "nb", "frase"}] per vittorie/sconfitte e casa/trasferta. Un
    confronto manca se uno dei due lati ha meno di 2 partite."""
    if log.empty:
        return []
    out = []
    for titolo, col, ea, eb, nelle, alle in (
            ("Vittorie e sconfitte", "vinta", "Vittorie", "Sconfitte", "Nelle vittorie", "alle sconfitte"),
            ("Casa e trasferta", "casa", "In casa", "In trasferta", "In casa", "alla trasferta")):
        ok = log[log[col].notna()]
        da, db = ok[ok[col].astype(bool)], ok[~ok[col].astype(bool)]
        if len(da) < MIN_PARTITE_SPLIT or len(db) < MIN_PARTITE_SPLIT:
            continue
        a, b = _riga_split(da), _riga_split(db)
        righe = []
        for k, voce, dec, suf in VOCI_SPLIT:
            if pd.isna(a[k]) and pd.isna(b[k]):
                continue
            segno = "+" if k == "pm" else ""
            ta = (segno if k == "pm" and pd.notna(a[k]) and a[k] > 0 else "") + _it(a[k], dec, suf)
            tb = (segno if k == "pm" and pd.notna(b[k]) and b[k] > 0 else "") + _it(b[k], dec, suf)
            righe.append({"chiave": k, "voce": voce, "a": a[k], "b": b[k], "testo_a": ta, "testo_b": tb,
                          "diff": a[k] - b[k] if pd.notna(a[k]) and pd.notna(b[k]) else np.nan})
        dp, dt = a["punti"] - b["punti"], a["ts"] - b["ts"]
        pezzi = []
        if abs(dp) >= 2:
            pezzi.append(f"{_it(abs(dp))} punti in {'più' if dp > 0 else 'meno'}")
        if pd.notna(dt) and abs(dt) >= 5:
            pezzi.append(f"resa al tiro {'più alta' if dt > 0 else 'più bassa'} di {_it(abs(dt), 0)} punti percentuali")
        frase = (f"{nelle}: " + " e ".join(pezzi) + f" rispetto {alle}.") if pezzi else \
            f"Numeri simili: {ea.lower()} e {eb.lower()}."
        out.append({"titolo": titolo, "a": ea, "b": eb, "na": a["n"], "nb": b["n"], "righe": righe, "frase": frase})
    return out


# ------------------------------------------------------------------ tra i pari ruolo

# le caratteristiche di stile su cui si misura la somiglianza
STILE = ["punti_p40", "usg_pct", "ts_pct", "t3a_rate", "ft_rate", "ast_pct", "tov_pct", "orb_pct", "drb_pct",
         "stl_pct", "blk_pct"]
# (colonna, sigla, più alto è meglio, decimali, suffisso) della tabella dei giocatori simili
MIN_TRIPLE_GRAFICO = 10                      # triple tentate in stagione per entrare nel grafico del tiro da 3
VOCI_PARI = [("minuti_pg", "MIN", None, 1, ""), ("punti_p40", "PT/40", True, 1, ""), ("ts_pct", "TS%", True, 0, "%"),
             ("usg_pct", "USG%", None, 0, "%"), ("t3_pct", "3P%", True, 0, "%"), ("ast_pct", "AST%", True, 0, "%"),
             ("tov_pct", "PERSE%", False, 0, "%"), ("trb_pct", "RIM%", True, 1, "%"), ("stl_pct", "REC%", True, 1, "%"),
             ("blk_pct", "STOP%", True, 1, "%")]


def tra_i_pari(ctx, sid: int, gid: str, n: int = 6) -> dict | None:
    """Il giocatore tra i pari ruolo: {"punti": tabella per i grafici (giocatore, squadra, usg_pct,
    ts_pct, ast_pct, tov_pct, io, simile), "mediane": {...}, "simili": [{giocatore, squadra,
    somiglianza, celle: [{sigla, testo, pct}]}] con lui in prima riga, "voci": sigle, "gruppo", "n"}.
    I simili sono i pari ruolo di altre squadre con lo stile più vicino (distanza sulle
    caratteristiche standardizzate)."""
    x = pari(ctx, sid, gid)
    if x is None or x["n"] < MIN_PARI:
        return None
    p = x["pari"].copy()
    feats = [f for f in STILE if f in p.columns]
    X = p[feats].astype(float).replace([np.inf, -np.inf], np.nan)
    mu, sd = X.mean(), X.std().replace(0, 1)
    Z = ((X - mu) / sd).fillna(0).clip(-3, 3)
    zr = Z[p["io"].values].iloc[0]
    p["distanza"] = np.sqrt(((Z - zr) ** 2).sum(axis=1))
    p["somiglianza"] = (100 * np.exp(-(p["distanza"] ** 2) / (2 * len(feats)))).round(0)
    cand = p[(~p["io"]) & (p["squadra_id"] != sid)].sort_values("distanza").head(n)
    p["simile"] = p.index.isin(cand.index)

    def celle(r):
        out = []
        for col, sigla, alto, dec, suf in VOCI_PARI:
            v = r.get(col)
            ok = v is not None and pd.notna(v) and np.isfinite(v)
            pct = None
            if ok and alto is not None:
                s = p[col].replace([np.inf, -np.inf], np.nan).dropna()
                pct = SG._pct(s, v) if alto else 100 - SG._pct(s, v)
            out.append({"sigla": sigla, "testo": _it(v, dec, suf) if ok else "–", "pct": pct})
        return out
    me = p[p["io"]].iloc[0]
    simili = [{"giocatore": me["giocatore"], "squadra": me["squadra"], "somiglianza": None, "io": True,
               "celle": celle(me)}]
    for _, r in cand.iterrows():
        simili.append({"giocatore": r["giocatore"], "squadra": r["squadra"], "somiglianza": float(r["somiglianza"]),
                       "io": False, "celle": celle(r)})
    p = p.copy()
    # la percentuale da 3 conta nei grafici solo con abbastanza tentativi
    p["t3_pct_graf"] = p["t3_pct"].where(p["t3a"].fillna(0) >= MIN_TRIPLE_GRAFICO) if "t3a" in p else np.nan
    misure = ["usg_pct", "ts_pct", "ast_pct", "tov_pct", "t3a_rate", "t3_pct_graf", "orb_pct", "drb_pct"]
    for c in misure:
        if c not in p:
            p[c] = np.nan
    cols = ["giocatore", "squadra", *misure, "io", "simile"]
    return {"punti": p[cols].copy(), "mediane": {c: float(p[c].median()) for c in misure},
            "simili": simili, "voci": [v[1] for v in VOCI_PARI], "gruppo": x["gruppo"], "n": x["n"]}


# le colonne della stagione per la riga di media nella tabella «partita per partita · statistiche avanzate»
STAGIONE_AVANZATE = ["poss_pg", "ppp", "usg_pct", "efg_pct", "ts_pct", "ft_ratio", "tov_pct", "ast_pct", "orb_pct",
                     "drb_pct", "stl_pct", "blk_pct", "ortg_on", "drtg_on", "net_on"]


def stagione_avanzate(ctx, sid: int, gid: str) -> dict:
    """I valori della stagione per le colonne avanzate (vuoto se il giocatore non è nella tabella)."""
    try:
        from . import statistiche as STAT
        t = STAT.tabella(ctx)
        r = t[(t["squadra_id"] == sid) & (t["giocatore_id"] == gid)]
    except (KeyError, ValueError, TypeError):
        return {}
    if r.empty:
        return {}
    return {c: float(r.iloc[0][c]) for c in STAGIONE_AVANZATE if c in r and pd.notna(r.iloc[0][c])}


def profilo(ctx, sid: int, gid: str) -> dict:
    """Tutto insieme, per il report: ogni parte è None (o vuota) quando i dati non bastano."""
    log = partite(ctx, sid, gid)
    return {"distingue": distingue(ctx, sid, gid), "come_segna": come_segna(ctx, sid, gid), "partite": log,
            "stagione": stagione_avanzate(ctx, sid, gid),
            "andamento": lettura_andamento(log), "uso_resa": uso_e_resa(log) if not log.empty else None,
            "costanza": costanza(ctx, sid, gid, log), "splits": splits(log), "pari": tra_i_pari(ctx, sid, gid)}
