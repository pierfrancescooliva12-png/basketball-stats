"""Argentina (basket.argentina): calendario e partita dalle pagine di laliganacional.com.ar."""
import html
import json

from basket import argentina as A
from basket import config
from basket import genius as G


def _riga(id_c, casa, id_o, osp, punti, data, token="v2abc=="):
    def sq(i, n):
        return (f'<a class="equipo" href="/laliga/equipo/1/{i}/x/inicio" title="{n}">'
                f'<img class="escudo" src="/escudos/1/{i}" alt="{n}" /></a>'
                f'<a class="equipo" href="/laliga/equipo/1/{i}/x/inicio"><strong class="nombre-equipo">{n}</strong></a>')
    return (f'<tr class="fila-tabla-calendarios datos-estadisticos"><td>{sq(id_c, casa)}</td>'
            f'<td class="resultados"><strong>{punti[0]}</strong></td><td class="resultados"><strong>{punti[1]}</strong></td>'
            f'<td>{sq(id_o, osp)}</td><td class="fecha-campo"><strong>{data}</strong><small>X</small></td>'
            f'<td><a class="btn-estadisticas" href="/laliga/partido/{token}/a-vs-b">s</a></td></tr>')


def test_calendario_con_codici_stabili():
    pagina = "<table><tr><th>Local</th></tr>" + "".join((
        _riga(10, "LAN&#xDA;S", 20, "GIMNASIA (CR)", (74, 92), "28/09/2026 22:05", "v2uno=="),
        _riga(20, "GIMNASIA (CR)", 10, "LAN&#xDA;S", (0, 0), "02/02/2027 21:00", "v2due=="),
        _riga(10, "LAN&#xDA;S", 20, "GIMNASIA (CR)", (0, 0), "03/03/2027 21:00", "v2tre=="))) + "</table>"
    cal = A.calendario_da_pagina(pagina, "arg", "x2627")
    assert [g["genius_id"] for g in cal] == ["10-20-1", "20-10-1", "10-20-2"]   # non dal link, che cambia
    a = cal[0]
    assert (a["squadra_casa"], a["squadra_ospite"]) == ("Lanús", "Gimnasia (CR)")
    assert (a["data"], a["ora"], a["stato"], a["punti_casa"], a["punti_ospite"]) == ("2026-09-28", "22:05", "finished", 74, 92)
    assert cal[1]["stato"] == "ready" and cal[1]["punti_casa"] is None
    # femminile: stessa pagina, squadre con codici distinti da quelle maschili omonime
    f = A.calendario_da_pagina(pagina, "argf", "x2627")[0]
    assert f["lega"] == "argf" and f["squadra_casa_id"] != a["squadra_casa_id"]

    assert [g["giornata"] for g in cal] == [1, 2, 3]
    assert a["url"].endswith("/laliga/partido/v2uno==/a-vs-b")
    assert a["loghi"][G.squadra_id("arg", "Lanús")].endswith("/escudos/1/10")
    assert A._periodo("x2627") == ("2026-08-01", "2027-07-31")


def test_sezioni_e_schede():
    assert A.SEZIONI == {"arg": "laliga", "arg2": "laligaargentina", "argf": "lfb"}
    from basket import config
    assert config.famiglia("arg2") == "arg" and config.CAMPIONATI_GENIUS["argf"].get("femminile")
    assert "argf" in config.FEMMINILI and "arg2" not in config.FEMMINILI


