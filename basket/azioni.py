"""Le azioni nel dettaglio, dove la cronaca le registra (Serie A e campionati femminili): tipo di tiro,
canestri assistiti e non, palle perse e falli per tipo, stoppate, contatti subiti.

Il tipo di tiro, di palla persa e di fallo arriva dal campo «sotto» della cronaca (descrizione della Lega
Serie A in italiano, sottotipo FIBA in inglese): qui le due fonti diventano le stesse categorie.
Le azioni collegate (assist -> canestro, recupero -> palla persa, stoppata -> tiro, fallo subito ->
fallo) si riconoscono dall'ordine della cronaca: stessa squadra o squadra avversaria, stesso secondo,
eventi vicini. Sulla Serie A coincide con il collegamento ufficiale del sito.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config

TIRI_CAMPO = ("tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato")

TIPI_TIRO = [("sospensione", "Tiro in sospensione"), ("arresto", "Arresto e tiro"), ("stepback", "Step back"),
             ("fadeaway", "Fadeaway, giro e tiro"), ("corsa", "Tiro in corsa"), ("gancio", "Gancio"),
             ("penetrazione", "Da penetrazione"), ("appoggio", "Appoggio"), ("schiacciata", "Schiacciata, alley-oop"),
             ("tapin", "Tap-in"), ("altro", "Altro / non indicato")]
_TIRO = {"tiro in sospensione": "sospensione", "jumpshot": "sospensione",
         "arresto e tiro": "arresto", "pullupjumpshot": "arresto",
         "tiro in step back": "stepback", "stepbackjumpshot": "stepback",
         "tiro in fadeaway": "fadeaway", "fadeaway": "fadeaway", "giro e tiro": "fadeaway",
         "turnaroundjumpshot": "fadeaway",
         "tiro in corsa": "corsa", "floatingjumpshot": "corsa",
         "gancio": "gancio", "hookshot": "gancio",
         "da penetrazione": "penetrazione", "drivinglayup": "penetrazione",
         "appoggio a canestro": "appoggio", "layup": "appoggio", "reverselayup": "appoggio",
         "schiacciata": "schiacciata", "dunk": "schiacciata", "alley-oop": "schiacciata", "alleyoop": "schiacciata",
         "tipinlayup": "tapin", "tipindunk": "tapin"}

TIPI_PERSA = [("passaggio", "Passaggio sbagliato"), ("palleggio", "Palleggio, doppio palleggio"),
              ("passi", "Passi"), ("offensivo", "Fallo offensivo"), ("fuori", "Fuori dal campo"),
              ("tempo", "Violazione di tempo (3\", 5\", 8\", 24\")"), ("campo", "Ritorno in zona"),
              ("altro", "Altro / non indicato")]
_PERSA = {"passaggio sbagliato": "passaggio", "badpass": "passaggio",
          "palleggio": "palleggio", "ballhandling": "palleggio", "doppio palleggio": "palleggio",
          "doubledribble": "palleggio",
          "passi": "passi", "travel": "passi", "offensive": "offensivo",
          "fuori dal campo": "fuori", "outofbounds": "fuori",
          "24 secondi": "tempo", "24sec": "tempo", "3 secondi": "tempo", "3sec": "tempo", "5 secondi": "tempo",
          "5sec": "tempo", "8 secondi": "tempo", "8sec": "tempo",
          "infrazione di campo": "campo", "backcourt": "campo"}

TIPI_FALLO = [("tiro", "Sul tiro"), ("personale", "Personale (non sul tiro)"), ("offensivo", "Offensivo"),
              ("antisportivo", "Antisportivo"), ("tecnico", "Tecnico"), ("altro", "Altro")]
_FALLO = {"personale": "personale", "personal": "personale", "tiro": "tiro", "offensivo": "offensivo",
          "offensive": "offensivo", "antisportivo": "antisportivo", "unsportsmanlike": "antisportivo",
          "flagrant": "antisportivo", "tattico": "personale", "disruptive": "personale"}

NOMI = {**dict(TIPI_TIRO), **{f"p_{k}": v for k, v in TIPI_PERSA}, **{f"f_{k}": v for k, v in TIPI_FALLO}}
MIN_TIRI_TIPO = 10          # sotto questi tiri la % di un tipo non si confronta con la media


def disponibile(ctx, sid: int) -> bool:
    """Le analisi servono la cronaca dettagliata: Serie A e campionati femminili."""
    return _camp(ctx, sid) in config.CRONACA_DETTAGLIATA


def _camp(ctx, sid: int) -> str | None:
    pl = ctx.players
    c = pl.loc[pl["squadra_id"] == sid, "campionato_id"]
    return c.iloc[0] if len(c) else None


def _norm(v) -> str:
    return str(v).strip().lower() if v is not None and not (isinstance(v, float) and np.isnan(v)) else ""


# ------------------------------------------------------------------ eventi arricchiti

def arricchisci(ev: pd.DataFrame) -> pd.DataFrame:
    """Gli eventi di una o più partite con: categoria del tiro, della palla persa e del fallo; per i
    canestri chi ha fatto l'assist; per le perse chi ha recuperato; per i tiri sbagliati chi ha stoppato;
    per i canestri se sono arrivati con fallo (and-one); per i falli subiti se era uno sfondamento."""
    if ev.empty or "sotto" not in ev.columns:
        return pd.DataFrame()
    e = ev.reset_index(drop=True).copy()
    sotto = e["sotto"].map(_norm)
    sit = e["situazioni"].fillna("").astype(str) if "situazioni" in e.columns else pd.Series("", index=e.index)
    tiro = e["tipo"].isin(TIRI_CAMPO)
    cat_t = sotto.map(_TIRO).fillna("altro")
    cat_t = np.where(e["zona"].eq("schiacciata") & tiro, "schiacciata", cat_t)
    e["tipo_tiro"] = np.where(tiro, cat_t, None)
    e["tipo_persa"] = np.where(e["tipo"].eq("persa"), sotto.map(_PERSA).fillna("altro"), None)
    cat_f = sotto.map(_FALLO).fillna("altro")
    cat_f = np.where(sit.str.contains("shooting") & (cat_f == "personale"), "tiro", cat_f)
    e["tipo_fallo"] = np.where(e["tipo"].eq("fallo_tecnico"), "tecnico",
                               np.where(e["tipo"].eq("fallo"), cat_f, None))
    for c in ("assistente", "rubata_da", "stoppato_da"):
        e[c] = None
    e["and_one"] = False
    e["sfondamento"] = False

    tipo, sq, sec, gid, pid = (e["tipo"].to_numpy(), e["squadra_id"].to_numpy(), e["secondi"].to_numpy(),
                               e["giocatore_id"].to_numpy(), e["partita_id"].to_numpy())
    n = len(e)
    assist, rubata, stopp = (np.full(n, None, dtype=object) for _ in range(3))
    and_one, sfond = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    tf = e["tipo_fallo"].to_numpy()

    def vicino(i, cond, passi=(-1, -2, 1, 2, -3, 3)):
        for d in passi:
            j = i + d
            if 0 <= j < n and pid[j] == pid[i] and sec[j] == sec[i] and cond(j):
                return j
        return None

    for i in range(n):
        t = tipo[i]
        if t == "assist" and gid[i]:
            j = vicino(i, lambda j, i=i: tipo[j] in ("tiro2_fatto", "tiro3_fatto") and sq[j] == sq[i] and assist[j] is None)
            if j is not None:
                assist[j] = gid[i]
        elif t == "recupero" and gid[i]:
            j = vicino(i, lambda j, i=i: tipo[j] == "persa" and sq[j] != sq[i] and rubata[j] is None)
            if j is not None:
                rubata[j] = gid[i]
        elif t == "stoppata" and gid[i]:
            j = vicino(i, lambda j, i=i: tipo[j] in ("tiro2_sbagliato", "tiro3_sbagliato") and sq[j] != sq[i]
                       and stopp[j] is None)
            if j is not None:
                stopp[j] = gid[i]
        elif t == "fallo_subito" and gid[i]:
            # canestro dello stesso giocatore nello stesso secondo: and-one
            j = vicino(i, lambda j, i=i: tipo[j] in ("tiro2_fatto", "tiro3_fatto") and gid[j] == gid[i], (-1, -2, -3, 1))
            if j is not None:
                and_one[j] = True
            k = vicino(i, lambda j, i=i: tipo[j] == "fallo" and sq[j] != sq[i] and tf[j] == "offensivo")
            if k is not None:
                sfond[i] = True
    # Serie A: la palla persa per fallo offensivo non ha il tipo, ma c'è il fallo nello stesso secondo
    tp = e["tipo_persa"].to_numpy(dtype=object, copy=True)
    for i in np.flatnonzero((tipo == "persa") & (tp == "altro")):
        if vicino(i, lambda j, i=i: tipo[j] == "fallo" and gid[j] == gid[i] and tf[j] == "offensivo") is not None:
            tp[i] = "offensivo"
    e["assistente"], e["rubata_da"], e["stoppato_da"] = assist, rubata, stopp
    e["and_one"], e["sfondamento"], e["tipo_persa"] = and_one, sfond, tp
    e["assistito"] = e["tipo"].isin(("tiro2_fatto", "tiro3_fatto")) & e["assistente"].notna()
    e["segnato"] = e["tipo"].isin(("tiro2_fatto", "tiro3_fatto"))
    e["punti_tiro"] = np.where(e["tipo"].eq("tiro3_fatto"), 3, np.where(e["tipo"].eq("tiro2_fatto"), 2, 0))
    return e


def lega(ctx, camp: str) -> pd.DataFrame:
    """Gli eventi arricchiti di tutto il campionato (calcolati una volta per contesto)."""
    cache = ctx.__dict__.setdefault("_cache_azioni", {})
    if camp not in cache:
        ev = ctx.ev
        cache[camp] = arricchisci(ev[ev["campionato_id"] == camp]) if not ev.empty else pd.DataFrame()
    return cache[camp]


def _partite(e: pd.DataFrame, sid: int) -> int:
    return max(int(e.loc[(e["squadra_id"] == sid) | (e["avversario_id"] == sid), "partita_id"].nunique()), 1)


# ------------------------------------------------------------------ tipo di tiro

def per_tipo_tiro(t: pd.DataFrame, rif: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per tipo di tiro: tiri, quota, %, punti per tiro, quota assistiti dei canestri e, con rif, gli
    stessi valori del campionato."""
    righe = []
    for k, nome in TIPI_TIRO:
        g = t[t["tipo_tiro"] == k]
        r = {"tipo": k, "Tipo": nome, "tiri": len(g), "quota": 100 * len(g) / max(len(t), 1),
             "pct": 100 * g["segnato"].mean() if len(g) else np.nan,
             "ppt": g["punti_tiro"].mean() if len(g) else np.nan,
             "assistiti": 100 * g["assistito"].sum() / g["segnato"].sum() if g["segnato"].sum() else np.nan}
        if rif is not None and not rif.empty:
            gr = rif[rif["tipo_tiro"] == k]
            r |= {"quota_lega": 100 * len(gr) / max(len(rif), 1),
                  "pct_lega": 100 * gr["segnato"].mean() if len(gr) else np.nan,
                  "ppt_lega": gr["punti_tiro"].mean() if len(gr) else np.nan}
        righe.append(r)
    d = pd.DataFrame(righe)
    # i tipi quasi assenti nel campionato (es. tap-in dove la fonte non li registra) non si mostrano
    if "quota_lega" in d.columns:
        d = d[(d["quota_lega"] >= 0.5) | (d["tiri"] > 0)]
    return d[d["tiri"] > 0] if rif is None else d


