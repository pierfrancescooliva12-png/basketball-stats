"""Raccoglitore della Lega Basket Femminile: tabellino, cronaca FIBA e quintetti dai cambi."""

from basket import config, lbf, mercato


def _giocatrici(prefisso: str, lato_uuid: str) -> list[dict]:
    out = []
    for i in range(6):
        minuti = 40 * 60 if i < 4 else (20 * 60)          # la 5ª e la 6ª si dividono la partita
        out.append({"team_id": lato_uuid, "starter": i < 5, "minutes": minuti,
                    "points": 2 if (prefisso == "c" and i == 0) else 0,
                    "fg2": {"made": 1 if (prefisso == "c" and i == 0) else 0, "attempted": 1 if (prefisso == "c" and i == 0) else 0},
                    "fg3": {"made": 0, "attempted": 0}, "ft": {"made": 0, "attempted": 0},
                    "player": {"id": f"{prefisso}{i}000000-0000-0000-0000-000000000000",
                               "first_name": f"Nome{prefisso}{'abcdef'[i]}", "last_name": f"Cognome{prefisso}{'abcdef'[i]}"}})
    return out


def _partita():
    casa, ospite = "aaaaaaaa-0000-0000-0000-000000000000", "bbbbbbbb-0000-0000-0000-000000000000"
    match = {"match": {"home": {"id": casa}, "away": {"id": ospite}, "slug": "prova"},
             "player_boxscores": _giocatrici("c", casa) + _giocatrici("o", ospite),
             "team_boxscores": [{"team_id": t, "points": p, "fg2": {"made": p // 2, "attempted": p // 2},
                                 "fg3": {"made": 0, "attempted": 0}, "ft": {"made": 0, "attempted": 0}}
                                for t, p in ((casa, 2), (ospite, 0))],
             "period_scores": [{"period": k, "home": 2 if k == 1 else 0, "away": 0} for k in range(1, 5)]}
    pl = {k: {str(i + 1): {"firstName": f"Nome{p}{'abcdef'[i]}", "familyName": f"Cognome{p}{'abcdef'[i]}", "shirtNumber": str(i + 4)}
              for i in range(6)} for k, p in (("1", "c"), ("2", "o"))}
    pbp = [
        {"period": 1, "periodType": "REGULAR", "gt": "09:00", "tno": 1, "pno": 1, "actionType": "2pt",
         "subType": "layup", "success": 1, "s1": "2", "s2": "0", "actionNumber": 5,
         "qualifier": ["pointsinthepaint", "fastbreak"]},
        # all'intervallo la 5ª esce e la 6ª entra, per entrambe le squadre
        *[{"period": 3, "periodType": "REGULAR", "gt": "10:00", "tno": t, "pno": n, "actionType": "substitution",
           "subType": s, "s1": "2", "s2": "0", "actionNumber": 10 + 2 * t + (s == "in")}
          for t in (1, 2) for n, s in ((5, "out"), (6, "in"))],
    ]
    fiba = {"tm": {k: {"pl": pl[k], "shot": [{"actionNumber": 5, "x": 5.0, "y": 50.0}] if k == "1" else []}
                   for k in ("1", "2")}, "pbp": pbp}
    return match, fiba


def test_id_stabili_e_separati_dall_lnp():
    sid = lbf.squadra_id("aaaaaaaa-0000-0000-0000-000000000000")
    assert sid == lbf.squadra_id("aaaaaaaa-0000-0000-0000-000000000000")
    assert sid >= 900_000_000
    assert lbf.giocatrice_id("c0000000-0000-0000-0000-000000000000").startswith("LBF")
    assert lbf.stagione_lbf("x2627") == "2026-27"


def test_tabellino_cronaca_e_quintetti_esatti():
    match, fiba = _partita()
    box = lbf.tabellino(match, fiba)
    assert [g["numero"] for g in box["casa"]["giocatori"]][:2] == ["4", "5"]
    eventi, pno = lbf.cronaca(fiba, box)
    assert len(pno["casa"]) == 6 and len(pno["ospite"]) == 6
    tiro = eventi[0]
    assert tiro["tipo"] == "tiro2_fatto" and tiro["zona"] == "area" and tiro["secondi"] == 60
    assert tiro["x"] == 5.0 and "fastbreak" in tiro["situazioni"]
    assert {e["tipo"] for e in eventi[1:]} == {"cambio", "uscita"}
    stints, q = lbf.quintetti(eventi, box)
    assert q["quintetti_ok"] and q["metodo"] == "cambi" and q["errore_minuti"] == 0
    casa = [s for s in stints if s["lato"] == "casa"]
    assert [(s["inizio"], s["fine"]) for s in casa] == [(0, 1200), (1200, 2400)]
    assert casa[0]["punti_fatti"] == 2 and casa[1]["punti_fatti"] == 0
    assert all(len(s["quintetto"].split(",")) == 5 for s in stints)


def test_secondi_supplementari():
    assert lbf._secondi({"period": 4, "gt": "00:00"}) == (4, 2400)
    assert lbf._secondi({"period": 1, "periodType": "OVERTIME", "gt": "02:00"}) == (5, 2580)


def test_maschile_e_femminile_separati():
    import pandas as pd
    assert set(config.CAMPIONATI_LBF) <= config.FEMMINILI          # più i campionati femminili esteri
    assert "argf" in config.FEMMINILI and "arg2" not in config.FEMMINILI
    assert not (set(config.CAMPIONATI_LNP) & config.FEMMINILI)
    cat = mercato.categoria(pd.Series(["ita2", "ita3_a", "lbf_a1", "lbf_a2_b"]))
    assert list(cat) == ["A2", "B Nazionale", "A1 Femminile", "A2 Femminile"]


def test_testi_al_femminile_solo_dove_serve():
    from reportlab.platypus import Paragraph, Table

    from basket import genere
    assert genere.volgi("Il giocatore con più minuti, con lui in campo") == \
        "La giocatrice con più minuti, con lei in campo"
    assert genere.volgi("I giocatori e i compagni") == "Le giocatrici e le compagne"
    assert genere.volgi("Luiss Roma accompagnato") == "Luiss Roma accompagnato"
    with genere.femminile(True):
        p = Paragraph("Giocatore")
        tab = Table([["Giocatore", 3]])
    assert p.text == "Giocatrice" and tab._cellvalues[0][0] == "Giocatrice"
    assert Paragraph("Giocatore").text == "Giocatore"          # fuori dal blocco resta maschile
    with genere.femminile(False):
        assert Paragraph("Giocatore").text == "Giocatore"


def test_logo_svg():
    from basket import brand
    logo = (b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            b'<rect fill="#0b2a5b" width="10" height="10"/><circle fill="#e30613" r="3"/>'
            b'<path fill="#ffffff" d="M0 0"/></svg>')
    assert brand.svg(logo) and not brand.svg(b"\x89PNG\r\n\x1a\n")
    assert brand.miniatura(logo).startswith("data:image/svg+xml;base64,")
    primario, secondario = brand.colori_da_logo(logo)
    assert {primario, secondario} == {"#0b2a5b", "#e30613"}


def test_mappa_tiro_zone_e_metà_campo():
    import pandas as pd

    from basket import mappa_tiro as MT
    ev = pd.DataFrame([
        # appoggio sotto il canestro vicino e lo stesso tiro verso il canestro lontano
        {"tipo": "tiro2_fatto", "x": 5.6, "y": 50.0, "squadra_id": 1},
        {"tipo": "tiro2_sbagliato", "x": 94.4, "y": 50.0, "squadra_id": 1},
        {"tipo": "tiro3_fatto", "x": 3.0, "y": 3.0, "squadra_id": 1},       # angolo
        {"tipo": "tiro3_sbagliato", "x": 30.0, "y": 50.0, "squadra_id": 1},  # centrale
        {"tipo": "tiro2_fatto", "x": 18.0, "y": 25.0, "squadra_id": 1},      # media distanza
        {"tipo": "tl_fatto", "x": None, "y": None, "squadra_id": 1},
    ])
    t = MT.tiri(ev)
    assert len(t) == 5
    assert list(t["zona_tiro"]) == ["ferro", "ferro", "angolo", "tre", "media"]
    assert abs(t["X"].iloc[0] - t["X"].iloc[1]) < 1e-9          # i due appoggi nella stessa metà campo
    z = MT.per_zona(t, t).set_index("zona")
    assert z.loc["ferro", "tiri"] == 2 and z.loc["ferro", "pct"] == 50
    assert z.loc["angolo", "ppt"] == 3 and z.loc["ferro", "diff_ppt"] == 0
    assert MT.tiri(pd.DataFrame({"tipo": ["tiro2_fatto"]})).empty   # senza coordinate (LNP): niente mappa


def test_mappa_tiro_fasce():
    import numpy as np
    import pandas as pd

    from basket import mappa_tiro as MT
    # X dalla linea di fondo, Y dalla laterale (metri); canestro a (1,575; 7,5)
    X = np.array([1.6, 4.5, 7.0, 5.5, 2.0, 5.5, 1.0, 1.0, 9.0, 7.0, 7.0])
    Y = np.array([7.5, 7.5, 7.5, 4.0, 3.5, 11.0, 0.4, 14.6, 7.5, 1.5, 13.5])
    da3 = np.array([False] * 6 + [True] * 5)
    assert list(MT._fascia(X, Y, da3)) == ["ferro", "area", "media_c", "media_sx", "media_fsx", "media_dx",
                                           "angolo_sx", "angolo_dx", "tre_c", "tre_sx", "tre_dx"]
    t = pd.DataFrame({"fascia": ["ferro", "ferro", "tre_c"], "segnato": [True, False, True]})
    f = MT.per_fascia(t, t).set_index("fascia")
    assert f.loc["ferro", "tiri"] == 2 and f.loc["ferro", "pct"] == 50 and f.loc["ferro", "diff_pct"] == 0
    assert round(f.loc["tre_c", "quota"]) == 33 and f.loc["area", "tiri"] == 0
    assert MT.classe(8) == 4 and MT.classe(-3) == 1 and MT.classe(1) == 2 and MT.classe(-8, meglio_alto=False) == 4
    assert len(MT.FASCE) == len(MT.POS_FASCE) == 12
