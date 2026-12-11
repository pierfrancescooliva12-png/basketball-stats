"""Anagrafica dei giocatori (basket.update.update_players): solo i giocatori LNP."""
from basket import update


def test_anagrafica_solo_giocatori_lnp(monkeypatch):
    chiesti, salvati = [], {}
    monkeypatch.setattr(update.db, "players_without_info", lambda conn: ["A35XY", "GS00172C7C58", "LBF123", "D01AB"])
    monkeypatch.setattr(update, "fetch_player", lambda client, gid: chiesti.append(gid) or {"ruolo": "G"})
    monkeypatch.setattr(update.db, "save_player_info", lambda conn, gid, info: salvati.update({gid: info}))
    assert update.update_players(None, None, 10) == 2
    assert chiesti == ["A35XY", "D01AB"] and set(salvati) == {"A35XY", "D01AB"}
