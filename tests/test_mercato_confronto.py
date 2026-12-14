"""Mercato su tutte le leghe (con il perché) e confronto di più giocatori con le statistiche avanzate."""

from basket import config, db, mercato
from basket import confronto as CF


def _dati():
    from basket.contesto import Contesto
    if not config.DB_PATH.exists():
        return None, None
    conn = db.connect(config.DB_PATH, readonly=True)
    ctx = Contesto(conn, config.STAGIONE)
    return ctx, mercato.season_lines(conn)


def test_perche_dice_valore_e_percentile():
    riga = {"pct_stl_pct": 93.0, "stl_pct": 3.4, "categoria": "A2"}
    for tipo, a in mercato.ARCHETIPI.items():
        if any(c == "stl_pct" for c, _, _ in a["profilo"]):
            testo = mercato.perche(riga, tipo)
            assert "93" in testo and "A2" in testo
            # in italiano le voci restano in italiano (prima uscivano sempre in inglese)
            assert mercato.ETICHETTE.get("stl_pct", "stl_pct") in testo
            break


def test_suggerimenti_da_tutte_le_leghe_con_il_perche():
    ctx, lines = _dati()
    if ctx is None:
        return
    prof = ctx.profile
    sid = int(prof[prof["campionato_id"] == "ita3_a"].iloc[0].squadra_id) if (
        prof["campionato_id"] == "ita3_a").any() else int(prof.iloc[0].squadra_id)
    lega = prof[prof["campionato_id"] == prof[prof["squadra_id"] == sid]["campionato_id"].iloc[0]]
    sugg = mercato.suggestions(lines, lega, sid, config.STAGIONE, categorie=None, n=8)
    assert sugg
    cand = [c for s in sugg for _, c in s["candidati"].iterrows()] if hasattr(
        sugg[0]["candidati"], "iterrows") else []
    if cand:
        assert all(str(c.get("perche", "")).strip() for c in cand)
    # il femminile non entra mai tra i candidati di una squadra maschile
    for s in sugg:
        df = s["candidati"]
        if hasattr(df, "columns") and "categoria" in df.columns:
            assert not set(df["categoria"]) & set(mercato.CATEGORIE_F)


def test_filtro_della_pagina_vale_sui_candidati():
    ctx, lines = _dati()
    if ctx is None:
        return
    sid = int(ctx.profile.iloc[0].squadra_id)
    lega = ctx.profile[ctx.profile["campionato_id"] == ctx.profile.iloc[0].campionato_id]
    sugg = mercato.suggestions(lines, lega, sid, config.STAGIONE, categorie=None, n=8,
                               filtro=lambda d: d[d["minuti_pg"] >= 25])
    for s in sugg:
        df = s["candidati"]
        if hasattr(df, "columns") and len(df):
            assert (df["minuti_pg"] >= 25).all()


def test_giovani_misurati_nella_propria_lega():
    ctx, lines = _dati()
    if ctx is None:
        return
    g = mercato.giovani(lines, config.STAGIONE, eta_max=23)
    if len(g):
        assert (g["eta"] <= 23).all() and (g["minuti_pg"] >= 15).all()


def test_confronto_di_tre_giocatori_con_le_avanzate():
    ctx, lines = _dati()
    if ctx is None:
        return
    cur = lines[(lines["stagione"] == config.STAGIONE) & (lines["minuti_pg"] >= 20)]
    ids = []
    for cat in cur["categoria"].drop_duplicates()[:3]:
        ids.append(str(cur[cur["categoria"] == cat].sort_values("minuti").iloc[-1]["giocatore_id"]))
    if len(ids) < 2:
        return
    chiavi = [(g, config.STAGIONE) for g in ids]
    scala = CF.scala_comune(lines, chiavi)
    schede = [CF.scheda(lines, g, config.STAGIONE, scala=scala) for g in ids]
    schede = [s for s in schede if s]
    assert len(schede) >= 2
    for s in schede:
        perc = CF.percentili_avanzati(lines, s)
        assert perc and all(v is None or 0 <= v <= 100 for v in perc.values())
    testo = CF.sintesi(schede, [f"G{i}" for i in range(len(schede))])
    assert isinstance(testo, list)


def test_scala_comune_solo_per_a2_e_b():
    ctx, lines = _dati()
    if ctx is None:
        return
    cur = lines[lines["stagione"] == config.STAGIONE]
    a2 = cur[cur["categoria"] == "A2"]
    lba = cur[cur["categoria"] == "Serie A"]
    if len(a2) and len(lba):
        chiavi = [(str(a2.iloc[0].giocatore_id), config.STAGIONE), (str(lba.iloc[0].giocatore_id), config.STAGIONE)]
        assert CF.scala_comune(lines, chiavi) is None


def test_eta_impossibili_scartate():
    ctx, lines = _dati()
    if ctx is None:
        return
    eta = lines["eta"].dropna()
    assert eta.empty or (eta.between(14, 50)).all()
