"""Lavagna: archivio dei giochi e disegno delle fasi nei PDF."""

from pathlib import Path

from basket import lavagna as L
from basket.note import Archivio


def gioco_esempio(gid="g1", nome="Pick and roll centrale"):
    o = [{"id": f"o{i}", "tipo": "o", "n": i, "x": x, "y": y}
         for i, (x, y) in enumerate([(75, 100), (126, 80), (24, 80), (138, 24), (60, 40)], 1)]
    x = [{"id": f"x{p['n']}", "tipo": "x", "n": p["n"], "x": p["x"], "y": p["y"] - 9} for p in o]
    f1 = {"giocatori": o + x, "palla": "o1", "nota": "5 blocca per 1",
          "linee": [{"id": "l1", "tipo": "blocco", "da": "o5", "punti": [[60, 40], [66, 62], [72, 88]]},
                    {"id": "l2", "tipo": "palleggio", "da": "o1", "punti": [[75, 100], [92, 94], [104, 82]]},
                    {"id": "l3", "tipo": "movimento", "da": "o4", "punti": [[138, 24], [140, 40], [134, 52]]}]}
    f2 = {"giocatori": o + x, "palla": "o1", "nota": "",
          "linee": [{"id": "l4", "tipo": "passaggio", "da": "o1", "a": "o5", "punti": [[104, 82], [84, 36]]}]}
    return {"id": gid, "nome": nome, "tipo": "nostro", "difesa": True, "fasi": [f1, f2]}


def test_archivio_giochi(tmp_path):
    a = Archivio(f"sqlite:///{tmp_path / 'n.sqlite'}")
    a.save_play("club", 10050, gioco_esempio(), "coach")
    a.save_play("club", 10050, gioco_esempio(nome="Pick and roll · v2"), "coach")   # sostituisce
    a.save_play("club", 13051, gioco_esempio("g2", "Horns"), "coach")
    a.save_play("altro", 10050, gioco_esempio("g3"), "x")
    giochi = a.plays("club", 10050)
    assert [g["nome"] for g in giochi] == ["Pick and roll · v2"]
    assert len(giochi[0]["fasi"]) == 2
    a.delete_play("club", "g2")
    assert a.plays("club", 13051) == []


def test_disegno_fase_e_pdf():
    g = gioco_esempio()
    d = L.disegno_fase(g["fasi"][0], True, 200)
    assert d.width == 200 and len(d.contents) > 30
    zig = L._campiona([[0, 0], [10, 0], [20, 5]], 1.6)
    assert 10 < len(zig) < 20
    from basket.report_pdf import build_giochi
    pdf = build_giochi([g, gioco_esempio("g2", "Horns")], "Unieuro Forlì")
    assert pdf[:4] == b"%PDF" and len(pdf) > 5_000


def test_componente_aggiornato():
    """Il componente della dashboard è generato dalla lavagna: devono restare allineati."""
    import pytest
    pytest.importorskip("streamlit")
    from dashboard import lavagna_ui
    base = Path(__file__).resolve().parent.parent / "dashboard" / "lavagna"
    assert (base / "componente" / "index.html").read_text() == lavagna_ui.pagina_componente()


def test_schemi_pronti_coerenti():
    from dashboard.lavagna.catalogo import CATEGORIE, SCHEMI
    assert {s["categoria"] for s in SCHEMI} == set(CATEGORIE)
    assert len(SCHEMI) >= 60 and len({s["id"] for s in SCHEMI}) == len(SCHEMI)
    for s in SCHEMI:
        assert s["categoria"] and s["descrizione"] and len(s["fasi"]) >= 2
        for i, f in enumerate(s["fasi"]):
            ids = {g["id"] for g in f["giocatori"]}
            for g in f["giocatori"]:
                assert 0 <= g["x"] <= 150 and 0 <= g["y"] <= 140, (s["nome"], g)
            for l in f["linee"]:
                assert l["da"] in ids
                for x, y in l["punti"]:
                    assert 0 <= x <= 150 and 0 <= y <= 140, (s["nome"], l)
                if l["tipo"] == "passaggio":
                    assert l["da"] == f["palla"], (s["nome"], i, l)   # passa chi ha la palla
            assert f["palla"] in ids
        # ogni schema si disegna anche nel PDF
        assert L.disegno_fase(s["fasi"][0], False, 150).width == 150


def test_difese_e_vista_3d():
    """Difese automatiche selezionabili e three.js incluso nel progetto (niente CDN)."""
    base = Path(__file__).resolve().parent.parent / "dashboard" / "lavagna"
    html = (base / "lavagna.html").read_text()
    for tipo in ("nessuna", "uomo", "2-3", "3-2", "1-3-1", "1-2-2", "box1", "manuale"):
        assert f'value="{tipo}"' in html
    for camera in ("alto", "tribuna", "canestro", "portatore"):
        assert f'data-camera="{camera}"' in html
    assert (base / "componente" / "three.min.js").stat().st_size > 100_000
    assert "cdn" not in html.lower()


def test_difesa_sul_pick_and_roll():
    """Le coperture del P&R sono le stesse nella lavagna e nei PDF, con la lettura per l'attacco."""
    import re
    base = Path(__file__).resolve().parent.parent / "dashboard" / "lavagna"
    html = (base / "lavagna.html").read_text()
    js = re.search(r"const COPERTURE = \{(.*?)\n\};", html, re.S).group(1)
    assert set(re.findall(r"^  (\w+): \[", js, re.M)) == set(L.COPERTURE)
    g = gioco_esempio()
    g.update(difesaTipo="uomo", copertura="show")
    testo = L.descrizione_difesa(g)
    assert "show alto" in testo and "Per l'attacco" in testo
    assert L.descrizione_difesa({"difesa": False}) == ""
    assert L.descrizione_difesa({"difesa": True}) == "Difesa disegnata a mano."


