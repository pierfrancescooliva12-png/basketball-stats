"""Accesso dimostrativo (solo visualizzazione): si guarda, non si scrive, non si scarica, non si aprono gli strumenti."""

import inspect
import sqlite3
from pathlib import Path

import pytest

from basket import accessi_demo, accesso, config, note

APP = Path(__file__).resolve().parent.parent / "streamlit_app.py"


def test_ogni_metodo_dell_archivio_e_classificato():
    """Un metodo nuovo di Archivio va messo tra le scritture o tra le letture: così non può scrivere
    per sbaglio un accesso dimostrativo."""
    metodi = {n for n, f in inspect.getmembers(note.Archivio, inspect.isfunction) if not n.startswith("_")}
    assert metodi - note.SCRITTURE - note.LETTURE == set()
    assert (note.SCRITTURE | note.LETTURE) - metodi == set()
    assert note.SCRITTURE & note.LETTURE == set()


def test_archivio_in_sola_lettura_legge_ma_non_scrive(tmp_path):
    vero = note.Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    vero.add_note("club", "squadra", 1, "nota vera", "staff")
    avvisi = []
    demo = note.SolaLettura(vero, lambda: avvisi.append(1))
    assert demo.add_note("club", "squadra", 1, "nota demo", "ospite") is None
    assert demo.delete_note("club", 1) is None
    demo.watch("club", "lista", "g1", "Giocatore", "ospite")
    demo.set_goals("club", {"ortg": 110})
    assert len(avvisi) == 4
    assert list(demo.notes("club", "squadra", 1)["testo"]) == ["nota vera"]
    assert demo.watchlist("club").empty and demo.goals("club") == {}
    assert demo.permanente is False
    for nome in note.SCRITTURE:                       # nessuna scrittura arriva all'archivio vero
        assert getattr(demo, nome).__func__ is note.SolaLettura._bloccata


def test_colonna_aggiunta_a_un_archivio_esistente(tmp_path):
    f = tmp_path / "vecchio.sqlite"
    with sqlite3.connect(f) as c:                     # la tabella com'era prima dell'accesso dimostrativo
        c.execute("CREATE TABLE utenti (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, club TEXT, "
                  "ruolo TEXT NOT NULL, attivo INTEGER NOT NULL DEFAULT 1, cambio_password INTEGER NOT NULL "
                  "DEFAULT 1, creato_il TEXT NOT NULL, creato_da TEXT, ultimo_accesso TEXT)")
        c.execute("INSERT INTO utenti (username, password_hash, club, ruolo, creato_il) "
                  "VALUES ('vecchio', 'x', NULL, 'staff', '2026-12-01')")
    a = note.Archivio(f"sqlite:///{f}")
    assert a.users()["vecchio"]["sola_lettura"] is False          # chi c'era resta com'era
    a.add_user("nuovo", "x", None, "staff", "prova", sola_lettura=True)
    a.set_sola_lettura("vecchio", True)
    u = a.users()
    assert u["nuovo"]["sola_lettura"] is True and u["vecchio"]["sola_lettura"] is True
    a.set_sola_lettura("vecchio", False)
    assert a.users()["vecchio"]["sola_lettura"] is False
    note.Archivio(f"sqlite:///{f}")                                # riaprire non riprova ad aggiungerla


def test_l_amministratore_non_e_mai_in_sola_lettura():
    assert accesso.sola_lettura({"ruolo": "staff", "sola_lettura": True})
    assert accesso.sola_lettura({"ruolo": "staff", "sola_lettura": 1, "club": "Club"})
    assert not accesso.sola_lettura({"ruolo": "admin", "sola_lettura": True})
    assert not accesso.sola_lettura({"ruolo": "staff"}) and not accesso.sola_lettura(None)
    utenti = accesso.unisci({}, {"ospite": {"password_hash": "x", "club": None, "ruolo": "staff", "sola_lettura": True}})
    assert accesso.dati_utente(utenti, "Ospite")["sola_lettura"] is True


def test_accessi_generici_da_passare_alla_sola_lettura():
    utenti = {"gdm": {"club": None, "ruolo": "staff"}, "ospite": {"club": "", "ruolo": "staff"},
              "socio": {"club": None, "ruolo": "staff", "attivo": False},
              "gia": {"club": None, "ruolo": "staff", "sola_lettura": True},
              "capo": {"club": None, "ruolo": "admin"}, "ferrarastaff": {"club": "Ferrara", "ruolo": "staff"},
              "romair": {"club": "Roma", "ruolo": "interregionale"}}
    p = accessi_demo.piano(utenti, [" GDM ", ""])
    assert p == {"passano": ["ospite", "socio"], "restano": ["gdm"], "gia": ["gia"], "sconosciuti": []}
    # un nome scritto male (o un accesso di club) tra quelli da lasciare completi: il comando si ferma
    assert accessi_demo.piano(utenti, ["gdn", "ferrarastaff"])["sconosciuti"] == ["ferrarastaff", "gdn"]


