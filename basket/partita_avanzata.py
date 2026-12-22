"""Statistiche avanzate di una partita, per il post-partita:

- per_quarto: per ogni periodo e squadra punti, possessi, ritmo, Off rating, TS%, OREB%, TOV%, perse con
  recupero avversario e FT rate (dalla cronaca);
- attesi: i punti reali contro quelli attesi, situazione per situazione (dopo canestro subito, rimbalzo
  difensivo, palla persa senza recupero, recupero, rimbalzo offensivo): atteso = azioni × punti per
  azione medi del campionato in quella situazione; più la serie nel tempo per il grafico;
- box_avanzato: per giocatore possessi usati, punti per possesso, USG%, TS%, TOV%, AST%, OREB%, DREB%,
  recuperi %, stoppate % e Off/Def/Net rating della squadra con lui in campo;
- quintetti: per quintetto minuti, punti fatti e subiti, possessi, ratings, eFG%, TOV% e stop consecutivi
  (tre difese di fila senza subire punti).
"""

import numpy as np
import pandas as pd

from . import analysis as A
from . import pbp as P

TIRI = ["tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato"]
SITUAZIONI = [("canestro_subito", "Dopo un canestro subito"), ("rimbalzo_dif", "Dopo un rimbalzo difensivo"),
              ("persa_avv", "Dopo una palla persa senza recupero"), ("recupero", "Dopo un recupero"),
              ("rimbalzo_off", "Dopo un rimbalzo offensivo"), ("altre", "Inizio periodo e altre")]


def _conta(e: pd.DataFrame, tipi) -> int:
    return int(e["tipo"].isin([tipi] if isinstance(tipi, str) else tipi).sum())


def _riga(e: pd.DataFrame, o: pd.DataFrame, durata: float) -> dict:
    """Voci di una squadra (eventi e) contro l'avversaria (eventi o) in un tratto di durata secondi."""
    pts = float(e["punti"].sum())
    fga, fta = _conta(e, TIRI), _conta(e, ["tl_fatto", "tl_sbagliato"])
    orb, drb_o = _conta(e, "rimb_off"), _conta(o, "rimb_dif")
    tov, rec_o = _conta(e, "persa"), _conta(o, "recupero")
    poss = fga - orb + tov + 0.44 * fta
    return {"punti": int(pts), "possessi": poss, "ritmo": poss * 2400 / durata if durata else None,
            "ortg": 100 * pts / poss if poss > 0 else None,
            "ts_pct": 100 * pts / (2 * (fga + 0.44 * fta)) if fga + fta else None,
            "orb_pct": 100 * orb / (orb + drb_o) if orb + drb_o else None,
            "tov_pct": 100 * tov / poss if poss > 0 else None,
            "ltov_pct": 100 * min(rec_o, tov) / poss if poss > 0 else None,
            "ft_rate": fta / fga if fga else None}


def per_quarto(ctx, sid: int, pid: str) -> pd.DataFrame:
    """Una riga per periodo e squadra: periodo, squadra_id, e le voci di _riga."""
    ev = ctx.ev
    if ev is None or ev.empty:
        return pd.DataFrame()
    e = ev[ev["partita_id"] == pid]
    if e.empty:
        return pd.DataFrame()
    avv = int(e.loc[e["squadra_id"] != sid, "squadra_id"].iloc[0]) if (e["squadra_id"] != sid).any() else None
    righe = []
    for p, q in e.groupby("periodo"):
        durata = 600 if p <= 4 else 300
        for s, altra in ((sid, avv), (avv, sid)):
            if s is None:
                continue
            righe.append({"periodo": int(p), "squadra_id": s,
                          **_riga(q[q["squadra_id"] == s], q[q["squadra_id"] == altra], durata)})
    return pd.DataFrame(righe)


def _ppp_lega(ctx, camp: str) -> dict:
    chiave = f"_ppp_lega_{camp}"
    if chiave not in ctx.__dict__:
        az = ctx.azioni
        az = az[az["campionato_id"] == camp].assign(
            origine=lambda d: d["origine"].where(d["origine"].isin([k for k, _ in SITUAZIONI]), "altre"))
        ctx.__dict__[chiave] = az.groupby("origine")["punti"].mean().to_dict()
    return ctx.__dict__[chiave]