def test_video_sincronizzato_nel_pdf():
    """I tempi del video segnati sulla lavagna finiscono nel PDF dei giochi."""
    from basket.report_pdf import build_giochi
    assert L.orario(65.34) == "1:05,3" and L.orario(3) == "0:03,0" and L.orario(3.25) == "0:03,3"
    g = gioco_esempio()
    g["video"] = {"nome": "clip.mp4", "tempi": [1.0, 3.25]}
    pdf = build_giochi([g], "Prova")
    assert pdf[:4] == b"%PDF"
    html = (Path(__file__).resolve().parent.parent / "dashboard" / "lavagna" / "lavagna.html").read_text()
    assert 'id="video"' in html and "createObjectURL" in html


def test_difensori_a_mezzaluna():
    """I difensori sono mezzelune rivolte verso l'uomo (o la palla), uguali sulla lavagna e nel PDF."""
    import math
    import re
    from reportlab.graphics.shapes import Polygon
    html = (Path(__file__).resolve().parent.parent / "dashboard" / "lavagna" / "lavagna.html").read_text()
    assert "M-3 -3 L3 3" not in html                                     # niente più X
    assert re.search(r"const R = 6\.2, SP = 2\.3, SU = -1\.7", html)       # stessa forma del PDF
    xs = [x for x, _ in L.MEZZALUNA]
    assert len(L.MEZZALUNA) == 24 and abs(min(xs) + max(xs)) < 1e-9          # simmetrica
    f = gioco_esempio()["fasi"][0]
    x1 = next(p for p in f["giocatori"] if p["id"] == "x1")
    assert abs(L.angolo_difensore(x1, f) - math.pi / 2) < 1e-9             # x1 sopra o1 (portatore): guarda giù
    x4 = next(p for p in f["giocatori"] if p["id"] == "x4")
    a = L.angolo_difensore(x4, f)
    assert math.pi / 2 < a < math.pi * 0.75                                  # giù verso o4, un po' verso la palla
    assert L.angolo_difensore({**x4, "ang": 1.0}, f) == 1.0                  # quello salvato dalla lavagna
    d = L.disegno_fase(f, True, 200)
    assert sum(isinstance(c, Polygon) and len(c.points) == 48 for c in d.contents) == 5


def test_linee_si_spostano_e_si_curvano():
    """Sulla lavagna linee spostabili e curvabili (tieni premuto, doppio tocco), senza cancellarle."""
    html = (Path(__file__).resolve().parent.parent / "dashboard" / "lavagna" / "lavagna.html").read_text()
    for pezzo in ("data-maniglia", "function piega(", "function riaggancia(", "function seguiGiocatore(",
                  "const TIENI = ", "doppio", "Tieni premuto su una linea per curvarla"):
        assert pezzo in html, pezzo


def test_consegnato_e_zone():
    """Consegnato (handoff) e zone colorate: sulla lavagna e nel PDF."""
    from reportlab.graphics.shapes import Circle, Polygon
    html = (Path(__file__).resolve().parent.parent / "dashboard" / "lavagna" / "lavagna.html").read_text()
    for pezzo in ('data-strumento="consegnato"', 'data-strumento="forma"', 'id="forma-tipo"', "function puntiForma(",
                  'value="triangolo"', 'value="rettangolo"', 'value="cerchio"', "forme: clona(f.forme"):
        assert pezzo in html, pezzo
    for colore, hex_ in L.COLORI_FORMA.items():
        assert f'{colore}: "{hex_}"' in html                         # stessi colori nella lavagna e nel PDF
    f = gioco_esempio()["fasi"][0]
    prima = len(L.disegno_fase(f, True, 200).contents)
    f["linee"].append({"id": "h", "tipo": "consegnato", "da": "o1", "a": "o3", "punti": [[75, 100], [24, 80]]})
    f["forme"] = [{"id": "z1", "forma": "triangolo", "colore": "giallo", "punti": [[120, 110], [110, 50], [140, 50]]},
                  {"id": "z2", "forma": "cerchio", "colore": "rosso", "punti": [[75, 40], [83, 40]]}]
    d = L.disegno_fase(f, True, 200)
    assert len(d.contents) == prima + 1 + 2 + 2                      # linea + due barre + due zone
    zone = [c for c in d.contents if isinstance(c, (Polygon, Circle)) and getattr(c.fillColor, "alpha", 1) < 1]
    assert len(zone) == 2


def test_difensori_ruotati_a_mano():
    """Il verso scelto a mano (rot) vince su quello calcolato, sulla lavagna e nel PDF."""
    html = (Path(__file__).resolve().parent.parent / "dashboard" / "lavagna" / "lavagna.html").read_text()
    for pezzo in ("function manigliaRotazione(", "data-ruota", "if (d.rot != null) return d.rot;", "difesaBase"):
        assert pezzo in html, pezzo
    f = gioco_esempio()["fasi"][0]
    x4 = next(p for p in f["giocatori"] if p["id"] == "x4")
    assert L.angolo_difensore({**x4, "rot": -2.0, "ang": 1.0}, f) == -2.0
