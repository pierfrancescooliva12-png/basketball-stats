"""Area del giocatore e della squadra: link personali, materiali pubblicati e pagina senza accesso."""

import sqlite3

import pandas as pd
import pytest

from basket import condivisioni as CD
from basket import config, mercato
from basket.note import Archivio


@pytest.fixture
def arch(tmp_path):
    return Archivio(f"sqlite:///{tmp_path}/archivio.sqlite")


def test_link_solo_impronta_in_archivio(arch, tmp_path):
    codice = arch.crea_condivisione("Club", "giocatore", 9606, "g1", "ROSSI Mario", "x2627", "coach")
    assert len(codice) >= 30
    c = arch.condivisione(codice)
    assert c["nome"] == "ROSSI Mario" and c["squadra_id"] == "9606" and c["opzioni"] == {}
    # nel file dell'archivio il codice non c'è: solo la sua impronta
    righe = sqlite3.connect(f"{tmp_path}/archivio.sqlite").execute("SELECT * FROM condivisioni").fetchall()
    assert codice not in str(righe) and CD.impronta(codice) in str(righe)
    assert arch.condivisione("codice-inventato") is None
    assert arch.condivisione("") is None and arch.condivisione("x" * 500) is None


def test_link_nuovo_spegne_il_precedente_e_revoca(arch):
    primo = arch.crea_condivisione("Club", "giocatore", 9606, "g1", "Rossi", "x2627", "coach")
    altro = arch.crea_condivisione("Club", "giocatore", 9606, "g2", "Bianchi", "x2627", "coach")
    squadra = arch.crea_condivisione("Club", "squadra", 9606, None, None, "x2627", "coach")
    secondo = arch.crea_condivisione("Club", "giocatore", 9606, "g1", "Rossi", "x2627", "coach",
                                     opzioni={"report": False})
    assert arch.condivisione(primo) is None                      # sostituito
    assert arch.condivisione(secondo)["opzioni"] == {"report": False}
    assert arch.condivisione(altro) and arch.condivisione(squadra)["tipo"] == "squadra"
    assert len(arch.condivisioni("Club", 9606)) == 3 and arch.condivisioni("Altro club") == []
    arch.tocca_condivisione(CD.impronta(secondo))
    arch.tocca_condivisione(CD.impronta(secondo))
    assert arch.condivisione(secondo)["aperture"] == 2 and arch.condivisione(secondo)["ultima_apertura"]
    arch.revoca_condivisione("Altro club", CD.impronta(secondo))  # un altro club non revoca
    assert arch.condivisione(secondo)
    arch.revoca_condivisione("Club", CD.impronta(secondo))
    assert arch.condivisione(secondo) is None


def test_link_scaduto_non_vale(arch):
    codice = arch.crea_condivisione("Club", "squadra", 9606, None, None, "x2627", "coach", giorni=-1)
    assert arch.condivisione(codice) is None and arch.condivisioni("Club") == []


def test_materiali_per_destinatario_e_per_club(arch):
    a = arch.pubblica("Club", 9606, "g1", "nota", "Solo per Rossi", {"testo": "ciao"}, "coach")
    arch.pubblica("Club", 9606, CD.TUTTI, "video", "Per tutti", {"url": "https://youtu.be/x"}, "coach")
    arch.pubblica("Club", 9606, "g2", "nota", "Solo per Bianchi", {"testo": "ciao"}, "coach")
    arch.pubblica("Altro club", 9606, CD.TUTTI, "nota", "Di un altro club", {"testo": "x"}, "coach")
    rossi = arch.pubblicati("Club", 9606, [CD.TUTTI, "g1"])
    assert {m["titolo"] for m in rossi} == {"Solo per Rossi", "Per tutti"}
    assert [m["titolo"] for m in arch.pubblicati("Club", 9606, [CD.TUTTI])] == ["Per tutti"]
    assert len(arch.pubblicati("Club", 9606)) == 3 and rossi[0]["dati"]
    arch.togli_pubblicato("Altro club", a)
    assert len(arch.pubblicati("Club", 9606)) == 3
    arch.togli_pubblicato("Club", a)
    assert len(arch.pubblicati("Club", 9606)) == 2


def test_momenti_e_indirizzi():
    m = CD.leggi_momenti("12:05 Uscita dai blocchi\nriga senza orario\n1:02:30 - Aiuto\n75\n")
    assert m == [{"t": 75, "nota": ""}, {"t": 725, "nota": "Uscita dai blocchi"}, {"t": 3750, "nota": "Aiuto"}]
    assert CD.leggi_momenti(CD.scrivi_momenti(m)) == m
    assert CD.orario(725) == "12:05" and CD.orario(3750) == "1:02:30"
    assert CD.al_momento("https://youtu.be/abc?t=3", 75) == "https://youtu.be/abc?t=75s"
    assert CD.al_momento("https://www.youtube.com/watch?v=abc", 75) == "https://www.youtube.com/watch?v=abc&t=75s"
    assert CD.al_momento("https://drive.google.com/file/d/ID/view?usp=sharing", 75).endswith("usp=sharing&t=75")
    assert CD.al_momento("https://vimeo.com/123", 75) == "https://vimeo.com/123#t=75s"
    assert CD.al_momento("https://esempio.it/video.mp4", 75) == "https://esempio.it/video.mp4"