def attesi(ctx, sid: int, pid: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tabella: situazione, per ogni squadra azioni/attesi/reali/differenza; serie: squadra_id, secondi,
    reali e attesi cumulati)."""
    az = ctx.azioni
    if az is None or az.empty:
        return pd.DataFrame(), pd.DataFrame()
    a = az[az["partita_id"] == pid].sort_values("inizio")
    if a.empty:
        return pd.DataFrame(), pd.DataFrame()
    ppp = _ppp_lega(ctx, a["campionato_id"].iloc[0])
    a = a.assign(origine=a["origine"].where(a["origine"].isin([k for k, _ in SITUAZIONI]), "altre"))
    a = a.assign(atteso=a["origine"].map(ppp).fillna(0.0))
    avv = int(a.loc[a["squadra_id"] != sid, "squadra_id"].iloc[0]) if (a["squadra_id"] != sid).any() else None
    righe = []
    for k, nome in SITUAZIONI + [("totale", "Totale")]:
        r = {"chiave": k, "situazione": nome}
        for pre, s in (("", sid), ("opp_", avv)):
            x = a[(a["squadra_id"] == s) & ((a["origine"] == k) if k != "totale" else True)]
            r[pre + "azioni"] = len(x)
            r[pre + "attesi"] = float(x["atteso"].sum())
            r[pre + "reali"] = int(x["punti"].sum())
            r[pre + "diff"] = r[pre + "reali"] - r[pre + "attesi"]
            r[pre + "ppp_lega"] = ppp.get(k) if k != "totale" else None
        righe.append(r)
    serie = []
    for s in (sid, avv):
        x = a[a["squadra_id"] == s]
        serie.append(pd.DataFrame({"squadra_id": s, "secondi": x["inizio"].astype(float),
                                   "reali": x["punti"].cumsum(), "attesi": x["atteso"].cumsum()}))
    return pd.DataFrame(righe), pd.concat(serie, ignore_index=True)


def _on_court(st: pd.DataFrame, gid: str) -> dict:
    on = st[st["quintetto"].astype(str).str.split(",").map(lambda q: gid in q)]
    pf, ps = float(on["punti_fatti"].sum()), float(on["punti_subiti"].sum())
    pof, pos = float(on["poss_fatti"].sum()), float(on["poss_subiti"].sum())
    o = 100 * pf / pof if pof > 0 else None
    d = 100 * ps / pos if pos > 0 else None
    return {"ortg_on": o, "drtg_on": d, "net_on": o - d if o is not None and d is not None else None}


def box_avanzato(ctx, sid: int, pid: str) -> pd.DataFrame:
    bg, bs = ctx.bg_tutti, ctx.bs_tutte          # anche una squadra ospite (fuori conference)
    g = bg[(bg["partita_id"] == pid) & (bg["squadra_id"] == sid) & bg["giocata"]]
    if g.empty:
        return pd.DataFrame()
    s = A.player_summary(g.assign(affidabile=True), bs[bs["partita_id"] == pid])
    s["poss_usati"] = s["fga"] + 0.44 * s["tla"] + s["perse"]
    s["ppp"] = s["punti"] / s["poss_usati"].where(s["poss_usati"] > 0)
    from .rotazioni_partita import stints_partita
    st = stints_partita(ctx, pid)
    st = st[st["squadra_id"] == sid] if not st.empty else pd.DataFrame()
    on = pd.DataFrame([{"giocatore_id": x, **_on_court(st, x)} for x in s["giocatore_id"]]) if not st.empty \
        else pd.DataFrame({"giocatore_id": s["giocatore_id"], "ortg_on": None, "drtg_on": None, "net_on": None})
    s = s.merge(on, on="giocatore_id", how="left")
    cols = ["giocatore_id", "giocatore", "minuti", "punti", "poss_usati", "ppp", "usg_pct", "ts_pct", "efg_pct",
            "tov_pct", "ast_pct", "orb_pct", "drb_pct", "stl_pct", "blk_pct", "ortg_on", "drtg_on", "net_on"]
    return s[cols].sort_values("minuti", ascending=False).reset_index(drop=True)


def _stop_consecutivi(az: pd.DataFrame, sid: int) -> list[float]:
    """Gli istanti in cui la squadra completa tre difese di fila senza subire punti (si riparte da zero
    dopo ogni terna e a ogni periodo)."""
    dif = az[az["avversario_id"] == sid].sort_values("inizio")
    out, fila, periodo = [], 0, None
    for x in dif.itertuples():
        if x.periodo != periodo:
            fila, periodo = 0, x.periodo
        fila = fila + 1 if x.punti == 0 else 0
        if fila == 3:
            out.append(float(x.inizio))
            fila = 0
    return out


def _voci_tratto(ee: pd.DataFrame, oo: pd.DataFrame) -> dict:
    """Le statistiche di base di una squadra (eventi ee) contro l'avversaria (eventi oo) in un tratto."""
    t2m, t2a = _conta(ee, "tiro2_fatto"), _conta(ee, ["tiro2_fatto", "tiro2_sbagliato"])
    t3m, t3a = _conta(ee, "tiro3_fatto"), _conta(ee, ["tiro3_fatto", "tiro3_sbagliato"])
    tlm, tla = _conta(ee, "tl_fatto"), _conta(ee, ["tl_fatto", "tl_sbagliato"])
    return {"t2m": t2m, "t2a": t2a, "t3m": t3m, "t3a": t3a, "tlm": tlm, "tla": tla,
            "rimb_off": _conta(ee, "rimb_off"), "rimb_dif": _conta(ee, "rimb_dif"), "assist": _conta(ee, "assist"),
            "perse": _conta(ee, "persa"), "recuperi": _conta(ee, "recupero"), "stoppate": _conta(ee, "stoppata"),
            "opp_rimb_off": _conta(oo, "rimb_off"), "opp_rimb_dif": _conta(oo, "rimb_dif")}


