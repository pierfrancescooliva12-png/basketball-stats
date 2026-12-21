"""Pagine a riquadri: griglia, catalogo dello Scouting e traduzioni dei testi nuovi."""

import pytest

pytest.importorskip("streamlit")

from basket import lingua
from dashboard import riquadri as RQ
from dashboard.riquadri import Riquadro


def _r(chiave, larghezza, base=False):
    return Riquadro(chiave, chiave.title(), lambda cx: None, larghezza=larghezza, base=base)


def test_griglia_a_sei_colonne():
    righe = RQ.impagina([_r("a", 4), _r("b", 2), _r("c", 4), _r("d", 3), _r("e", 6), _r("f", 2), _r("g", 2)])
    assert [[x.chiave for x in riga] for riga in righe] == [["a", "b"], ["c"], ["d"], ["e"], ["f", "g"]]
    assert RQ.impagina([]) == []
    assert len(RQ.impagina([_r("x", 9)])) == 1         # larghezze fuori scala: una riga intera


def test_catalogo_dello_scouting():
    from dashboard import scouting_ui as SC
    chiavi = [r.chiave for r in SC.CATALOGO]
    assert len(chiavi) == len(set(chiavi)) and all(c.replace("_", "").isalnum() for c in chiavi)
    base = [r for r in SC.CATALOGO if r.base]
    assert [r.chiave for r in base] == ["sintesi", "four_factors", "giocatori", "ultime", "rotazione"]
    # la vista essenziale riempie le righe: 4+2, 4+2, 6
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina(base)] == [6, 6, 6]
    assert all(r.filtri for r in base[:4])              # i riquadri essenziali seguono i filtri
    assert {r.gruppo for r in SC.CATALOGO} == {"Squadra", "Giocatori", "Quintetti e rotazioni",
                                                "Gioco (dalla cronaca)", "Preparazione"}


def test_testi_dei_riquadri_in_inglese():
    from dashboard import scouting_ui as SC
    testi = [*RQ.ULTIME, *RQ.LUOGO, *RQ.ESITO, "Filtri", "Azzera i filtri", "Aggiungi un riquadro",
             "Personalizza la pagina", "Vista essenziale", "Tutti i riquadri", "non segue i filtri"]
    testi += [r.titolo for r in SC.CATALOGO] + [r.gruppo for r in SC.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []


def test_catalogo_della_mia_squadra():
    from dashboard import mia_ui as MI
    from dashboard import scouting_ui as SC
    chiavi = [r.chiave for r in MI.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    base = [r.chiave for r in MI.CATALOGO if r.base]
    assert base == ["sintesi", "four_factors", "aree", "ultime", "obiettivi_ff", "giocatori"]
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in MI.CATALOGO if r.base])] == [6, 6, 6, 6]
    # la preparazione della partita resta dello scouting; i riquadri presi da lì non entrano nella vista essenziale
    assert not {"chiavi", "obiettivi", "giochi", "note"} & set(chiavi)
    assert not any(r.base for r in MI.CATALOGO if r.chiave in MI._DA_SCOUTING)
    assert all(r.base for r in SC.CATALOGO if r.chiave == "rotazione")     # lo scouting non cambia
    testi = [r.titolo for r in MI.CATALOGO] + [r.gruppo for r in MI.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []


def test_catalogo_della_scheda_giocatore():
    from dashboard import giocatore_ui as GI
    chiavi = [r.chiave for r in GI.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    base = [r.chiave for r in GI.CATALOGO if r.base]
    assert base == ["profilo", "andamento", "scheda", "game_log"]
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in GI.CATALOGO if r.base])] == [6, 6, 6]
    # andamento e game log seguono i filtri; gli altri dichiarano di restare sulla stagione
    assert {r.chiave for r in GI.CATALOGO if r.filtri} == {"andamento", "game_log"}
    testi = [r.titolo for r in GI.CATALOGO] + [r.gruppo for r in GI.CATALOGO]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []


def test_partite_del_giocatore_nel_campione():
    """I filtri scelgono le partite della squadra: del giocatore restano quelle giocate tra quelle."""
    import pandas as pd

    from basket import spaccato as S
    from dashboard import giocatore_ui as GI

    bs = pd.DataFrame({"squadra_id": [1] * 4, "partita_id": [10, 11, 12, 13],
                       "data": ["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"],
                       "giornata": [1, 2, 3, 4], "casa": [1, 0, 1, 0], "vinta": [1, 0, 0, 1]})
    log = pd.DataFrame({"partita_id": [10, 11, 13], "punti": [8, 12, 20]})

    from types import SimpleNamespace
    a = SimpleNamespace(ctx=SimpleNamespace(bs=bs))
    tutte = GI._nel_campione(a, 1, log, S.Campione(None, None, None))
    assert list(tutte["partita_id"]) == [10, 11, 13]
    ultime2 = GI._nel_campione(a, 1, log, S.Campione(2, None, None))
    assert list(ultime2["partita_id"]) == [13]                    # la 12 non l'ha giocata
    fuori = GI._nel_campione(a, 1, log, S.Campione(None, "trasferta", None))
    assert list(fuori["partita_id"]) == [11, 13]


