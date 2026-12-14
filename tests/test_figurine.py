"""Figurine dei giocatori: dati della carta e HTML."""

from types import SimpleNamespace as NS

import pandas as pd
import pytest

from basket import confronto as CF
from basket import figurine as FG
from basket import scheda_giocatori as SG


def _riga(gid, punti, rimb, ast, stp, t2m, t2a, t3m, t3a, **extra):
    return {"giocatore_id": gid, "stagione": "2025-26", "categoria": "Serie A", "partite": 10, "minuti": 250,
            "minuti_pg": 25.0, "punti_pg": punti, "rimb_tot_pg": rimb, "rimb_off_pg": rimb / 3, "assist_pg": ast,
            "recuperate_pg": 1.0, "stoppate_pg": stp, "t2m": t2m, "t2a": t2a, "t3m": t3m, "t3a": t3a,
            "t2_pct": 100 * t2m / t2a, "t3_pct": 100 * t3m / t3a if t3a else float("nan"), "tlm": 20, "tla": 30,
            "tl_pct": 66.7, **extra}


# un lungo come Nebo (nessuna tripla, 75% da 2, 1,8 stoppate) e altri dieci giocatori del campionato
HIST = pd.DataFrame([_riga(1, 11.0, 6.0, 0.8, 1.8, 60, 80, 0, 0)] +
                    [_riga(100 + i, 8.0 + i, 3.0 + i / 5, 2.0 + i / 3, 0.2, 40, 80, 10 + i, 30) for i in range(10)])


def _scheda(gid, stagione):
    if gid == 2:
        return None
    # la riga del confronto ha le percentuali «prudenti» (con zero triple: la media del campionato)
    riga = pd.Series({**HIST.iloc[0].to_dict(), "t3_pct": 36.0})
    dims = {"Realizzazione": 82.0, "Creazione": 30.0, "Tiro da fuori": float("nan"), "Rimbalzo": 95.0,
            "Difesa e attività": 60.0, "Impatto": 77.0}
    return {"riga": riga, "ruolo": "Lungo", "dimensioni": dims, "pool": 41, "scala": "A2",
            "pochi_dati": False}


def test_carte(monkeypatch):
    monkeypatch.setattr(SG, "schede", lambda ctx, sid, **k: [
        {"giocatore_id": 1, "nome": "Mario De Rossi", "maglia": "12", "ruolo": "Centro", "foto": None},
        {"giocatore_id": 2, "nome": "Senza Dati", "maglia": None, "ruolo": None, "foto": None}])
    monkeypatch.setattr(SG, "meta", lambda s: "#12 · Centro")
    monkeypatch.setattr(CF, "scheda", lambda hist, gid, stagione: _scheda(gid, stagione))
    carte = FG.carte(NS(stagione="2025-26"), HIST, 10)
    assert len(carte) == 1
    c = carte[0]
    assert (c["nome"], c["cognome"], c["sigla"], c["impatto"]) == ("Mario", "De Rossi", "LUNGO", 77.0)
    assert c["barre"]["Difesa"] == 60.0 and list(c["barre"])[0] == "Realizzazione"
    # spicca per rimbalzi, rimbalzi offensivi, stoppate e tiro da 2; mai la % da 3 senza triple
    assert [k for k, _ in c["numeri"]] == ["RIM", "RO", "STP", "2P%"]
    assert dict(c["numeri"])["2P%"] == "75,0" and "3P%" not in dict(c["numeri"])
    assert c["piede"] == "Confronto con 41 lunghi di A2 · 10 partite, 25,0 minuti"


def test_carta_html():
    pytest.importorskip("streamlit")
    from dashboard import figurine_ui as FU
    c = {"nome": "Mario", "cognome": "Rossi<", "maglia": "12", "sigla": "PLAY", "meta": "x", "foto": None,
         "impatto": 77.4, "barre": {"Realizzazione": 82.0, "Tiro da fuori": float("nan")},
         "numeri": [("PT", "14,2")], "piede": "p", "pochi_dati": True}
    h = FU.carta(c, "Luiss", 2)
    assert "<b>77</b>" in h and "Rossi&lt;" in h and "pochi dati" in h and "width:0%" in h
    assert 'class="sil"' in h and "animation-delay:0.12s" in h


def test_dividi_nome():
    assert FG.dividi_nome("Andrea De Nicolao") == ("Andrea", "De Nicolao")
    assert FG.dividi_nome("Niccolo De Vico") == ("Niccolo", "De Vico")
    assert FG.dividi_nome("Regimantas Miniotas") == ("Regimantas", "Miniotas")
    assert FG.dividi_nome("Nene") == ("", "Nene")


def test_locandina():
    pytest.importorskip("streamlit")
    from basket.brand import Tema
    from dashboard import locandina as LO
    assert LO.quando("2026-10-21", "20:30:00") == "Mercoledì 21 ottobre · ore 20:30"
    t = Tema(1, "A", "#101820", "#202830", "#ff7a1a", "#ffffff", "#f4f6fa", "data:image/png;base64,xx", True)
    h = LO.html("CMT Orange Tools Pesaro", "UEB Gesteco Cividale", t, None, "Prossima partita",
                ["5ª giornata", "", "PalaX"], prob=0.76)
    assert 'src="data:image/png;base64,xx"' in h and '<div class="ini">CIV</div>' in h
    assert "<span>PalaX</span>" in h and "<span></span>" not in h and "76%" in h and "24%" in h
    # stesso fondo per le due squadre (loghi mancanti): la seconda metà cambia colore
    col = LO._colori(None, None)
    assert col["c1"] != col["c2"]


def test_maiuscole():
    assert FG.maiuscole("Andrea De nicolao") == "Andrea De Nicolao"
    assert FG.maiuscole("Cheick yaya Sissoko") == "Cheick Yaya Sissoko"
    assert FG.maiuscole("Luca di Prima") == "Luca di Prima"


def test_nota_dei_calcoli_allineata_ai_pesi():
    """La nota «Come si calcolano i numeri delle figurine» riporta i pesi veri di confronto.DIMENSIONI."""
    from basket import confronto as CF
    from basket import figurine as FG
    testi = dict(FG.SPIEGA_BARRE)
    etichette = dict(FG.BARRE)
    for dim, voci in CF.DIMENSIONI.items():
        if dim == "Impatto":                  # nelle figurine l'On-Off non c'è: conta solo il Game Score
            assert "Game Score" in testi["Impatto (il numero grande)"]
            continue
        testo = testi[etichette[dim]]
        pesi = [f"{round(100 * p)}%" for _, _, p in voci]
        assert all(p in testo for p in pesi), (dim, pesi, testo)
    assert "15 per i tiri da 2 e da 3, 10 per i liberi" in FG.SPIEGA_PRUDENTI
    from basket import mercato
    assert {k: v[2] for k, v in mercato.PRUDENZA.items()} == {"t3_pct": 15, "t2_pct": 15, "tl_pct": 10}
