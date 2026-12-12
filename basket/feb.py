"""Spagna, campionati della federazione (FEB): Primera FEB, Segunda FEB (gironi Oeste ed Este), Liga
Femenina Endesa e LF Challenge.

Calendario: la pagina «calendario» di baloncestoenvivo.feb.es (una tabella per giornata, con il
risultato o il giorno della partita). Partita: il servizio LiveStats della FEB (intrafeb.feb.es), che
la pagina pubblica della partita interroga con il token che contiene; il token si prende dalla pagina
e non si scrive mai nei log. Tabellino e cronaca (con la posizione dei tiri) si convertono nel
formato del file FIBA, così passano per :mod:`basket.genius` e :mod:`basket.lbf` come le altre leghe.

La cronaca FEB non ha il tipo di tiro né il tipo di palla persa: i campionati sono «non dettagliati»,
ma con la mappa di tiro.
"""
from __future__ import annotations

import datetime as dt
import html
import logging
import re
import time

from . import config
from . import genius as G
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

LEGA = "feb"
LEGA_F = "febf"
# La Segunda FEB ha codici a parte: le seconde squadre giocano con lo stesso nome della prima
# (Movistar Estudiantes è sia in Primera FEB sia in Segunda FEB) e sono squadre diverse.
LEGHE = {"segundafeb_oeste": "feb2", "segundafeb_este": "feb2"}
SITO = "https://baloncestoenvivo.feb.es"
CALENDARIO = SITO + "/calendario.aspx?g={g}&t={anno}"
PAGINA = SITO + "/partido/{id}"
API = "https://intrafeb.feb.es/LiveStats.API/api/v1/{servizio}/{id}"
# codice del campionato nel sito della FEB
GRUPPI = {"primerafeb": 1, "lfendesa": 4, "lfchallenge": 67, "segundafeb_oeste": 2, "segundafeb_este": 2}
# campionati a più gironi: la lettera del girone nel menu «Liga Regular "A"» della pagina
GIRONI = {"segundafeb_oeste": "A", "segundafeb_este": "B"}
_MENU_GIRONI = "_ctl0:MainContentPlaceHolderMaster:gruposDropDownList"
_MENU_STAGIONI = "_ctl0:MainContentPlaceHolderMaster:temporadasDropDownList"

