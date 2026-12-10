import pandas as pd

from basket import competizioni as CO


def _profilo():
    righe = []
    for camp, sid, nome, pace in (("lba", 1, "Armani Olimpia Milano", 75.0), ("lba", 2, "Virtus Costa Bologna", 77.0),
                                  ("lba", 3, "Maxima Roma", 76.0), ("lba", 4, "BC Roma", 76.0),
                                  ("euroleague", 11, "Olimpia Milano", 74.0), ("euroleague", 12, "Virtus Bologna", 72.0),
                                  ("eurocup_b", 21, "Maxima Roma", 80.0), ("eurocup_d", 22, "Roma", 70.0),
                                  ("ita2", 31, "Urania Milano", 71.0)):
        righe.append({"campionato_id": camp, "squadra_id": sid, "squadra": nome, "pace": pace, "partite": 10})
    return pd.DataFrame(righe)


def test_collegate_stesso_club_tra_campionato_e_coppa():
    p = _profilo()
    assert CO.collegate(p, 1) == [11] and CO.collegate(p, 11) == [1]
    assert CO.collegate(p, 2) == [12]
    assert CO.collegate(p, 3) == [21] and CO.collegate(p, 4) == [22]     # due club di Roma, senza scambi
    assert CO.collegate(p, 31) == []                                       # l'LNP non si collega


def test_media_eurocup_su_tutti_i_gironi():
    p = _profilo()
    pace = next(r for r in CO.confronto(p, 3, 21) if r["voce"].startswith("Ritmo"))
    assert pace["a"] == 76.0 and pace["media_a"] == 76.0            # media della Serie A
    assert pace["b"] == 80.0 and pace["media_b"] == 75.0             # media dei due gironi di EuroCup
    assert CO.nome_competizione("eurocup_b") == "EuroCup"
    assert CO.e_tra("Serie A", "EuroCup") == "Serie A ed EuroCup"


def test_giocatori_uniti_anche_se_scritti_diversamente():
    g = pd.DataFrame([
        (1, "R.J. Cole", 9, 22.3, 13.7), (1, "Charles Brown", 10, 26.3, 13.0), (1, "Darius Brown", 9, 26.1, 8.3),
        (1, "José Alfred Medina Bouza", 7, 11.3, 3.1), (1, "Solo Campionato", 3, 5.0, 1.0),
        (11, "Rj Cole", 15, 17.3, 8.2), (11, "Charlie Brown Jr", 9, 26.3, 11.7), (11, "Darius Brown II", 8, 26.3, 13.5),
        (11, "Jose Medina Bouza", 7, 11.2, 5.9), (11, "Solo Coppa", 2, 4.0, 0.0),
    ], columns=["squadra_id", "giocatore", "partite", "minuti_pg", "punti_pg"])
    g["giocatore_id"] = [f"G{i}" for i in range(len(g))]
    m = CO.minuti(g, 1, 11).set_index("giocatore")
    assert len(m) == 6
    assert m.at["R.J. Cole", "partite_b"] == 15 and m.at["Charles Brown", "punti_pg_b"] == 11.7
    assert m.at["Darius Brown", "minuti_pg_b"] == 26.3 and m.at["José Alfred Medina Bouza", "partite_b"] == 7
    assert pd.isna(m.at["Solo Campionato", "partite_b"]) and pd.isna(m.at["Solo Coppa", "partite_a"])


def test_riferimento_pesato_sulle_due_leghe():
    from basket import mappa_tiro as MT
    # lega A: 10 tiri al ferro, 8 segnati (80%); lega B: 10 tiri al ferro, 4 segnati (40%)
    a = pd.DataFrame({"fascia": ["ferro"] * 10, "zona_tiro": ["ferro"] * 10, "segnato": [True] * 8 + [False] * 2,
                      "punti_tiro": [2] * 8 + [0] * 2})
    b = a.assign(segnato=[True] * 4 + [False] * 6, punti_tiro=[2] * 4 + [0] * 6)
    # il giocatore ha 3 tiri nella lega A e 1 nella B: riferimento 3/4 da A e 1/4 da B = 70%
    rif = pd.concat([a.assign(peso=3 / 10), b.assign(peso=1 / 10)], ignore_index=True)
    t = pd.concat([a.head(3), b.head(1)], ignore_index=True)
    f = MT.per_fascia(t, rif).set_index("fascia")
    assert round(f.at["ferro", "pct_lega"], 1) == 70.0 and f.at["ferro", "tiri"] == 4
    assert round(MT.per_zona(t, rif).set_index("zona").at["ferro", "pct_lega"], 1) == 70.0