def tiri_squadra(ctx, sid: int, concessi: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tiri della squadra o concessi, tiri del campionato), arricchiti."""
    camp = _camp(ctx, sid)
    e = lega(ctx, camp) if camp else pd.DataFrame()
    if e.empty:
        return e, e
    t = e[e["tipo"].isin(TIRI_CAMPO)]
    return t[(t["avversario_id"] if concessi else t["squadra_id"]) == sid], t


# ------------------------------------------------------------------ giocatori: come segnano

def eventi_giocatore(ctx, gid: str, sid: int) -> tuple[pd.DataFrame, int]:
    """Gli eventi arricchiti del giocatore e le sue partite, nelle competizioni del club con la cronaca
    dettagliata: per chi gioca campionato e coppa le due insieme (in coppa la cronaca non ha il
    dettaglio, quindi le tendenze vengono dal campionato)."""
    from . import competizioni as CO
    parti, partite = [], 0
    for g, s in CO.giocatore_in(ctx, gid, sid):
        camp = _camp(ctx, s)
        if camp not in config.CRONACA_DETTAGLIATA:
            continue
        e = lega(ctx, camp)
        if e.empty:
            continue
        d = e[(e["giocatore_id"] == g) & (e["squadra_id"] == s)]
        if d.empty:
            continue
        parti.append(d)
        pl = ctx.players[(ctx.players["squadra_id"] == s) & (ctx.players["giocatore_id"] == g)]
        partite += int(pl["partite"].iloc[0]) if len(pl) else d["partita_id"].nunique()
    if not parti:
        return pd.DataFrame(), 0
    return pd.concat(parti, ignore_index=True), max(partite, 1)


def tiri_giocatore(ctx, gid: str, sid: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(tiri dal campo del giocatore nelle competizioni con il dettaglio, tiri del campionato di
    riferimento: quello con il dettaglio)."""
    d, _ = eventi_giocatore(ctx, gid, sid)
    if d.empty:
        return d, d
    e = lega(ctx, d["campionato_id"].iloc[0])
    return d[d["tipo"].isin(TIRI_CAMPO)], e[e["tipo"].isin(TIRI_CAMPO)]


