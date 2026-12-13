"""Guida e demo guidata: parte da sola solo per lo staff dei club, una volta per pagina."""

import re
from pathlib import Path

import pytest

HTML = Path(__file__).resolve().parent.parent / "dashboard" / "guida" / "index.html"


def test_pagine_viste_per_utente(tmp_path):
    from basket.note import Archivio
    a = Archivio(f"sqlite:///{tmp_path / 'n.sqlite'}")
    assert a.guida_viste("staff1") == []
    a.segna_guida("staff1", "home")
    a.segna_guida("staff1", "home")                 # due volte: una sola riga
    a.segna_guida("staff1", "scouting")
    assert sorted(a.guida_viste("staff1")) == ["home", "scouting"]
    assert a.guida_viste("staff2") == []
    a.azzera_guida("staff1")
    assert a.guida_viste("staff1") == []


def test_chi_vede_la_demo_da_sola():
    pytest.importorskip("streamlit")
    from dashboard import guida
    staff = {"username": "x", "club": "fortitudo", "ruolo": "staff"}
    assert guida.da_mostrare(staff, set(), "home")
    assert not guida.da_mostrare(staff, {"home"}, "home")           # già vista
    assert not guida.da_mostrare(staff, set(), "classifica")         # pagina semplice: niente demo
    assert not guida.da_mostrare({**staff, "ruolo": "admin"}, set(), "home")
    assert not guida.da_mostrare({"username": "demo", "club": None, "demo": True}, set(), "home")


def test_passi_della_demo():
    pytest.importorskip("streamlit")
    from dashboard import guida, pagine
    src = Path(pagine.__file__).read_text()
    # il titolo può essere un testo o un'espressione (una pagina cambia nome per i club)
    chiavi = set(re.findall(r'P\(\w+,\s*[^,]+?,\s*"[\w-]+",\s*"(\w+)"', src, flags=re.S))
    chiavi |= {"scouting_ir", "video_ir"}         # pagine delle utenze di B Interregionale
    tipi = {"nav", "filtri", "esperto", "pagina", "tip", "sez", "btn", "tab", "exp", "sel", "frame", "chiave"}
    for k, passi in guida.TOUR.items():
        assert k in chiavi and k in guida.NOMI, k
        assert 1 <= len(passi) <= 8, k
        for dove, titolo, testo in passi:
            assert dove and all(d.split(":")[0] in tipi for d in dove), (k, dove)
            assert titolo and len(titolo) <= 60 and 20 <= len(testo) <= 260, (k, titolo)
    assert {t for t, _, _ in guida.GUIDA} >= {"Primi passi", "Lavagna sul video", "Lavagna dei giochi", "Mercato"}
    # la parte sulle previsioni solo nella guida dell'amministratore
    assert "Anteprima e scenari" not in {t for t, _, _ in guida.sezioni(False)}
    assert "Anteprima e scenari" in {t for t, _, _ in guida.sezioni(True)}


def test_componente_della_demo():
    s = HTML.read_text()
    # un solo valore torna alla piattaforma: il nome della pagina di cui la demo è stata vista
    assert s.count("streamlit:setComponentValue") == 1
    assert "invia({ visto: dati.chiave, t: Date.now() })" in s
    for vietato in ("fetch(", "XMLHttpRequest", "localStorage", "sendBeacon"):
        assert vietato not in s, vietato
    assert not re.findall(r"https?://", s)


def test_utenze_di_b_interregionale():
    pytest.importorskip("streamlit")
    from dashboard import guida, interregionale
    from basket.note import Archivio
    staff = {"username": "giorgio-donati", "club": "Basket Roma", "ruolo": interregionale.RUOLO}
    assert guida.da_mostrare(staff, set(), "scouting_ir") and guida.da_mostrare(staff, set(), "video_ir")
    assert {t for t, _, _ in guida.GUIDA_IR} == {"Scouting delle avversarie con Excel", "Lavagna dei giochi",
                                                 "Lavagna sul video"}
    assert interregionale.slug("Stella Azzurra Roma!") == "stella-azzurra-roma"


def test_avversarie_del_club(tmp_path):
    pytest.importorskip("streamlit")
    from basket.note import Archivio
    from dashboard import interregionale as IR
    a = IR.AppLibera(utente={"username": "u", "club": "Basket Roma", "ruolo": IR.RUOLO},
                     archivio=Archivio(f"sqlite:///{tmp_path / 'n.sqlite'}"))
    assert a.club == "Basket Roma" and a.mia_squadra is None
    assert IR.salva_avversaria(a, "Stella Azzurra") == "stella-azzurra"
    IR.salva_avversaria(a, "Stella Azzurra")          # due volte: una sola
    IR.salva_avversaria(a, "Alfa Basket")
    assert [x["nome"] for x in IR.avversarie(a)] == ["Alfa Basket", "Stella Azzurra"]
    a.archivio.set_video_dati(a.club, "scout:alfa-basket", {"dati": {"squadra": {"punti": 70}}})
    assert IR.altre_caricate(a, "stella-azzurra") == [{"squadra": {"punti": 70}}]
    assert IR.altre_caricate(a, "alfa-basket") == []
