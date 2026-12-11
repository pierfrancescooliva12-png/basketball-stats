"""Riepilogo settimanale: contenuto, destinatari, una volta per settimana."""

from datetime import date

from basket import accesso, settimanale as S
from basket.contesto import open_readonly
from basket.note import Archivio


def _archivio(tmp_path):
    a = Archivio(f"sqlite:///{tmp_path / 'a.sqlite'}")
    h = accesso.hash_password("x", iterazioni=1000)
    a.add_user("agrigentostaff", h, "Moncada Energy Agrigento", "staff")
    a.add_user("gdm", h, None, "staff")
    a.add_user("romastaff", h, "Basket Roma", "interregionale")
    a.add_user("vecchio", h, "Rimadesio Desio", "staff")
    a.set_active("vecchio", False)
    a.add_user("nostop", h, "Rimadesio Desio", "staff")
    a.set_email_report("agrigentostaff", "Moncada Energy Agrigento", "Ag@club.it", inserita_da="admin")
    a.set_email_report("gdm", None, "gdm@club.it", inserita_da="admin")
    a.set_email_report("romastaff", "Basket Roma", "roma@club.it")
    a.set_email_report("vecchio", "Rimadesio Desio", "vecchio@club.it")
    a.set_email_report("nostop", "Rimadesio Desio", "no@club.it", settimanale=False)
    return a


def test_destinatari(tmp_path):
    d = S.destinatari(_archivio(tmp_path))
    assert sorted(x["email"] for x in d) == ["ag@club.it", "gdm@club.it"]


def test_funzioni_cambiano_ogni_settimana():
    a, b = S.da_provare(date(2026, 11, 30)), S.da_provare(date(2026, 12, 7))
    assert len(a) == 2 and a != b
    from datetime import timedelta
    viste = {t for k in range(len(S.FUNZIONI)) for t, *_ in S.da_provare(date(2026, 1, 5) + timedelta(weeks=k))}
    assert viste == {t for t, *_ in S.FUNZIONI}


def test_componi_squadra_e_generico():
    ctx = open_readonly()
    ogg, testo, pagina = S.componi(ctx, {"email": "a@b.it", "squadra": "Moncada Energy Agrigento", "scouting": True})
    assert "Moncada Energy Agrigento" in ogg
    assert "L'ULTIMA PARTITA" in testo and "QUESTA SETTIMANA SU ASSIST" in testo and "stop" in testo
    assert "campionato=ita3_a" in testo and "<html" not in pagina and "Entra in ASSIST" in pagina
    ogg, testo, _ = S.componi(ctx, {"email": "a@b.it", "squadra": None})
    assert ogg == "ASSIST · la tua settimana" and "ULTIMA PARTITA" not in testo


def test_componi_in_inglese():
    ctx = open_readonly()
    ogg, testo, pagina = S.componi(ctx, {"email": "a@b.it", "squadra": "Moncada Energy Agrigento",
                                         "scouting": True, "lingua": "en"})
    assert ogg == "ASSIST · the week of Moncada Energy Agrigento"
    assert "THE LAST GAME" in testo and "THIS WEEK ON ASSIST" in testo and "Record:" in testo
    assert "Open ASSIST" in pagina and "Buongiorno" not in testo
    assert len(S.FUNZIONI_EN) == len(S.FUNZIONI)
    assert [p for *_, p in S.FUNZIONI_EN] == [p for *_, p in S.FUNZIONI]


def test_una_volta_a_settimana(tmp_path, monkeypatch):
    from basket import invio_email as IE
    a = _archivio(tmp_path)
    monkeypatch.setattr(IE, "_archivio", lambda: a)
    monkeypatch.setenv("SMTP_HOST", "smtp.prova")
    inviati = []
    monkeypatch.setattr(IE, "send", lambda msgs, fatti: (inviati.extend(m[0] for m in msgs),
                                                           fatti.extend(range(len(msgs)))))
    assert S.main([]) == 0 and sorted(inviati) == ["ag@club.it", "gdm@club.it"]
    assert all(len(m) for m in inviati)
    S.main([])
    assert len(inviati) == 2                                  # la stessa settimana non riparte


def test_nascondi_log():
    from basket.invio_email import nascondi
    assert nascondi("mario.rossi@club.it") == "m***@club.it"