def test_catalogo_della_pagina_partite():
    from dashboard import partita_ui as PA
    chiavi = [r.chiave for r in PA.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    assert [r.chiave for r in PA.CATALOGO if r.base] == ["andamento", "box_casa", "box_ospite"]
    assert not any(r.filtri for r in PA.CATALOGO)                  # una partita sola: niente filtri sul campione
    # i box score ci sono sempre; il resto dichiara quando ha i dati (cronaca, mappa, leverage)
    assert [r.chiave for r in PA.CATALOGO if r.serve is None] == ["box_casa", "box_ospite"]
    testi = [r.titolo for r in PA.CATALOGO] + [r.gruppo for r in PA.CATALOGO] + [r.nota for r in PA.CATALOGO if r.nota]
    with lingua.in_lingua("en"), lingua.raccogli():
        for t in testi:
            lingua.traduci(t)
        assert lingua.mancanti() == []
    assert PA._giorno("2026-12-06") == "06/12/2026" and PA._giorno(None) == ""


def test_serie_aperta_e_menu_in_inglese():
    """La serie nella riga «Forma» («4 vittorie di fila») e il menu Previsioni, visti nella pagina in inglese."""
    with lingua.in_lingua("en"):
        assert lingua.traduci("4 vittorie di fila") == "4 wins in a row"
        assert lingua.traduci("2 sconfitte di fila") == "2 losses in a row"
        assert lingua.traduci("Previsioni") == "Predictions"


def test_senza_partite_sopra_le_viste_del_gruppo():
    """I filtri della piattaforma: la connessione non vede più le partite escluse, nemmeno attraverso le
    viste che già restringono i campionati."""
    import sqlite3

    from basket import db
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE partite (partita_id TEXT, campionato_id TEXT);
        CREATE TABLE calendario (partita_id TEXT, campionato_id TEXT);
        CREATE TABLE box_squadra (partita_id TEXT, squadra_id INT);
        CREATE TABLE box_giocatore (partita_id TEXT, giocatore_id TEXT);
        INSERT INTO partite VALUES ('a1','a'),('a2','a'),('a3','a'),('b1','b');
        INSERT INTO calendario VALUES ('a1','a'),('a2','a'),('a3','a'),('a4','a'),('b1','b');
        INSERT INTO box_squadra VALUES ('a1',1),('a1',2),('a2',1),('a2',3),('a3',2),('a3',3),('b1',9);
        INSERT INTO box_giocatore VALUES ('a1','x'),('a2','x'),('a3','y'),('b1','z');
    """)
    db.limita(conn, ["a"])
    assert conn.execute("SELECT COUNT(*) FROM partite").fetchone()[0] == 3
    db.senza_partite(conn, {"a2"})
    assert [r[0] for r in conn.execute("SELECT partita_id FROM partite ORDER BY 1")] == ["a1", "a3"]
    assert [r[0] for r in conn.execute("SELECT partita_id FROM calendario ORDER BY 1")] == ["a1", "a3", "a4"]
    assert conn.execute("SELECT COUNT(*) FROM box_squadra").fetchone()[0] == 4
    assert [r[0] for r in conn.execute("SELECT partita_id FROM box_giocatore ORDER BY 1")] == ["a1", "a3"]
    assert conn.execute("SELECT COUNT(*) FROM main.partite").fetchone()[0] == 4      # le tabelle non si toccano
    db.senza_partite(conn, [])                                                        # niente da escludere
    assert conn.execute("SELECT COUNT(*) FROM partite").fetchone()[0] == 2


def test_i_riquadri_aggiunti_seguono_i_filtri():
    """Ogni riquadro o gestisce i filtri da sé, o si ricalcola sulle partite scelte; restano sulla stagione
    solo quelli legati a calendario, note, obiettivi e confronti con la stagione."""
    from dashboard import giocatore_ui as GI
    from dashboard import mia_ui as MI
    from dashboard import scouting_ui as SC
    fissi = {r.chiave for r in SC.CATALOGO if r.stagione}
    assert fissi == {"ultime_stagione", "nazionale", "ultime5", "casa_trasferta", "coppa", "chiavi", "obiettivi",
                     "giochi", "situazioni", "note", "figurine", "fisico"}
    assert not any(r.filtri and r.stagione for m in (SC, MI, GI) for r in m.CATALOGO)
    assert {r.chiave for r in MI.CATALOGO if r.stagione} - fissi == {"obiettivi_ff", "andamento_rating",
                                                                      "post_partita"}
    assert {r.chiave for r in GI.CATALOGO if r.stagione} == {"casa_trasferta", "ultime", "carriera", "simili", "note",
                                                            "pf_distingue", "pf_segna", "pf_pari", "pf_costanza",
                                                            "pf_split", "pf_stat"}
    # i riquadri presi dallo scouting tengono la stessa regola nella pagina della propria squadra
    sc = {r.chiave: r.stagione for r in SC.CATALOGO}
    assert all(r.stagione == sc[r.chiave] for r in MI.CATALOGO if r.chiave in MI._DA_SCOUTING)


def test_cataloghi_delle_pagine_del_campionato():
    from dashboard import campionato_ui as CA
    assert set(CA.CATALOGHI) == set(CA.TITOLI) == {"campionato", "squadre", "giocatori"}
    for pagina, catalogo in CA.CATALOGHI.items():
        chiavi = [r.chiave for r in catalogo]
        assert len(chiavi) == len(set(chiavi)), pagina
        assert not any(r.filtri for r in catalogo)            # qui i riquadri seguono i filtri, o lo dichiarano
        assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in catalogo if r.base])] \
            == [6] * sum(r.base for r in catalogo)
    assert [r.chiave for r in CA.CATALOGHI["campionato"] if r.base] == ["classifica", "leader", "mappa"]
    assert {r.chiave for r in CA.CATALOGHI["squadre"] if r.stagione} == {"casa_trasferta", "ultime5"}
    assert {r.chiave for r in CA.CATALOGHI["giocatori"] if r.stagione} == {"leverage"}
    with lingua.in_lingua("en"):
        for catalogo in CA.CATALOGHI.values():
            for r in catalogo:
                assert lingua.traduci(r.titolo) != r.titolo or r.titolo == "Leader" or r.titolo == "Leverage", r.titolo


def test_campionato_ogni_squadra_sul_proprio_campione():
    """Nelle pagine del campionato i filtri valgono per tutte: ogni squadra sulle sue ultime N partite."""
    import dataclasses
    from types import SimpleNamespace

    import pandas as pd

    from basket import spaccato as S
    from dashboard import stato

    bs = pd.DataFrame({"squadra_id": [1, 1, 1, 2, 2, 2], "partita_id": [10, 11, 12, 10, 13, 14],
                       "data": ["2026-10-01", "2026-10-08", "2026-10-15"] * 2,
                       "casa": [1, 0, 1, 0, 1, 0], "vinta": [1, 0, 1, 0, 1, 1]})
    bg = pd.DataFrame({"squadra_id": [1, 1, 2], "partita_id": [10, 12, 14], "giocatore_id": ["a", "a", "b"]})

    @dataclasses.dataclass
    class Finta:
        ctx: object
        camp: str
        bs_c: pd.DataFrame
        bg_c: pd.DataFrame
        players: pd.DataFrame
        profile: pd.DataFrame

    visti = {}

    def riassunto(bg_, bs_):
        visti["bs"] = sorted(zip(bs_["squadra_id"], bs_["partita_id"]))
        return pd.DataFrame({"giocatore_id": sorted(set(bg_["giocatore_id"]))})

    import basket.analysis as A
    veri = A.player_summary, A.team_profile
    A.player_summary = riassunto
    A.team_profile = lambda bs_, bg_, q: pd.DataFrame({"squadra_id": sorted(set(bs_["squadra_id"]))})
    try:
        a = Finta(SimpleNamespace(quarters=pd.DataFrame()), "x", bs, bg,
                  pd.DataFrame(columns=["giocatore_id", "on_off"]), pd.DataFrame(columns=["squadra_id", "break_fatti"]))
        assert stato.app_lega(a, S.Campione(None, None, None)) is a
        f = stato.app_lega(a, S.Campione(2, None, None))
        assert visti["bs"] == [(1, 11), (1, 12), (2, 13), (2, 14)]
        assert sorted(zip(f.bg_c["squadra_id"], f.bg_c["partita_id"])) == [(1, 12), (2, 14)]
        assert "on_off" in f.players and "break_fatti" in f.profile          # le voci della cronaca restano, vuote
        casa = stato.app_lega(a, S.Campione(None, "casa", "vinte"))
        assert sorted(zip(casa.bs_c["squadra_id"], casa.bs_c["partita_id"])) == [(1, 10), (1, 12), (2, 13)]
        assert stato.app_lega(a, S.Campione(2, None, None)).bs_c is f.bs_c    # stessa vista, già calcolata
    finally:
        A.player_summary, A.team_profile = veri


def test_catalogo_della_home():
    from dashboard import home_ui as HO
    chiavi = [r.chiave for r in HO.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    base = [r for r in HO.CATALOGO if r.base]
    assert [r.chiave for r in base] == ["locandina", "prossima", "ultima", "squadra", "avversaria", "avvisi",
                                        "campionato_breve"]
    assert not any(r.filtri or r.stagione for r in HO.CATALOGO)      # in Home non ci sono filtri sulle partite
    assert all(r.serve is not None for r in base)                    # ognuno solo se ha qualcosa da mostrare

    class Finto:                                                     # un club con la partita in calendario
        mia, avv, ng, ultima = 1, 2, {"casa_id": 1}, "p1"
        avvisi = __import__("pandas").DataFrame({"squadra_id": [1]})
    visibili = [r.chiave for r in base if r.serve(Finto)]
    assert visibili == ["locandina", "prossima", "ultima", "squadra", "avversaria", "avvisi"]
    # la vista essenziale: locandina, tre schede affiancate, avversaria, avvisi
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in base if r.serve(Finto)])] \
        == [6, 6, 6, 6]

    class Senza:                                                     # senza una squadra: solo il campionato
        mia = avv = ng = ultima = None
        avvisi = __import__("pandas").DataFrame()
    assert [r.chiave for r in HO.CATALOGO if r.serve is None or r.serve(Senza)] \
        == ["campionato_breve", "classifica", "leader", "mappa"]
    with lingua.in_lingua("en"):
        assert lingua.traduci("Locandina della prossima partita") == "Next game poster"
        assert lingua.traduci("In 30 secondi · l'avversaria") == "In 30 seconds · the opponent"


def test_catalogo_dello_sviluppo():
    """Sviluppo dei giocatori: priorità, il giocatore in primo piano con i suoi grafici e le figurine con il PDF; i
    giocatori seguono i filtri (schede e grafici si ricalcolano sulle partite scelte), le figurine e gli obiettivi
    restano sulla stagione."""
    from dashboard import sviluppo_ui as SV
    chiavi = [r.chiave for r in SV.CATALOGO]
    assert len(chiavi) == len(set(chiavi))
    assert [r.chiave for r in SV.CATALOGO if r.base] == ["priorita", "giocatore", "pf_distingue", "pf_segna",
                                                         "pf_partite", "pf_pari", "pf_stat",
                                                         "figurine_pdf"]
    assert [sum(x.larghezza for x in riga) for riga in RQ.impagina([r for r in SV.CATALOGO if r.base])] == [6] * 7
    grafici = [r for r in SV.CATALOGO if r.gruppo == SV.GR_G]
    assert {r.chiave for r in grafici} == {"pf_distingue", "pf_segna", "pf_partite", "pf_pari", "pf_costanza",
                                           "pf_split", "pf_log", "pf_stat"}
    assert not any(r.filtri or r.stagione for r in grafici)     # seguono le partite scelte in alto
    propri = {r.chiave: r for r in SV.CATALOGO if r.gruppo == SV.SV_G}
    assert {k for k, r in propri.items() if r.stagione} == {"figurine_pdf", "obiettivi_singoli"}
    assert not any(r.filtri for r in propri.values())           # le schede arrivano dal contesto filtrato
    with lingua.in_lingua("en"):
        for r in SV.CATALOGO:
            assert lingua.traduci(r.titolo) != r.titolo, r.titolo


def test_sviluppo_segue_i_filtri():
    """Con «Ultime 3» le schede dei giocatori si ricalcolano sulle sole ultime tre partite della squadra."""
    import os

    from basket import config, db
    from basket import spaccato as S
    from basket.contesto import Contesto
    from dashboard import sviluppo_ui as SV
    if not os.path.exists(config.DB_PATH):
        pytest.skip("database non disponibile")
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    bs = ctx.bs
    sid = int(bs.groupby("squadra_id")["partita_id"].nunique().sort_values().index[-1])
    tutte = SV.SV.squadra(ctx, sid, foto=False)
    n = S.Campione(3, None, None)
    mie = bs[bs["squadra_id"] == sid]
    tieni = set(S.partite_campione(mie, n)["partita_id"])
    f = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE, ctx.famiglia,
                 senza_partite=set(mie["partita_id"]) - tieni, variante="prova")
    ultime = SV.SV.squadra(f, sid, foto=False)
    assert tutte and ultime
    assert max(g["partite"] for g in ultime) <= 3 < max(g["partite"] for g in tutte)
