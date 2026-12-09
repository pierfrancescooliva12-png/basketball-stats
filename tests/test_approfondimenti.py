"""Nuove analisi: rotazioni, taglia dei quintetti, momenti, presenze, riposo e trasferte,
confronto tra categorie, frasi di sintesi, report post-partita e individuale."""

import pandas as pd
import pytest

from basket import approfondimenti as X
from basket import luoghi
from tests.test_pbp import Client


@pytest.fixture(autouse=True)
def _cronaca_tmp(tmp_path, monkeypatch):
    from basket import config
    monkeypatch.setattr(config, "CRONACA_DIR", tmp_path / "cronaca")


@pytest.fixture
def ctx(tmp_path):
    from basket import db, update
    from basket.contesto import Contesto
    conn = db.connect(tmp_path / "t.sqlite")
    update.update_league(conn, Client(), "ita2", "x2627", {2})
    return Contesto(conn, "x2627")


def _stint(squadra, partita, inizio, fine, quintetto, pf=0, ps=0):
    return {"campionato_id": "ita2", "squadra_id": squadra, "partita_id": partita,
            "inizio": inizio, "fine": fine, "quintetto": quintetto, "punti_fatti": pf,
            "punti_subiti": ps, "poss_fatti": (fine - inizio) / 30,
            "poss_subiti": (fine - inizio) / 30, "secondi": fine - inizio}


def test_rotazioni_griglia_e_titolari():
    q1, q2 = "a,b,c,d,e", "a,b,c,d,f"
    st = pd.DataFrame([_stint(1, "p1", 0, 600, q1), _stint(1, "p1", 600, 2400, q2),
                       _stint(1, "p2", 0, 2400, q1)])
    r = X.rotazioni(st)
    g = r["griglia"].set_index(["giocatore_id", "minuto"])["quota"]
    assert g[("a", 0)] == 100                       # sempre in campo
    assert g[("e", 15)] == 50                       # in campo solo nella seconda partita
    assert g[("f", 15)] == 50
    gi = r["giocatori"].set_index("giocatore_id")
    assert gi.loc["e", "quota_titolare"] == 100 and gi.loc["f", "quota_titolare"] == 0
    assert gi.loc["f", "minuto_ingresso"] == 10
    sq = r["squadre"].iloc[0]
    assert sq["quota_quintetto_base"] == 100 and sq["minuto_primo_cambio"] == 25


def test_taglia_quintetti_soglie_e_rendimento():
    alti = {g: 200 for g in "abcde"} | {g: 185 for g in "fghij"} | {g: 193 for g in "klmno"}
    st = pd.DataFrame([_stint(1, "p1", 0, 800, "a,b,c,d,e", 30, 10),
                       _stint(1, "p1", 800, 1600, "f,g,h,i,j", 10, 30),
                       _stint(1, "p1", 1600, 2400, "k,l,m,n,o", 20, 20)])
    t = X.taglia_quintetti(st, alti).set_index("taglia")
    assert t.loc["Grande", "net_rtg"] > 0 > t.loc["Piccolo", "net_rtg"]
    assert t["quota_minuti"].sum() == pytest.approx(100)


def test_luoghi_e_distanze():
    assert luoghi.citta_palazzetto("PalaDozza - Bologna") == "Bologna"
    assert luoghi.citta_palazzetto("Vitrifrigo Arena") == "Pesaro"
    assert luoghi.citta_palazzetto("Palasport") is None
    assert 60 < luoghi.distanza_km("Bologna", "Forlì") < 100
    assert luoghi.distanza_km("Bologna", "Atlantide") is None


def test_presenze_conta_le_partite_saltate():
    bs = pd.DataFrame({"squadra_id": [1] * 4, "partita_id": list("wxyz"),
                       "data": ["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"]})
    bg = pd.DataFrame({"squadra_id": [1, 1, 1], "giocatore_id": ["g"] * 3,
                       "partita_id": ["w", "y", "z"], "minuti": [20, 0, 25]})
    p = X.presenze(bg, bs).iloc[0]
    assert p["saltate"] == 1 and p["senza_entrare"] == 1 and p["presenze_pct"] == 75


