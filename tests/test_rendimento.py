"""Rendimento per situazione: tratti di gioco per scarto, quarto, minuti e compagni in campo."""

from types import SimpleNamespace

import pandas as pd

from basket import rendimento as RE
from tests.test_approfondimenti import _cronaca_tmp, ctx  # noqa: F401  (fixture)


def _finta():
    # squadra 1 in casa contro la 2: due quintetti, cambio a 300" (5'); un quarto di 600"
    st = pd.DataFrame([
        {"squadra_id": 1, "partita_id": "p", "inizio": 0, "fine": 300, "quintetto": "a,b,c,d,e"},
        {"squadra_id": 1, "partita_id": "p", "inizio": 300, "fine": 900, "quintetto": "a,b,c,d,f"}])
    base = {"partita_id": "p", "squadra_casa_id": 1, "periodo": 1}
    righe = [(1, "a", "tiro3_fatto", 100, 3, 3, 0),        # 3-0
             (2, "x", "tiro2_fatto", 200, 2, 3, 2),        # 3-2
             (1, "e", "tiro2_fatto", 250, 2, 5, 2),        # 5-2
             (1, "f", "tiro2_fatto", 400, 2, 7, 2),        # 7-2 (con f, senza e)
             (1, "a", "assist", 400, 0, 7, 2),
             (1, "f", "tiro3_sbagliato", 700, 0, 7, 2)]    # 2° quarto
    ev = pd.DataFrame([{**base, "squadra_id": s, "giocatore_id": g, "tipo": t, "secondi": sec, "punti": p,
                        "punti_casa": pc, "punti_ospite": po} for s, g, t, sec, p, pc, po in righe])
    return SimpleNamespace(stints=st, ev=ev, nomi_giocatori={k: k.upper() for k in "abcdef"})


def test_tratti_e_filtri():
    c = _finta()
    tr, ev = RE.tratti(c, 1)
    # tagli ai canestri (100, 200, 250, 400) e al cambio di quarto (600)
    assert list(tr["inizio"]) == [0, 100, 200, 250, 300, 400, 600]
    assert list(tr["scarto"]) == [0, 3, 1, 3, 3, 5, 5]
    assert set(tr["periodo"]) == {1, 2}
    assert len(ev) == 6 and ev["tratto"].notna().all()
    out, r = RE.rendimento(c, 1)
    g = out.set_index("giocatore_id")
    assert g.loc["a", "minuti"] == 15 and g.loc["e", "minuti"] == 5 and g.loc["f", "minuti"] == 10
    assert g.loc["a", "punti"] == 3 and g.loc["a", "assist"] == 1 and g.loc["f", "t3"] == "0/1"
    assert g.loc["e", "piu_meno"] == 3 and g.loc["f", "piu_meno"] == 2 and r["punti_fatti"] == 7
    # senza e in campo: solo il secondo quintetto
    out, r = RE.rendimento(c, 1, senza=["e"])
    assert "e" not in set(out["giocatore_id"]) and r["minuti"] == 10 and r["punti_fatti"] == 2
    # con f, solo 2° quarto
    out, r = RE.rendimento(c, 1, con=["f"], quarti=["2° quarto"])
    assert r["minuti"] == 5 and r["punti_fatti"] == 0
    # avanti di 6 o più: mai
    out, r = RE.rendimento(c, 1, scarto=RE.SCARTI["Avanti di 6 o più"])
    assert out.empty and r["minuti"] == 0
    # minuti 4-6 della partita: 2' di gioco, il canestro di f a 400" (6'40") resta fuori
    t = RE.filtra(tr, minuti=(4, 6))
    assert t["durata"].sum() == 120
    out, r = RE.rendimento(c, 1, minuti=(4, 6))
    assert r["punti_fatti"] == 2 and r["minuti"] == 2


def test_rendimento_su_partite_reali(ctx):  # noqa: F811
    sid = int(ctx.stints["squadra_id"].iloc[0]) if ctx.stints is not None and not ctx.stints.empty else None
    if sid is None:
        return
    out, r = RE.rendimento(ctx, sid, minuti_min=0)
    assert not out.empty and r["partite"] >= 1
    # i punti per giocatore tornano con la cronaca
    mie = ctx.ev[(ctx.ev["squadra_id"] == sid) & ctx.ev["partita_id"].isin(set(ctx.stints["partita_id"]))]
    assert out["punti"].sum() <= mie["punti"].sum()
    assert abs(r["minuti"] - out["minuti"].sum() / 5) < 1
