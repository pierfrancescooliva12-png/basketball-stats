"""Argentina, Liga Nacional de Básquetbol dal sito laliganacional.com.ar.

Il sito pubblica per ogni partita il tabellino (con i dati di ogni giocatore in JSON), la cronaca
azione per azione con i cambi e i tiri con la posizione sul campo (in percentuale, come FIBA
LiveStats). Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e
quintetti passano per :mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

La cronaca non dice il tipo di tiro, di palla persa e di fallo: il campionato non ha le analisi
«Le azioni nel dettaglio» (config: ``"dettagliata": False``).

Calendario: la pagina del calendario tra due date. L'indirizzo delle partite cambia a ogni
richiesta, quindi il codice della partita si ricava dalle squadre (casa, ospite e quante volte
si sono già incontrate così).
"""
from __future__ import annotations

import html as _html
import json
import logging
import re

from . import genius as G
from .lba import _cognome

log = logging.getLogger(__name__)

SITO = "https://www.laliganacional.com.ar"
LEGA = "arg"
# sezione del sito per campionato: Liga Nacional, Liga Argentina (seconda serie), Liga Femenina
SEZIONI = {"arg": "laliga", "arg2": "laligaargentina", "argf": "lfb"}
_DEC = json.JSONDecoder()


# ------------------------------------------------------------------ calendario

_RIGA = re.compile(r'<tr class="fila-tabla-calendarios[^"]*">(.*?)</tr>', re.DOTALL)
_SQUADRA = re.compile(r'href="/[a-z]+/equipo/\d+/(\d+)/[^"]*"[^>]*>\s*<strong class="nombre-equipo">([^<]*)</strong>')
_PUNTI = re.compile(r'<td class="resultados"><strong>(\d+)</strong></td>')
_DATA = re.compile(r'<strong>(\d{2})/(\d{2})/(\d{4}) (\d{2}:\d{2})</strong>')
_LINK = re.compile(r'href="(/[a-z]+/partido/[^"]+)"')
_SCUDO = re.compile(r'<img class="escudo" src="(/escudos/[^"]+)"')


def _periodo(stagione: str) -> tuple[str, str]:
    """Le date della stagione «x2627»: da agosto 2026 a luglio 2027."""
    a = 2000 + int(stagione[1:3])
    return f"{a}-08-01", f"{a + 1}-07-31"


def _nome_squadra(s: str) -> str:
    """«GIMNASIA (CR)» -> «Gimnasia (CR)»: maiuscole normali, sigle tra parentesi invariate."""
    t = _html.unescape(s).strip().title()
    return re.sub(r"\(([^)]*)\)", lambda m: f"({m.group(1).upper()})", t)


