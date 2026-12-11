"""Inghilterra, Super League Basketball (basket.inghilterra): calendario dalle pagine Genius «hosted»."""
from datetime import date

import requests

from basket import config, inghilterra
from basket import genius as G

H = "https://hosted.dcd.shared.geniussports.com/SLB/en/competition/49597"


def _partita(gid, stato, casa, osp, quando, pc="", po=""):
    return (f'<div class="match-wrap {stato}" id = "extfix_{gid}"><div class="match-details-wrap">'
            f'<div class="match-time"><h6>Date / Time: </h6><span>{quando}</span></div>'
            f'<div class="match-venue"><a href="{H}/venue/1?" class="venuename">Arena &amp; Co</a></div></div>'
            f'<div class="home-team"><div class="home-team-logo team-logo"><a href="#"><img src = "https://img/{gid}h.png" alt="{casa}"></a></div>'
            f'<div class="team-name"><a><span class="team-name-full">{casa}</span></a></div>'
            f'<div class="team-score homescore">\n<div class="fake-cell">{pc}</div></div></div>'
            f'<div class="away-team"><div class="away-team-logo team-logo"><a href="#"><img src = "https://img/{gid}a.png" alt="{osp}"></a></div>'
            f'<div class="team-name"><a><span class="team-name-full">{osp}</span></a></div>'
            f'<div class="team-score awayscore">\n<div class="fake-cell">{po}</div></div></div>'
            f'<a href="{H}/match/{gid}/boxscore?">x</a></div>')


PAGINA = (_partita(10, "STATUS_COMPLETE", "Bristol Flyers", "London Lions", "Sep 18, 2026, 7:30 PM", "78", "80")
          + _partita(11, "STATUS_SCHEDULED", "Leicester Riders", "Caledonia Gladiators", "Dec 11, 2026, 7:00 PM"))


def test_giornate():
    t = "".join(f'<a href="{H}/schedule?phaseName=Regular season&amp;roundNumber={n}&amp;">' for n in (2, 10, 1, 2))
    assert inghilterra.giornate(t) == [1, 2, 10]


def test_calendario():
    a, b = inghilterra.calendario_da_pagina(PAGINA, "slb", "x2627", 3)
    assert (a["genius_id"], a["giornata"], a["data"], a["ora"]) == ("10", 3, "2026-09-18", "19:30")
    assert (a["squadra_casa"], a["squadra_ospite"], a["stato"]) == ("Bristol Flyers", "London Lions", "finished")
    assert (a["punti_casa"], a["punti_ospite"], a["palazzetto"]) == (78, 80, "Arena & Co")
    assert a["loghi"][G.squadra_id("slb", "London Lions")] == "https://img/10a.png"
    assert a["url"] == f"{H}/match/10/boxscore"
    assert (b["stato"], b["punti_casa"], b["data"], b["ora"]) == ("ready", None, "2026-12-11", "19:00")


def test_registrazione():
    G._carica_leghe()
    assert config.CAMPIONATI_GENIUS["slb"]["calendario"] == "slb"
    assert G.CALENDARI["slb"] is inghilterra.calendario


def test_partita_di_oggi_senza_file_non_e_un_errore(monkeypatch, tmp_path):
    """Il file FIBA di una partita di oggi non ancora finita risponde 403: si riprova domani."""
    from basket import db
    conn = db.connect(tmp_path / "t.sqlite")
    g = inghilterra.calendario_da_pagina(PAGINA, "slb", "x2627", 3)[1]

    def vietato(*a, **k):
        r = requests.Response()
        r.status_code = 403
        raise requests.HTTPError("403", response=r)

    monkeypatch.setattr(G, "importa_partita", vietato)
    s = G.aggiorna(conn, None, "slb", "x2627", [g], oggi=date(2026, 12, 11))
    assert (s["nuove"], s["errori"]) == (0, [])
