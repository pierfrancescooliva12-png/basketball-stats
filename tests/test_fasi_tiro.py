"""Tiro per fase dell'azione: secondi dall'inizio del possesso, fasi e voci per squadra."""

import pandas as pd

from basket import pbp as P


def _ev(righe):
    base = {"campionato_id": "c", "partita_id": "p", "periodo": 1, "punti": 0}
    out = []
    for t, sq, tipo, *punti in righe:
        out.append({**base, "secondi": t, "squadra_id": sq, "avversario_id": 2 if sq == 1 else 1, "tipo": tipo,
                    "punti": punti[0] if punti else 0})
    return pd.DataFrame(out)


def test_fasi_dall_inizio_del_possesso():
    ev = _ev([
        (5, 1, "tiro2_fatto", 2),          # inizio periodo → 5": 0-8
        (8, 2, "tiro3_sbagliato"),         # rimessa dopo canestro a 5" → 3": 0-8
        (9, 1, "rimb_dif"),
        (30, 1, "tiro2_sbagliato"),        # 21" dal rimbalzo: 18-24
        (31, 1, "rimb_off"),
        (33, 1, "tiro2_fatto", 2),         # dopo rimbalzo offensivo: seconda
        (35, 1, "persa"),                  # (palla persa di 1 → possesso di 2 da 35")
        (47, 2, "tiro3_fatto", 3),         # 12": 8-18
        (50, 1, "recupero"),
        (60, 2, "fallo"),                  # fallo della difesa dopo 10": restano 14", nessun cambio
        (64, 2, "fallo"),                  # dopo 14": i 24" ripartono da 14 → l'azione conta da 54"
        (75, 1, "tiro2_sbagliato"),        # 21" da 54": 18-24 (senza la correzione sarebbero 25")
        (200, 2, "tiro2_sbagliato"),       # ultimo inizio di possesso di 2 a 35": tempo non attendibile
    ])
    t = P.tiri_per_fase(ev)
    assert list(t["fase"].fillna("–")) == ["0-8", "0-8", "18-24", "seconda", "8-18", "18-24", "–"]
    assert list(t["secondi_azione"])[:5] == [5, 3, 21, 2, 12]


def test_quota_ed_efficienza_per_fase():
    ev = _ev([(3, 1, "tiro3_fatto", 3), (10, 2, "rimb_dif"), (12, 1, "tiro2_sbagliato"), (13, 2, "rimb_dif"),
              (20, 1, "tiro2_fatto", 2)])
    t = P.tiri_per_fase(ev)
    a = P.tiro_fasi(t).set_index("fase")
    assert a.loc["0-8", "fga"] == 1 and a.loc["0-8", "punti_tiro"] == 3 and a.loc["0-8", "efg"] == 150
    tot = P.tiro_fasi(t)["quota"].sum()
    assert abs(tot - 100) < 1e-9
    d = P.tiro_fasi(t, "avversario_id")
    assert set(d["squadra_id"]) == {2}                      # tiri concessi da 2
