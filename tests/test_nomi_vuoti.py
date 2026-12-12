"""Giocatori senza nome nel tabellino LNP: i report non devono andare in errore."""
import copy
from pathlib import Path

from basket import db, pbp
from basket.contesto import Contesto
from basket.scraper import parse_boxscore

FIX = Path(__file__).parent / "fixtures"


def _partita(conn, box):
    game = dict(gameid="ita2_412", campionato="ita2", stagione="x2627", giornata=2,  # noqa: C408
                data="2026-10-03", ora="20:30", squadra_casa_id=10050,
                squadra_casa="Unieuro Forlì", squadra_ospite_id=100118,
                squadra_ospite="Sella Cento", punti_casa=80, punti_ospite=73,
                palazzetto="Unieuro Arena", stato="finished")
    db.upsert_campionato(conn, "ita2", "x2627", "Serie A2")
    db.save_calendario(conn, [game])
    db.save_partita(conn, game, box, "url")


def test_cognome_e_quintetto():
    assert pbp.cognome("Mario Rossi") == "Rossi"
    assert pbp.cognome("", "A1") == "A1"
    assert pbp.cognome(None) == "?"
    assert pbp.cognome("N. 18") == "N. 18"
    nomi = {"A1": "Mario Rossi", "A2": "", "A3": "N. 7"}
    assert pbp.name_lineup("A1,A2,A3,A4", nomi) == "Rossi · A2 · N. 7 · A4"


def test_nome_vuoto_non_cancella_e_ha_la_maglia(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    box = parse_boxscore((FIX / "boxscore_ita2_412.html").read_text(encoding="utf-8"))
    _partita(conn, box)
    g = box["casa"]["giocatori"][0]
    nome = g["nome"]
    # un tabellino successivo senza nome non cancella quello già salvato
    vuoto = copy.deepcopy(box)
    vuoto["casa"]["giocatori"][0]["nome"] = ""
    _partita(conn, vuoto)
    nomi = Contesto(conn, "x2627", "ita2").nomi_giocatori
    assert nomi[g["giocatore_id"]] == nome
    # se il nome non è mai arrivato, il contesto usa la maglia
    conn.execute("UPDATE giocatori SET nome = '' WHERE giocatore_id = ?", (g["giocatore_id"],))
    nomi = Contesto(conn, "x2627", "ita2").nomi_giocatori
    assert nomi[g["giocatore_id"]] == f"N. {g['numero']}"
