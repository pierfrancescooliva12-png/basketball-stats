"""ABA League (Lega adriatica) dal sito della lega (aba-liga.com).

Il calendario della stagione è la pagina «Calendar» (``/calendar/<sez>/1/``): una sezione per
giornata («ROUND n») con le partite, il risultato e il collegamento alla pagina partita.
La pagina partita (``/match/<n>/<sez>/1/Overview/...``) contiene il tabellino (con i quintetti
iniziali segnati da «*») e la cronaca di ogni periodo, in testo: «22 GUNN R. made 2 points
(drivinglayup)», dall'azione più recente alla prima. I tiri con la posizione sul campo arrivano da un
file a parte (``create_shooting_chart.php``) senza l'istante del tiro: si abbinano ai tiri della
cronaca giocatore per giocatore, nell'ordine in cui sono stati presi.
Qui la partita si converte nel formato del file FIBA, così tabellino, cronaca e quintetti passano per
:mod:`basket.genius` come le altre leghe.
"""
from __future__ import annotations

import html
import logging
import re

from . import genius as G
from .plk import _falli_sul_tiro
from .proa import _SCARTO_MAX

log = logging.getLogger(__name__)

SITO = "https://www.aba-liga.com"
LEGA = "aba"
LOGO = SITO + "/images/club/100x100/{id}.png"
FOTO = SITO + "/stats/img/foto/{id}.png"
TIRI = SITO + "/live-match/rezultati-1718/create_shooting_chart.php?id={n}&sez={sez}&lea={lea}"
# campionato (ed etichetta delle sue squadre) -> (sito del calendario e delle partite, numero della lega
# sul sito): la ABA 2 sta su un sottodominio, con loghi, foto e tiri sul sito principale
LEGHE = {"aba": (SITO, "1"), "aba2": ("https://druga.aba-liga.com", "2")}


def _sez(stagione: str) -> str:
    """«x2627» -> «26», come il sito numera le stagioni."""
    return str(int(stagione[1:3]))


