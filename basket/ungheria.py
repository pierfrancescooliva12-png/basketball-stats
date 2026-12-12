"""Ungheria, NB I/A maschile e femminile, dal sito della federazione (MKOSZ, hunbasket.hu).

- Calendario: ``mkosz.hu/bajnoksag-musor/<stagione>/<campionato>/phase/0``, la stagione regolare
  intera in una pagina (squadre, data, ora, risultato, palazzetto). Non dice la giornata: è la
  settimana dalla prima partita, come per le leghe delle pagine «hosted».
- Partita: ``hunbasket.hu/merkozes/<stagione>/<campionato>/<codice>`` ha il tabellino completo dei
  giocatori (con i minuti arrotondati all'intero) e i punti di ogni quarto.
- Cronaca: ``hunbasket.hu/merkozes-esemenylista/…`` elenca le azioni con il tempo trascorso nel
  quarto, il punteggio, la squadra (dal logo) e il giocatore (dal codice della sua foto), compresi
  cambi e time-out. Non ha la posizione dei tiri né chi commette il fallo: la cronaca dice solo chi
  lo subisce, e il fallo si registra alla squadra avversaria senza giocatore (i falli di ogni
  giocatore restano quelli del tabellino). Alcune partite non hanno la cronaca: resta il tabellino.

Tutto si converte nel formato del file FIBA, così passa per :mod:`basket.genius` come le altre leghe.
"""
from __future__ import annotations

import html
import logging
import re
import unicodedata

from . import config
from . import genius as G
from .inghilterra import per_settimana
from .plk import _falli_sul_tiro

log = logging.getLogger(__name__)

CALENDARIO = "https://mkosz.hu/bajnoksag-musor/{stagione}/{nat}/phase/0"
PAGINA = "https://hunbasket.hu/merkozes/{stagione}/{nat}/{id}"
EVENTI = "https://hunbasket.hu/merkozes-esemenylista/{stagione}/{nat}/{id}"
LOGO = "https://hunbasketimg.webpont.com/art/logo/{stagione}-{cod}.gif"
FOTO = "https://15th.webpont.com/art/player/profile/{id}.png"
# codice del campionato nel sito della federazione
NAT = {"hunnb1": "hun", "hunnb1f": "whun"}
_TOLLERANZA_MIN = 1.5      # i minuti del tabellino sono arrotondati all'intero

_MESI = {"január": 1, "február": 2, "március": 3, "április": 4, "május": 5, "június": 6, "július": 7,
         "augusztus": 8, "szeptember": 9, "október": 10, "november": 11, "december": 12}
_DATA = re.compile(r"(\d{4})\.\s*([a-záéíóöőúüű]+)\s*(\d{1,2})\.", re.IGNORECASE)
_RIGA_CAL = re.compile(r"<tr>(.*?)</tr>", re.DOTALL)
_SQUADRA = re.compile(r'/csapat/[^/]+/[^/]+/(\d+)/[^"]*"\s+title="([^"]*)"')
_PARTITA = re.compile(r'/merkozes/[^/]+/[^/]+/(\w+_\d+)">\s*(\d+)\s*-\s*(\d+)')
_ORA = re.compile(r">\s*(\d{1,2}:\d{2})\s*<")
_PALAZZETTO = re.compile(r'non-breaking"\s+title="([^"]*)"')


def _lega(campionato: str) -> str:
    return "hunf" if config.CAMPIONATI_GENIUS.get(campionato, {}).get("femminile") else "hun"


