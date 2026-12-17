"""Riepilogo degli accessi dei club per l'amministratore."""
import json
from datetime import datetime, timezone

from basket import accessi_club as AC


def test_riepilogo_conta_e_ordina():
    adesso = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    utenti = [{"username": "admin", "club": None, "ruolo": "admin"},
              {"username": "astaff", "club": "Squadra A", "ruolo": "staff", "creato_il": "2026-12-01T10:00:00+00:00"},
              {"username": "bstaff", "club": "Squadra B", "ruolo": "staff"},
              {"username": "cstaff", "club": "Squadra C", "ruolo": "staff"}]
    att = [{"utente": "astaff", "tipo": "accesso", "quando": "2026-12-14T08:00:00+00:00"},
           {"utente": "astaff", "tipo": "accesso", "quando": "2026-12-02T08:00:00+00:00"},
           {"utente": "astaff", "tipo": "pagina", "quando": "2026-12-14T08:01:00+00:00"},
           {"utente": "bstaff", "tipo": "accesso", "quando": "2026-12-10T08:00:00+00:00"},
           {"utente": "admin", "tipo": "accesso", "quando": "2026-12-14T08:00:00+00:00"}]
    d = AC.riepilogo(utenti, att, adesso)
    assert d["utenze"] == 3 and d["attive_oggi"] == 1 and d["attive_sett"] == 2
    assert [r["utente"] for r in d["club"]] == ["astaff", "bstaff", "cstaff"]
    a = d["club"][0]
    assert (a["oggi"], a["sett"], a["totale"], a["pagine7"]) == (1, 1, 2, 1)
    assert d["club"][2]["ultimo"] is None


def test_testo_contiene_il_json():
    d = AC.riepilogo([{"username": "x", "club": "C", "ruolo": "staff"}], [], datetime.now(timezone.utc))
    t = AC.testo(d)
    js = t.split(AC.INIZIO)[1].split(AC.FINE)[0]
    assert json.loads(js)["utenze"] == 1