def _testo(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


# ------------------------------------------------------------------ calendario

_SEZIONE = re.compile(r'<h4 class="panel-title">(.*?)</h4>(.*?)(?=<h4 class="panel-title">|\Z)', re.DOTALL)
_RIGA = re.compile(r"<tr>(.*?)</tr>", re.DOTALL)
_CELLA = re.compile(r"<td[^>]*>(.*?)</td>", re.DOTALL)
_PARTITA = re.compile(r'href="(https://(?:www|druga)\.aba-liga\.com/match/(\d+)/(\d+)/(\d+)/)Overview/[^"]*"'
                      r'[^>]*>(.*?)</a>', re.DOTALL)
_SQUADRA = re.compile(r'/team/(\d+)/\d+/1/[^"]*"[^>]*>\s*([^<]{2,60}?)\s*<')


def squadre_da_pagina(testo: str, sez: str, lea: str = "1") -> dict[str, str]:
    """Nome della squadra -> codice del sito (per il logo), dai collegamenti della pagina."""
    out = {}
    for i, nome in re.findall(_SQUADRA.pattern.replace(r"\d+/1/", f"{sez}/{lea}/", 1), testo):
        nome = _testo(nome)
        if len(nome) > 3:
            out.setdefault(nome, i)
            out.setdefault(re.sub(r"^(?:KK|OKK|KD|BC)\s+", "", nome), i)     # ABA 2: «KK Borac WWIN»
    return out


def _codice(codici: dict[str, str], nome: str) -> str | None:
    """Il codice della squadra: per nome, o per l'ultima parola se una sola squadra la ha
    («GGD Šenčur» e «KK Gorenjska gradbena družba Šenčur»)."""
    if nome in codici:
        return codici[nome]
    ultima = nome.split()[-1].lower() if nome.split() else ""
    trovati = {c for n, c in codici.items() if n.split() and n.split()[-1].lower() == ultima}
    return trovati.pop() if len(trovati) == 1 else None


def calendario_da_pagina(testo: str, campionato: str, stagione: str, lega: str = LEGA) -> list[dict]:
    """Le partite della pagina «Calendar» nel formato di :func:`genius.partita` (solo le giornate
    di campionato, non la Supercoppa)."""
    sez, lea = _sez(stagione), LEGHE[lega][1]
    codici = squadre_da_pagina(testo, sez, lea)
    out = []
    for titolo, corpo in _SEZIONE.findall(testo):
        m = re.match(r"ROUND\s+(\d+)\b", _testo(titolo), re.IGNORECASE)
        if not m:
            continue
        giornata = int(m.group(1))
        for riga in _RIGA.findall(corpo):
            celle = _CELLA.findall(riga)
            if len(celle) < 3:
                continue
            p = [x for x in _PARTITA.findall(celle[0]) if x[2] == sez and x[3] == lea]
            nomi = [[_testo(y) for y in x[4].split("<span>:</span>")] for x in p]
            nomi = [x for x in nomi if len(x) == 2 and all(x)]
            if not nomi:
                continue
            casa, osp = max(nomi, key=lambda x: len(x[0]) + len(x[1]))
            n = p[0][1]
            punti = re.search(r"(\d+)\s*:\s*(\d+)", _testo(celle[1]))
            quando = re.search(r"(\d{2})\.(\d{2})\.(\d{4})\s+(\d{1,2}:\d{2})?", _testo(celle[2]))
            finita = bool(punti) and int(punti.group(1)) + int(punti.group(2)) > 0
            r = G.partita(lega, campionato, stagione, n, giornata,
                          f"{quando.group(3)}-{quando.group(2)}-{quando.group(1)}" if quando else None,
                          quando.group(4) if quando else None, casa, osp,
                          stato="finished" if finita else "ready",
                          punti_casa=int(punti.group(1)) if finita else None,
                          punti_ospite=int(punti.group(2)) if finita else None,
                          loghi={G.squadra_id(lega, nome): LOGO.format(id=_codice(codici, nome))
                                 for nome in (casa, osp) if _codice(codici, nome)})
            r["url"] = p[0][0] + "Overview/"
            out.append(r)
    return out


@G.calendario("aba")
def calendario(client, scheda: dict, stagione: str) -> list[dict]:
    lega = scheda["codice"] if scheda["codice"] in LEGHE else LEGA
    sito, lea = LEGHE[lega]
    r = client.get(f"{sito}/calendar/{_sez(stagione)}/{lea}/")
    r.raise_for_status()
    return calendario_da_pagina(r.text, scheda["codice"], stagione, lega)


# ------------------------------------------------------------------ tabellino

def _n(v) -> int:
    try:
        return int(float(str(v).strip() or 0))
    except ValueError:
        return 0


def _nome(link: str, testo: str) -> tuple[str, str]:
    """(nome, cognome) dal tabellino: «Wesson JR K.» e l'indirizzo «.../keith-andre-wesson-jr/»."""
    cognome = re.sub(r"\s+[A-ZČĆŠĐŽ][a-zčćšđž]?\.$", "", testo.strip()).strip()
    parole = [x for x in link.strip("/").split("/")[-1].split("-") if x]
    n = len(re.split(r"[\s-]+", cognome))
    nome = " ".join(parole[:-n]).title() if len(parole) > n else ""
    return nome, cognome


_GIOCATORE = re.compile(r"<tr[^>]*>\s*<td>\s*(\d*)\s*</td>\s*<td>(.*?)</td>(.*?)</tr>", re.DOTALL)
_LINK = re.compile(r"""href=['"](/player/(\d+)/[^'"]*)['"][^>]*>(.*?)</a>""", re.DOTALL)


def tabellini(testo: str) -> list[dict[str, dict]]:
    """I due tabellini (casa, ospite) della pagina partita: codice giocatore -> riga FIBA."""
    i = testo.find('id="Boxscore"')
    tabelle = re.findall(r'<table class="[^"]*match_boxscore_team_table[^"]*">(.*?)</table>', testo[i:],
                         re.DOTALL)[:2] if i >= 0 else []
    out = []
    for t in tabelle:
        pl = {}
        for num, chi, resto in _GIOCATORE.findall(t):
            m = _LINK.search(chi)
            if not m:
                continue
            nome, cognome = _nome(m.group(1), _testo(m.group(3)))
            v = [_testo(c) for c in _CELLA.findall(resto)]
            minuti = v[0] if v else "00:00"
            if len(v) < 27:
                v = [minuti] + ["0"] * 26
            sec = sum(int(x) * f for x, f in zip(minuti.split(":")[-2:], (60, 1), strict=False)) \
                if re.fullmatch(r"\d+:\d+", minuti) else 0
            pl[m.group(2)] = {
                "firstName": nome, "familyName": cognome, "shirtNumber": num,
                "starter": int("*" in chi.split("</a>")[-1]), "photoS": FOTO.format(id=m.group(2)),
                "sMinutes": f"{sec // 60}:{sec % 60:02d}", "sPoints": _n(v[1]),
                "sTwoPointersMade": _n(v[3]), "sTwoPointersAttempted": _n(v[4]),
                "sThreePointersMade": _n(v[6]), "sThreePointersAttempted": _n(v[7]),
                "sFreeThrowsMade": _n(v[9]), "sFreeThrowsAttempted": _n(v[10]),
                "sReboundsDefensive": _n(v[12]), "sReboundsOffensive": _n(v[13]),
                "sReboundsTotal": _n(v[14]), "sAssists": _n(v[15]), "sSteals": _n(v[16]),
                "sTurnovers": _n(v[17]), "sBlocks": _n(v[18]), "sBlocksReceived": _n(v[19]),
                "sFoulsPersonal": _n(v[20]), "sFoulsOn": _n(v[21])}
        out.append(pl)
    return out


# ------------------------------------------------------------------ cronaca

_TIRO = (("tip indunk", "tipindunk"), ("tip inlayup", "tipinlayup"), ("tip in", "tipinlayup"),
         ("alley", "alleyoop"), ("reverselayup", "reverselayup"), ("drivinglayup", "drivinglayup"),
         ("dunk", "dunk"), ("layup", "layup"), ("eurostep", "drivinglayup"), ("hookshot", "hookshot"),
         ("turnaround", "turnaroundjumpshot"), ("fadeaway", "fadeaway"), ("stepback", "stepbackjumpshot"),
         ("pullupjump", "pullupjumpshot"), ("floatingjump", "floatingjumpshot"), ("jump shot", "jumpshot"))
_PERSE = (("bad pass", "badpass"), ("ballhandling", "ballhandling"), ("double dribble", "doubledribble"),
          ("travel", "travel"), ("outofbounds", "outofbounds"), ("out of bounds", "outofbounds"),
          ("24sec", "24sec"), ("shot clock", "24sec"), ("3sec", "3sec"), ("5sec", "5sec"), ("8sec", "8sec"),
          ("backcourt", "backcourt"), ("offensive", "offensive"))
_FALLI = (("offensive", "offensive"), ("unsportsmanlike", "unsportsmanlike"), ("disqualifying", "disqualifying"),
          ("technical", "technical"), ("disruptive", "personal"), ("personal", "personal"))


def azione(testo: str) -> tuple[str, str, bool | None] | None:
    """(actionType, subType, riuscito) FIBA della descrizione inglese; None se non serve."""
    s = testo.strip().lower()
    m = re.match(r"(made|missed) (2 points|3 points|free throw)\s*(.*)", s)
    if m:
        ok = m.group(1) == "made"
        if m.group(2) == "free throw":
            return "freethrow", "", ok
        sub = next((v for k, v in _TIRO if k in m.group(3)), "jumpshot" if m.group(2) == "3 points" else "")
        return ("3pt" if m.group(2) == "3 points" else "2pt"), sub, ok
    if s.startswith("rebound"):
        return "rebound", "offensive" if "offensive" in s else "defensive", None
    if s == "assist":
        return "assist", "", None
    if s == "steal":
        return "steal", "", None
    if s == "block":
        return "block", "", None
    if s == "foul on":
        return "foulon", "", None
    if s.startswith("foul"):
        return "foul", next((v for k, v in _FALLI if k in s), "personal"), None
    if s.startswith("turnover"):
        return "turnover", next((v for k, v in _PERSE if k in s), "other"), None
    if s.startswith("substitution"):
        return "substitution", "in" if "(in)" in s else "out", None
    return None


def _sec(t: str) -> int:
    m = re.match(r"(\d+):(\d+)", t or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else 0


def _mmss(sec: int) -> str:
    return f"{sec // 60:02d}:{sec % 60:02d}"


def righe_cronaca(testo: str) -> list[tuple[int, list[str]]]:
    """(periodo, [cella casa, centro, cella ospite]) dalla prima all'ultima azione della partita."""
    out = []
    for q in range(1, 12):
        m = re.search(rf'id="q{q}">(.*?)(?=id="q{q + 1}"|<!-- Overview -->|\Z)', testo, re.DOTALL)
        if not m:
            break
        tb = re.search(r"<tbody>(.*?)</tbody>", m.group(1), re.DOTALL)
        righe = [c for r in re.findall(r"<tr>(.*?)</tr>", tb.group(1) if tb else "", re.DOTALL)
                 for c in [_CELLA.findall(r)] if len(c) == 3]
        if not righe:
            if q > 4:
                break
            continue
        out.extend((q, c) for c in reversed(righe))        # il sito le scrive dalla più recente
    return out


def fiba(testo: str, tiri: list[dict] | None, g: dict) -> dict:
    """La partita nel formato del file FIBA LiveStats (tm, pbp), dalla pagina partita e dai tiri."""
    box = tabellini(testo)
    while len(box) < 2:
        box.append({})
    tm = {}
    for k, nome in (("1", g["squadra_casa"]), ("2", g["squadra_ospite"])):
        tm[k] = {"name": nome, "pl": box[int(k) - 1], "shot": [], "score": None,
                 "tot_sReboundsTeamOffensive": 0, "tot_sReboundsTeamDefensive": 0, "tot_sTurnoversTeam": 0}
    pbp, punti, n = [], [0, 0], 0
    periodi: dict[int, list[int]] = {}
    sec_ora = 600

    def evento(q, sec, k, pno, az, sub="", ok=None):
        nonlocal n
        n += 1
        ev = {"actionNumber": n, "period": q if q <= 4 else q - 4,
              "periodType": "REGULAR" if q <= 4 else "OVERTIME", "gt": _mmss(sec),
              "tno": int(k) if k else 0, "pno": int(pno) if k and pno else 0, "actionType": az,
              "subType": sub, "s1": punti[0], "s2": punti[1], "qualifier": []}
        if ok is not None:
            ev["success"] = 1 if ok else 0
        pbp.append(ev)
        periodi[q] = list(punti)
        return ev

    for q, celle in righe_cronaca(testo):
        centro = _testo(celle[1])
        t = re.search(r"(\d{2}:\d{2})", centro)
        if t:
            sec_ora = _sec(t.group(1))
        low = centro.lower()
        if "start of" in low:
            if q == 1:
                evento(q, 600, None, 0, "game", "start")
            evento(q, 600 if q <= 4 else 300, None, 0, "period", "start")
            continue
        if "end of" in low:
            evento(q, 0, None, 0, "period", "end")
            continue
        if "game finished" in low:
            evento(q, 0, None, 0, "game", "end")
            continue
        if low.startswith("timeout") and "official" not in low:
            evento(q, sec_ora, None, 0, "timeout", "full")
            continue
        for k, cella in (("1", celle[0]), ("2", celle[2])):
            if not cella.strip():
                continue
            m = _LINK.search(cella)
            descr = _testo(cella)
            if m:
                descr = descr.split(_testo(m.group(3)), 1)[-1].lstrip(". ").strip()
                if "starting lineup" in descr:
                    continue
                az = azione(descr)
                if az is None:
                    continue
                a, sub, ok = az
                if ok and a in ("2pt", "3pt", "freethrow"):     # il punteggio scritto dal sito a volte sbaglia
                    punti[int(k) - 1] += {"2pt": 2, "3pt": 3, "freethrow": 1}[a]
                evento(q, sec_ora, k, m.group(2), a, sub, ok)
                continue
            d = descr.strip("() ").lower()                       # azioni di squadra o della panchina
            if d in ("offensive", "defensive"):
                evento(q, sec_ora, k, 0, "rebound", d)
                tm[k]["tot_sReboundsTeam" + d.title()] += 1
            elif "technical" in d:                               # «(foul)» da solo segna il bonus: non serve
                evento(q, sec_ora, k, 0, "foul", "coachtechnical" if "coach" in d else "benchtechnical")
            elif d.startswith("turnover"):
                evento(q, sec_ora, k, 0, "turnover", next((v for kk, v in _PERSE if kk in d), "other"))
                tm[k]["tot_sTurnoversTeam"] += 1
    _falli_sul_tiro(pbp)
    for k in ("1", "2"):
        tm[k]["score"] = punti[int(k) - 1]
    prima = [0, 0]
    for q in sorted(periodi):
        fine = periodi[q]
        tm["1"][f"p{q}_score"], tm["2"][f"p{q}_score"] = fine[0] - prima[0], fine[1] - prima[1]
        prima = fine
    for (q, k), v in parziali(testo).items():                     # i parziali ufficiali
        tm[k][f"p{q}_score"] = v
    ufficiale = [sum(p["sPoints"] for p in tm[k]["pl"].values()) for k in ("1", "2")]
    if any(ufficiale) and pbp and max(abs(a - b) for a, b in zip(punti, ufficiale, strict=True)) > _SCARTO_MAX:
        log.warning("%s: cronaca incompleta (punti %s, tabellino %s)", g.get("gameid"), punti, ufficiale)
        for k in ("1", "2"):
            tm[k]["score"] = ufficiale[int(k) - 1]
        fine = pbp[-1]["actionType"] == "game" and pbp[-1]["subType"] == "end"
        pbp[:] = [{"actionNumber": 1, "period": 4, "periodType": "REGULAR", "gt": "00:00", "tno": 0, "pno": 0,
                   "actionType": "game", "subType": "end", "s1": ufficiale[0], "s2": ufficiale[1],
                   "qualifier": []}] if fine else []
        return {"tm": tm, "pbp": pbp}
    if any(ufficiale):                         # il risultato è quello del tabellino (la cronaca può perdere un libero)
        for k in ("1", "2"):
            tm[k]["score"] = ufficiale[int(k) - 1]
    if tiri:
        _posizioni(tm, pbp, tiri)
        _nomi_completi(tm, tiri)
    return {"tm": tm, "pbp": pbp}


def parziali(testo: str) -> dict[tuple[int, str], int]:
    """I punti di ogni periodo dalla tabella dei quarti della pagina («Q1 … 14:13 20:17 …»)."""
    m = re.search(r'id="match_cetrtine_rezultat"(.*?)</table>', testo, re.DOTALL)
    if not m:
        return {}
    out = {}
    for q, (c, o) in enumerate(re.findall(r"(\d+)\s*:\s*(\d+)", _testo(m.group(1))), start=1):
        out[(q, "1")], out[(q, "2")] = int(c), int(o)
    return out


def _nomi_completi(tm: dict, tiri: list[dict]) -> None:
    """Il file dei tiri ha nome e cognome completi (con gli accenti): si usano per il nome."""
    nomi = {str(s.get("player_id")): str(s.get("player_name") or "").strip() for s in tiri}
    for k in ("1", "2"):
        for pid, p in tm[k]["pl"].items():
            completo = nomi.get(pid, "")
            cognome = p["familyName"]
            if cognome and completo.lower().endswith(cognome.lower()) and len(completo) > len(cognome):
                p["firstName"] = completo[:-len(cognome)].strip()


def _posizioni(tm: dict, pbp: list[dict], tiri: list[dict]) -> None:
    """Abbina i tiri con la posizione ai tiri della cronaca, giocatore per giocatore e nell'ordine:
    si usano solo se per quel giocatore numero e esito dei tiri coincidono."""
    da_cronaca: dict[tuple[str, str], list[dict]] = {}
    for e in pbp:
        if e["actionType"] in ("2pt", "3pt") and e["pno"]:
            da_cronaca.setdefault((str(e["tno"]), str(e["pno"])), []).append(e)
    dal_file: dict[tuple[str, str], list[dict]] = {}
    for s in tiri:
        dal_file.setdefault((str(s.get("ekipa")), str(s.get("player_id"))), []).append(s)
    for chiave, ev in da_cronaca.items():
        pos = dal_file.get(chiave) or []
        esiti = [e["success"] for e in ev]
        for ordine in (pos, pos[::-1]):
            if len(ordine) == len(ev) and [int(_n(s.get("koordinata_uspeh")) > 0) for s in ordine] == esiti:
                for e, s in zip(ev, ordine, strict=True):
                    x, y = float(s.get("koordinata_x") or 0), float(s.get("koordinata_y") or 0)
                    if x > 50:                                   # canestro a sinistra, come FIBA
                        x, y = 100 - x, 100 - y
                    tm[chiave[0]]["shot"].append({"actionNumber": e["actionNumber"],
                                                 "x": round(x, 2), "y": round(y, 2)})
                break


@G.scaricatore("aba")
def scarica(client, g: dict) -> dict | None:
    r = client.get(g["url"])
    if r.status_code == 404:
        return None
    r.raise_for_status()
    tiri = None
    try:
        lea = LEGHE.get(g.get("campionato") or LEGA, LEGHE[LEGA])[1]
        t = client.get(TIRI.format(n=g["genius_id"], sez=_sez(g["stagione"]), lea=lea))
        if t.status_code == 200 and t.text.strip().startswith("["):
            tiri = t.json()
    except (OSError, ValueError) as e:                                     # i tiri sono un di più
        log.warning("%s: posizioni dei tiri non lette (%s)", g.get("gameid"), e)
    return fiba(r.text, tiri, g)