def test_indirizzo_valido_solo_web():
    assert CD.url_valido("youtu.be/abc") == "https://youtu.be/abc"
    assert CD.url_valido(" https://drive.google.com/file/d/1/view ") == "https://drive.google.com/file/d/1/view"
    for cattivo in ("javascript:alert(1)", "javascript://x.y/%0aalert(1)", "data:text/html,ciao", "file:///etc/passwd",
                    "ftp://x.y/z", "", "senza punto", "https://a b.it"):
        assert CD.url_valido(cattivo) is None, cattivo


def test_link_e_messaggio():
    link = CD.indirizzo("https://app.assistscouting.com/", "abc")
    assert link == "https://app.assistscouting.com/?area=abc"
    assert link in CD.messaggio("ROSSI Mario", link, "Vicenza") and "personale" in CD.messaggio("ROSSI Mario", link, "V")
    assert "squadra" in CD.messaggio(None, link, "Vicenza")
    assert "personal" in CD.messaggio("ROSSI Mario", link, "V", inglese=True)
    assert "team" in CD.messaggio(None, link, "V", inglese=True)
    assert CD.cognome_per_tag("ROSSI Mario") == "rossi" and CD.cognome_per_tag("Mario Rossi") == "rossi"


def test_momenti_dai_tag_del_video():
    sit = pd.DataFrame([
        {"t": 100.0, "prima": None, "azione": "Pick and roll", "schema": None, "giocatore": "Rossi", "assist": None,
         "difensore": None, "nota": "bene"},
        {"t": 40.0, "prima": 5, "azione": "Isolamento", "schema": "Pugno", "giocatore": "Bianchi", "assist": "Rossi",
         "difensore": None, "nota": None},
        {"t": None, "prima": None, "azione": "Senza tempo", "schema": None, "giocatore": "Rossi", "assist": None,
         "difensore": None, "nota": None},
        {"t": 300.0, "prima": None, "azione": "Zona", "schema": None, "giocatore": "Verdi", "assist": None,
         "difensore": None, "nota": None}])
    tutti = CD.momenti_dai_tag(sit)
    assert [m["t"] for m in tutti] == [35, 92, 292]              # qualche secondo prima della segnalazione
    assert tutti[0]["nota"] == "Isolamento · Pugno · Bianchi"
    assert [m["t"] for m in CD.momenti_dai_tag(sit, "rossi")] == [35, 92]


def _riga(gid, nome, stagione, minuti=20.0, partite=10, squadra="S", gs=10.0):
    return {"giocatore_id": gid, "giocatore": nome, "stagione": stagione, "squadra": squadra, "categoria": "A2",
            "minuti": minuti * partite, "minuti_pg": minuti, "partite": partite, "game_score_p40": gs}


def test_senza_squadra_riconosce_chi_gioca_ancora():
    righe = pd.DataFrame([
        _riga("a", "Mario Rossi", "x2526"), _riga("a", "Mario Rossi", "x2627"),          # stesso identificativo
        _riga("b", "Jessica Lynn Shepard", "x2526", gs=30), _riga("z9", "Jessica Shepard", "x2627"),   # altra lega
        _riga("c", "ROSSI Luca", "x2526", gs=20), _riga("k1", "Luca Rossí", "x2627"),    # ordine e accenti
        _riga("d", "Paolo Verdi", "x2526", gs=15),                                        # non gioca più
        _riga("e", "Ugo Neri", "x2526", minuti=3.0, gs=99),                               # troppo pochi minuti
        _riga("f", "Marco Rossi", "x2627")])
    fuori = mercato.senza_squadra(righe, "x2627")
    assert fuori["giocatore"].tolist() == ["Paolo Verdi"]
    assert mercato.senza_squadra(righe, "x2526").empty               # nessuna stagione precedente
    assert mercato.chiave_nome("ROSSI Luca") == mercato.chiave_nome("Luca Rossí") == "luca rossi"


def _app(tmp_path, codice: str | None = None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(config.ROOT / "streamlit_app.py"), default_timeout=600)
    at.secrets["database"] = {"url": f"sqlite:///{tmp_path}/archivio.sqlite"}
    at.secrets["utenti"] = {"prova": {"password_hash": "x", "club": "Club"}}
    if codice is not None:
        at.query_params["area"] = codice
    return at


