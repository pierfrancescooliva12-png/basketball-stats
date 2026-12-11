"""Giappone (basket.giappone): calendario e partita dalle pagine di bleague.jp nel formato FIBA."""
import json

from basket import config
from basket import genius as G
from basket import giappone as J


def _voce(gid, casa, osp, punti=("70", "83"), stato="FINAL"):
    return (f'<li class="list-item" id="{gid}"><div class="inner"><a class="data-game" href="/game_detail/?ScheduleKey={gid}">'
            f'<div class="game "><span class="team home"><span class="team-logo"><img src="/files/user/common/img/logo/2026/s/ac.png"'
            f' alt="{casa}"></span><span class="team-name">{casa}</span></span><span class="point font-blg">'
            f'<span class="number home-score gr"><span>{punti[0]}</span></span><span class="hifun"></span>'
            f'<span class="number away-score "><span>{punti[1]}</span></span></span><span class="team away">'
            f'<span class="team-name">{osp}</span><span class="team-logo"><img src="https://x.jp/logo/2026/s/se.png"></span>'
            f'</span></div><div class="info"><div class="info-arena"><span class="setu-none"></span><span>千葉県 | ちばアリ</span>'
            f'<span>19:05</span></div><div class="info-scorestate"><span>{stato}</span></div></div></a></div></li>')


def test_calendario():
    pagina = ('<a data-day="04"></a><a data-day="11"></a><a data-day="04"></a>'
              '<ul class="round-list" id="schedule-b1">' + _voce("506633", "A千葉", "仙台")
              + _voce("506634", "琉球", "A東京", ("", ""), "")
              + _voce("506592", "信州", "茨城", ("20", "0"), "").replace("</a>", "<span>不戦勝／不戦敗</span></a>")
              + "</ul>"
              '<ul class="round-list" id="schedule-b2">' + _voce("507188", "福島", "愛媛")
              + _voce("507999", "B.BLACK", "B.WHITE") + "</ul>")
    assert J.giorni_del_mese(pagina) == ["04", "11"]
    a, b, c = J.calendario_da_pagina(pagina, "bleague", "x2627", "2026-12-11")
    assert c["stato"] == "cancelled"
    assert (a["genius_id"], a["data"], a["ora"], a["squadra_casa"], a["squadra_ospite"]) == \
        ("506633", "2026-12-11", "19:05", "Altiri Chiba", "Sendai 89ers")
    assert (a["stato"], a["punti_casa"], a["punti_ospite"], a["giornata"]) == ("finished", 70, 83, 15)
    assert a["loghi"][G.squadra_id("bleague", "Altiri Chiba")] == "https://www.bleague.jp/files/user/common/img/logo/2026/s/ac.png"
    assert (b["squadra_casa"], b["squadra_ospite"], b["stato"], b["punti_casa"]) == \
        ("Ryukyu Golden Kings", "Alvark Tokyo", "ready", None)
    # B.ONE: stessa pagina, lista della seconda divisione (senza l'All-Star)
    (d,) = J.calendario_da_pagina(pagina, "bone", "x2627", "2026-12-11")
    assert (d["genius_id"], d["campionato"], d["squadra_casa"], d["squadra_ospite"]) == \
        ("507188", "bone", "Fukushima Firebonds", "Ehime Orange Vikings")


def _box(squadra, base):
    righe = []
    for i in range(5):
        r = {"PlayerID": str(base + i), "PlayerNo": str(i), "PlayerNameE": f"Nome Cognome{i}", "StartingFlg": 1,
             "PlayTime": "20:00", "PeriodCategory": 18, "Point": 0}
        righe += [r, r | {"PeriodCategory": 1}]
    righe[0] |= {"PlayerNameE": "Troy Murphy Jr.", "Point": 3, "PT3M": 1, "PT3A": 1}
    return righe


def _azione(no, cd, ha=None, pid=None, testo="", tempo="10:00", punteggio="", x=None, y=None, periodo=1):
    return {"No": no, "ActionCD1": cd, "HomeAway": ha, "PlayerID1": pid, "PlayText": testo, "RestTime": tempo,
            "Score": punteggio, "Period": periodo, "X": x, "Y": y}