MINUTI_MIN_QUINTETTO = 1.0     # sotto il minuto in campo un quintetto non si analizza


def quintetti_analizzati(ctx, sid: int, pid: str) -> tuple[pd.DataFrame, str]:
    """(quintetti con almeno un minuto in campo, frase sugli esclusi: quanti e per quanti minuti in tutto)."""
    q = quintetti(ctx, sid, pid)
    if q.empty:
        return q, ""
    corti = q[q["minuti"] < MINUTI_MIN_QUINTETTO]
    q = q[q["minuti"] >= MINUTI_MIN_QUINTETTO].reset_index(drop=True)
    if corti.empty:
        return q, ""
    n, m = len(corti), corti["minuti"].sum()
    durata = f"{m:.1f}".replace(".", ",")
    cosa = "1 quintetto rimasto" if n == 1 else f"{n} quintetti rimasti"
    return q, f"Non analizzati {cosa} in campo meno di un minuto ({durata}' in tutto)."


def quintetti(ctx, sid: int, pid: str, minuti_min: float = 0.0) -> pd.DataFrame:
    """Ogni quintetto della squadra nella partita, per minuti: statistiche di base (punti, tiri, rimbalzi,
    assist, perse, recuperi, stoppate) e avanzate (possessi, ratings, eFG%, TS%, TOV%, OREB%, DREB%, stop
    consecutivi). Gli eventi contano nel quintetto in campo nell'istante in cui avvengono."""
    from .rotazioni_partita import stints_partita
    st = stints_partita(ctx, pid)
    if st is None or st.empty:
        return pd.DataFrame()
    s = st[(st["partita_id"] == pid) & (st["squadra_id"] == sid)]
    if s.empty or ctx.ev.empty:                  # lega intera (NCAA «Tutte»): la cronaca non è caricata
        return pd.DataFrame()
    ev = ctx.ev[ctx.ev["partita_id"] == pid]
    e, o = ev[ev["squadra_id"] == sid], ev[ev["squadra_id"] != sid]
    az = ctx.azioni[ctx.azioni["partita_id"] == pid]
    stop = np.array(_stop_consecutivi(az, sid))
    nomi = ctx.nomi_giocatori
    righe = []
    for q, x in s.groupby("quintetto"):
        sec = float((x["fine"] - x["inizio"]).sum())
        if sec <= 0 or sec < 60 * minuti_min:
            continue
        de, do = np.zeros(len(e), dtype=bool), np.zeros(len(o), dtype=bool)
        n_stop = 0
        for a, b in zip(x["inizio"], x["fine"], strict=True):
            de |= ((e["secondi"] > a) & (e["secondi"] <= b)).to_numpy()
            do |= ((o["secondi"] > a) & (o["secondi"] <= b)).to_numpy()
            n_stop += int(((stop > a) & (stop <= b)).sum()) if len(stop) else 0
        v = _voci_tratto(e[de], o[do])
        fga, fgm = v["t2a"] + v["t3a"], v["t2m"] + v["t3m"]
        pf, ps = int(x["punti_fatti"].sum()), int(x["punti_subiti"].sum())
        pof, pos = float(x["poss_fatti"].sum()), float(x["poss_subiti"].sum())
        o_r = 100 * pf / pof if pof > 0 else None
        d_r = 100 * ps / pos if pos > 0 else None
        orb_c, drb_c = v["rimb_off"] + v["opp_rimb_dif"], v["rimb_dif"] + v["opp_rimb_off"]
        righe.append({"quintetto": q, "giocatori": P.name_lineup(str(q), nomi),
                      "minuti": sec / 60, "punti_fatti": pf, "punti_subiti": ps, "piu_meno": pf - ps, **v,
                      "possessi": (pof + pos) / 2, "ortg": o_r, "drtg": d_r,
                      "net": o_r - d_r if o_r is not None and d_r is not None else None,
                      "efg_pct": 100 * (fgm + 0.5 * v["t3m"]) / fga if fga else None,
                      "ts_pct": 100 * pf / (2 * (fga + 0.44 * v["tla"])) if fga + v["tla"] else None,
                      "tov_pct": 100 * v["perse"] / (fga + 0.44 * v["tla"] + v["perse"])
                      if fga + v["tla"] + v["perse"] else None,
                      "orb_pct": 100 * v["rimb_off"] / orb_c if orb_c else None,
                      "drb_pct": 100 * v["rimb_dif"] / drb_c if drb_c else None,
                      "stop3": n_stop})
    out = pd.DataFrame(righe)
    return out.sort_values("minuti", ascending=False).reset_index(drop=True) if not out.empty else out


def stop_totali(ctx, sid: int, pid: str) -> int:
    az = ctx.azioni
    return len(_stop_consecutivi(az[az["partita_id"] == pid], sid)) if az is not None and not az.empty else 0
