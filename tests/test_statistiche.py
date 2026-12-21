"""Tutte le statistiche del giocatore per categoria (basket.statistiche): solo le voci calcolabili, con il percentile."""
import math

import pytest

from basket import config, db, lingua
from basket import statistiche as ST
from basket.contesto import Contesto


@pytest.fixture(scope="module")
def ctx():
    if not config.DB_PATH.exists():
        pytest.skip("database non disponibile")
    return Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)


def _primo(ctx, campionati):
    """Il giocatore con più minuti tra le squadre dei campionati dati: (squadra, giocatore) o None."""
    bs = ctx.bs
    sq = set(bs.loc[bs["campionato_id"].isin(campionati), "squadra_id"])
    rosa = ctx.players[ctx.players["squadra_id"].isin(sq)].sort_values("minuti", ascending=False)
    return (int(rosa.iloc[0]["squadra_id"]), str(rosa.iloc[0]["giocatore_id"])) if len(rosa) else None


def _righe(sch):
    return {r["col"]: r for z in sch["sezioni"] for r in z["righe"]}


def test_registro_delle_voci():
    chiavi = [s[0] for s in ST.SEZIONI]
    assert len(chiavi) == len(set(chiavi)) == 12
    for _, titolo, _, voci in ST.SEZIONI:
        assert titolo and voci and all(v.verso in (-1, 0, 1) for v in voci)
        assert len({v.sigla for v in voci}) == len(voci)          # una sigla una sola volta per categoria


def test_solo_voci_calcolabili_senza_coordinate(ctx):
    """In A2 e B la cronaca non dice da dove parte il tiro: le categorie per zona non compaiono, e nessuna
    voce resta vuota."""
    caso = _primo(ctx, {"ita3_a", "ita3_b", "ita2"})
    if not caso:
        pytest.skip("nessuna squadra LNP")
    sch = ST.scheda(ctx, *caso)
    assert sch and sch["n"] >= ST.MIN_PARI_VOCE and not sch["coordinate"]
    sezioni = {z["chiave"] for z in sch["sezioni"]}
    assert {"partita", "liberi", "passaggi", "perse", "rimb_off", "rimb_dif", "difesa", "impatto"} <= sezioni
    assert not {"interno", "media"} & sezioni
    righe = _righe(sch)
    assert not {"c3_pps", "l3_pps", "opp_int_pps_on"} & set(righe)
    for r in righe.values():
        assert r["testo"] and not math.isnan(float(r["valore"]))
        assert r["pct"] is None or 0 <= r["pct"] <= 100
    assert len(righe) >= 45 and righe["partite"]["pct"] is None   # le partite giocate non hanno percentile


def test_zone_di_tiro_dove_ci_sono_le_coordinate(ctx):
    caso = _primo(ctx, {"lba"})
    if not caso:
        pytest.skip("Serie A non disponibile")
    sch = ST.scheda(ctx, *caso)
    assert sch["coordinate"]
    sezioni = {z["chiave"]: z for z in sch["sezioni"]}
    assert {"interno", "media", "fuori", "ferro"} <= set(sezioni)
    assert sezioni["interno"]["titolo"] == "Tiro al ferro"
    sigle = {r["sigla"] for z in sch["sezioni"] for r in z["righe"]}
    assert {"RIM FGA", "MID FGA", "C3 FREQ", "L3 FREQ"} <= sigle and not any("{" in s for s in sigle)
    righe = _righe(sch)
    quote = [righe[c]["valore"] for c in ("int_freq", "mid_freq", "c3_freq", "l3_freq")]
    assert sum(quote) == pytest.approx(100, abs=0.6)            # le quattro zone coprono tutti i tiri


def test_percentile_girato_per_le_voci_da_tenere_basse(ctx):
    """Per le palle perse il percentile è già girato: chi ne perde meno sta più in alto."""
    t = ST.tabella(ctx)
    caso = _primo(ctx, {"ita3_a", "ita3_b", "ita2", "lba"})
    sch = ST.scheda(ctx, *caso)
    righe = _righe(sch)
    io = t[(t["squadra_id"] == caso[0]) & (t["giocatore_id"] == caso[1])].iloc[0]
    assert righe["tov_pct"]["verso"] == -1 and righe["tov_pct"]["valore"] == pytest.approx(io["tov_pct"])
    stessa = [r for r in righe.values() if r["col"] in ("perse_pg", "punti_pg") and r["pct"] is not None]
    assert len(stessa) == 2
    from basket import profilo as P
    pari = P.pari(ctx, *caso)["pari"]
    ids = set(zip(pari["squadra_id"], pari["giocatore_id"], strict=True))
    gruppo = t[[k in ids for k in zip(t["squadra_id"], t["giocatore_id"], strict=True)]]
    meno = (gruppo["perse_pg"] > io["perse_pg"]).mean() * 100    # quota di pari ruolo che perde più palloni
    assert righe["perse_pg"]["pct"] == pytest.approx(meno, abs=3)


def test_con_lui_in_campo_uguale_in_ogni_contesto(ctx):
    """I numeri «con lui in campo e senza» non dipendono dall'ordine dei dati (piattaforma e PDF coincidono)."""
    from basket import avanzate as AV
    a = AV.on_off_squadra(ctx).set_index(["squadra_id", "giocatore_id"]).sort_index()
    ctx2 = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    b = AV.on_off_squadra(ctx2).set_index(["squadra_id", "giocatore_id"]).sort_index()
    col = ["orb_on", "orb_diff", "net_on", "stl_on", "pace_on", "ts_on"]
    assert a[col].round(6).equals(b[col].round(6))


def test_titoli_e_voci_in_inglese():
    testi = set()
    for _, titolo, sotto, voci in ST.SEZIONI:
        for z in ST._NOMI_ZONE.values():
            for x in [titolo, sotto] + [v.nome for v in voci]:
                for k, v in z.items():
                    x = x.replace("{" + k + "}", v)
                if x:
                    testi.add(x)
    testi |= {z[k] for z in ST._NOMI_ZONE.values() for k in ("interno", "ferro")} | {"Stoppate"}
    with lingua.in_lingua("en"):
        mancano = sorted(x for x in testi if lingua.t(x) == x)
    assert mancano == []
