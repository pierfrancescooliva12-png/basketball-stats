"""Controllo di funzionamento: quando avvisare."""
import datetime as dt

from basket import controllo_servizio as C

ORA = dt.datetime(2026, 12, 12, 12, 0, tzinfo=dt.UTC)


def run(ore_fa, conclusione="success", stato="completed"):
    t = (ORA - dt.timedelta(hours=ore_fa)).isoformat().replace("+00:00", "Z")
    return {"created_at": t, "updated_at": t, "conclusion": conclusione, "status": stato}


def test_aggiornamenti():
    assert C.problemi_aggiornamenti([run(2)], [run(2)], ORA) == []
    vecchio = C.problemi_aggiornamenti([run(9)], [run(9)], ORA)
    assert len(vecchio) == 1 and "9 ore" in vecchio[0]
    falliti = [run(1, "failure"), run(2, "failure"), run(3, "failure"), run(5)]
    assert any("3 aggiornamenti" in p for p in C.problemi_aggiornamenti([run(5)], falliti, ORA))
    assert C.problemi_aggiornamenti([], [], ORA)


def test_verifiche_e_online():
    assert C.problemi_verifiche([run(10)], ORA) == []
    assert C.problemi_verifiche([run(10, "failure")], ORA)
    assert C.problemi_verifiche([run(40)], ORA)
    assert C.problemi_online({"sito": 200, "piattaforma": 200}) == []
    assert C.problemi_online({"sito": 200, "piattaforma": None}) == ["Piattaforma non risponde (nessuna risposta)."]


def test_avviso_non_ripetuto():
    assert C.da_avvisare([], ORA)                                         # primo controllo
    assert C.da_avvisare([run(3)], ORA)                                   # prima andava bene
    # problema iniziato 3 ore fa, già avvisato: niente nuova email
    assert not C.da_avvisare([run(3, "failure"), run(6)], ORA)
    # problema iniziato 13 ore fa, ultimo controllo 1 ora fa (12 ore dall'inizio): si ripete ora?
    assert not C.da_avvisare([run(1, "failure"), run(4, "failure"), run(13, "failure"), run(16)], ORA)
    # passate le 12 ore dall'inizio tra il controllo precedente e questo: nuova email
    assert C.da_avvisare([run(3, "failure"), run(14, "failure"), run(17)], ORA)