def con_dettaglio(ctx, sid: int) -> str | None:
    """Il campionato con la cronaca dettagliata da cui vengono le tendenze dei giocatori di sid: il suo,
    o quello del club se sid è una squadra di coppa (None se nessuno)."""
    from . import competizioni as CO
    for s in [sid, *CO.collegate(ctx.profile, sid)]:
        if _camp(ctx, s) in config.CRONACA_DETTAGLIATA:
            return _camp(ctx, s)
    return None


def giocatori(ctx, sid: int, min_tiri: int = 25) -> pd.DataFrame:
    """Per giocatore: tiri dal campo, canestri, quota assistiti (da 2 e da 3), tipo di tiro più usato,
    falli subiti a partita, and-one, sfondamenti subiti, perse con il tipo più frequente."""
    pl = ctx.players[ctx.players["squadra_id"] == sid].drop_duplicates("giocatore_id")
    righe = []
    for g in pl["giocatore_id"]:
        d, partite = eventi_giocatore(ctx, g, sid)
        if d.empty:
            continue
        t = d[d["tipo"].isin(TIRI_CAMPO)]
        if len(t) < min_tiri:
            continue
        fatti = t[t["segnato"]]
        f2, f3 = fatti[fatti["tipo"] == "tiro2_fatto"], fatti[fatti["tipo"] == "tiro3_fatto"]
        uso = t["tipo_tiro"].value_counts()
        uso = uso.drop("altro", errors="ignore")
        perse = d[d["tipo"] == "persa"]
        tp = perse["tipo_persa"].value_counts().drop("altro", errors="ignore")
        righe.append({
            "giocatore_id": g, "Giocatore": ctx.nomi_giocatori.get(g, g), "partite": partite,
            "tiri": len(t), "canestri": len(fatti),
            "assistiti": 100 * fatti["assistito"].mean() if len(fatti) else np.nan,
            "assistiti_2": 100 * f2["assistito"].mean() if len(f2) else np.nan,
            "assistiti_3": 100 * f3["assistito"].mean() if len(f3) else np.nan,
            "tipo_principale": NOMI.get(uso.index[0], "") if len(uso) else "",
            "quota_tipo": 100 * uso.iloc[0] / len(t) if len(uso) else np.nan,
            "falli_subiti_pg": (d["tipo"] == "fallo_subito").sum() / partite,
            "and_one": int(t["and_one"].sum()),
            "falli_off_subiti": int(d["sfondamento"].sum()),
            "perse_pg": len(perse) / partite,
            "persa_principale": NOMI.get(f"p_{tp.index[0]}", "") if len(tp) else "",
        })
    return pd.DataFrame(righe).sort_values("tiri", ascending=False) if righe else pd.DataFrame()