def test_fattori_categoria_e_proiezione():
    righe = []
    for i in range(15):
        base = {"giocatore_id": f"g{i}", "minuti": 600, "minuti_pg": 25, "partite": 20,
                "ts_pct": 55.0, "usg_pct": 22.0, "rimb_tot_p40": 8.0, "assist_p40": 4.0,
                "game_score_p40": 15.0}
        righe.append(base | {"stagione": "x2425", "categoria": "B Nazionale", "punti_p40": 20.0})
        righe.append(base | {"stagione": "x2526", "categoria": "A2", "punti_p40": 16.0,
                             "ts_pct": 53.0})
    lines = pd.DataFrame(righe)
    f = X.fattori_categoria(lines).set_index("statistica")
    assert f.loc["punti_p40", "valore"] == pytest.approx(0.8)
    assert f.loc["ts_pct", "valore"] == pytest.approx(-2.0)
    assert f.loc["punti_p40", "coppie"] == 15
    pr = X.proiezione_a2(lines[lines["categoria"] == "B Nazionale"], f.reset_index())
    assert pr["punti_p40_a2"].iloc[0] == pytest.approx(16.0)


def test_frase_squadra_e_posizione():
    prof = pd.DataFrame({"squadra_id": range(10), "ortg": range(100, 110),
                         "drtg": [100] * 10, "pace": [70] * 10})
    assert "segna più punti per possesso della media" in X.frase_squadra(prof, 9)
    assert "segna meno punti per possesso della media" in X.frase_squadra(prof, 0)
    s = prof.set_index("squadra_id")["ortg"]
    assert X.posizione(s, 9) == (1, 10)
    assert X.posizione(s, 9, piu_alto_meglio=False) == (10, 10)


def test_momenti_e_calendario_su_partita_reale(ctx):
    m = ctx.momenti
    assert set(m["momento"]) == set(X.MOMENTI)
    assert (m["partite"] == 1).all()
    cal = ctx.calendario_fisico
    assert {"giorni_riposo", "km", "riposo", "viaggio"} <= set(cal.columns)
    oc = ctx.origini_concesse
    tot = ctx.origins.set_index("squadra_id")["punti_da_perse"]
    conc = oc.set_index("squadra_id")["concessi_da_perse"]
    assert conc[10050] == tot[100118] and conc[100118] == tot[10050]


def test_report_post_partita_e_giocatore(ctx):
    from basket import report_extra as R
    pid = R.ultima_partita(ctx, 10050)
    r = R.riepilogo_partita(ctx, 10050, pid)
    assert r["vinta"] and int(r["riga"]["punti"]) == 80
    assert r["frasi"] and len(r["fattori"]) == 8
    pdf = R.build_post_partita(ctx, 10050)
    assert pdf[:4] == b"%PDF" and len(pdf) > 10_000
    # confronto di squadra a specchio: punti, rimbalzi… e le percentuali con fatti/tentati
    righe = R.confronto_righe(r["riga"])
    voci = [x[0] for x in righe]
    assert voci[0] == "Punti" and righe[0][1] == 80 and "Tiri liberi %" in voci and "Tiro da 3 %" in voci
    tl = righe[voci.index("Tiri liberi %")]
    assert "/" in tl[3] and 0 <= tl[1] <= 100
    # punti da seconda occasione, contropiede e palle perse (dalla cronaca), coerenti con i punti
    cic = dict((t, (a, b)) for t, a, b in R.ciambelle_voci(ctx, 10050, pid))
    if cic:
        assert {"Seconda occasione", "Contropiede", "Da palle perse"} <= set(cic)
        assert all(0 <= a <= 80 for a, _ in cic.values())
    # tiro nelle fasi dell'azione: partita e media stagionale per le 4 fasi
    fasi = R.fasi_righe(ctx, 10050, pid)
    if fasi:
        quota, punti = fasi
        assert len(quota) == len(punti) == 4
        assert abs(sum(q[2] for q in quota) - 100) < 0.5
    # tre fasce con i «di cui» (seconde occasioni dentro le fasce, ultimi secondi)
    from basket import fasi_tiro as FT
    fasce = FT.fasce_partita(ctx, 10050, pid)
    if fasce:
        assert [f["fascia"] for f in fasce] == ["0-8", "8-16", "16-24"]
        assert abs(sum(f["partita"]["quota"] for f in fasce) - 100) < 0.5
        for f in fasce:
            assert 0 <= f["partita"]["seconda"] <= f["partita"]["tiri"]
            assert 0 <= f["partita"]["ultimi"] <= f["partita"]["tiri"]
    # dal tabellino alle avanzate: il calcolo usa i numeri del box score
    riga = r["riga"]
    ponte = R.ponte_avanzate(riga, r["stagione"], None, "Loro")
    assert len(ponte) == 9 and all(len(x) == 5 for x in ponte)
    assert ponte[1][1].startswith(f"{int(riga['punti'])} punti")
    assert ponte[0][4] == "–"
    # percentili al tiro tra le partite del campionato: tra 0 e 100
    for _, a, b, _, _ in R.percentili_tiro(ctx, 10050, pid):
        assert a is None or 0 <= a <= 100
        assert b is None or 0 <= b <= 100
    pdf = R.build_post_sintesi(ctx, 10050)
    assert pdf[:4] == b"%PDF"
    gid = ctx.players[ctx.players["squadra_id"] == 10050].sort_values("minuti").iloc[-1]
    pdf = R.build_giocatore(ctx, gid["giocatore_id"], 10050)
    assert pdf[:4] == b"%PDF"


