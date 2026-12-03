import json

import pandas as pd

from basket import esporta_tag as ET
from basket import situazioni as SI


def _ev():
    # una partita: squadra 1 (casa) contro 2; al 1° quarto, 100" dall'inizio, canestro da 3 della squadra 1
    return pd.DataFrame([
        {"partita_id": "p1", "n": 1, "periodo": 1, "secondi": 100, "squadra_id": 1, "tipo": "tiro3_fatto",
         "squadra_casa_id": 1, "squadra_ospite_id": 2}])


def test_esito_dalla_cronaca_o_dallo_staff():
    mem = {"p1": {"segnalazioni": [
        {"id": "a", "azione": "Pick and roll", "t": 30, "fp": "v.mp4|1", "p": 1, "gs": 98, "esito": "x", "gioc": "Rossi"},
        {"id": "b", "azione": "Isolamento", "t": 60, "fp": "v.mp4|1", "esito": "2", "lato": "D", "zona": 1, "x": 150, "y": 60,
         "cron": "7-0", "nota": "cambio"}]}}
    sit = SI.situazioni(mem, _ev(), 1)
    a, b = sit.iloc[0], sit.iloc[1]
    assert a["fonte"] == "cronaca" and a["punti"] == 3 and a["attacco"] == "noi"        # la cronaca vince
    assert b["fonte"] == "staff" and b["punti"] == 2 and b["attacco"] == "loro" and b["zona"] == "Pitturato"
    assert SI.riepilogo(sit, ["zona"], "loro")["situazioni"].tolist() == [1]


def test_esportazioni():
    mem = {"p1": {"segnalazioni": [{"id": "a", "azione": "Pick & roll <A>", "t": 30, "p": 1, "gs": 98, "prima": 5,
                                    "gioc": "Rossi", "zona": 7, "x": 150, "y": 190}]}}
    sit = SI.situazioni(mem, _ev(), 1)
    xml = ET.sportscode_xml(sit, {"prima": 8, "dopo": 12}).decode()
    assert "<start>25.00</start>" in xml and "<end>42.00</end>" in xml and "Pick &amp; roll &lt;A&gt;" in xml
    assert "<group>Giocatore</group>" in xml and "<ROWS>" in xml and "<pos_x>7.50</pos_x>" in xml
    csv = ET.csv(sit, {"p1": "Treviglio – Omegna"}, {"prima": 8, "dopo": 12}).decode("utf-8-sig")
    testa, riga = csv.split("\r\n")[:2]
    assert testa.startswith("Partita;Quarto;Tempo di gioco") and "Treviglio – Omegna;1° quarto;8:22;30,0;25,0;42,0" in riga


def test_import_offline():
    pac = {"formato": "assist-tagging", "file": "partita.mp4", "dimensione": 123, "categorie": ["Isolamento", "Post"],
           "tag": [{"id": "x1", "t": 12.5, "q": "2", "tempo": "7:30", "cat": 1, "lato": "A", "gioc": "7", "esito": "3",
                    "zona": 6, "x": 40, "y": 150, "cron": "15-8"},
                   {"t": 3, "cat": 9}]}
    seg, cat = ET.da_offline(json.loads(json.dumps(pac)))
    assert cat == ["Isolamento", "Post"] and len(seg) == 1
    s = seg[0]
    assert s["azione"] == "Post" and s["fp"] == "partita.mp4|123" and s["p"] == 2 and s["gs"] == 150.0
    assert s["esito"] == "3" and s["zona"] == 6 and s["id"] == "offx1"
    import pytest
    with pytest.raises(ValueError):
        ET.da_offline({"formato": "altro"})
