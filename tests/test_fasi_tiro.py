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
        (9, 2, "tiro3_sbagliato"),         # canestro a 5", rimessa di 3" (cronometro che corre) → 1": 0-8
        (9.5, 1, "rimb_dif"),
        (30.5, 1, "tiro2_sbagliato"),      # 21" dal rimbalzo: 16-24
        (31, 1, "rimb_off"),
        (33, 1, "tiro2_fatto", 2),         # dopo rimbalzo offensivo: seconda
        (35, 1, "persa"),                  # (palla persa di 1 → possesso di 2 da 35")
        (47, 2, "tiro3_fatto", 3),         # 12": 8-16
        (50, 1, "recupero"),
        (60, 2, "fallo"),                  # fallo della difesa dopo 10": restano 14", nessun cambio
        (64, 2, "fallo"),                  # dopo 14": i 24" ripartono da 14 → l'azione conta da 54"
        (75, 1, "tiro2_sbagliato"),        # 21" da 54": 16-24 (senza la correzione sarebbero 25")
        (200, 2, "tiro2_sbagliato"),       # ultimo inizio di possesso di 2 a 35": tempo non attendibile
    ])
    t = P.tiri_per_fase(ev)
    assert list(t["fase"].fillna("–")) == ["0-8", "0-8", "16-24", "seconda", "8-16", "16-24", "–"]
    assert list(t["secondi_azione"])[:5] == [5, 1, 21, 2, 12]


def test_rimessa_dopo_canestro_e_tiri_oltre_i_24():
    """Il cronometro di gioco corre durante la rimessa dopo un canestro dal campo (tranne negli ultimi 2' del 4°
    quarto e dei supplementari): quei secondi non sono dei 24. I tiri oltre i 24 secondi stimati non si
    classificano (24 ripartiti per una violazione della difesa che la cronaca non registra)."""
    def secondi(righe, periodo=1):
        ev = _ev(righe).assign(periodo=periodo)
        return list(P.tiri_per_fase(ev)["secondi_azione"])
    canestro = [(100, 1, "tiro2_fatto", 2), (110, 2, "tiro2_sbagliato")]
    assert secondi(canestro)[1] == 10 - P.RITARDO_RIMESSA                    # 1° quarto: si tolgono
    fine4 = [(2400 - 60, 1, "tiro2_fatto", 2), (2400 - 50, 2, "tiro2_sbagliato")]
    assert secondi(fine4, periodo=4)[1] == 10                               # ultimi 2': cronometro fermo
    liberi = [(100, 1, "tl_fatto", 1), (110, 2, "tiro2_sbagliato")]
    assert secondi(liberi) == [10]                                          # dopo i liberi: cronometro fermo
    lungo = _ev([(100, 1, "rimb_dif"), (126, 1, "tiro2_sbagliato")])
    t = P.tiri_per_fase(lungo)
    assert t["secondi_azione"].iloc[0] == 26 and pd.isna(t["fase"].iloc[0])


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