def test_pdf_mia_squadra(ctx):
    from basket.report_mia import build_mia_squadra
    from test_lavagna import gioco_esempio
    pdf = build_mia_squadra(ctx, 10050, {"efg_pct": 50.0}, [gioco_esempio()])
    assert pdf[:4] == b"%PDF" and len(pdf) > 20_000


def test_piano_partita_e_pdf_completo(ctx):
    from basket import piano_partita as PP
    from basket.report_pdf import build_pdf
    c = PP.consigli(ctx, 10050)
    assert list(c) == PP.GRUPPI and all(isinstance(v, list) for v in c.values())
    assert all(len(v) <= PP.MAX_PER_GRUPPO for v in c.values())
    nota = [{"testo": "Pressano a tutto campo <dopo i canestri>", "autore": "coach",
             "creata_il": "2026-10-11"}]
    for mia in (None, 100118):
        pdf = build_pdf(ctx, 10050, mia, note=nota)
        assert pdf[:4] == b"%PDF" and len(pdf) > 20_000


def test_piano_partita_confronta_le_due_squadre(ctx):
    from basket import piano_partita as PP
    loro = PP.consigli(ctx, 10050)
    confronto = PP.consigli(ctx, 10050, 100118)
    assert list(confronto) == PP.GRUPPI
    # con la propria squadra compaiono i consigli sui vostri giocatori nei finali
    assert any("Da voi" in t for t in confronto[PP.F]) or confronto != loro
    # un'avversaria contro sé stessa equivale a nessuna propria squadra
    assert PP.consigli(ctx, 10050, 10050) == loro


def test_confronto_giocatori(ctx):
    from basket import confronto as CF
    from basket import mercato
    hist = mercato.season_lines(ctx.conn, ["x2627"])
    top = hist.sort_values("minuti", ascending=False)
    a, b = top.iloc[0], top.iloc[1]
    sa, sb = CF.confronta(hist, (a["giocatore_id"], "x2627"), (b["giocatore_id"], "x2627"))
    for s in (sa, sb):
        assert set(s["dimensioni"]) == set(CF.DIMENSIONI) and not s["convertito"]
        assert all(0 <= v <= 100 for v in s["dimensioni"].values() if v == v)
        p = s["possesso"]
        assert p["punti_100"] > 0 and 0 <= p["perse_100"] <= 100
    frasi = CF.verdetto(sa, sb)
    assert 2 <= len(frasi) <= 3 and all(isinstance(f, str) and f for f in frasi)
    assert CF._cognome("Stacy Davis IV") == "Davis"
    ka, kb = (a["giocatore_id"], "x2627"), (b["giocatore_id"], "x2627")
    aa = CF.affidabilita(ctx.conn, *ka)
    assert aa["partite"] >= 1 and aa["gs_p40"] == aa["gs_p40"]
    fit = CF.adattamento(hist, ctx.profile, int(a["squadra_id"]), [ka, kb])
    assert {"bisogno", "priorita", ka, kb} <= set(fit.columns)
    from basket.report_confronto import build_confronto
    pdf = build_confronto(sa, sb, aa, CF.affidabilita(ctx.conn, *kb), fit, [ka, kb], ["A", "B"])
    assert pdf[:4] == b"%PDF"
