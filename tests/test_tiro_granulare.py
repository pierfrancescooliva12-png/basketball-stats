"""Tiro secondo per secondo, tiri della squadra con/senza un giocatore, punto a punto in tutta la partita."""

import pandas as pd
import pytest

from basket import fasi_tiro as FT, punto_a_punto as PP, tiri_onoff as TO
from basket.contesto import open_readonly


@pytest.fixture(scope="module")
def ctx():
    c = open_readonly()
    if c.ev.empty:
        pytest.skip("cronaca non disponibile")
    return c


def _squadra(ctx):
    r = ctx.bs.groupby(["squadra_id", "campionato_id"]).size().idxmax()
    return int(r[0]), r[1]


def test_fasi_3x8(ctx):
    sid, camp = _squadra(ctx)
    t = FT.tabella(ctx, sid, camp)
    assert list(t["fase"]) == ["0-8", "8-16", "16-24", "seconda"]
    assert t["quota"].sum() == pytest.approx(100, abs=0.5)
    assert t["sotto"].iloc[0] == "24–16 (stima)"


def test_secondo_per_secondo(ctx):
    sid, camp = _squadra(ctx)
    for concessi in (False, True):
        t = FT.tabella_secondi(ctx, sid, camp, concessi)
        assert list(t["secondo"]) == list(range(25)) and list(t["cronometro"]) == list(range(24, -1, -1))
        assert t["quota"].sum() == pytest.approx(100, abs=0.5)
        prima = FT.tabella(ctx, sid, camp)
        prima = prima[prima["fase"] != "seconda"]["conc_fga" if concessi else "fga"].sum()
        assert t["fga"].sum() == prima                       # gli stessi tiri della vista standard
        assert t["lega_punti_tiro_3s"].notna().all()


def test_tiri_con_e_senza(ctx):
    sid, camp = _squadra(ctx)
    # il giocatore con più minuti in totale (non di media: chi ha giocato poche partite tira meno)
    g = ctx.players[ctx.players["squadra_id"] == sid].sort_values("minuti", ascending=False).iloc[0]
    c = TO.confronto(ctx, sid, g["giocatore_id"])
    assert c is not None
    con, senza = c["attacco"]["con"], c["attacco"]["senza"]
    assert con["tiri"] > senza["tiri"] > 0 and 0 < c["quota_sua"] < 60
    assert sum(con["fase_" + f] for f, _, _ in TO.FASI) == pytest.approx(100, abs=0.5)
    righe = pd.DataFrame(TO.righe(c))
    assert set(righe["Lato"]) == {"Tiri della squadra", "Tiri concessi agli avversari"}
    assert not righe["Differenza"].str.fullmatch(r"-0(,0+)?( punti %)?").any()      # niente «-0», sì «-0,03»
    assert TO.confronto(ctx, sid, "nessuno") is None


def test_punto_a_punto(ctx):
    sid, camp = _squadra(ctx)
    r = PP.squadra(ctx, sid, camp)
    assert r is not None and 0 < r["quota_possessi"] < 100 and r["partite"] > 0
    assert list(r["attacco"]["chiave"]) == [k for k, *_ in PP.VOCI]
    g = PP.giocatori(ctx, sid, camp, ctx.nomi_giocatori)
    assert g["quota_tiri"].sum() == pytest.approx(100, abs=0.5)
    assert PP.confronta("punti_100", 110, 100, True, False) == "meglio"
    assert PP.confronta("punti_100", 110, 100, True, True) == "peggio"          # in difesa concedere di più
    assert PP.confronta("tl_pct", 69.7, 70.4, True, False) == "simile"
    assert PP.confronta("quota_3", 40, 30, None, False) == "–"
    assert PP.testo(float("nan"), "{:.1f}") == "–"
