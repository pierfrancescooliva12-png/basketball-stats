import json

import pytest

from basket import accesso, crea_utenza as CU
from basket.note import Archivio

NOMI = ["La T Tecnica Gema Montecatini", "Fabo Herons Montecatini", "Adamant Ferrara"]
H = accesso.hash_password("abcd-efgh-ijkl", iterazioni=1000)


def test_squadra_esatta_o_unica():
    assert CU.trova_squadra("adamant ferrara", NOMI) == "Adamant Ferrara"
    assert CU.trova_squadra("Gema", NOMI) == "La T Tecnica Gema Montecatini"
    with pytest.raises(ValueError, match="ambiguo"):
        CU.trova_squadra("Montecatini", NOMI)
    with pytest.raises(ValueError, match="nessuna"):
        CU.trova_squadra("Agrigento", NOMI)


def test_prepara_regole_admin():
    assert CU.prepara("FerraraStaff", "Ferrara", "staff", H, [], NOMI) == ("ferrarastaff", "Adamant Ferrara", "staff")
    assert CU.prepara("gdm", "tutte", "staff", H, [], NOMI)[1] is None
    assert CU.prepara("romastaff", "Basket Roma", "interregionale", H, [], NOMI)[1] == "Basket Roma"
    with pytest.raises(ValueError, match="esiste già"):
        CU.prepara("gdm", "", "staff", H, ["GDM"], NOMI)
    with pytest.raises(ValueError, match="impronta"):
        CU.prepara("nuovo", "", "staff", "abcd-efgh-ijkl", [], NOMI)
    with pytest.raises(ValueError, match="ruolo"):
        CU.prepara("nuovo", "", "superuser", H, [], NOMI)
    # amministratore: senza club; il nome può essere l'email della persona
    assert CU.prepara("Nome.Cognome@Esempio.it", "", "admin", H, [], NOMI) == ("nome.cognome@esempio.it", None, "admin")
    with pytest.raises(ValueError, match="club"):
        CU.prepara("nuovoadmin", "Ferrara", "admin", H, [], NOMI)
    with pytest.raises(ValueError, match="nome utente"):
        CU.prepara("nome@", "", "admin", H, [], NOMI)


def test_admin_con_email_non_finisce_nel_log(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'a.sqlite'}"
    evento = tmp_path / "evento.json"
    evento.write_text(json.dumps({"inputs": {"utente": "mario.rossi@esempio.it", "club": "", "ruolo": "admin",
                                             "hash": H, "email": "mario.rossi@esempio.it"}}))
    monkeypatch.setenv("ARCHIVIO_URL", url)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(evento))
    monkeypatch.setattr(CU, "squadre", lambda: NOMI)
    assert CU.main() == 0
    utenti = Archivio(url).users(anche_disattivi=True)
    assert utenti["mario.rossi@esempio.it"]["ruolo"] == "admin" and utenti["mario.rossi@esempio.it"]["club"] is None
    ok = accesso.authenticate(utenti, " Mario.Rossi@esempio.it ", "abcd-efgh-ijkl")
    assert ok["ruolo"] == "admin" and ok["username"] == "mario.rossi@esempio.it"
    out = capsys.readouterr().out
    assert "creata" in out and "mario.rossi" not in out and "m***@esempio.it" in out


def test_crea_da_evento_github(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'a.sqlite'}"
    evento = tmp_path / "evento.json"
    evento.write_text(json.dumps({"inputs": {"utente": "ferrarastaff", "club": "Ferrara", "ruolo": "staff",
                                             "hash": H}}))
    monkeypatch.setenv("ARCHIVIO_URL", url)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(evento))
    monkeypatch.setattr(CU, "squadre", lambda: NOMI)
    assert CU.main() == 0
    u = Archivio(url).users(anche_disattivi=True)["ferrarastaff"]
    assert u["club"] == "Adamant Ferrara" and u["creato_da"] == CU.AUTORE and u["cambio_password"]
    assert accesso.authenticate({"ferrarastaff": u}, "ferrarastaff", "abcd-efgh-ijkl")
    out = capsys.readouterr().out
    assert "creata" in out and H not in out
    assert CU.main() == 1                                   # la seconda volta il nome esiste già


def test_squadre_stagione_corrente():
    nomi = CU.squadre()
    assert "Moncada Energy Agrigento" in nomi and len(nomi) == len(set(nomi))
