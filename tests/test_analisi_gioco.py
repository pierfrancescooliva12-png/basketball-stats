"""Analisi del gioco: Four Factors in matrice, ritmo imposto o subito, azioni dalla cronaca,
punti per azione, parziali, quando segna, coppie e chi serve chi."""

import pandas as pd

from basket import analisi_gioco as AG
from tests.test_approfondimenti import _cronaca_tmp, ctx  # noqa: F401  (fixture)


def _ev(righe):
    base = {"campionato_id": "c", "partita_id": "p", "periodo": 1, "giocatore_id": "g", "clutch": False}
    return pd.DataFrame([{**base, "n": i, "punti": {"tiro2_fatto": 2, "tiro3_fatto": 3, "tl_fatto": 1}.get(t, 0),
                          "squadra_id": s, "avversario_id": 3 - s, "tipo": t, "secondi": sec}
                         for i, (s, t, sec) in enumerate(righe)])


def test_azioni_origine_e_punti():
    ev = _ev([(1, "tiro2_fatto", 10),                 # 1 segna (azione d'inizio periodo)
              (2, "persa", 20), (1, "recupero", 20),  # 2 perde, 1 recupera
              (1, "tiro3_fatto", 25),                 # 3 punti dopo il recupero
              (2, "tiro2_sbagliato", 40), (2, "rimb_off", 41), (2, "tiro2_fatto", 43),   # seconda occasione
              (1, "tiro2_sbagliato", 60), (2, "rimb_dif", 61), (2, "tl_fatto", 70), (2, "tl_fatto", 70)])
    az = AG.azioni(ev)
    assert az["punti"].sum() == 2 + 3 + 2 + 2
    o = az.set_index("origine")["punti"]
    assert o["recupero"] == 3 and o["rimbalzo_off"] == 2 and o["rimbalzo_dif"] == 2
    # i due liberi nello stesso istante restano nella stessa azione
    assert (az["origine"] == "rimbalzo_dif").sum() == 1
    f = AG.flusso(az, 1).set_index("chiave")
    assert f.loc["recupero", "ppp"] == 3 and f.loc["tutte", "azioni_pg"] == (az["squadra_id"] == 1).sum()


def test_parziali_e_tabella():
    ev = _ev([(1, "tiro3_fatto", 10), (1, "tiro3_fatto", 30), (2, "persa", 40), (1, "tiro3_fatto", 45),
              (2, "tiro2_fatto", 60)])
    az = AG.azioni(ev)
    p = AG.parziali(ev, az, 1)
    assert len(p["fatti"]) == 1 and p["fatti"][0]["punti"] == 9 and p["fatti"][0]["perse"] == 1
    voci = dict((v, (a, b)) for v, a, b in AG.parziali_tabella(p))
    assert voci["Punti medi del parziale"][0] == "9,0" and voci["Parziali a partita"][1] == "0,00"


def test_analisi_su_partite_reali(ctx):  # noqa: F811
    sid = int(ctx.bs["squadra_id"].iloc[0])
    m = AG.ff_matrice(ctx.bs, sid)
    assert not m.empty and m.set_index("colonna").loc["partite", "Stagione"] == \
        ctx.bs[(ctx.bs["squadra_id"] == sid) & ctx.bs["affidabile"]].shape[0]
    d, r = AG.ritmo_partite(ctx.bs, sid)
    assert r["imposto"] + r["subito"] <= r["partite"] == len(d)
    az = ctx.azioni
    assert az["punti"].sum() == ctx.ev[ctx.ev["punti"] > 0]["punti"].sum()
    q = AG.quando_segna(ctx.bg, ctx.bs, sid, partite_min=1)
    for x in q.itertuples():
        assert x.sopra_n + x.sotto_n + x.assente_n == ctx.bs[ctx.bs["squadra_id"] == sid].shape[0]
    mat, cov = AG.chi_serve_chi(ctx.assists, ctx.bs, sid)
    assert cov is None or 0 < cov <= 1.01
    from basket import report_pdf as R
    pdf = R.build_pdf(ctx, sid, foto=False)
    assert pdf[:4] == b"%PDF"