def _giocatore(id_eq, id_g, dorsale, nome, punti, quintetto):
    o = {"IdJugador": id_g, "IdEquipo": id_eq, "Dorsal": str(dorsale), "NombreCompleto": nome, "Puntos": punti,
         "TirosDos": {"Aciertos": punti // 2, "Totales": punti // 2}, "TirosTres": {"Aciertos": 0, "Totales": 0},
         "TirosLibres": {"Aciertos": 0, "Totales": 0}, "TiempoJuego": "20:00", "CincoInicial": quintetto}
    return f'<tr onclick="EstadisticasComponente({html.escape(json.dumps(o))}, \'1\')"><td>x</td></tr>'


def _azione(classi, testo):
    return f'<li class="accion {classi}"><div class="informacion"><strong class="titulo">{testo}</strong></div></li>'


def test_partita_nel_formato_fiba():
    giocatori = "".join([_giocatore(1, 100 + i, i, f"CASA{i}, NOME", 2 if i == 1 else 0, i <= 5) for i in range(1, 7)]
                        + [_giocatore(2, 200 + i, i, f"OSPITE{i}, NOME", 0, i <= 5) for i in range(1, 6)])
    azioni = [  # in ordine di tempo; la pagina li mostra dal fondo
        _azione("INICIO-PARTIDO accion-0", "INICIO-PARTIDO 21:00:46 h."),
        *[_azione("local CAMBIO-JUGADOR-ENTRA accion-1", f"CAMBIO #{d} X Cuarto 1 - 00:10:00") for d in range(1, 6)],
        _azione("INICIO-PERIODO accion-2", "INICIO-PERIODO 1 21:00:46 h."),
        _azione("local CANASTA-2P accion-3", "CANASTA-2P CASA1, NOME #1 - Cuarto 1 - 00:09:54 | 2 - 0"),
        _azione("visitante FALTA-COMETIDA accion-4", "FALTA-COMETIDA OSPITE2, NOME #2 - Cuarto 1 - 00:09:54"),
        _azione("local 1-TIRO-LIBRE accion-5", "1-TIRO-LIBRE #1 CASA1, NOME Cuarto 1 - 00:09:54"),
        _azione("local TIRO1-FALLADO accion-6", "TIRO1-FALLADO CASA1, NOME #1 - Cuarto 1 - 00:09:54"),
        _azione("visitante REBOTE-DEFENSIVO accion-7", "REBOTE-DEFENSIVO #-1 - Cuarto 1 - 00:09:50"),
        _azione("FINAL-PERIODO accion-8", "FINAL-PERIODO 1 21:20:00 h."),
        # secondo periodo: entrano i cinque che iniziano (il 6 al posto del 5), nessuno «esce»
        *[_azione("local CAMBIO-JUGADOR-ENTRA accion-9", f"CAMBIO #{d} X Cuarto 2 - 00:10:00") for d in (1, 2, 3, 4, 6)],
        _azione("INICIO-PERIODO accion-10", "INICIO-PERIODO 2 21:22:00 h."),
        _azione("local TIRO3-FALLADO accion-11", "TIRO3-FALLADO CASA6, NOME #6 - Cuarto 2 - 00:09:00"),
        _azione("FINAL-PERIODO accion-12", "FINAL-PERIODO 4 22:44:39 h."),
        _azione("FINAL-PARTIDO accion-13", "FINAL-PARTIDO 4 22:44:39 h."),
    ]
    tiri = [{"local": True, "accion_tipo": "CANASTA-2P", "posicion_x": "10.5%", "posicion_y": "50.0%"},
            {"local": True, "accion_tipo": "TIRO3-FALLADO", "posicion_x": "30.0%", "posicion_y": "8.0%"}]
    pagina = (f"<table>{giocatori}</table><ul>{''.join(reversed(azioni))}</ul>"
              f"<script>tiros = {json.dumps(tiri[::-1])};</script>")
    g = G.partita("arg", "arg", "x2627", "1-2-1", 1, None, None, "Casa", "Ospite")
    g["arg_casa"], g["arg_ospite"] = 1, 2
    f = A.fiba(pagina, g)
    casa, osp = f["tm"]["1"], f["tm"]["2"]
    assert casa["pl"]["101"]["familyName"] == "Casa1" and casa["pl"]["101"]["starter"] == 1
    assert casa["pl"]["106"]["starter"] == 0 and casa["score"] == 2 and osp["score"] == 0
    assert casa["p1_score"] == 2 and osp["tot_sReboundsTeamDefensive"] == 1
    assert [(s["x"], s["y"]) for s in casa["shot"]] == [A._sul_campo("10.5%", "50.0%"), A._sul_campo("30.0%", "8.0%")]
    pbp = f["pbp"]
    tiro = next(e for e in pbp if e["actionType"] == "2pt")
    assert casa["shot"][0]["actionNumber"] == tiro["actionNumber"] and tiro["pno"] == 101 and tiro["gt"] == "09:54"
    assert next(e for e in pbp if e["actionType"] == "foul")["qualifier"] == ["shooting"]      # and-one
    # all'inizio del secondo periodo esce chi non è tra i cinque
    uscite = [e for e in pbp if e["subType"] == "out"]
    assert [(e["pno"], e["period"]) for e in uscite] == [(105, 2)]
    assert pbp[-1]["actionType"] == "game" and pbp[-1]["period"] == 4 and G.finita(f)


def test_argentina_registrata_senza_azioni_nel_dettaglio():
    assert config.CAMPIONATI["arg"] == "Liga Nacional (Argentina)" and config.famiglia("arg") == "arg"
    assert "arg" not in config.CRONACA_DETTAGLIATA and "plk" in config.CRONACA_DETTAGLIATA
    G._carica_leghe()
    assert "arg" in G.CALENDARI and "arg" in G.SCARICATORI


def test_coordinate_del_disegno_sul_campo():
    # il sito disegna il campo con un bordo: gli angoli del campo diventano 0 e 100
    assert A._sul_campo("4.397%", "7.621%") == (0.0, 0.0)
    assert A._sul_campo("95.603%", "92.708%") == (100.0, 100.0)
    x, y = A._sul_campo("50%", "50%")
    assert abs(x - 50) < 0.1 and abs(y - 50) < 0.5