def test_fiba():
    dati = {"Game": {"GameEndedFlg": True, "HomeTeamScore": 3, "AwayTeamScore": 2, "HomeTeamScore01": 3,
                     "AwayTeamScore01": 2},
            "HomeBoxscores": _box("casa", 100), "AwayBoxscores": _box("osp", 200),
            "PlayByPlays": [
                _azione(1, 80), _azione(2, 86, 1, "100"), _azione(3, 82),
                _azione(4, 1, 1, "100", "#0 X 3Pシュート○  ジャンプショット  ファストブレイク", "9:20", "3-0", 80.0, 30.0),
                _azione(5, 12, 1, "101", "#1 Y アシスト", "9:20"),
                _azione(6, 6, 2, "200", "#0 Z 2Pシュートインサイドペイント×  レイアップ", "9:00", "", 10.0, 50.0),
                _azione(7, 9, 1, "102", "ディフェンスリバウンド", "8:58"),
                _azione(8, 23, 1, "103", "オフェンスファウル", "8:40"),
                _azione(9, 13, 1, "103", "ターンオーバー", "8:40"),
                _azione(10, 22, 1, "104", "パーソナルファウル   フリースローオンファウル2  シュートファウル", "8:00"),
                _azione(11, 15, 2, "200", "ファウルドローン", "8:00"),
                _azione(12, 87, 1, "104", "プレイヤーアウト", "8:00"),
                _azione(13, 4, 2, "200", "2Pシュートインサイドペイント○  ダンク", "7:50", "3-2", 8.0, 50.0),
                _azione(14, 17, 1, None, "チームターンオーバー (1本)  24秒", "7:00"),
                _azione(15, 88, 2, None, "タイムアウト", "6:00"),
                _azione(16, 83, tempo="0:00"), _azione(17, 81, tempo="0:00"),
            ]}
    g = G.partita("bleague", "bleague", "x2627", "506500", 8, "2026-10-24", "15:05", "Akita", "Yokohama")
    f = J.fiba(json.loads(json.dumps(dati)), g)
    assert (f["tm"]["1"]["score"], f["tm"]["2"]["score"], f["tm"]["1"]["p1_score"]) == (3, 2, 3)
    pl = f["tm"]["1"]["pl"]["100"]
    assert (pl["firstName"], pl["familyName"], pl["starter"], pl["sThreePointersMade"]) == ("Troy", "Murphy Jr.", 1, 1)
    az = [(e["actionType"], e["subType"], e["tno"], e["gt"]) for e in f["pbp"]]
    assert az[:2] == [("game", "start", 0, "10:00"), ("period", "start", 0, "10:00")]   # quintetto iniziale escluso
    tiro = next(e for e in f["pbp"] if e["actionType"] == "3pt")
    assert (tiro["subType"], tiro["qualifier"], tiro["success"], tiro["s1"]) == ("jumpshot", ["fastbreak"], 1, 3)
    assert f["tm"]["1"]["shot"] == [{"actionNumber": tiro["actionNumber"], "x": 20.0, "y": 70.0}]
    assert ("2pt", "layup", 2, "09:00") in az and ("2pt", "dunk", 2, "07:50") in az
    assert ("foul", "offensive", 1, "08:40") in az and ("turnover", "offensive", 1, "08:40") in az
    fallo = next(e for e in f["pbp"] if e["subType"] == "personal")
    assert fallo["qualifier"] == ["shooting"]
    assert ("foulon", "", 2, "08:00") in az and ("substitution", "out", 1, "08:00") in az
    assert ("turnover", "shotclock", 1, "07:00") in az and f["tm"]["1"]["tot_sTurnoversTeam"] == 1
    assert az[-2:] == [("period", "end", 0, "00:00"), ("game", "end", 0, "00:00")]
    assert G.finita(f)
    box = G.tabellino(f, "bleague", ("Akita", "Yokohama"))
    assert box["casa"]["totali"]["punti"] == 3


def test_dati_partita():
    oggetto = {"Game": {"GameEndedFlg": True}, "PlayByPlays": [{"No": 1}]}
    pagina = f'<script>_contexts_s3id.data = {json.dumps(oggetto)};\n</script>'
    assert J.dati_partita(pagina) == oggetto
    assert J.dati_partita("<html></html>") is None


def test_registrazione():
    G._carica_leghe()
    assert "bleague" in G.CALENDARI and "bleague" in G.SCARICATORI
    assert config.CAMPIONATI_GENIUS["bleague"]["calendario"] == "bleague"
    assert config.CAMPIONATI_GENIUS["bone"]["calendario"] == "bleague" and config.famiglia("bone") == "bleague"