def _testo(pezzo: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", pezzo))).strip()


def _n(v) -> int:
    m = re.match(r"\s*(-?\d+)", str(v if v is not None else ""))
    return int(m.group(1)) if m else 0


def data_ungherese(testo: str) -> str | None:
    """«2026. szeptember 25.» -> «2026-09-25»."""
    m = _DATA.search(str(testo or ""))
    mese = _MESI.get(m.group(2).lower()) if m else None
    return f"{m.group(1)}-{mese:02d}-{int(m.group(3)):02d}" if mese else None


# ------------------------------------------------------------------ calendario

def calendario_da_pagina(pagina: str, campionato: str, stagione: str) -> list[dict]:
    """Le partite dalla pagina del calendario: squadre, data, ora, risultato («0 - 0» se da giocare)."""
    lega, out = _lega(campionato), []
    for riga in _RIGA_CAL.findall(pagina):
        sq, p = _SQUADRA.findall(riga), _PARTITA.search(riga)
        if len(sq) < 2 or not p:
            continue
        casa, ospite = (html.unescape(n).strip() for _, n in sq[:2])
        pc, po = int(p.group(2)), int(p.group(3))
        giocata = (pc, po) != (0, 0)
        ora, luogo = _ORA.search(riga), _PALAZZETTO.search(riga)
        r = G.partita(lega, campionato, stagione, p.group(1), 0, data_ungherese(riga),
                      ora.group(1).zfill(5) if ora else None, casa, ospite,
                      stato="finished" if giocata else "ready",
                      punti_casa=pc if giocata else None, punti_ospite=po if giocata else None,
                      palazzetto=html.unescape(luogo.group(1)).strip() if luogo else None,
                      loghi={G.squadra_id(lega, nome): LOGO.format(stagione=stagione, cod=cod)
                             for cod, nome in ((sq[0][0], casa), (sq[1][0], ospite))})
        r["url"] = PAGINA.format(stagione=stagione, nat=NAT[campionato], id=p.group(1))
        out.append(r)
    return per_settimana(out)


@G.calendario("hun")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    r = client.get(CALENDARIO.format(stagione=stagione, nat=NAT[scheda["codice"]]))
    if r.status_code == 404:
        return []
    r.raise_for_status()
    return calendario_da_pagina(r.content.decode("utf-8", "replace"), scheda["codice"], stagione)


# ------------------------------------------------------------------ tabellino

_TABELLA = re.compile(r"<table.*?</table>", re.DOTALL)
_RIGA = re.compile(r"<tr[^>]*>(.*?)</tr>", re.DOTALL)
_CELLA = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.DOTALL)
_GIOCATORE = re.compile(r'/jatekos/[^/]+/[^/]+/(\w+)/')
_NOME = re.compile(r'player-name-span[^>]*>\s*([^<]*?)\s*</span>\s*<span>\s*([^<]*?)\s*</span>', re.DOTALL)
_LOGO_SQUADRA = re.compile(r"/art/logo/[^-\"]+-(\d+)\.gif")
_QUARTI = re.compile(r"\((\d+-\d+(?:\s*,\s*\d+-\d+)+)\)")
_COLONNE = 32


def _riga_giocatore(celle: list[str], riga: str, lega: str) -> tuple[str, dict] | None:
    cod = _GIOCATORE.search(riga)
    if not cod or len(celle) < _COLONNE:
        return None
    nome = _NOME.search(riga)
    cognome, proprio = (html.unescape(x).strip() for x in nome.groups()) if nome else (_testo(celle[1]), "")
    m2, a2, m3, a3 = _n(celle[5]), _n(celle[6]), _n(celle[11]), _n(celle[12])
    return cod.group(1), {
        "firstName": proprio, "familyName": cognome, "shirtNumber": _testo(celle[0]),
        "starter": int("*" in celle[2]), "sMinutes": f"{_n(celle[4])}:00", "sPoints": _n(celle[3]),
        "sTwoPointersMade": m2, "sTwoPointersAttempted": a2,
        "sThreePointersMade": m3, "sThreePointersAttempted": a3,
        "sFreeThrowsMade": _n(celle[14]), "sFreeThrowsAttempted": _n(celle[15]),
        "sReboundsDefensive": _n(celle[17]), "sReboundsOffensive": _n(celle[18]),
        "sReboundsTotal": _n(celle[19]), "sSteals": _n(celle[20]), "sTurnovers": _n(celle[21]),
        "sFoulsPersonal": _n(celle[22]), "sFoulsOn": _n(celle[23]), "sAssists": _n(celle[24]),
        "sBlocks": _n(celle[25]), "sBlocksReceived": _n(celle[26]),
        "assistId": G.giocatore_id(lega, "", f"#{cod.group(1)}"),      # codice della federazione: niente omonimi
        "photoS": FOTO.format(id=cod.group(1))}