_PARTITA = re.compile(r"Partido\.aspx\?p=(\d+)'>([^<]*)<")
_GIORNATA = re.compile(r"Jornada\s+(\d+)\s+(\d\d)/(\d\d)/(\d{4})")
_SQUADRA = re.compile(r'Equipo\.aspx\?i=(\d+)">([^<]*)</a>')
_RISULTATO = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*$")
_TOKEN = re.compile(r'id="_ctl0_token"\s+value="([^"]+)"')
_NASCOSTO = re.compile(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"')
_OPZIONE = re.compile(r'<option(?P<sel>[^>]*)value="(?P<v>\d+)"[^>]*>(?P<nome>[^<]*)')
_SIGLE = re.compile(r"^(?:[A-ZÀ-Ý]\.)+$|^[B-DF-HJ-NP-TV-Z]{2,4}$")


def _n(v) -> int:
    m = re.match(r"\s*(-?\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else 0


def nome_squadra(nome: str) -> str:
    """«AZULMARINO MALLORCA PALMA» -> «Azulmarino Mallorca Palma» (sigle come «B.C.», «CB» restano)."""
    parole = []
    for p in str(nome or "").split():
        parole.append(p if _SIGLE.match(p) else p.capitalize() if p.isupper() else p)
    return " ".join(parole)


def _giocatore(nome: str) -> tuple[str, str]:
    """«M. BOTA GARCIA» -> («M.», «Bota Garcia»)."""
    pezzi = str(nome or "").split()
    if pezzi and re.fullmatch(r"[A-ZÀ-Ý]\.", pezzi[0]):
        return pezzi[0], " ".join(p.capitalize() for p in pezzi[1:])
    return "", " ".join(p.capitalize() for p in pezzi)


# ------------------------------------------------------------------ calendario

def calendario_da_pagina(html: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite dalla pagina del calendario: le giornate con la data e, per ogni partita, le
    squadre e il risultato (o il giorno, se non è ancora giocata)."""
    # le squadre femminili hanno spesso lo stesso nome di quelle maschili (Movistar Estudiantes)
    lega = LEGHE.get(campionato) or (
        LEGA_F if config.CAMPIONATI_GENIUS.get(campionato, {}).get("femminile") else LEGA)
    out = []
    pezzi = _GIORNATA.split(html)
    # [prima, n, gg, mm, aaaa, blocco, n, gg, mm, aaaa, blocco, ...]
    for i in range(1, len(pezzi) - 4, 5):
        giornata = int(pezzi[i])
        data = f"{pezzi[i + 3]}-{pezzi[i + 2]}-{pezzi[i + 1]}"
        for riga in re.split(r"<tr>", pezzi[i + 4])[1:]:
            sq = _SQUADRA.findall(riga)
            p = _PARTITA.search(riga)
            if len(sq) < 2 or not p:
                continue
            casa, osp = nome_squadra(sq[0][1]), nome_squadra(sq[1][1])
            ris = _RISULTATO.match(p.group(2))
            r = G.partita(lega, campionato, stagione, p.group(1), giornata, data, None, casa, osp,
                          stato="finished" if ris else "ready",
                          punti_casa=int(ris.group(1)) if ris else None,
                          punti_ospite=int(ris.group(2)) if ris else None,
                          loghi={G.squadra_id(lega, nome): f"https://imagenes.feb.es/Imagen.aspx?i={sid}&ti=1"
                                 for sid, nome in ((sq[0][0], casa), (sq[1][0], osp))})
            r["url"] = PAGINA.format(id=p.group(1))
            out.append(r)
    return out


def gironi_della_pagina(pagina: str) -> dict[str, tuple[str, bool]]:
    """I gironi del menu della pagina: {lettera: (valore dell'opzione, è quello mostrato)}.
    «Liga Regular "A"» -> «A»; le altre fasi (coppe, playoff) non hanno la lettera e restano fuori."""
    m = re.search(r'gruposDropDownList"[^>]*>(.*?)</select>', pagina, re.DOTALL)
    out = {}
    for o in _OPZIONE.finditer(m.group(1) if m else ""):
        nome = html.unescape(o.group("nome")).strip()
        lettera = re.fullmatch(r'Liga Regular\s+"([A-Z])"', nome, re.IGNORECASE)
        if lettera:
            out[lettera.group(1).upper()] = (o.group("v"), "selected" in o.group("sel"))
    return out


def modulo_girone(pagina: str, valore: str, anno: int) -> dict:
    """I campi da inviare per scegliere un girone nel menu della pagina (modulo ASP.NET)."""
    campi = {n: html.unescape(v) for n, v in _NASCOSTO.findall(pagina)}
    campi["__EVENTTARGET"] = _MENU_GIRONI.replace(":", "$")
    campi[_MENU_STAGIONI] = str(anno)
    campi[_MENU_GIRONI] = valore
    return campi


@G.calendario("feb")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    anno = 2000 + int(stagione[1:3])
    url = CALENDARIO.format(g=GRUPPI[scheda["codice"]], anno=anno)
    r = client.get(url)
    r.raise_for_status()
    pagina = r.content.decode("utf-8", "replace")
    lettera = GIRONI.get(scheda["codice"])
    if lettera:
        gironi = gironi_della_pagina(pagina)
        if lettera not in gironi:
            return []
        valore, mostrato = gironi[lettera]
        if not mostrato:                     # la pagina apre sul primo girone: l'altro si sceglie dal menu
            r = client.post_form(url, modulo_girone(pagina, valore, anno))
            r.raise_for_status()
            pagina = r.content.decode("utf-8", "replace")
            if not gironi_della_pagina(pagina).get(lettera, ("", False))[1]:
                raise RuntimeError(f"{scheda['codice']}: il sito non ha mostrato il girone {lettera}")
    return calendario_da_pagina(pagina, scheda["codice"], stagione)


# ------------------------------------------------------------------ partita -> formato FIBA

def _mmss(testo) -> int:
    m = re.match(r"\s*(\d+):(\d+)", str(testo or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _riga_giocatore(p: dict) -> dict:
    sec = _n(p.get("min"))
    nome, cognome = _giocatore(p.get("name"))
    out = {"firstName": nome, "familyName": cognome, "shirtNumber": str(p.get("no") or ""),
           "starter": int(_n(p.get("inn")) == 1), "sMinutes": f"{sec // 60}:{sec % 60:02d}",
           "sPoints": _n(p.get("pts")),
           "sTwoPointersMade": _n(p.get("p2m")), "sTwoPointersAttempted": _n(p.get("p2a")),
           "sThreePointersMade": _n(p.get("p3m")), "sThreePointersAttempted": _n(p.get("p3a")),
           "sFreeThrowsMade": _n(p.get("p1m")), "sFreeThrowsAttempted": _n(p.get("p1a")),
           "sReboundsOffensive": _n(p.get("ro")), "sReboundsDefensive": _n(p.get("rd")),
           "sReboundsTotal": _n(p.get("rt")), "sAssists": _n(p.get("assist")),
           "sSteals": _n(p.get("st")), "sBlocks": _n(p.get("bs")), "sBlocksReceived": _n(p.get("tc")),
           "sTurnovers": _n(p.get("to")), "sFoulsPersonal": _n(p.get("pf")), "sFoulsOn": _n(p.get("rf"))}
    if p.get("id"):
        out["assistId"] = G.giocatore_id(LEGA, "", f"#{p['id']}")      # codice della FEB: niente omonimi
        out["photoS"] = f"https://imagenes.feb.es/foto.aspx?c={p['id']}"
    return out


def fiba(box: dict, cronaca: list[dict], g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dal tabellino e dalla cronaca FEB."""
    squadre = (box.get("BOXSCORE") or {}).get("TEAM") or []
    tm, chi = {}, {}
    for k, t in zip(("1", "2"), squadre, strict=False):
        tm[k] = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [],
                 "score": _n((t.get("TOTAL") or {}).get("pts")), "tot_sReboundsTeamOffensive": 0,
                 "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
        chi[str((t.get("TOTAL") or {}).get("id"))] = k
        for p in t.get("PLAYER") or []:
            if p.get("id"):
                tm[k]["pl"][str(p["id"])] = _riga_giocatore(p)
    quarti = ((box.get("HEADER") or {}).get("QUARTERS") or {}).get("QUARTER") or []
    for q in quarti:
        if "1" in tm and "2" in tm:
            tm["1"][f"p{_n(q.get('n'))}_score"] = _n(q.get("scoreA"))
            tm["2"][f"p{_n(q.get('n'))}_score"] = _n(q.get("scoreB"))
    licenze = {str(e["idLicense"]): str(e["idPlayer"]) for e in cronaca if e.get("idLicense") and e.get("idPlayer")}
    pbp, punti, n = [], [0, 0], 0

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": f"{sec // 60:02d}:{sec % 60:02d}",
              "tno": int(k) if k else 0, "pno": _n(pno) if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        return ev

    iniziata, aperto = False, 0
    ultimo_errore = None                            # squadra dell'ultimo tiro sbagliato (per i rimbalzi)
    for e in sorted(cronaca, key=lambda x: _n(x.get("num"))):
        if e.get("deleted"):
            continue
        az, q, sec = e.get("action"), _n(e.get("quarter")) or 1, _mmss(e.get("time"))
        k = chi.get(str(e.get("idTeam"))) or {"1": "1", "2": "2"}.get(str(e.get("team") or ""))
        pid = str(e.get("idPlayer") or "")
        if az == "period":
            if str(e.get("text") or "").startswith("Comienzo"):
                if not iniziata:
                    iniziata = True
                    evento(q, sec, None, 0, "game", "start")
                evento(q, 600 if q <= 4 else 300, None, 0, "period", "start")
                aperto = q
            elif aperto:
                evento(aperto, 0, None, 0, "period", "end")
                aperto = 0
            continue
        if not k:
            continue
        if e.get("scoreA") not in (None, "") and e.get("scoreB") not in (None, ""):
            punti[:] = [_n(e["scoreA"]), _n(e["scoreB"])]               # il punteggio della lega
        if az == "subst":
            if pid:
                entra = "Entra" in str(e.get("text") or "")
                evento(q, sec, k, pid, "substitution", "in" if entra else "out")
        elif az == "shoot":
            ok, valore = _n(e.get("logParam4")) == 1, _n(e.get("logParam6"))
            ev = evento(q, sec, k, pid, "3pt" if valore == 3 else "2pt", "", ok)
            ultimo_errore = None if ok else k
            if e.get("Position") and "|" in e["Position"]:
                x, y = (float(v) for v in e["Position"].split("|")[:2])
                if x > 50:                                                # canestro a sinistra, come FIBA
                    x, y = 100 - x, 100 - y
                tm[k]["shot"].append({"actionNumber": ev["actionNumber"], "x": round(x, 2), "y": round(y, 2)})
        elif az == "fthrow":
            ok = _n(e.get("logParam4")) == 1
            evento(q, sec, k, pid, "freethrow", "", ok)
            ultimo_errore = None if ok else k
        elif az == "rebound":
            sub = "offensive" if ultimo_errore == k else "defensive"
            if pid:
                evento(q, sec, k, pid, "rebound", sub)
            else:
                evento(q, sec, k, 0, "rebound", sub)
                tm[k]["tot_sReboundsTeam" + sub.capitalize()] += 1
            ultimo_errore = None
        elif az == "assist" and pid:
            evento(q, sec, k, pid, "assist")
        elif az == "blockshot" and pid:
            evento(q, sec, k, pid, "block")
        elif az == "recovery" and pid:
            evento(q, sec, k, pid, "steal")
        elif az == "lose":
            if pid:
                evento(q, sec, k, pid, "turnover", "other")
            else:
                evento(q, sec, k, 0, "turnover", "other")
                tm[k]["tot_sTurnoversTeam"] += 1
        elif az == "foul" and pid:
            tipo = _n(e.get("logParam3"))
            evento(q, sec, k, pid, "foul", "offensive" if tipo == 8 else "personal")
            subito = licenze.get(str(e.get("logParam4") or ""))
            if subito:
                altro = "2" if k == "1" else "1"
                evento(q, sec, altro, subito, "foulon")
        elif az == "timeout":
            evento(q, sec, k, 0, "timeout", "full")
    _falli_sul_tiro(pbp)
    if pbp:
        ult = pbp[-1]
        qq = ult["period"] + (4 if ult["periodType"] == "OVERTIME" else 0)
        if not (ult["actionType"] == "period" and ult["subType"] == "end"):
            evento(qq, 0, None, 0, "period", "end")
        evento(qq, 0, None, 0, "game", "end")
    return {"tm": tm, "pbp": pbp}


# ------------------------------------------------------------------ scaricamento

_TOKEN_CACHE: dict = {}


def _token(client, gid) -> str | None:
    """Il token che la pagina pubblica della partita usa per il servizio LiveStats (riusato per
    qualche minuto; mai scritto nei log)."""
    if _TOKEN_CACHE.get("t") and time.monotonic() - _TOKEN_CACHE.get("quando", 0) < 600:
        return _TOKEN_CACHE["t"]
    r = client.get(PAGINA.format(id=gid))
    r.raise_for_status()
    m = _TOKEN.search(r.content.decode("utf-8", "replace"))
    if not m:
        return None
    _TOKEN_CACHE.update(t=m.group(1), quando=time.monotonic())
    return m.group(1)


def _servizio(client, gid, servizio: str) -> dict | None:
    for tentativo in range(2):
        tok = _token(client, gid)
        if not tok:
            return None
        r = client.get(API.format(servizio=servizio, id=gid),
                       headers={"Authorization": f"Bearer {tok}"})
        if r.status_code in (401, 403) and not tentativo:
            _TOKEN_CACHE.clear()                                        # token scaduto: se ne prende un altro
            continue
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()
    return None


def finita(box: dict) -> bool:
    h = (box or {}).get("HEADER") or {}
    return str(h.get("status")) == "3" or str(h.get("statusText") or "").upper() == "FINISHED"


@G.scaricatore("feb")
def scarica(client, g: dict) -> dict | None:
    box = _servizio(client, g["genius_id"], "BoxScore")
    if not box or not (box.get("BOXSCORE") or {}).get("TEAM"):
        if g.get("stato") != "finished":
            raise ValueError("partita non ancora finita")
        return None
    if not finita(box):
        raise ValueError("partita non ancora finita")
    fatti = _servizio(client, g["genius_id"], "KeyFacts") or {}
    cronaca = ((fatti.get("PLAYBYPLAY") or {}).get("LINES")) or []
    if not cronaca:
        return None
    return fiba(box, cronaca, g)


def data_partita(testo: str) -> str | None:
    """«09-12-2026 - 19:00» -> «2026-12-09» (data dell'intestazione del tabellino)."""
    m = re.match(r"(\d\d)-(\d\d)-(\d{4})", str(testo or ""))
    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat() if m else None
