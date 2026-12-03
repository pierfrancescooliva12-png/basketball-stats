from datetime import date

from basket import attivazione as AT
from basket.note import Archivio


def test_codice_firmato_e_scadenza(tmp_path):
    a = Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    assert AT.codice(a, "trevigliostaff", "Treviglio") is None and not AT.configurata(a)
    pub = AT.genera(a)
    assert AT.genera(a) == pub and AT.configurata(a)                 # una volta sola
    c = AT.codice(a, "trevigliostaff", "Treviglio", oggi=date(2026, 12, 3))
    d = AT.verifica(c, pub, oggi=date(2026, 12, 20))
    assert d == {"u": "trevigliostaff", "c": "Treviglio", "s": "2027-01-02"}
    assert AT.verifica(c, pub, oggi=date(2027, 1, 3)) is None         # scaduto dopo 30 giorni
    falso = c.rsplit(".", 1)[0].replace("A1.", "A1.e") + "." + c.rsplit(".", 1)[1]
    assert AT.verifica(falso, pub) is None                             # dati cambiati: firma non valida
    altra = AT.genera(a, nuova=True)
    assert altra != pub and AT.verifica(c, altra, oggi=date(2026, 12, 20)) is None