# ------------------------------------------------------------------ perse, falli, stoppate

def perse_per_tipo(ctx, sid: int, concessi: bool = False) -> pd.DataFrame:
    """Palle perse per tipo, a partita, con la media del campionato e la quota recuperata dagli
    avversari (perse «vive»). Con concessi: le perse provocate negli avversari."""
    camp = _camp(ctx, sid)
    e = lega(ctx, camp) if camp else pd.DataFrame()
    if e.empty:
        return pd.DataFrame()
    p = e[e["tipo"] == "persa"]
    mia = p[(p["avversario_id"] if concessi else p["squadra_id"]) == sid]
    n_mie, n_lega = _partite(e, sid), max(e["partita_id"].nunique() * 2, 1)
    righe = []
    for k, nome in TIPI_PERSA:
        g, gl = mia[mia["tipo_persa"] == k], p[p["tipo_persa"] == k]
        if not len(g) and not len(gl):
            continue
        righe.append({"tipo": k, "Tipo": nome, "pg": len(g) / n_mie,
                      "pg_lega": len(gl) / n_lega, "quota": 100 * len(g) / max(len(mia), 1),
                      "recuperate": 100 * g["rubata_da"].notna().mean() if len(g) else np.nan})
    return pd.DataFrame(righe)


def falli_per_tipo(ctx, sid: int) -> pd.DataFrame:
    """Falli commessi per tipo, a partita, con la media del campionato; più i falli subiti."""
    camp = _camp(ctx, sid)
    e = lega(ctx, camp) if camp else pd.DataFrame()
    if e.empty:
        return pd.DataFrame()
    f = e[e["tipo_fallo"].notna()]
    mia = f[f["squadra_id"] == sid]
    n_mie, n_lega = _partite(e, sid), max(e["partita_id"].nunique() * 2, 1)
    righe = []
    for k, nome in TIPI_FALLO:
        g, gl = mia[mia["tipo_fallo"] == k], f[f["tipo_fallo"] == k]
        if len(g) or len(gl):
            righe.append({"tipo": k, "Tipo": nome, "pg": len(g) / n_mie, "pg_lega": len(gl) / n_lega})
    sub = e[e["tipo"] == "fallo_subito"]
    righe.append({"tipo": "subiti", "Tipo": "Falli subiti", "pg": (sub["squadra_id"] == sid).sum() / n_mie,
                  "pg_lega": len(sub) / n_lega})
    fatti = e[e["segnato"]]
    righe.append({"tipo": "and_one", "Tipo": "Canestri con fallo (and-one)",
                  "pg": fatti[fatti["squadra_id"] == sid]["and_one"].sum() / n_mie,
                  "pg_lega": fatti["and_one"].sum() / n_lega})
    return pd.DataFrame(righe)