def _testo(at) -> str:
    return " ".join(m.value for m in at.markdown)


def _pagine(at) -> list[str]:
    """Le pagine della piattaforma registrate nel menu (nessuna, per chi entra da un link)."""
    return [i["url_pathname"] for i in at._registered_pages.values() if i.get("url_pathname")]


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_link_sbagliato_non_apre_niente(tmp_path):
    at = _app(tmp_path, "codice-inventato")
    at.run()
    assert not at.exception
    assert "non è più valido" in _testo(at)
    assert not _pagine(at) and not at.text_input        # né pagine della piattaforma né modulo di accesso


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_pagina_del_giocatore_senza_accesso(tmp_path, arch):
    from basket import db
    conn = db.connect(config.DB_PATH, readonly=True)
    r = conn.execute("""SELECT b.squadra_id, b.giocatore_id, g.nome FROM box_giocatore b
                        JOIN partite p USING (partita_id) JOIN giocatori g USING (giocatore_id)
                        WHERE p.stagione = ? AND p.campionato_id = 'ita2'
                        GROUP BY 1, 2 ORDER BY SUM(b.minuti) DESC LIMIT 1""", (config.STAGIONE,)).fetchone()
    if not r:
        pytest.skip("nessun giocatore")
    sid, gid, nome = r
    codice = arch.crea_condivisione("Club", "giocatore", sid, gid, nome, config.STAGIONE, "coach")
    arch.pubblica("Club", sid, gid, "video", "Clip individuali", {"url": "https://youtu.be/abc", "testo": "Guarda qui",
                  "momenti": [{"t": 725, "nota": "Uscita dai blocchi"}]}, "coach")
    arch.pubblica("Club", sid, CD.TUTTI, "nota", "Regole di squadra", {"testo": "Ritrovo alle 15"}, "coach")
    arch.pubblica("Club", sid, "altro-giocatore", "nota", "Non per lui", {"testo": "privato"}, "coach")
    arch.pubblica("Altro club", sid, CD.TUTTI, "nota", "Di un altro club", {"testo": "x"}, "coach")
    at = _app(tmp_path, codice)
    at.run()
    assert not at.exception
    testo = _testo(at)
    assert "Clip individuali" in testo and "Regole di squadra" in testo and "https://youtu.be/abc?t=725s" in testo
    assert "Non per lui" not in testo and "Di un altro club" not in testo
    assert "COSA FA BENE" in testo and [b.label for b in at.button if "report individuale" in b.label]
    assert not _pagine(at) and not at.text_input        # nessun'altra pagina della piattaforma
    assert arch.condivisione(codice)["aperture"] == 1
    # il link della squadra: solo i materiali per tutti, niente scheda del giocatore
    at = _app(tmp_path, arch.crea_condivisione("Club", "squadra", sid, None, None, config.STAGIONE, "coach"))
    at.run()
    assert not at.exception
    testo = _testo(at)
    assert "Regole di squadra" in testo and "Clip individuali" not in testo and "COSA FA BENE" not in testo


@pytest.mark.skipif(not config.DB_PATH.exists(), reason="database non disponibile")
def test_lo_staff_crea_il_link_e_pubblica(tmp_path, arch):
    import re

    from basket import db
    from dashboard import controllo_pagine as C
    club = C.club_da_provare(db.connect(config.DB_PATH, readonly=True), quanti_esteri=0)
    if not club:
        pytest.skip("nessun club")
    nome = club[0][1]

    def apri():
        at = C._app(nome)
        at.secrets["database"] = {"url": f"sqlite:///{tmp_path}/archivio.sqlite"}
        return at
    at = apri()
    at.run()
    pagina = next(h for h, i in at._registered_pages.items() if i.get("url_pathname") == "area-squadra")
    at = apri()
    at._page_hash = pagina
    at.run()
    assert not at.exception
    at.multiselect(key="area_chi").select("__squadra__").run()
    at.button(key="area_crea").click().run()
    assert not at.exception
    codice = re.search(r"\?area=([\w-]+)", " ".join(c.value for c in at.code)).group(1)
    c = arch.condivisione(codice)
    assert c["tipo"] == "squadra" and c["club"] == nome
    # una nota per tutta la squadra
    at.text_input(key="area_titolo").set_value("Regole di squadra")
    at.text_area(key="area_testo").set_value("Ritrovo alle 15").run()
    at.button(key="area_pubblica_btn").click().run()
    assert not at.exception
    voci = arch.pubblicati(nome, c["squadra_id"])
    assert [(m["tipo"], m["titolo"], m["destinatario"]) for m in voci] == [("nota", "Regole di squadra", CD.TUTTI)]
    assert at.text_input(key="area_titolo").value == ""          # campi puliti dopo la pubblicazione
