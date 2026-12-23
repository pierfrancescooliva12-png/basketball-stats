"""Limite di ritmo per utenza (troppe pagine in poco tempo) e dispositivi contati per utenza."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from basket import accessi_club, accesso, config, note, ritmo

APP = Path(__file__).resolve().parent.parent / "streamlit_app.py"


def _orologio():
    t = [1000.0]
    return t, (lambda: t[0])


def test_pausa_dopo_troppe_pagine_in_pochi_minuti():
    t, ora = _orologio()
    r = ritmo.Ritmo(orologio=ora)
    for _ in range(40):                               # 40 pagine in 80 secondi: ancora dentro
        assert r.vista("club") is None
        t[0] += 2
    scatto = r.vista("club")
    assert scatto == {"viste": 41, "secondi": 300, "pausa": 900}
    assert ritmo.testo(scatto) == "41 pagine in 5 minuti · pausa di 15 minuti"
    assert 890 < r.pausa("club") <= 901 and r.pausa("altro") == 0
    assert r.vista("club") is None                    # in pausa non si conta
    assert r.vista("altro") is None                   # ogni utenza ha il suo conto
    t[0] += 901
    assert r.pausa("club") == 0 and r.vista("club") is None   # finita la pausa si riparte da zero


def test_uso_normale_non_va_mai_in_pausa():
    t, ora = _orologio()
    r = ritmo.Ritmo(orologio=ora)
    for _ in range(140):                              # una pagina ogni 30 secondi per più di un'ora
        assert r.vista("club") is None
        t[0] += 30
    assert r.pausa("club") == 0


def test_soglie_dell_ora_e_del_giorno():
    t, ora = _orologio()
    r = ritmo.Ritmo(orologio=ora)
    scatto = None
    for _ in range(200):                              # una pagina ogni 10 secondi: sotto la soglia breve
        scatto = r.vista("club")
        if scatto:
            break
        t[0] += 10
    assert scatto == {"viste": 151, "secondi": 3600, "pausa": 3600}
    t, ora = _orologio()
    r = ritmo.Ritmo(orologio=ora)
    scatto = None
    for _ in range(600):                              # una ogni 2 minuti e mezzo: 24 all'ora, tutto il giorno
        scatto = r.vista("club")
        if scatto:
            break
        t[0] += 150
    assert scatto == {"viste": 501, "secondi": 86400, "pausa": 43200}
    r.riprendi("club")
    assert r.pausa("club") == 0


def test_durata_in_parole():
    assert [ritmo.durata(s) for s in (60, 300, 900, 3600, 43200, 847)] == [
        "1 minuto", "5 minuti", "15 minuti", "1 ora", "12 ore", "14 minuti"]


def test_chi_e_limitato():
    assert accesso.limitato({"username": "clubstaff", "ruolo": "staff", "club": "Club"})
    assert accesso.limitato({"username": "ospite", "ruolo": "staff", "club": None})
    assert not accesso.limitato({"username": "capo", "ruolo": "admin"})
    assert not accesso.limitato({"username": "demo", "ruolo": "admin", "demo": True}) and not accesso.limitato(None)


def test_sessione_unica_chiude_gli_altri_dispositivi(tmp_path):
    a = note.Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    a.crea_sessione("telefono", "clubstaff", "p", 30, massimo=1)
    a.crea_sessione("altro-club", "altrostaff", "p", 30, massimo=1)
    assert a.sessione_viva("telefono")
    a.crea_sessione("computer", "clubstaff", "p", 30, massimo=1)     # entra dal computer: il telefono esce
    assert a.sessione_viva("computer") and not a.sessione_viva("telefono")
    assert a.sessione("telefono") is None and a.sessione_viva("altro-club")
    a.chiudi_sessione("computer")
    assert not a.sessione_viva("computer")
    # l'amministratore (senza limite) resta dentro da più dispositivi; con due posti restano gli ultimi due
    for k in ("a1", "a2", "a3"):
        a.crea_sessione(k, "capo", "p", 30)
    assert all(a.sessione_viva(k) for k in ("a1", "a2", "a3"))
    a.crea_sessione("b1", "staff2", "p", 30, massimo=2)
    a.crea_sessione("b2", "staff2", "p", 30, massimo=2)
    a.crea_sessione("b3", "staff2", "p", 30, massimo=2)
    assert sum(a.sessione(k) is not None for k in ("b1", "b2", "b3")) == 2 and a.sessione("b3") is not None


def test_avvisi_di_ritmo_nell_archivio_e_nel_riepilogo(tmp_path):
    a = note.Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    a.registra_ritmo("clubstaff", "41 pagine in 5 minuti · pausa di 15 minuti")
    avvisi = a.avvisi_ritmo()
    assert [(x["utente"], x["dettaglio"]) for x in avvisi] == [("clubstaff", "41 pagine in 5 minuti · pausa di 15 minuti")]
    adesso = datetime.now(timezone.utc)
    utenti = [{"username": "clubstaff", "club": "Club", "ruolo": "staff", "attivo": 1, "creato_il": "2026-12-01"}]
    attivita = [{"utente": "clubstaff", "tipo": "accesso", "quando": adesso.isoformat()},
                {"utente": "ospite", "tipo": "ritmo", "quando": (adesso - timedelta(hours=2)).isoformat(),
                 "pagina": "151 pagine in 1 ora · pausa di 1 ora"},
                {"utente": "clubstaff", "tipo": "ritmo", "quando": (adesso - timedelta(days=3)).isoformat(),
                 "pagina": "vecchio"}]
    dati = accessi_club.riepilogo(utenti, attivita, adesso)
    assert [(x["utente"], x["dettaglio"]) for x in dati["avvisi"]] == [("ospite", "151 pagine in 1 ora · pausa di 1 ora")]
    assert dati["club"][0]["totale"] == 1                 # gli avvisi non contano come accessi o pagine
    corpo = accessi_club.testo(dati)
    assert "ATTENZIONE" in corpo and "ospite: 151 pagine in 1 ora" in corpo
    assert "ATTENZIONE" not in accessi_club.testo(accessi_club.riepilogo(utenti, attivita[:1], adesso))


def _app(tmp_path, utente, ruolo="staff", codice=None):
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
    at = AppTest.from_file(str(APP), default_timeout=600)
    at.secrets["utenti"] = {utente: {"password_hash": "x", "club": None, "ruolo": ruolo}}
    at.secrets["database"] = {"url": f"sqlite:///{tmp_path / 'arch.sqlite'}"}
    at.session_state["utente"] = {"username": utente, "club": None, "ruolo": ruolo, "fonte": "secrets", "cambio": False}
    if codice:
        at.session_state["_codice"] = codice
    return at


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_piattaforma_esce_se_l_utenza_entra_da_un_altro_dispositivo(tmp_path, monkeypatch):
    # nella piattaforma chi entra svuota la memoria delle sessioni dello stesso archivio; qui il nuovo
    # accesso arriva da un altro oggetto, quindi la memoria si spegne
    monkeypatch.setattr(note.Archivio, "SESSIONE_TTL", 0)
    a = note.Archivio(f"sqlite:///{tmp_path / 'arch.sqlite'}")
    a.crea_sessione(accesso.impronta("telefono"), "ospite", "p", 30, massimo=1)
    at = _app(tmp_path, "ospite", codice="telefono")
    at.run()
    assert "utente" in at.session_state and not at.exception          # l'unico dispositivo resta dentro
    note.Archivio(f"sqlite:///{tmp_path / 'arch.sqlite'}").crea_sessione(
        accesso.impronta("computer"), "ospite", "p", 30, massimo=1)
    at = _app(tmp_path, "ospite", codice="telefono")
    at.run()
    assert "utente" not in at.session_state and not at.exception
    assert any("altri dispositivi" in str(w.value) and "2 dispositivi alla volta" in str(w.value) for w in at.warning)
    at = _app(tmp_path, "capo", ruolo="admin", codice="mai-esistito")   # l'amministratore non ha il limite
    at.run()
    assert "utente" in at.session_state and not at.exception


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_piattaforma_in_pausa_dopo_troppe_pagine(tmp_path, monkeypatch):
    monkeypatch.setattr(ritmo, "REGISTRO", ritmo.Ritmo(finestre=((300, 3, 900),)))
    at = _app(tmp_path, "ospite")
    at.run()                                                            # la Home: prima pagina contata
    pagine = {info.get("url_pathname") or "home": h for h, info in at._registered_pages.items()}
    testi = []
    for url in ("classifica", "partite", "squadre"):                   # la quarta pagina supera la soglia di prova
        at = _app(tmp_path, "ospite")
        at._page_hash = pagine[url]
        at.run()
        assert not at.exception, url
        testi.append(" ".join(str(m.value) for m in at.markdown))
    assert "Utenza in pausa" not in testi[1] and "Utenza in pausa" in testi[2]
    assert ritmo.REGISTRO.pausa("ospite") > 0
    avvisi = note.Archivio(f"sqlite:///{tmp_path / 'arch.sqlite'}").avvisi_ritmo()
    assert [(x["utente"], x["dettaglio"]) for x in avvisi] == [("ospite", "4 pagine in 5 minuti · pausa di 15 minuti")]
    at = _app(tmp_path, "ospite")                                       # finché dura la pausa, solo l'avviso
    at._page_hash = pagine["classifica"]
    at.run()
    assert "Utenza in pausa" in " ".join(str(m.value) for m in at.markdown)
    monkeypatch.setattr(ritmo, "REGISTRO", ritmo.Ritmo(finestre=((300, 3, 900),)))
    for url in ("classifica", "partite", "squadre", "giocatori"):       # l'amministratore non ha il limite
        at = _app(tmp_path, "capo", ruolo="admin")
        at._page_hash = pagine[url]
        at.run()
        assert not at.exception and "Utenza in pausa" not in " ".join(str(m.value) for m in at.markdown)
