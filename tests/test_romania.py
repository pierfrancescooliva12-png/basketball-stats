"""Romania, Liga Națională (basket.romania): calendario dalla pagina della federazione."""
import json

from basket import config
from basket import genius as G
from basket import romania as R


def _pagina(partite: list[dict]) -> str:
    dati = json.dumps({"competitionId": 50100, "matches": partite}, ensure_ascii=False)
    return "<script>self.__next_f.push([1," + json.dumps("77:" + dati) + "])</script>"


def _partita(pid, casa, osp, quando, stato="final", punti=(93, 82), giornata="10"):
    return {"id": pid, "state": stato, "startsAt": quando, "venue": "Arena", "roundCode": giornata,
            "home": {"teamId": 1, "name": casa, "logoUrl": "https://x/c.png",
                     "score": punti[0] if stato == "final" else None},
            "away": {"teamId": 2, "name": osp, "logoUrl": "https://x/o.png",
                     "score": punti[1] if stato == "final" else None},
            "liveStatsUrl": f"https://fibalivestats.dcd.shared.geniussports.com/u/FRB/{pid}/"}


def test_calendario():
    html = _pagina([
        _partita(2910819, "CS Dinamo Bucuresti", "CSM Targu Mures", "2026-12-11T18:00:00.000Z"),
        _partita(2910808, "CSM Galati", "CS Rapid Bucuresti", "2026-12-12T16:00:00.000Z", stato="scheduled"),
        {"id": 2910808, "home": "$L1", "away": "$L2"},          # riferimento incompleto: ignorato
    ])
    a, b = R.calendario_da_pagina(html, "lnbm", "x2627")
    assert (a["genius_id"], a["squadra_casa"], a["squadra_ospite"], a["giornata"]) == \
        ("2910819", "CS Dinamo Bucuresti", "CSM Targu Mures", 10)
    assert (a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == \
        ("2026-12-11", "20:00", "finished", 93, 82)
    assert a["org"] == "FRB"
    assert a["loghi"][G.squadra_id("rom", "CS Dinamo Bucuresti")] == "https://x/c.png"
    assert (b["stato"], b["punti_casa"], b["data"], b["ora"]) == ("ready", None, "2026-12-12", "18:00")


def test_femminile_separato():
    html = _pagina([_partita(1, "CS Rapid Bucuresti", "CSM Galati", "2026-10-03T09:00:00.000Z")])
    (m,) = R.calendario_da_pagina(html, "lnbm", "x2627")
    (f,) = R.calendario_da_pagina(html, "lnbf", "x2627")
    assert m["squadra_casa_id"] != f["squadra_casa_id"]


def test_campionati_registrati():
    for c in ("lnbm", "lnbf"):
        assert config.CAMPIONATI_GENIUS[c]["calendario"] == "rom"
    assert "lnbf" in config.FEMMINILI
    assert "lnbm" not in config.FEMMINILI
