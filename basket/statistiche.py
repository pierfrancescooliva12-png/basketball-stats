"""Tutte le statistiche del giocatore, per categoria: valore e percentile tra i pari ruolo del campionato.

Una voce compare solo se si può calcolare con i dati di quella lega e di quel giocatore: niente
caselle vuote. Le voci di tiro per zona usano le coordinate dove ci sono (ferro, angolo), altrimenti
la zona scritta in cronaca (in area, da 2 fuori area); quelle «con lui in campo» chiedono i quintetti.
Le formule sono le stesse del resto della piattaforma (analysis, avanzate): qui si aggiungono solo
quelle che mancavano."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import analysis as A
from . import avanzate as AV
from . import mappa_tiro as MT
from . import profilo as P

MIN_PARI_VOCE = 8           # sotto questi valori nel gruppo il percentile non si calcola
MIN_TIRI_ZONA = 5           # tiri in una zona perché i punti per tiro abbiano senso
MIN_POSS_ON = 100           # possessi in campo per le voci «con lui in campo»
QUOTA_COORDINATE = 0.8      # quota di tiri con coordinate perché la lega usi le zone del campo
RESA_AREA_CREDIBILE = (0.35, 0.85)   # % al tiro in area della lega perché la zona della cronaca sia credibile


@dataclass(frozen=True)
class Voce:
    col: str
    sigla: str
    nome: str
    dec: int = 1
    suf: str = ""
    verso: int = 1          # 1: più alto è meglio · -1: più basso è meglio · 0: descrive (nessun giudizio)
    segno: bool = False     # il valore si scrive con il segno (differenze con/senza)


V = Voce
SEZIONI: list[tuple[str, str, str, list[Voce]]] = [
    ("partita", "A partita", "produzione e resa, a partita", [
        V("partite", "GP", "Partite giocate", 0, "", 0), V("minuti_pg", "MIN", "Minuti", 1, "", 0),
        V("poss_pg", "POSS", "Azioni chiuse (tiri, liberi, perse)", 1, "", 0),
        V("usg_pct", "USG%", "Quota delle azioni di squadra che chiude", 1, "%", 0),
        V("punti_pg", "PTS", "Punti"), V("ppp", "PPP", "Punti per azione chiusa", 2),
        V("fg_pct", "FG%", "Tiro dal campo", 1, "%"), V("t2_pct", "2P%", "Tiro da 2", 1, "%"),
        V("t3_pct", "3P%", "Tiro da 3", 1, "%"), V("tl_pct", "FT%", "Tiri liberi", 1, "%"),
        V("efg_pct", "eFG%", "Tiro effettivo (la tripla vale di più)", 1, "%"),
        V("ts_pct", "TS%", "Tiro reale (liberi compresi)", 1, "%"),
        V("rimb_off_pg", "ORB", "Rimbalzi d'attacco"), V("rimb_dif_pg", "DRB", "Rimbalzi difensivi"),
        V("assist_pg", "AST", "Assist"), V("perse_pg", "TOV", "Palle perse", 1, "", -1),
        V("recuperate_pg", "ST", "Palle recuperate"), V("stoppate_pg", "BLK", "Stoppate"),
        V("valutazione_pg", "VAL", "Valutazione"),
    ]),
    ("interno", "Tiro da vicino", "", [                 # titolo e voci dipendono dai dati della lega
        V("int_m_pg", "{I} FGM", "Canestri {i}"), V("int_a_pg", "{I} FGA", "Tiri {i}", 1, "", 0),
        V("int_pps", "{I} PPS", "Punti per tiro {i}", 2),
        V("int_freq", "{I} FREQ", "Quota dei suoi tiri presi {i}", 1, "%", 0),
    ]),
    ("media", "Tiro dalla media", "", [
        V("mid_m_pg", "MID FGM", "Canestri {m}"), V("mid_a_pg", "MID FGA", "Tiri {m}", 1, "", 0),
        V("mid_pps", "MID PPS", "Punti per tiro {m}", 2),
        V("mid_freq", "MID FREQ", "Quota dei suoi tiri presi {m}", 1, "%", 0),
    ]),
    ("fuori", "Tiro da 3", "", [
        V("t3m_pg", "3PM", "Triple segnate"), V("t3a_pg", "3PA", "Triple tentate", 1, "", 0),
        V("t3_pct", "3P%", "Tiro da 3", 1, "%"),
        V("t3a_rate", "3P FREQ", "Quota dei suoi tiri presi da 3", 1, "%", 0),
        V("c3_pps", "C3 PPS", "Punti per tripla dall'angolo", 2),
        V("c3_freq", "C3 FREQ", "Quota dei suoi tiri presi dall'angolo", 1, "%", 0),
        V("l3_pps", "L3 PPS", "Punti per tripla fuori dagli angoli", 2),
        V("l3_freq", "L3 FREQ", "Quota dei suoi tiri presi da 3 fuori dagli angoli", 1, "%", 0),
    ]),
    ("liberi", "Tiri liberi", "", [
        V("tlm_pg", "FTM", "Liberi segnati"), V("tla_pg", "FTA", "Liberi tentati"),
        V("tl_pct", "FT%", "Tiri liberi", 1, "%"), V("ft_ratio", "FT RATIO", "Liberi tentati ogni 100 tiri", 0),
        V("falli_subiti_pg", "PF DRAWN", "Falli subiti"),
    ]),
    ("passaggi", "Passaggi", "", [
        V("assist_pg", "AST", "Assist"), V("ast_pct", "AST%", "Canestri dei compagni che nascono da un suo assist", 1, "%"),
        V("ast_ratio", "AST RATIO", "Assist ogni 100 azioni che chiude"),
        V("ast_to", "AST/TO", "Assist per palla persa", 2),
        V("ast2_pg", "AST 2P", "Assist per canestri da 2"), V("ast3_pg", "AST 3P", "Assist per triple"),
        V("pt_creati_pg", "AST PTS", "Punti creati con gli assist"),
    ]),
    ("perse", "Palle perse", "", [
        V("perse_pg", "TOV", "Palle perse", 1, "", -1),
        V("tov_pct", "TOV%", "Palle perse ogni 100 azioni che chiude", 1, "%", -1),
        V("ltov_pct", "LTOV%", "Perse a palla viva (rubate) sul totale delle sue perse", 0, "%", -1),
        V("dtov_pct", "DTOV%", "Perse a palla morta (passi, fuori, sfondamenti) sul totale", 0, "%", 0),
    ]),
    ("rimb_off", "Rimbalzo d'attacco", "", [
        V("rimb_off_pg", "ORB", "Rimbalzi d'attacco"),
        V("orb_pct", "ORB%", "Rimbalzi d'attacco disponibili che cattura", 1, "%"),
        V("orb_on", "TM ON ORB%", "Rimbalzo d'attacco della squadra con lui in campo", 1, "%"),
        V("orb_diff", "TM NET ORB%", "Differenza con lui in campo e senza", 1, "", 1, True),
    ]),
    ("rimb_dif", "Rimbalzo difensivo", "", [
        V("rimb_dif_pg", "DRB", "Rimbalzi difensivi"),
        V("drb_pct", "DRB%", "Rimbalzi difensivi disponibili che cattura", 1, "%"),
        V("drb_on", "TM ON DRB%", "Rimbalzo difensivo della squadra con lui in campo", 1, "%"),
        V("drb_diff", "TM NET DRB%", "Differenza con lui in campo e senza", 1, "", 1, True),
    ]),
    ("difesa", "Attività difensiva", "", [
        V("recuperate_pg", "ST", "Palle recuperate"),
        V("stl_pct", "ST%", "Azioni avversarie chiuse da un suo recupero", 1, "%"),
        V("stl_on", "TM ON ST%", "Recuperi della squadra ogni 100 azioni avversarie, con lui in campo", 1, "%"),
        V("stl_diff", "TM NET ST%", "Differenza con lui in campo e senza", 1, "", 1, True),
        V("opp_tov_on", "OPP ON TOV%", "Palle perse degli avversari con lui in campo", 1, "%"),
        V("opp_tov_diff", "OPP NET TOV%", "Differenza con lui in campo e senza", 1, "", 1, True),
        V("falli_commessi_pg", "PF", "Falli commessi", 1, "", -1),
    ]),
    ("ferro", "Protezione dell'area", "", [
        V("stoppate_pg", "BLK", "Stoppate"),
        V("blk_pct", "BLK%", "Tiri da 2 avversari che stoppa", 1, "%"),
        V("opp_int_pps_on", "OPP ON {I} PPS", "Punti per tiro concessi {i} con lui in campo", 2, "", -1),
        V("opp_int_freq_on", "OPP ON {I} FREQ", "Quota dei tiri avversari presi {i} con lui in campo", 1, "%", -1),
        V("opp_int_pps_diff", "OPP NET {I} PPS", "Differenza con lui in campo e senza", 2, "", -1, True),
        V("opp_int_freq_diff", "OPP NET {I} FREQ", "Differenza con lui in campo e senza", 1, "", -1, True),
    ]),
    ("impatto", "Impatto sulla squadra", "", [
        V("ortg_on", "OFF RTG ON", "Punti segnati dalla squadra ogni 100 possessi con lui in campo"),
        V("drtg_on", "DEF RTG ON", "Punti subiti dalla squadra ogni 100 possessi con lui in campo", 1, "", -1),
        V("net_on", "NET RTG ON", "Saldo della squadra ogni 100 possessi con lui in campo", 1, "", 1, True),
        V("on_off", "ON-OFF", "Saldo con lui in campo meno saldo senza di lui", 1, "", 1, True),
        V("plus_minus_40", "+/- 40'", "Più/meno ogni 40 minuti in campo", 1, "", 1, True),
        V("pie", "PIE", "Quota di tutto ciò che accade nelle sue partite che porta la sua firma", 1, "%"),
    ]),
]
_ON = {"orb_on", "orb_diff", "drb_on", "drb_diff", "stl_on", "stl_diff", "opp_tov_on", "opp_tov_diff",
       "opp_int_pps_on", "opp_int_freq_on", "opp_int_pps_diff", "opp_int_freq_diff", "ortg_on", "drtg_on",
       "net_on", "on_off", "plus_minus_40"}
_SENZA = {"orb_diff", "drb_diff", "stl_diff", "opp_tov_diff", "opp_int_pps_diff", "opp_int_freq_diff", "on_off"}
# (zona interna, media) a seconda dei dati: con le coordinate «al ferro», altrimenti «in area»
_NOMI_ZONE = {True: {"I": "RIM", "i": "al ferro", "m": "da 2 lontano dal ferro",
                     "interno": "Tiro al ferro", "ferro": "Protezione del ferro"},
              False: {"I": "PAINT", "i": "in area", "m": "da 2 fuori area",
                      "interno": "Tiro in area", "ferro": "Protezione dell'area"}}


def _div(a, b) -> pd.Series:
    """Divisione riga per riga che resta una serie (NaN dove il divisore è zero o manca)."""
    a = pd.Series(a) if not isinstance(a, pd.Series) else a
    b = b if isinstance(b, pd.Series) else pd.Series(b, index=a.index)
    return (a / b.where(b != 0)).replace([np.inf, -np.inf], np.nan)


def _it(v: float, dec: int, suf: str = "", segno: bool = False) -> str:
    t = f"{v:+.{dec}f}" if segno else f"{v:.{dec}f}"
    return t.replace(".", ",").replace("-", "−") + suf


# ------------------------------------------------------------------ dalla cronaca

def _tiri(ev: pd.DataFrame) -> pd.DataFrame:
    """I tiri dal campo con la zona: «int» (al ferro o in area), «mid», «c3», «l3». Dove quasi tutti i
    tiri di una lega hanno le coordinate la zona viene dal punto del campo, altrimenti dalla cronaca."""
    t = ev[ev["tipo"].isin(("tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato"))
           & ev["squadra_id"].notna()].copy()
    if t.empty:
        return t.assign(z=pd.Series(dtype=object), punti_tiro=0, coord=False)
    t["da3"] = t["tipo"].str.startswith("tiro3")
    t["punti_tiro"] = np.where(t["tipo"].str.endswith("fatto"), np.where(t["da3"], 3, 2), 0)
    ha_xy = t["x"].notna() & t["y"].notna() if "x" in t.columns else pd.Series(False, index=t.index)
    coord = ha_xy.groupby(t["campionato_id"]).transform("mean") >= QUOTA_COORDINATE
    t["coord"] = coord
    z = pd.Series(np.where(t["da3"], "l3", None), index=t.index, dtype=object)
    con = t[coord & ha_xy]
    if not con.empty:
        x, y = con["x"].astype(float), con["y"].astype(float)
        lontano = x > 50
        X = np.where(lontano, 100 - x, x) / 100 * MT.LUNGO
        Y = np.where(lontano, 100 - y, y) / 100 * MT.LARGO
        zona = MT._zona(X, Y, con["da3"].to_numpy())
        z.loc[con.index] = pd.Series(zona, index=con.index).map(
            {"ferro": "int", "area": "mid", "media": "mid", "angolo": "c3", "tre": "l3"})
    senza = t[~coord]
    if not senza.empty:
        # la zona scritta in cronaca vale solo se nella lega è credibile: in alcune i canestri segnati
        # risultano tutti «fuori area» e in area restano solo gli errori. Se non lo è, niente zone.
        zt = senza["zona"].map({"area": "int", "schiacciata": "int", "fuori_area": "mid"}) \
            if "zona" in senza.columns else pd.Series(None, index=senza.index, dtype=object)
        zt = zt.where(~senza["da3"], "l3")
        resa = (senza["punti_tiro"] > 0).where(zt == "int").groupby(senza["campionato_id"]).transform("mean")
        z.loc[senza.index] = zt.where(resa.between(*RESA_AREA_CREDIBILE))
    t["z"] = z
    return t


def _dalla_cronaca(ctx) -> pd.DataFrame:
    """Per giocatore e squadra, i conteggi che servono dalla cronaca: tiri per zona, assist per tipo
    di canestro, palle perse rubate."""
    ev = ctx.ev
    chiavi = ["squadra_id", "giocatore_id"]
    if ev is None or ev.empty:
        return pd.DataFrame(columns=chiavi)
    t = _tiri(ev)
    t = t[t["giocatore_id"].notna()]
    pezzi = []
    if not t.empty:
        g = t.assign(squadra_id=t["squadra_id"].astype(int))
        for z in ("int", "mid", "c3", "l3"):
            x = g[g["z"] == z].groupby(chiavi).agg(**{f"{z}_a": ("punti_tiro", "size"),
                                                      f"{z}_m": ("punti_tiro", lambda s: int((s > 0).sum())),
                                                      f"{z}_pt": ("punti_tiro", "sum")})
            pezzi.append(x)
        pezzi.append(g.groupby(chiavi).agg(tiri_zona=("z", lambda s: int(s.notna().sum())),
                                           tiri_cronaca=("z", "size"), coord=("coord", "max")))
    # assist: il canestro è l'evento della stessa squadra allo stesso istante
    a = ev[(ev["tipo"] == "assist") & ev["giocatore_id"].notna() & ev["squadra_id"].notna()]
    c = ev[ev["tipo"].isin(("tiro2_fatto", "tiro3_fatto")) & ev["squadra_id"].notna()]
    if not a.empty and not c.empty:
        c = c.drop_duplicates(["partita_id", "squadra_id", "secondi"])[["partita_id", "squadra_id", "secondi", "tipo"]]
        m = a[["partita_id", "squadra_id", "secondi", "giocatore_id"]].merge(
            c.rename(columns={"tipo": "canestro"}), on=["partita_id", "squadra_id", "secondi"], how="inner")
        m["squadra_id"] = m["squadra_id"].astype(int)
        pezzi.append(m.groupby(chiavi).agg(ast2=("canestro", lambda s: int((s == "tiro2_fatto").sum())),
                                           ast3=("canestro", lambda s: int((s == "tiro3_fatto").sum()))))
    # perse a palla viva: un recupero avversario nello stesso istante
    p = ev[(ev["tipo"] == "persa") & ev["giocatore_id"].notna() & ev["squadra_id"].notna()]
    r = ev[(ev["tipo"] == "recupero") & ev["squadra_id"].notna()]
    if not p.empty and not r.empty:
        r = r[["partita_id", "secondi", "squadra_id"]].drop_duplicates().rename(columns={"squadra_id": "ladra"})
        m = p[["partita_id", "secondi", "squadra_id", "giocatore_id"]].merge(r, on=["partita_id", "secondi"], how="left")
        m["viva"] = m["ladra"].notna() & (m["ladra"] != m["squadra_id"])
        m = m.groupby(["partita_id", "secondi", "squadra_id", "giocatore_id"], as_index=False)["viva"].max()
        m["squadra_id"] = m["squadra_id"].astype(int)
        pezzi.append(m.groupby(chiavi).agg(perse_cronaca=("viva", "size"), perse_vive=("viva", "sum")))
    if not pezzi:
        return pd.DataFrame(columns=chiavi)
    return pd.concat(pezzi, axis=1).reset_index()


def _area_concessa(ctx) -> pd.DataFrame:
    """Con lui in campo e senza: quanto tirano gli avversari da vicino (al ferro o in area) e quanto
    rende loro ogni tiro. Dai tiri della cronaca assegnati al quintetto in campo."""
    st = ctx.stints
    if st is None or st.empty or ctx.ev.empty:
        return pd.DataFrame()
    t = _tiri(ctx.ev)
    t = t[t["z"].notna()]
    if t.empty:
        return pd.DataFrame()
    t["difende"] = np.where(t["squadra_id"].astype(int) == t["squadra_casa_id"], t["squadra_ospite_id"],
                            t["squadra_casa_id"]).astype(int)
    t["secondi"] = t["secondi"].astype(float)
    st = st.reset_index(drop=True).copy()
    st["_stint"] = np.arange(len(st))
    x = t[["partita_id", "secondi", "difende", "z", "punti_tiro"]].rename(columns={"difende": "squadra_id"})
    m = pd.merge_asof(x.sort_values("secondi", kind="stable"), AV.chiavi_stint(st), left_on="secondi",
                      right_on="inizio", by=["partita_id", "squadra_id"], direction="backward")
    m = m[m["_stint"].notna()]
    m["vicino"] = (m["z"] == "int").astype(float)
    m["pt_vicino"] = m["punti_tiro"] * m["vicino"]
    per = m.groupby("_stint").agg(s_tiri=("vicino", "size"), s_vicino=("vicino", "sum"), s_pt=("pt_vicino", "sum"))
    st = st.join(per, on="_stint").fillna({"s_tiri": 0, "s_vicino": 0, "s_pt": 0})
    somme = ["s_tiri", "s_vicino", "s_pt"]
    on = st.assign(giocatore_id=st["quintetto"].str.split(",")).explode("giocatore_id") \
           .groupby(["squadra_id", "giocatore_id"])[somme].sum()
    tot = st.groupby("squadra_id")[somme].sum()
    off = tot.reindex(on.index.get_level_values("squadra_id")).set_axis(on.index) - on
    out = pd.DataFrame(index=on.index)
    for nome, d in (("on", on), ("off", off)):
        out[f"opp_int_pps_{nome}"] = _div(d["s_pt"], d["s_vicino"]).where(d["s_vicino"] >= 20)
        out[f"opp_int_freq_{nome}"] = (100 * _div(d["s_vicino"], d["s_tiri"])).where(d["s_tiri"] >= 40)
    out["opp_int_pps_diff"] = out["opp_int_pps_on"] - out["opp_int_pps_off"]
    out["opp_int_freq_diff"] = out["opp_int_freq_on"] - out["opp_int_freq_off"]
    return out.reset_index()


# ------------------------------------------------------------------ la tabella della lega

def tabella(ctx) -> pd.DataFrame:
    """Una riga per giocatore e squadra con tutte le colonne delle SEZIONI (una volta per contesto).
    Una colonna resta vuota (NaN) dove i dati non bastano: quella voce non comparirà."""
    if "_statistiche" in ctx.__dict__:
        return ctx.__dict__["_statistiche"]
    p = AV.tabella(ctx).copy()
    chiuse = p["fga"] + A.FT * p["tla"] + p["perse"]
    p["poss_pg"] = _div(chiuse, p["partite"])
    p["ppp"] = _div(p["punti"], chiuse)
    p["ft_ratio"] = 100 * p["ft_rate"]
    c = _dalla_cronaca(ctx)
    if len(c):
        p = p.merge(c, on=["squadra_id", "giocatore_id"], how="left")
    for col in ("int_a", "int_m", "int_pt", "mid_a", "mid_m", "mid_pt", "c3_a", "c3_m", "c3_pt", "l3_a", "l3_m",
                "l3_pt", "tiri_zona", "tiri_cronaca", "coord", "ast2", "ast3", "perse_cronaca", "perse_vive"):
        if col not in p:
            p[col] = np.nan
    # zone: valgono solo se la cronaca copre (quasi) tutti i tiri del tabellino del giocatore
    coperto = (p["tiri_zona"].fillna(0) >= 0.85 * p["fga"]) & (p["fga"] > 0)
    p["zone_coord"] = p["coord"].fillna(False).astype(bool)
    for z in ("int", "mid"):
        a_, m_, pt = p[f"{z}_a"].fillna(0), p[f"{z}_m"].fillna(0), p[f"{z}_pt"].fillna(0)
        p[f"{z}_a_pg"] = _div(a_, p["partite"]).where(coperto)
        p[f"{z}_m_pg"] = _div(m_, p["partite"]).where(coperto)
        p[f"{z}_pps"] = _div(pt, a_).where(coperto & (a_ >= MIN_TIRI_ZONA))
        p[f"{z}_freq"] = (100 * _div(a_, p["tiri_zona"])).where(coperto)
    for z in ("c3", "l3"):                              # angolo e resto dell'arco: solo con le coordinate
        a_, pt = p[f"{z}_a"].fillna(0), p[f"{z}_pt"].fillna(0)
        ok = coperto & p["zone_coord"]
        p[f"{z}_pps"] = _div(pt, a_).where(ok & (a_ >= MIN_TIRI_ZONA))
        p[f"{z}_freq"] = (100 * _div(a_, p["tiri_zona"])).where(ok)
    # assist per tipo di canestro: solo se la cronaca li collega (quasi) tutti
    legati = p["ast2"].fillna(0) + p["ast3"].fillna(0)
    ok = (legati >= 0.85 * p["assist"]) & (p["assist"] > 0)
    p["ast2_pg"] = _div(p["ast2"].fillna(0), p["partite"]).where(ok)
    p["ast3_pg"] = _div(p["ast3"].fillna(0), p["partite"]).where(ok)
    p["pt_creati_pg"] = _div(2 * p["ast2"].fillna(0) + 3 * p["ast3"].fillna(0), p["partite"]).where(ok)
    ok = (p["perse_cronaca"].fillna(0) >= 0.85 * p["perse"]) & (p["perse"] >= 5)
    p["ltov_pct"] = (100 * _div(p["perse_vive"], p["perse_cronaca"])).where(ok)
    p["dtov_pct"] = 100 - p["ltov_pct"]
    oo = AV.on_off_squadra(ctx)
    if not oo.empty:
        col = ["orb_on", "orb_diff", "drb_on", "drb_diff", "stl_on", "stl_diff", "opp_tov_on", "opp_tov_diff", "poss_on"]
        p = p.merge(oo[["squadra_id", "giocatore_id"] + col], on=["squadra_id", "giocatore_id"], how="left")
    ac = _area_concessa(ctx)
    if not ac.empty:
        p = p.merge(ac[["squadra_id", "giocatore_id", "opp_int_pps_on", "opp_int_freq_on", "opp_int_pps_diff",
                        "opp_int_freq_diff"]], on=["squadra_id", "giocatore_id"], how="left")
    for col in _ON | {"poss_on"}:
        if col not in p:
            p[col] = np.nan
    poco = ~(p["poss_on"] >= MIN_POSS_ON)               # pochi possessi in campo: le voci «con lui» non valgono
    for col in _ON:
        p.loc[poco, col] = np.nan
    ctx.__dict__["_statistiche"] = p
    return p


# ------------------------------------------------------------------ la scheda di un giocatore

def scheda(ctx, sid: int, gid: str) -> dict | None:
    """{"sezioni": [{"chiave", "titolo", "righe": [{"sigla", "nome", "testo", "pct", "verso"}]}],
    "gruppo", "n"}. pct: per le voci con un verso, quanti pari ruolo fanno peggio (più alto = meglio);
    per le voci descrittive, quanti hanno un valore più basso. Le voci senza dato non ci sono."""
    pr = P.pari(ctx, sid, gid)
    if not pr:
        return None
    t = tabella(ctx)
    me = t[(t["squadra_id"] == sid) & (t["giocatore_id"] == gid)]
    if me.empty:
        return None
    me = me.iloc[0]
    chi = pr["pari"][["squadra_id", "giocatore_id"]]
    pool = t.merge(chi, on=["squadra_id", "giocatore_id"])
    nomi = _NOMI_ZONE[bool(me.get("zone_coord", False))]
    sezioni = []
    for chiave, titolo, _sotto, voci in SEZIONI:
        righe = []
        for v in voci:
            val = me.get(v.col)
            if val is None or pd.isna(val) or not np.isfinite(val):
                continue
            serie = pool[v.col].replace([np.inf, -np.inf], np.nan).dropna() if v.col in pool else pd.Series(dtype=float)
            pct = None
            if len(serie) >= MIN_PARI_VOCE and v.col != "partite":
                pct = float(100 * (serie < val).mean() + 50 * (serie == val).mean())
                if v.verso == -1:
                    pct = 100 - pct
            righe.append({"col": v.col, "sigla": v.sigla.format(**nomi), "nome": v.nome.format(**nomi),
                          "valore": float(val), "testo": _it(float(val), v.dec, v.suf, v.segno), "pct": pct,
                          "verso": v.verso})
        if righe:
            tit = nomi.get(chiave, titolo)
            if chiave == "ferro" and not any(r["col"].startswith("opp_int") for r in righe):
                tit = "Stoppate"
            sezioni.append({"chiave": chiave, "titolo": tit, "righe": righe})
    return {"sezioni": sezioni, "gruppo": pr["gruppo"], "n": pr["n"], "coordinate": bool(me.get("zone_coord", False))}
