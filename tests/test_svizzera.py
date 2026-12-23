"""Svizzera, SB League (basket.svizzera): calendario dal gestionale della federazione (Basketplan)."""
import pytest

from basket import config
from basket import genius as G
from basket import svizzera as S


def _riga(cod, casa, osp, quando="Sa 26.09.26 17:30", giorno="Day 1", punti=(73, 91), fiba=2909390):
    risultato = (f'<td class="txt8" align="right">{punti[0]}</td><td class="txt8" align="center">:</td>'
                 f'<td class="txt8" align="left">{punti[1]}</td>') if punti else \
        '<td class="txt8" colspan="3" align="center" nowrap="nowrap">nicht gespielt</td>'
    stat = (f'<a href="https://fibalivestats.dcd.shared.geniussports.com/u/SUI/{fiba}/" target="_blank">'
            '<img src="img/fiba.jpg"></a>') if fiba else ""
    return f"""<tr>
      <td class="txt8" nowrap="nowrap">{quando or "&nbsp;"}</td><td class="txt8"></td><td class="txt8">1</td>
      <td><a href="findMatchdaysById.do?leagueHoldingId=11321&amp;leaguedaysId=11656&amp;federationId=12"
             class="a_txt8"> {giorno} </a></td>
      <td class="txt8"><a href="showGameOverview.do?gameId={cod}" class="a_txt8">26-00816</a></td>
      <td class="txt8"><a href="/findLocationById.do?locationId=605" class="a_txt8">Sporthalle&nbsp;(Birsfelden)</a></td>
      <td class="txt8"><a href="/findTeamById.do?teamId=339" class="a_txt8">{casa}</a></td>
      <td class="txt8"><a href="/findTeamById.do?teamId=356" class="a_txt8">{osp}</a></td>
      <td>Arbitro Uno</td>{risultato}
      <td class="txt8" align="center">&nbsp;</td><td class="txt8" align="center">{stat}</td></tr>"""


def test_calendario():
    html = "<table><tr><th>Datum</th></tr>" + _riga(367239, "Starwings Basket", "A++ Massagno") + \
        _riga(367298, "Union Neuch&acirc;tel Basket", "BBC Monthey-Chablais", quando="", giorno="Day 12",
              punti=None, fiba=None) + "</table>"
    a, b = S.calendario_da_pagina(html, "suisbl", "x2627")
    assert (a["gameid"], a["genius_id"], a["org"]) == ("suisbl_367239", "2909390", "SUI")
    assert (a["data"], a["ora"], a["giornata"], a["stato"]) == ("2026-09-26", "17:30", 1, "finished")
    assert (a["squadra_casa"], a["punti_casa"], a["punti_ospite"], a["squadra_ospite"]) == \
        ("Starwings Basket", 73, 91, "A++ Massagno")
    assert a["palazzetto"] == "Sporthalle (Birsfelden)"
    # partita ancora da fissare: in calendario senza data, senza risultato e senza codice FIBA
    assert (b["gameid"], b["genius_id"], b["data"], b["ora"], b["stato"], b["punti_casa"]) == \
        ("suisbl_367298", None, None, None, "ready", None)
    assert (b["squadra_casa"], b["giornata"]) == ("Union Neuchâtel Basket", 12)


def test_il_codice_della_partita_non_cambia_quando_arrivano_le_statistiche():
    prima = S.calendario_da_pagina(_riga(1, "A", "B", punti=None, fiba=None), "suisbl", "x2627")[0]
    dopo = S.calendario_da_pagina(_riga(1, "A", "B"), "suisbl", "x2627")[0]
    assert prima["gameid"] == dopo["gameid"] and prima["genius_id"] is None and dopo["genius_id"] == "2909390"


def test_giornate_delle_fasi_successive_e_femminile_separato():
    (g,) = S.calendario_da_pagina(_riga(5, "GC Zürich", "BBC Nyon", giorno="Day 2"), "suisbl", "x2627", 27)
    assert g["giornata"] == 29
    (f,) = S.calendario_da_pagina(_riga(5, "GC Zürich", "BBC Nyon"), "suisblf", "x2627")
    assert f["lega"] == "suif" and f["squadra_casa_id"] != g["squadra_casa_id"]


def test_fasi_del_campionato():
    def riga(cod, nome, fase):
        return (f'<tr><td><a href="showLeagueSchedule.do?leagueHoldingId={cod}&amp;federationId=12">{nome}</a></td>'
                f"<td>{fase}</td><td>24.09.26</td><td>30.06.27</td><td>SBL</td></tr>")
    elenco = "<table>" + riga(11330, "Friendly Games SB League", "Friendly Game") + riga(11674, "SBL Cup", "SBL Cup Men") + \
        riga(11321, "SB League", "Preliminary phase") + riga(11322, "SB League Women", "Preliminary phase") + \
        riga(11900, "SB League", "Playoffs") + riga(11328, "NLB Men", "Preliminary phase") + "</table>"
    assert S.fasi(elenco, "suisbl") == [11321, 11900]
    assert S.fasi(elenco, "suisblf") == [11322]


def test_scarica_solo_le_partite_collegate_alle_statistiche():
    class Client:
        def get(self, url, **_):
            raise AssertionError("nessuna richiesta senza codice FIBA")
    g = S.calendario_da_pagina(_riga(1, "A", "B", punti=None, fiba=None), "suisbl", "x2627")[0]
    with pytest.raises(ValueError, match="non ancora finita"):      # rinviata: si salta senza avvisi
        S.scarica(Client(), g)
    g["stato"] = "finished"                                         # giocata senza statistiche: si riprova
    assert S.scarica(Client(), g) is None


def test_loghi_dal_file_fiba():
    g = S.calendario_da_pagina(_riga(1, "Starwings Basket", "A++ Massagno"), "suisbl", "x2627")[0]
    fiba = {"tm": {"1": {"logoS": {"url": "https://x/s.png"}, "logoT": {"url": "https://x/t.png"}, "logo": ""},
                   "2": {"logoT": {"url": "https://x/m.png"}}}}
    assert S.loghi(fiba, g) == {G.squadra_id("sui", "Starwings Basket"): "https://x/s.png",
                                G.squadra_id("sui", "A++ Massagno"): "https://x/m.png"}


def test_campionati_registrati():
    G._carica_leghe()
    for c in ("suisbl", "suisblf"):
        assert config.CAMPIONATI_GENIUS[c]["calendario"] == "sui"
    assert "sui" in G.CALENDARI and "sui" in G.SCARICATORI
    assert "suisblf" in config.FEMMINILI and "suisbl" not in config.FEMMINILI
