import json

import pytest

from basket import abbina_email as AE, accesso
from basket.note import Archivio


def test_leggi_elenco():
    assert AE.leggi_elenco("DesioStaff a@b.it, luccastaff c@d.it\n") == [("desiostaff", "a@b.it"),
                                                                         ("luccastaff", "c@d.it")]
    with pytest.raises(ValueError):
        AE.leggi_elenco("solo-utente")


def test_abbina_da_evento(tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'a.sqlite'}"
    a = Archivio(url)
    h = accesso.hash_password("x", iterazioni=1000)
    for u in ("desiostaff", "luccastaff", "uraniastaff"):
        a.add_user(u, h, "Club " + u, "staff")
    a.set_email_report("uraniastaff", "Club uraniastaff", "sua@club.it")          # scritta dall'utente
    evento = tmp_path / "e.json"
    evento.write_text(json.dumps({"inputs": {"elenco": "desiostaff Dan@Club.it\nuraniastaff altra@club.it\n"
                                                       "nessuno x@y.it\nluccastaff non-email"}}))
    monkeypatch.setenv("ARCHIVIO_URL", url)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(evento))
    assert AE.main([]) == 1                                    # due righe saltate
    out = capsys.readouterr().out
    assert "dan@club.it" not in out and "desiostaff: email d***@club.it abbinata" in out
    r = a.email_report("desiostaff")
    assert r["email"] == "dan@club.it" and r["club"] == "Club desiostaff" and r["inserita_da"] == AE.AUTORE
    assert a.email_report("uraniastaff")["email"] == "sua@club.it"
    assert "inesistente" in out and "non valida" in out


def test_indirizzo_archivio_con_a_capo():
    from basket.note import normalizza_url
    assert normalizza_url("postgresql://u:p@ep-abc-\n  pooler.neon.tech/db?sslmode=require\n") == \
        "postgresql+psycopg2://u:p@ep-abc-pooler.neon.tech/db?sslmode=require"
