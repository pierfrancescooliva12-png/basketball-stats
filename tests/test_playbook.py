"""Playbook, PDF che porta con sé i giochi e invio dei giochi tra allenatori."""

import base64
import json
import zlib

import pytest
from test_lavagna import gioco_esempio

from basket import playbook as PB
from basket.note import Archivio
from basket.report_pdf import build_giochi


def test_pulizia_dei_giochi():
    g = gioco_esempio()
    g["nome"] = "<b>Horns</b>" + "x" * 500
    g["fasi"][0]["giocatori"].append({"id": "o9", "x": "75", "y": 10})       # coordinate non numeriche
    g["fasi"][0]["linee"].append({"id": "l9", "punti": [[1, 2], [float("nan"), 3]]})
    g["fasi"][0]["linee"].append({"id": "l10", "punti": "M0 0"})
    g["fasi"][0]["extra"] = {"a": [1, {"b": {"c": {"d": 1}}}]}
    g["tipo"] = "<script>"
    p = PB.pulisci_gioco(g)
    assert len(p["nome"]) == PB.MAX_NOME and p["tipo"] == "nostro"
    assert [x["id"] for x in p["fasi"][0]["giocatori"]].count("o9") == 0
    assert {l["id"] for l in p["fasi"][0]["linee"]} == {"l1", "l2", "l3"}
    assert p["fasi"][0]["extra"] == {"a": [1, {"b": None}]}
    assert PB.pulisci_gioco({"nome": "x"}) is None
    assert PB.pulisci_gioco({"fasi": ["a", 3]}) is None
    # il gioco pulito si disegna ancora nel PDF
    assert build_giochi([p], "Prova")[:5] == b"%PDF-"


def test_pdf_modificabile_andata_e_ritorno():
    pytest.importorskip("pypdfium2")                     # l'aggiornamento notturno non lo installa
    giochi = [gioco_esempio("g1", "Pick and roll centrale"), {**gioco_esempio("g2", "Horns"), "_riferimento": "10"}]
    pdf = build_giochi(giochi, "Attacco a metà campo", eyebrow="Playbook", modificabile=True)
    pac = PB.leggi_file(pdf)
    assert pac["nome"] == "Attacco a metà campo" and pac["tipo"] == "playbook"
    assert [g["nome"] for g in pac["giochi"]] == ["Pick and roll centrale", "Horns"]
    assert "_riferimento" not in pac["giochi"][1]
    assert pac["giochi"][0]["fasi"][0]["linee"][0]["punti"] == [[60.0, 40.0], [66.0, 62.0], [72.0, 88.0]]
    # un PDF qualsiasi (o un report senza giochi) non contiene niente
    assert PB.leggi_file(build_giochi(giochi, "Senza dati")) is None
    assert PB.leggi_file(b"%PDF-1.4 rotto") is None
    assert PB.leggi_file(b"") is None


def test_file_json_e_dati_malevoli():
    solo = json.dumps(gioco_esempio()).encode()
    pac = PB.leggi_file(solo)
    assert pac["tipo"] == "gioco" and len(pac["giochi"]) == 1
    assert PB.leggi_file(b"{not json") is None
    assert PB.leggi_file(json.dumps({"giochi": [1, "a"]}).encode()) is None
    # bomba di compressione: oltre il limite non si legge
    bomba = PB.PREFISSO + base64.b64encode(zlib.compress(b" " * (PB.MAX_BYTE + 10), 9)).decode()
    assert PB.decodifica(bomba) is None
    assert PB.decodifica(PB.PREFISSO + "%%%") is None
    assert PB.decodifica(PB.codifica(PB.pacchetto("x", [gioco_esempio()])))["nome"] == "x"


def test_copie_e_ordine():
    g = gioco_esempio("g1")
    c = PB.copie([g], "coach · Club")[0]
    assert c["id"] != "g1" and c["ricevuto"] == "coach · Club" and g["id"] == "g1"
    pb = {"id": "p1", "nome": "PB", "giochi": ["g2", "manca", "g1"]}
    club = {"g1": gioco_esempio("g1"), "g2": gioco_esempio("g2")}
    assert [x["id"] for x in PB.ordina(pb, club)] == ["g2", "g1"]


def test_archivio_playbook_e_ricevuti(tmp_path):
    a = Archivio(f"sqlite:///{tmp_path / 'n.sqlite'}")
    a.save_play("club", 10, gioco_esempio("g1", "B"), "coach")
    a.save_play("club", 20, gioco_esempio("g2", "A"), "coach")
    a.save_play("altro", 10, gioco_esempio("g3"), "x")
    tutti = a.all_plays("club")
    assert [(g["id"], g["_riferimento"]) for g in tutti] == [("g2", "20"), ("g1", "10")]
    a.save_playbook("club", {"id": "p1", "nome": "Rimesse", "giochi": ["g1", "g2"]}, "coach")
    a.save_playbook("club", {"id": "p1", "nome": "Rimesse laterali", "giochi": ["g2"]}, "coach")
    assert a.playbooks("club") == [{"id": "p1", "nome": "Rimesse laterali", "giochi": ["g2"]}]
    assert a.playbooks("altro") == []
    pac = PB.pacchetto("Rimesse", [gioco_esempio("g1")])
    i = a.send_plays("altro", "altrostaff", "coach", "Club", pac)
    assert a.received("club") == []
    r = a.received("altro")
    assert len(r) == 1 and r[0]["invio_id"] == i and r[0]["aperti"] is None
    assert r[0]["pacchetto"]["giochi"][0]["id"] == "g1"
    assert a.sent_today("Club") == 1 and a.sent_today("altro") == 0
    a.mark_opened("altro", i, ["gx"])
    assert a.received("altro")[0]["aperti"] == ["gx"]
    a.delete_received("club", i)                       # un altro club non lo tocca
    assert len(a.received("altro")) == 1
    a.delete_received("altro", i)
    assert a.received("altro") == []
    a.delete_playbook("club", "p1")
    assert a.playbooks("club") == []