def test_comando_senza_applica_non_cambia_niente(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'a.sqlite'}"
    a = note.Archivio(url)
    for u in ("gdm", "ospite", "altroospite"):
        a.add_user(u, "x", None, "staff", "prova")
    monkeypatch.setenv("ARCHIVIO_URL", url)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    monkeypatch.setattr("sys.argv", ["accessi_demo", "--eccetto", "gdm"])
    assert accessi_demo.main() == 0
    assert not any(d["sola_lettura"] for d in note.Archivio(url).users().values())
    monkeypatch.setattr("sys.argv", ["accessi_demo", "--eccetto", "gdn", "--applica"])
    assert accessi_demo.main() == 1                                # nome sbagliato: niente
    assert not any(d["sola_lettura"] for d in note.Archivio(url).users().values())
    monkeypatch.setattr("sys.argv", ["accessi_demo", "--eccetto", "gdm", "--applica"])
    assert accessi_demo.main() == 0
    dopo = note.Archivio(url).users()
    assert {u: d["sola_lettura"] for u, d in dopo.items()} == {"gdm": False, "ospite": True, "altroospite": True}
    uscita = capsys.readouterr().out
    assert "ospite" not in uscita and "gdm" not in uscita          # nei log pubblici niente nomi interi


def test_scaricamenti_spenti_in_un_punto_solo(monkeypatch):
    from dashboard import lingua_ui, ui
    visti = {}

    def finto(etichetta, data=None, **k):
        visti.update(k, etichetta=etichetta, data=data)

    blocca = lingua_ui._blocca_download(finto)
    monkeypatch.setattr(ui, "sola_lettura", lambda: False)
    blocca("PDF", b"contenuto", on_click="ignore")
    assert visti["data"] == b"contenuto" and "disabled" not in visti
    monkeypatch.setattr(ui, "sola_lettura", lambda: True)
    visti.clear()
    blocca("PDF", lambda: b"contenuto", on_click="ignore")
    assert visti["data"] == b"" and visti["disabled"] is True and "on_click" not in visti
    visti.clear()
    blocca("PDF", data=b"contenuto")
    assert visti["data"] == b"" and visti["disabled"] is True


def _nodi(n, out):
    for c in getattr(n, "children", {}).values() if hasattr(n, "children") else []:
        out.append(c)
        _nodi(c, out)
    return out


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_piattaforma_con_l_accesso_dimostrativo():
    """Gli strumenti non si aprono (al loro posto la presentazione) e nessun pulsante scarica qualcosa."""
    AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

    def app():
        at = AppTest.from_file(str(APP), default_timeout=600)
        at.secrets["utenti"] = {"ospite": {"password_hash": "x", "club": None, "ruolo": "staff", "sola_lettura": True}}
        at.session_state["utente"] = {"username": "ospite", "club": None, "ruolo": "staff", "fonte": "secrets",
                                      "cambio": False}
        return at

    at = app()
    at.run()
    pagine = {info.get("url_pathname") or "home": h for h, info in at._registered_pages.items()}
    from dashboard import pagine as PG
    riservate = {"chiedi", "guida", "lavagna", "lavagna-avversaria", "allenamento", "area-squadra", "video"}
    assert len(riservate) == len(PG.RISERVATE) and riservate <= set(pagine)
    for url in sorted(riservate | {"home", "sviluppo"}):
        at = app()
        at._page_hash = pagine[url]
        at.run()
        assert not at.exception and not at.error, url
        nodi = _nodi(at.main, [])
        testo = " ".join(str(getattr(n, "value", "")) for n in nodi if getattr(n, "type", "") == "markdown")
        assert "Accesso dimostrativo, solo visualizzazione" in testo, url
        assert ('class="riservata"' in testo) == (url in riservate), url
        assert 'class="tip"' not in testo, url                      # il metodo di calcolo non si mostra
        assert all(n.proto.disabled for n in nodi if getattr(n, "type", "") == "download_button"), url
        if url in riservate:                                        # lo strumento non arriva al browser
            assert not [n for n in nodi if getattr(n, "type", "") in ("component_instance", "bidi_component")], url