def stoppate(ctx, sid: int) -> dict:
    """Quota dei tiri da 2 stoppati, propri e degli avversari, per tipo di tiro, con la media del
    campionato; chi stoppa di più e chi viene stoppato di più."""
    camp = _camp(ctx, sid)
    e = lega(ctx, camp) if camp else pd.DataFrame()
    if e.empty:
        return {}
    t2 = e[e["tipo"].isin(("tiro2_fatto", "tiro2_sbagliato"))]
    out = {}
    righe = []
    for k, nome in TIPI_TIRO:
        g = t2[t2["tipo_tiro"] == k]
        if len(g) < 30:
            continue
        mie, loro = g[g["squadra_id"] == sid], g[g["avversario_id"] == sid]
        righe.append({"Tipo": nome, "tiri": len(mie), "stoppati": 100 * mie["stoppato_da"].notna().mean()
                      if len(mie) else np.nan, "tiri_avv": len(loro),
                      "stoppati_avv": 100 * loro["stoppato_da"].notna().mean() if len(loro) else np.nan,
                      "lega": 100 * g["stoppato_da"].notna().mean()})
    out["per_tipo"] = pd.DataFrame(righe)
    nomi = ctx.nomi_giocatori
    st_ = t2[(t2["avversario_id"] == sid) & t2["stoppato_da"].notna()]["stoppato_da"].value_counts().head(4)
    sub = t2[(t2["squadra_id"] == sid) & t2["stoppato_da"].notna()]["giocatore_id"].value_counts().head(4)
    out["stoppano"] = [(nomi.get(g, g), int(n)) for g, n in st_.items()]
    out["stoppati"] = [(nomi.get(g, g), int(n)) for g, n in sub.items()]
    return out


def partita(ctx, pid: str) -> pd.DataFrame:
    """Gli eventi arricchiti di una partita."""
    ev = ctx.ev
    if ev.empty:
        return pd.DataFrame()
    g = ev[ev["partita_id"] == pid]
    if g.empty or g["campionato_id"].iloc[0] not in config.CRONACA_DETTAGLIATA:
        return pd.DataFrame()
    return arricchisci(g)