def tabellino(pagina: str, g: dict) -> tuple[dict, dict, dict] | None:
    """(tm, codice della squadra -> lato, codice del giocatore -> (lato, numero)) dalla pagina della
    partita. None se il tabellino non c'è ancora."""
    tm, squadre, giocatori = {}, {}, {}
    tabelle = [t for t in _TABELLA.findall(pagina) if "/jatekos/" in t][:2]
    if len(tabelle) < 2:
        return None
    for k, tab in zip(("1", "2"), tabelle, strict=True):
        cod = _LOGO_SQUADRA.search(tab)
        if cod:
            squadre[cod.group(1)] = k
        t = {"name": g["squadra_casa"] if k == "1" else g["squadra_ospite"], "pl": {}, "shot": [], "score": 0,
             "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
        for riga in _RIGA.findall(tab):
            celle = _CELLA.findall(riga)
            if len(celle) < _COLONNE:
                continue
            p = _riga_giocatore(celle, riga, g["lega"])
            if p:
                n = len(t["pl"]) + 1
                t["pl"][str(n)] = p[1]
                giocatori[p[0]] = (k, n)
            elif _testo(celle[1]) == "Csapat":                         # azioni di squadra
                t["tot_sReboundsTeamDefensive"] = _n(celle[17])
                t["tot_sReboundsTeamOffensive"] = _n(celle[18])
                t["tot_sTurnoversTeam"] = _n(celle[21])
            elif not _testo(celle[1]) and _testo(celle[3]).isdigit():   # totali
                t["score"] = _n(celle[3])
        tm[k] = t
    quarti = _QUARTI.search(_testo(pagina[pagina.find("main-info"):][:6000]) if "main-info" in pagina else "")
    if quarti:
        for i, q in enumerate(quarti.group(1).split(","), start=1):
            a, b = (int(x) for x in q.strip().split("-"))
            tm["1"][f"p{i}_score"], tm["2"][f"p{i}_score"] = a, b
    return tm, squadre, giocatori


# ------------------------------------------------------------------ cronaca

_EVENTO = re.compile(r'<div class="game-event-row(?![-\w])')
_TEMPO = re.compile(r"game-event-subresult\">\s*Q(\d+)\s*/\s*(\d+):(\d+)")
_PUNTI = re.compile(r"game-event-result\">\s*<span[^>]*>\s*(\d+)\s*</span>\s*-\s*<span[^>]*>\s*(\d+)", re.DOTALL)
_FOTO_EV = re.compile(r"/art/player/profile/(\w+)\.png")
_AZIONE = re.compile(r'game-event-item-subtitle"+>\s*([^<]*?)\s*<')
_NOMI_EV = re.compile(r"<strong>(.*?)</strong>(?:\s*<span>(.*?)</span>)?", re.DOTALL)
# azione della cronaca -> (azione FIBA, sottotipo, riuscita)
AZIONI = {
    "sikeres közeli": ("2pt", "", True), "sikertelen közeli": ("2pt", "", False),
    "sikeres középtávoli": ("2pt", "jumpshot", True), "sikertelen középtávoli": ("2pt", "jumpshot", False),
    "sikeres zsákolás": ("2pt", "dunk", True), "sikertelen zsákolás": ("2pt", "dunk", False),
    "sikeres hárompontos": ("3pt", "", True), "sikertelen hárompontos": ("3pt", "", False),
    "sikeres büntető": ("freethrow", "", True), "sikertelen büntető": ("freethrow", "", False),
    "védőlepattanó": ("rebound", "defensive", None), "támadólepattanó": ("rebound", "offensive", None),
    "gólpassz": ("assist", "", None), "eladott labda": ("turnover", "other", None),
    "labdaszerzés": ("steal", "", None), "blokk": ("block", "", None),
    "kiharcolt foult": ("foulon", "", None), "kiharcolt fault": ("foulon", "", None),
}


_DI_SQUADRA = ("védőlepattanó", "támadólepattanó", "eladott labda")


def _chiave(nome: str) -> str:
    s = unicodedata.normalize("NFKD", html.unescape(nome or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def eventi_da_pagina(pagina: str) -> list[dict]:
    """Le righe della cronaca: periodo, secondi trascorsi, punteggio, codice della squadra, codice
    del giocatore (dalla foto), azione e, per i cambi, i nomi di chi entra e di chi esce."""
    inizio = pagina.find('class="game-events"')
    if inizio < 0:
        return []
    out = []
    for pezzo in _EVENTO.split(pagina[inizio:])[1:]:
        t = _TEMPO.search(pezzo)
        if not t:
            continue
        punti, sq, foto = _PUNTI.search(pezzo), _LOGO_SQUADRA.search(pezzo), _FOTO_EV.search(pezzo)
        azione = _AZIONE.search(pezzo)
        testo = _testo(pezzo)
        nomi = [_testo(" ".join(x for x in m if x)) for m in _NOMI_EV.findall(pezzo)]
        out.append({"q": int(t.group(1)), "sec": int(t.group(2)) * 60 + int(t.group(3)),
                    "punti": (int(punti.group(1)), int(punti.group(2))) if punti else None,
                    "squadra": sq.group(1) if sq else None, "giocatore": foto.group(1) if foto else None,
                    "azione": "csere" if "- csere -" in testo else
                              "időkérés" if "időkérés" in testo else
                              html.unescape(azione.group(1)).strip().lower() if azione else
                              # azioni di squadra: il testo è senza giocatore e senza il suo riquadro
                              next((a for a in _DI_SQUADRA if a in testo), ""),
                    "nomi": nomi})
    return out


def fiba(tm: dict, squadre: dict, giocatori: dict, righe: list[dict]) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp) dal tabellino e dalla cronaca."""
    finale = [tm["1"]["score"], tm["2"]["score"]]
    fine = {"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00", "tno": 0, "pno": 0,
            "actionType": "game", "subType": "end", "s1": finale[0], "s2": finale[1], "qualifier": []}
    if not righe:
        return {"tm": tm, "pbp": [fine]}
    # nome mostrato nella cronaca -> giocatore, per chi esce in un cambio (lì c'è solo il nome)
    per_nome: dict[tuple[str, str], int] = {}
    for e in righe:
        if e["giocatore"] in giocatori and e["nomi"]:
            k, n = giocatori[e["giocatore"]]
            per_nome[(k, _chiave(e["nomi"][0]))] = n

    def dal_nome(k: str, nome: str) -> int:
        chiave = _chiave(nome)
        if (k, chiave) in per_nome:
            return per_nome[(k, chiave)]
        # mai visto con il codice: il giocatore del tabellino con lo stesso cognome (prima parola)
        cognome = _chiave(re.split(r"[\s -]", html.unescape(nome).strip())[0])
        simili = [int(n) for n, p in tm[k]["pl"].items() if cognome and _chiave(p["familyName"]).startswith(cognome)]
        return simili[0] if len(simili) == 1 else 0

    pbp, punti, n = [], [0, 0], 0

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        durata = 600 if q <= 4 else 300
        resto = max(durata - sec, 0)
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": f"{resto // 60:02d}:{resto % 60:02d}",
              "tno": int(k) if k else 0, "pno": pno if k else 0, "actionType": az, "subType": sub,
              "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        return ev

    aperto = 0
    evento(1, 0, None, 0, "game", "start")
    for e in righe:
        q, sec = e["q"], e["sec"]
        if q != aperto:
            if aperto:
                evento(aperto, 600 if aperto <= 4 else 300, None, 0, "period", "end")
            evento(q, 0, None, 0, "period", "start")
            aperto = q
        k = squadre.get(e["squadra"] or "")
        chi = giocatori.get(e["giocatore"] or "")
        if chi and not k:
            k = chi[0]
        if not k:
            continue
        pno = chi[1] if chi and chi[0] == k else 0
        if e["azione"] == "csere":
            entra = pno or (dal_nome(k, e["nomi"][0]) if e["nomi"] else 0)
            esce = dal_nome(k, e["nomi"][1]) if len(e["nomi"]) > 1 else 0
            if esce:
                evento(q, sec, k, esce, "substitution", "out")
            if entra:
                evento(q, sec, k, entra, "substitution", "in")
            continue
        if e["azione"] == "időkérés":
            evento(q, sec, k, 0, "timeout", "full")
            continue
        az = AZIONI.get(e["azione"])
        if not az:
            continue
        tipo, sub, ok = az
        if ok and e["punti"]:
            punti[:] = e["punti"]                                       # il punteggio della cronaca
        if tipo == "foulon":
            altro = "2" if k == "1" else "1"
            evento(q, sec, altro, 0, "foul", "personal")               # la cronaca non dice chi lo commette
            if pno:
                evento(q, sec, k, pno, "foulon")
            continue
        if not pno and tipo not in ("rebound", "turnover"):
            continue
        evento(q, sec, k, pno, tipo, sub, ok)
    _falli_sul_tiro(pbp)
    evento(aperto, 600 if aperto <= 4 else 300, None, 0, "period", "end")
    if max(abs(a - b) for a, b in zip(punti, finale, strict=True)) > 3:
        # cronaca incompleta: resta il tabellino
        return {"tm": tm, "pbp": [fine]}
    evento(aperto, 600 if aperto <= 4 else 300, None, 0, "game", "end")
    return {"tm": tm, "pbp": pbp, "tolleranza_minuti": _TOLLERANZA_MIN}


# ------------------------------------------------------------------ scaricamento

@G.scaricatore("hun")
def scarica(client, g: dict) -> dict | None:
    if g.get("stato") != "finished":
        raise ValueError("partita non ancora finita")
    nat = NAT[g["campionato"]]
    r = client.get(PAGINA.format(stagione=g["stagione"], nat=nat, id=g["genius_id"]))
    if r.status_code == 404:
        return None
    r.raise_for_status()
    dati = tabellino(r.content.decode("utf-8", "replace"), g)
    if not dati or not all(t["pl"] and t["score"] for t in dati[0].values()):
        return None                                                     # tabellino non ancora pubblicato
    r = client.get(EVENTI.format(stagione=g["stagione"], nat=nat, id=g["genius_id"]))
    righe = eventi_da_pagina(r.content.decode("utf-8", "replace")) if r.status_code == 200 else []
    return fiba(*dati, righe)
