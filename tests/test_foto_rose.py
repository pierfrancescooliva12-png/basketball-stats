"""Foto dalle rose dei siti delle leghe (basket.foto_rose) e foto per partita (Grecia, Giappone)."""
import sqlite3

from basket import db
from basket import foto_rose as F
from basket import giappone as J
from basket import grecia as GR
from basket.scheda_giocatori import foto_url


def test_chiave():
    assert F.chiave("Ömer  Yurtseven Jr.") == "omer yurtseven"
    assert F.chiave("T.J Leaf") == F.chiave("TJ Leaf") == "tj leaf"
    assert F.chiave("Benedetta Dell'Orto") == "benedetta dellorto"


def test_abbina():
    senza = {"LBF1": "Gaia Adragna", "G1": "Madison Teonie Christiana Scott", "G2": "Iati Shnaps",
             "G3": "Mario Rossi", "G4": "Nessuno Qui"}
    voci = [{"id": "LBF1", "nome": "Gaia A.", "foto": "u1"}, {"nome": "Madison Scott", "foto": "u2"},
            {"nome": "Itai Shnaps", "foto": "u3"},
            {"nome": "Mario Rossi", "foto": "u4"}, {"nome": "Mario Rossi", "foto": "u5"}]   # omonimi: nessuna
    assert F.abbina(senza, voci) == {"LBF1": "u1", "G1": "u2", "G2": "u3"}


def test_squadre_israele():
    pagina = ('<a href="player.asp?PlayerId=28243&lang=en">\n<div class="box_role_data"><img src="img/default_player.jpg" '
              'alt="Victor Sanders" /></div>'
              '<a href="player.asp?PlayerId=26066&lang=en"><div class="box_role_data"><img '
              'src="/pics/2026-2027/x/sanogo.jpg" alt="Adama Sanogo" /></div>')
    assert F.squadre_israele(pagina) == [{"nome": "Adama Sanogo", "foto": "https://basket.co.il/pics/2026-2027/x/sanogo.jpg"}]


def test_completa():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE giocatori (giocatore_id TEXT, nome TEXT);"
        "CREATE TABLE partite (partita_id TEXT, campionato_id TEXT, stagione TEXT);"
        "CREATE TABLE box_giocatore (partita_id TEXT, giocatore_id TEXT);"
        "CREATE TABLE giocatori_info (giocatore_id TEXT PRIMARY KEY, data_nascita, nazionalita, altezza_cm, "
        "peso_kg, societa, aggiornato_il, ruolo, maglia, foto_url, versione);"
        "INSERT INTO giocatori VALUES ('LBF1', 'Gaia Adragna'), ('LBF2', 'Altra'), ('LBF3', 'Terza');"
        "INSERT INTO partite VALUES ('p1', 'lbf_a1', 'x2627');"
        "INSERT INTO box_giocatore VALUES ('p1', 'LBF1'), ('p1', 'LBF2'), ('p1', 'LBF3');")
    db.save_player_info(conn, "LBF2", {"foto_url": "gia"})
    db.save_player_info(conn, "LBF3", {"maglia": "7"})
    F.ROSE["prova"] = (("lbf_a1",), lambda client, stagione: [{"id": "LBF1", "foto": "u1"}, {"id": "LBF3", "foto": "u3"}])
    try:
        assert F.completa(conn, None, "x2627", ["prova"]) == {"prova": (2, 2)}
    finally:
        del F.ROSE["prova"]
    righe = {r[0]: r[1:] for r in conn.execute("SELECT giocatore_id, foto_url, maglia FROM giocatori_info")}
    assert righe == {"LBF1": ("u1", None), "LBF2": ("gia", None), "LBF3": ("u3", "7")}   # la maglia resta


def test_foto_grecia():
    riga = ('<td class="table-left"><a href="/el/action/EsakeplayerView?idplayer={p}&mode=1&idteam={t}'
            '&idchampionship=1">#{m}<div class="table-image-wrapper"><img src="/dat/esakeplayer/{p}/f.png" '
            'class="table-image"></div><SPAN>X</SPAN> Y</a></td>')
    pagina = (riga.format(p="A1", t="T1", m=0) + riga.format(p="A2", t="T1", m=4) + riga.format(p="B1", t="T2", m=0)
              + riga.format(p="A1", t="T1", m=0))
    casa, ospite = GR.foto_da_pagina(pagina)
    assert casa == {"0": "https://www.esake.gr/dat/esakeplayer/A1/f.png", "4": "https://www.esake.gr/dat/esakeplayer/A2/f.png"}
    assert ospite == {"0": "https://www.esake.gr/dat/esakeplayer/B1/f.png"}


def test_foto_giappone():
    p = J._giocatore({"TeamID": 716, "PlayerID": "51000658", "PlayerNameE": "Kevon Harris"}, "x2627")
    assert p["photoS"] == "https://bleague.bl.kuroco-img.app/files/user/roster/716/2026-27/51000658_03.png"
    assert J._giocatore({"PlayerNameE": "X"})["photoS"] is None


def test_foto_url_solo_lnp():
    assert foto_url("GS0123456789", {}, "x2627") == ""
    assert foto_url("ELP123", {}, "x2627") == ""
    assert foto_url("A3512345", {}, "x2627").endswith("/x2627/A3512345.jpg")
    assert foto_url("GS0123456789", {"foto_url": "https://x/y.jpg"}, "x2627") == "https://x/y.jpg"