def calendario_da_pagina(testo: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite della pagina del calendario nel formato di :func:`genius.partita`."""
    lega = "argf" if campionato == "argf" else LEGA    # squadre femminili con lo stesso nome di quelle maschili
    righe = []
    for r in _RIGA.findall(testo):
        sq, punti, data, link = _SQUADRA.findall(r), _PUNTI.findall(r), _DATA.search(r), _LINK.search(r)
        if len(sq) < 2 or not data:
            continue
        g, m, a, ora = data.groups()
        righe.append({"casa": sq[0], "ospite": sq[1], "punti": [int(p) for p in punti[:2]],
                      "data": f"{a}-{m}-{g}", "ora": ora, "url": SITO + link.group(1) if link else None,
                      "scudi": _SCUDO.findall(r)})
    righe.sort(key=lambda x: (x["data"], x["ora"]))
    incontri: dict[tuple, int] = {}
    giocate: dict[str, int] = {}
    out = []
    for x in righe:
        (id_c, casa), (id_o, osp) = x["casa"], x["ospite"]
        casa, osp = _nome_squadra(casa), _nome_squadra(osp)
        n = incontri[(id_c, id_o)] = incontri.get((id_c, id_o), 0) + 1
        # giornata: la partita numero n della squadra di casa (il campionato non ha giornate)
        giornata = giocate[id_c] = giocate.get(id_c, 0) + 1
        giocate[id_o] = giocate.get(id_o, 0) + 1
        finita = len(x["punti"]) == 2 and sum(x["punti"]) > 0
        r = G.partita(lega, campionato, stagione, f"{id_c}-{id_o}-{n}", giornata, x["data"], x["ora"],
                      casa, osp, stato="finished" if finita else "ready",
                      punti_casa=x["punti"][0] if finita else None,
                      punti_ospite=x["punti"][1] if finita else None,
                      loghi={G.squadra_id(lega, nome): SITO + s
                             for nome, s in zip((casa, osp), x["scudi"][:2], strict=False)})
        r["url"] = x["url"]
        r["arg_casa"], r["arg_ospite"] = int(id_c), int(id_o)
        out.append(r)
    return out


@G.calendario("arg")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    dal, al = _periodo(stagione)
    sezione = SEZIONI.get(scheda["codice"], "laliga")
    r = client.get(f"{SITO}/{sezione}/fixture", params={"handler": "ProximosPartidos", "fechaInicio": dal,
                                                     "fechaFin": al})
    r.raise_for_status()
    return calendario_da_pagina(r.text, scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

def _giocatori(testo: str) -> list[dict]:
    """I dati dei giocatori del tabellino (un oggetto JSON per giocatore)."""
    out, visti = [], set()
    for m in re.finditer(r'EstadisticasComponente\(', testo):
        frammento = _html.unescape(testo[m.end():m.end() + 6000])
        try:
            o = _DEC.raw_decode(frammento)[0]
        except ValueError:
            continue
        chiave = (o.get("IdEquipo"), o.get("IdJugador"))
        if isinstance(o, dict) and o.get("IdJugador") and chiave not in visti:
            visti.add(chiave)
            out.append(o)
    return out


def _tiri(testo: str) -> list[dict]:
    i = testo.find("tiros = [")
    if i < 0:
        return []
    try:
        return _DEC.raw_decode(testo, i + len("tiros = "))[0]
    except ValueError:
        return []


# Il campo dei tiri è un disegno di 640x380 con un bordo: le percentuali del sito sono sull'intero
# disegno, quelle FIBA sul solo campo (28x15 m). Linee del campo nel disegno, in pixel.
_DISEGNO = (640.0, 380.0)
_CAMPO_X = (28.14, 611.86)
_CAMPO_Y = (28.96, 352.29)


def _sul_campo(x: str | float, y: str | float) -> tuple[float, float]:
    """Coordinate del sito (percentuali del disegno) -> percentuali del campo come FIBA."""
    px = float(str(x).rstrip("%")) / 100 * _DISEGNO[0]
    py = float(str(y).rstrip("%")) / 100 * _DISEGNO[1]
    fx = (px - _CAMPO_X[0]) / (_CAMPO_X[1] - _CAMPO_X[0]) * 100
    fy = (py - _CAMPO_Y[0]) / (_CAMPO_Y[1] - _CAMPO_Y[0]) * 100
    return round(min(max(fx, 0.0), 100.0), 2), round(min(max(fy, 0.0), 100.0), 2)


_AZIONE = re.compile(r'<li class="accion ([^"]*)">(.*?)</li>', re.DOTALL)
_DORSALE = re.compile(r"#(-?\d+)")
_QUARTO = re.compile(r"Cuarto (\d+) - (\d{2}):(\d{2}):(\d{2})")
_PUNTEGGIO = re.compile(r"\|\s*(\d+)\s*-\s*(\d+)")
_N_PERIODO = re.compile(r"(?:PERIODO|PARTIDO)\s+(\d+)(?![\d:])")      # non l'ora «21:00:46»

_SEMPLICI = {"REBOTE-OFENSIVO": ("rebound", "offensive"), "REBOTE-DEFENSIVO": ("rebound", "defensive"),
             "ASISTENCIA": ("assist", ""), "RECUPERACION": ("steal", ""), "TAPON-COMETIDO": ("block", ""),
             "PERDIDA": ("turnover", ""), "FALTA-RECIBIDA": ("foulon", ""),
             "FALTA-COMETIDA": ("foul", "personal"), "FALTA-TECNICA": ("foul", "technical"),
             "FALTA-ANTIDEPORTIVA": ("foul", "unsportsmanlike"),
             "FALTA-DESCALIFICANTE": ("foul", "disqualifying"),
             "TIEMPO-MUERTO-SOLICITADO": ("timeout", "full"),
             "CAMBIO-JUGADOR-ENTRA": ("substitution", "in"), "CAMBIO-JUGADOR-SALE": ("substitution", "out")}
_TIRI = {"CANASTA-1P": ("freethrow", True), "TIRO1-FALLADO": ("freethrow", False),
         "CANASTA-2P": ("2pt", True), "TIRO2-FALLADO": ("2pt", False),
         "CANASTA-3P": ("3pt", True), "TIRO3-FALLADO": ("3pt", False)}


def _azioni(testo: str) -> list[dict]:
    """La cronaca in ordine di tempo: lato (local/visitante/None), tipo, dorsale, periodo, orologio,
    punteggio (se l'azione lo cambia)."""
    out = []
    for classi, corpo in reversed(_AZIONE.findall(testo)):        # la pagina parte dalla fine
        c = classi.split()
        lato = c[0] if c and c[0] in ("local", "visitante") else None
        tipo = next((x for x in c if x not in ("accion", "local", "visitante") and not x.startswith("accion-")), "")
        t = _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", corpo)))
        q, d, p, np_ = _QUARTO.search(t), _DORSALE.search(t), _PUNTEGGIO.search(t), _N_PERIODO.search(t)
        out.append({"lato": lato, "tipo": tipo, "dorsale": d.group(1) if d else None,
                    "periodo": int(q.group(1)) if q else (int(np_.group(1)) if np_ else None),
                    "gt": f"{q.group(3)}:{q.group(4)}" if q else None,
                    "punti": (int(p.group(1)), int(p.group(2))) if p else None})
    return out


def _quintetti_di_periodo(azioni: list[dict]) -> dict[tuple[int, str], set]:
    """I cinque che iniziano ogni periodo: chi «entra» prima dell'inizio del periodo."""
    out: dict[tuple[int, str], set] = {}
    iniziati: set[int] = set()
    for a in azioni:
        if a["tipo"] == "INICIO-PERIODO" and a["periodo"]:
            iniziati.add(a["periodo"])
        elif a["tipo"] == "CAMBIO-JUGADOR-ENTRA" and a["periodo"] and a["periodo"] not in iniziati:
            out.setdefault((a["periodo"], a["lato"]), set()).add(a["dorsale"])
    return out


def fiba(testo: str, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp), dalla pagina della partita."""
    lati = {g["arg_casa"]: ("1", "local"), g["arg_ospite"]: ("2", "visitante")}
    tm, dorsali = {}, {}
    for eq, (k, lato) in lati.items():
        pl = {}
        for o in _giocatori(testo):
            if o.get("IdEquipo") != eq:
                continue
            cognome, _, nome = (o.get("NombreCompleto") or o.get("Nombre") or "").partition(",")
            t2, t3, tl = o.get("TirosDos") or {}, o.get("TirosTres") or {}, o.get("TirosLibres") or {}
            pl[str(o["IdJugador"])] = {
                "firstName": _cognome(nome), "familyName": _cognome(cognome), "shirtNumber": o.get("Dorsal"),
                "starter": int(bool(o.get("CincoInicial"))), "photoS": f"{SITO}/fotos/{o['IdJugador']}",
                "sMinutes": o.get("TiempoJuego") or "0:00", "sPoints": o.get("Puntos"),
                "sTwoPointersMade": t2.get("Aciertos"), "sTwoPointersAttempted": t2.get("Totales"),
                "sThreePointersMade": t3.get("Aciertos"), "sThreePointersAttempted": t3.get("Totales"),
                "sFreeThrowsMade": tl.get("Aciertos"), "sFreeThrowsAttempted": tl.get("Totales"),
                "sReboundsOffensive": o.get("ReboteOfensivo"), "sReboundsDefensive": o.get("ReboteDefensivo"),
                "sReboundsTotal": o.get("RebotesTotales"), "sAssists": o.get("Asistencias"),
                "sTurnovers": o.get("Perdidas"), "sSteals": o.get("Recuperaciones"),
                "sBlocks": o.get("TaponCometido"), "sBlocksReceived": o.get("TaponRecibido"),
                "sFoulsPersonal": o.get("FaltaCometida"), "sFoulsOn": o.get("FaltaRecibida")}
            dorsali[(lato, str(o.get("Dorsal")))] = int(o["IdJugador"])
        tm[k] = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": pl, "shot": [],
                 "score": g.get("punti_casa") if k == "1" else g.get("punti_ospite"),
                 "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
    tno = {"local": 1, "visitante": 2}
    azioni = _azioni(testo)
    cinque = _quintetti_di_periodo(azioni)
    in_campo = {lato: {str(p["shirtNumber"]) for p in tm[k]["pl"].values() if p["starter"]}
                for k, lato in (("1", "local"), ("2", "visitante"))}
    tiri = iter(_tiri(testo)[::-1])                 # come la cronaca, la lista parte dalla fine
    pbp, punti, n, cambiato = [], (0, 0), 0, set()
    fine_periodo: dict[int, tuple[int, int]] = {}

    def evento(a, tipo, sotto, lato, dorsale, **extra):
        nonlocal n
        n += 1
        per = a["periodo"] or 1
        pno = dorsali.get((lato, dorsale), 0) if lato else 0
        ev = {"actionNumber": n, "period": per if per <= 4 else per - 4,
              "periodType": "REGULAR" if per <= 4 else "OVERTIME", "gt": a["gt"] or "00:00",
              "tno": tno.get(lato, 0), "pno": pno, "actionType": tipo, "subType": sotto,
              "s1": punti[0], "s2": punti[1], "qualifier": [], **extra}
        pbp.append(ev)
        return ev

    ultimo = 1
    for a in azioni:
        tipo, lato = a["tipo"], a["lato"]
        a["periodo"] = ultimo = a["periodo"] or ultimo
        if a["punti"]:
            punti = a["punti"]
        if tipo == "CAMBIO-JUGADOR-ENTRA" and (a["periodo"], lato) in cinque and (a["periodo"], lato) not in cambiato:
            # inizio del periodo: escono quelli in campo che non sono tra i cinque che iniziano
            cambiato.add((a["periodo"], lato))
            for d in sorted(in_campo[lato] - cinque[(a["periodo"], lato)]):
                evento(a, "substitution", "out", lato, d)
            in_campo[lato] &= cinque[(a["periodo"], lato)]
        if tipo in _TIRI:
            az, ok = _TIRI[tipo]
            ev = evento(a, az, "", lato, a["dorsale"], success=int(ok))
            if az != "freethrow":
                s = next(tiri, None)
                k = "1" if lato == "local" else "2"
                if s and lato:
                    x, y = _sul_campo(s.get("posicion_x", "0"), s.get("posicion_y", "0"))
                    tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": x, "y": y})
        elif tipo in _SEMPLICI:
            az, sotto = _SEMPLICI[tipo]
            ev = evento(a, az, sotto, lato, a["dorsale"])
            if az == "substitution":
                (in_campo[lato].add if sotto == "in" else in_campo[lato].discard)(a["dorsale"])
            if lato and not ev["pno"]:                     # azioni di squadra (riga «Squadra»)
                k = "1" if lato == "local" else "2"
                if az == "rebound":
                    tm[k]["tot_sReboundsTeam" + ("Offensive" if sotto == "offensive" else "Defensive")] += 1
                elif az == "turnover":
                    tm[k]["tot_sTurnoversTeam"] += 1
        elif re.fullmatch(r"\d-TIROS?-LIBRES?", tipo):
            _fallo_sul_tiro(pbp, lato, int(tipo[0]))
        elif tipo in ("INICIO-PERIODO", "FINAL-PERIODO"):
            evento(a, "period", "start" if tipo.startswith("INICIO") else "end", None, None)
            if tipo == "FINAL-PERIODO" and a["periodo"]:
                fine_periodo[a["periodo"]] = punti
        elif tipo in ("INICIO-PARTIDO", "FINAL-PARTIDO"):
            evento(a, "game", "start" if tipo.startswith("INICIO") else "end", None, None)
    for k, tot in (("1", punti[0]), ("2", punti[1])):
        if tm[k]["score"] is None:
            tm[k]["score"] = tot
    prima = (0, 0)
    for per in sorted(fine_periodo):
        fine = fine_periodo[per]
        tm["1"][f"p{per}_score"], tm["2"][f"p{per}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    return {"tm": tm, "pbp": pbp}


def _fallo_sul_tiro(pbp: list[dict], lato: str | None, liberi: int) -> None:
    """«N tiri liberi» dopo un fallo: è sul tiro se i liberi sono 1 o 3, oppure se la squadra che
    commette il fallo non era ancora in bonus nel periodo (meno di 4 falli)."""
    tiratore = 1 if lato == "local" else 2
    for e in reversed(pbp[-6:]):
        if e["actionType"] == "foul" and e["subType"] == "personal" and e["tno"] and e["tno"] != tiratore:
            prima = sum(1 for f in pbp if f is not e and f["actionType"] == "foul" and f["tno"] == e["tno"]
                        and f["period"] == e["period"] and f["periodType"] == e["periodType"]
                        and f["actionNumber"] < e["actionNumber"])
            if liberi in (1, 3) or prima < 4:
                e["qualifier"] = ["shooting"]
            return


@G.scaricatore("arg")
def scarica(client, g: dict) -> dict | None:
    if not g.get("url"):
        return None
    r = client.get(g["url"])
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return fiba(r.text, g)
