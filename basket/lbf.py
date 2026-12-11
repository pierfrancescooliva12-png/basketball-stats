"""Lega Basket Femminile: Serie A1 e Serie A2 (girone A e B) nello stesso database dell'LNP.

Fonti (dati pubblici, uso verificato con la Lega):
- il sito della LBF (www.legabasketfemminile.it/rm/v1/...): calendario per giornata e tabellino
  di ogni partita, con codici stabili di squadre e giocatrici;
- le statistiche live FIBA (fibalivestats.dcd.shared.geniussports.com): la cronaca azione per
  azione, con i cambi (chi entra e chi esce) e le coordinate di ogni tiro.

Le partite si salvano nello stesso formato di quelle LNP (calendario, partite, box score, cronaca
e quintetti), quindi report e piattaforma funzionano senza modifiche. I quintetti non vanno
ricostruiti: la cronaca FIBA registra anche chi esce, quindi sono esatti.

Esempi:
    python -m basket.lbf                         # tutti e tre i campionati, stagione in corso
    python -m basket.lbf --campionati lbf_a1 --giornate 1-3
"""

import argparse
import difflib
import hashlib
import itertools
import logging
import re
import sys
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import requests

from . import config, db
from . import pbp as P
from .client import RateLimitedClient

log = logging.getLogger("basket.lbf")

SITO = "https://www.legabasketfemminile.it"
API = SITO + "/rm/v1"
FIBA = "https://fibalivestats.dcd.shared.geniussports.com/data/{}/data.json"
INTERVALLO_S = 1.0
ROMA = ZoneInfo("Europe/Rome")

# campionato ASSIST -> (competizione sul sito LBF, prefisso delle giornate)
CAMPIONATI = {
    "lbf_a1": ("serie-a1", ""),
    "lbf_a2_a": ("serie-a2", ""),
    "lbf_a2_b": ("serie-a2", "girone-b-"),
}
GIORNATE_MANCANTI_STOP = 3


def stagione_lbf(stagione: str) -> str:
    """x2627 -> 2026-27"""
    return f"20{stagione[1:3]}-{stagione[3:5]}"


def squadra_id(uuid: str) -> int:
    """Un numero stabile per la squadra (le squadre LNP usano numeri fino a qualche milione)."""
    return 900_000_000 + int(hashlib.sha1(uuid.encode()).hexdigest()[:7], 16)


def giocatrice_id(uuid: str) -> str:
    return "LBF" + uuid.replace("-", "")[:16]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z]", "", s)
    return s.replace("oe", "o").replace("ae", "a").replace("ue", "u")   # Sjoekvist = Sjökvist = Sjokvist


# ------------------------------------------------------------------ lettura

def _json(client: RateLimitedClient, url: str) -> dict | None:
    r = client.get(url)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def giornata(client, camp: str, stagione: str, n: int) -> dict | None:
    comp, pref = CAMPIONATI[camp]
    return _json(client, f"{API}/competitions/{comp}/{stagione_lbf(stagione)}/rounds/{pref}{n}-giornata.json")


def calendario(round_json: dict, camp: str, stagione: str) -> list[dict]:
    """Le partite della giornata nel formato del calendario ASSIST."""
    out = []
    for m in round_json.get("matches", []):
        inizio = datetime.fromisoformat(m["start_at"].replace("Z", "+00:00")).astimezone(ROMA) \
            if m.get("start_at") else None
        out.append({
            "gameid": f"{camp}_{m.get('genius_id') or m['id'][:8]}", "lbf_id": m["id"],
            "genius_id": m.get("genius_id"), "campionato": camp, "stagione": stagione,
            "giornata": int(m["round"]["number"]),
            "data": inizio.date().isoformat() if inizio else None,
            "ora": inizio.strftime("%H:%M") if inizio else None,
            "squadra_casa_id": squadra_id(m["home"]["id"]), "squadra_casa": m["home"]["name"],
            "squadra_ospite_id": squadra_id(m["away"]["id"]), "squadra_ospite": m["away"]["name"],
            "punti_casa": m.get("home_points") if m.get("status") == "final" else None,
            "punti_ospite": m.get("away_points") if m.get("status") == "final" else None,
            "palazzetto": (m.get("venue") or {}).get("name"),
            "stato": "finished" if m.get("status") == "final" else "ready",
            "stream_url": None,
            "loghi": {squadra_id(m["home"]["id"]): m["home"].get("logo_url"),
                      squadra_id(m["away"]["id"]): m["away"].get("logo_url")},
        })
    return out


# ------------------------------------------------------------------ tabellino

def _riga(p: dict) -> dict:
    return {"minuti": round((p.get("minutes") or 0) / 60, 2), "punti": p.get("points") or 0,
            "t2m": p["fg2"]["made"], "t2a": p["fg2"]["attempted"],
            "t3m": p["fg3"]["made"], "t3a": p["fg3"]["attempted"],
            "tlm": p["ft"]["made"], "tla": p["ft"]["attempted"],
            "rimb_off": p.get("offensive_rebounds") or 0, "rimb_dif": p.get("defensive_rebounds") or 0,
            "rimb_tot": p.get("total_rebounds") or 0, "assist": p.get("assists") or 0,
            "perse": p.get("turnovers") or 0, "recuperate": p.get("steals") or 0,
            "stoppate": p.get("blocks") or 0, "stoppate_subite": p.get("blocks_against") or 0,
            "falli_commessi": p.get("fouls_committed", p.get("fouls")) or 0,
            "falli_subiti": p.get("fouls_drawn") or 0, "valutazione": p.get("efficiency") or 0}


_VUOTA = {"fg2": {"made": 0, "attempted": 0}, "fg3": {"made": 0, "attempted": 0},
          "ft": {"made": 0, "attempted": 0}}


def tabellino(match: dict, fiba: dict | None) -> dict:
    """Il box score nel formato di scraper.parse_boxscore: per lato giocatori, totali e riga «Squadra»
    (rimbalzi e perse di squadra, dalla cronaca FIBA), più i parziali."""
    m = match["match"]
    lati = {m["home"]["id"]: "casa", m["away"]["id"]: "ospite"}
    numeri = {}
    if fiba:
        for k, lato in (("1", "casa"), ("2", "ospite")):
            for p in fiba["tm"][k]["pl"].values():
                numeri[(lato, _norm(p.get("familyName")), _norm(p.get("firstName")))] = p.get("shirtNumber")
    box = {}
    for uuid, lato in lati.items():
        giocatrici = []
        for p in match["player_boxscores"]:
            if p["team_id"] != uuid:
                continue
            pl = p["player"]
            giocatrici.append({
                "giocatore_id": giocatrice_id(pl["id"]),
                "nome": f"{pl.get('first_name', '')} {pl.get('last_name', '')}".strip(),
                "numero": numeri.get((lato, _norm(pl.get("last_name")), _norm(pl.get("first_name")))),
                "quintetto": bool(p.get("starter")), "oer": p.get("oer"), **_riga(p)})
        minuti = 200 * 60 + 25 * 60 * max(0, len(match.get("period_scores", [])) - 4)
        t = next((x for x in match.get("team_boxscores") or [] if x["team_id"] == uuid), None)
        if t is None:                    # tabellino di squadra mancante: la somma delle giocatrici
            tot = {k: sum(g[k] for g in giocatrici) for k in _riga(_VUOTA)} | {"minuti": minuti / 60}
        else:
            tot = _riga({**t, "minutes": minuti})
        sq = {"rimb_off": 0, "rimb_dif": 0, "perse": 0}
        if fiba:
            f = fiba["tm"]["1" if lato == "casa" else "2"]
            sq = {"rimb_off": f.get("tot_sReboundsTeamOffensive") or 0,
                  "rimb_dif": f.get("tot_sReboundsTeamDefensive") or 0,
                  "perse": f.get("tot_sTurnoversTeam") or 0}
        # i totali ASSIST comprendono la riga «Squadra»
        tot["rimb_off"] = sum(g["rimb_off"] for g in giocatrici) + sq["rimb_off"]
        tot["rimb_dif"] = sum(g["rimb_dif"] for g in giocatrici) + sq["rimb_dif"]
        tot["rimb_tot"] = tot["rimb_off"] + tot["rimb_dif"]
        tot["perse"] = sum(g["perse"] for g in giocatrici) + sq["perse"]
        box[lato] = {"id": squadra_id(uuid), "giocatori": giocatrici, "totali": tot, "riga_squadra": sq}
    box["parziali"] = [{"periodo": x["period"], "casa": x["home"], "ospite": x["away"]}
                       for x in match.get("period_scores", [])]
    return box


# ------------------------------------------------------------------ cronaca

TIPI_TIRO = {"2pt": "tiro2", "3pt": "tiro3"}
FALLI_TECNICI = {"technical", "benchtechnical", "coachtechnical", "adminTechnical"}


def _secondi(e: dict) -> tuple[int, int]:
    """(periodo ASSIST, secondi trascorsi dall'inizio della partita)."""
    per = int(e.get("period") or 1)
    if e.get("periodType") == "OVERTIME":
        per += 4
    mm, ss = (int(x) for x in (e.get("gt") or "00:00").split(":")[:2])
    rimasti = mm * 60 + ss
    if per <= 4:
        return per, (per - 1) * 600 + 600 - rimasti
    return per, 2400 + (per - 5) * 300 + 300 - rimasti


def _in_area(x: float | None, y: float | None) -> bool | None:
    """Il tiro è partito dall'area dei tre secondi? Coordinate FIBA in percentuale del campo (x lungo
    i 28 metri, y lungo i 15): l'area è profonda 5,8 m dalla linea di fondo e larga 4,9 m."""
    if x is None or y is None:
        return None
    return (x <= 100 * 5.8 / 28 or x >= 100 - 100 * 5.8 / 28) and abs(y - 50) <= 100 * 2.45 / 15


def cronaca(fiba: dict, box: dict) -> tuple[list[dict], dict[str, dict[int, str]]]:
    """(eventi nel formato ASSIST in ordine cronologico, codici giocatrice per lato e numero FIBA).
    Gli eventi hanno anche x, y del tiro (percentuale del campo) e i cambi in uscita («uscita»)."""
    pno = abbina(fiba, box)
    return _cronaca(fiba, pno), pno


def abbina(fiba: dict, box: dict) -> dict[str, dict[int, str]]:
    """Per lato, numero FIBA della giocatrice -> codice ASSIST (abbinamento per nome)."""
    pno = {}
    for k, lato in (("1", "casa"), ("2", "ospite")):
        per_nome = {(_norm(g["nome"].split(" ")[-1]), _norm(g["nome"].split(" ")[0])): g["giocatore_id"]
                    for g in box[lato]["giocatori"]}
        per_cognome = {}
        for g in box[lato]["giocatori"]:
            per_cognome.setdefault(_norm(g["nome"].split(" ")[-1]), []).append(g["giocatore_id"])
        mappa = {}
        ids = {g["giocatore_id"] for g in box[lato]["giocatori"]}
        for n, p in fiba["tm"][k]["pl"].items():
            if p.get("assistId") in ids:            # codice già pronto: niente abbinamento per nome
                mappa[int(n)] = p["assistId"]
                continue
            fam, first = _norm(p.get("familyName")), _norm(p.get("firstName"))
            # nome e cognome composti (es. «Marcos Nicolas» «Delia»): prima e ultima parola,
            # come nel nome del tabellino
            gid = per_nome.get((fam, first)) or per_nome.get(
                (_norm((p.get("familyName") or "").split(" ")[-1]), _norm((p.get("firstName") or "").split(" ")[0])))
            if gid is None:                      # cognomi composti: confronto per contenimento
                cand = [g["giocatore_id"] for g in box[lato]["giocatori"]
                        if fam and (fam in _norm(g["nome"]) or _norm(g["nome"]).endswith(fam))]
                gid = cand[0] if len(cand) == 1 else (per_cognome.get(fam) or [None])[0]
            if gid:
                mappa[int(n)] = gid
        # le rimaste: il nome più simile tra le giocatrici non ancora abbinate
        libere = {_norm(g["nome"]): g["giocatore_id"] for g in box[lato]["giocatori"]
                  if g["giocatore_id"] not in mappa.values()}
        for n, p in fiba["tm"][k]["pl"].items():
            if int(n) in mappa or not libere:
                continue
            simili = difflib.get_close_matches(_norm(f"{p.get('firstName', '')}{p.get('familyName', '')}"),
                                               list(libere), n=1, cutoff=0.8)
            if simili:
                mappa[int(n)] = libere.pop(simili[0])
        pno[lato] = mappa
    return pno


def _cronaca(fiba: dict, pno: dict[str, dict[int, str]]) -> list[dict]:
    coord = {}
    for k in ("1", "2"):
        for s in fiba["tm"][k].get("shot") or []:
            coord[s.get("actionNumber")] = (s.get("x"), s.get("y"))
    eventi = []
    # in ordine di tempo di gioco (le azioni corrette a posteriori hanno numeri più alti), a parità
    # di istante nell'ordine in cui sono state registrate
    for e in sorted(fiba.get("pbp", []), key=lambda x: (_secondi(x)[1], x.get("actionNumber") or 0)):
        lato = {1: "casa", 2: "ospite"}.get(e.get("tno"))
        if lato is None:
            continue
        a, sub = e.get("actionType"), e.get("subType") or ""
        quals = e.get("qualifier") or []
        zona, x, y = None, None, None
        if a in TIPI_TIRO:
            tipo = TIPI_TIRO[a] + ("_fatto" if e.get("success") else "_sbagliato")
            x, y = coord.get(e.get("actionNumber"), (None, None))
            if a == "3pt":
                zona = "tre"
            elif sub == "dunk":
                zona = "schiacciata"
            else:
                area = "pointsinthepaint" in quals or _in_area(x, y)
                zona = "area" if area else "fuori_area"
        elif a == "freethrow":
            tipo = "tl_fatto" if e.get("success") else "tl_sbagliato"
        elif a == "rebound":
            tipo = "rimb_off" if sub == "offensive" else "rimb_dif"
        elif a == "assist":
            tipo = "assist"
        elif a == "turnover":
            tipo = "persa"
        elif a == "steal":
            tipo = "recupero"
        elif a == "block":
            tipo = "stoppata"
        elif a == "foul":
            tipo = "fallo_tecnico" if sub in FALLI_TECNICI else "fallo"
        elif a == "foulon":
            tipo = "fallo_subito"
        elif a == "substitution":
            tipo = "cambio" if sub == "in" else "uscita"
        elif a == "timeout":
            tipo = "timeout"
        else:
            continue
        per, sec = _secondi(e)
        gid = pno[lato].get(int(e.get("pno") or 0))
        eventi.append({"n": len(eventi), "periodo": per, "secondi": sec, "lato": lato, "giocatore_id": gid,
                       "tipo": tipo, "zona": zona, "di_squadra": gid is None,
                       "punti_casa": int(e.get("s1") or 0), "punti_ospite": int(e.get("s2") or 0),
                       "x": x, "y": y, "sotto": sub, "situazioni": ",".join(quals) or None})
    return eventi


def quintetti(eventi: list[dict], box: dict, tolleranza: float = 1.0) -> tuple[list[dict], dict]:
    """I tratti con gli stessi 5 in campo, dai cambi registrati (chi entra e chi esce): punti e possessi
    come in pbp.reconstruct. Qualità: scarto massimo tra minuti calcolati e minuti del tabellino
    (``tolleranza``, più larga per i tabellini con i minuti arrotondati all'intero)."""
    n = len(eventi)
    in_campo = {lato: {g["giocatore_id"] for g in box[lato]["giocatori"] if g["quintetto"]}
                for lato in ("casa", "ospite")}
    minuti_box = {g["giocatore_id"]: g["minuti"] or 0 for lato in ("casa", "ospite")
                  for g in box[lato]["giocatori"]}
    confini = {lato: [(0, 0, frozenset(q))] for lato, q in in_campo.items()}
    entrato = {g: 0 for q in in_campo.values() for g in q}
    giocati = {g: 0.0 for g in minuti_box}
    i = 0
    while i < n:                                   # i cambi dello stesso istante insieme
        e = eventi[i]
        if e["tipo"] not in ("cambio", "uscita"):
            i += 1
            continue
        j, t = i, e["secondi"]
        while j < n and eventi[j]["secondi"] == t and eventi[j]["tipo"] in ("cambio", "uscita"):
            j += 1
        for lato in ("casa", "ospite"):
            gruppo = [x for x in eventi[i:j] if x["lato"] == lato and x["giocatore_id"]]
            if not gruppo:
                continue
            # conta l'ultimo movimento di ogni giocatore nello stesso istante (chi entra ed esce
            # subito, come nei cambi a catena dell'EuroLeague, resta fuori)
            ultimo = {x["giocatore_id"]: x["tipo"] for x in gruppo}
            for g, tipo in ultimo.items():
                if tipo == "uscita" and g in in_campo[lato]:
                    in_campo[lato].discard(g)
                    giocati[g] = giocati.get(g, 0) + t - entrato.get(g, t)
            for g, tipo in ultimo.items():
                if tipo == "cambio" and g not in in_campo[lato]:
                    in_campo[lato].add(g)
                    entrato[g] = t
            confini[lato].append((j, t, frozenset(in_campo[lato])))
        i = j
    fine = P.game_end(eventi)
    for campo in in_campo.values():
        for g in campo:
            giocati[g] = giocati.get(g, 0) + fine - entrato.get(g, fine)

    punti = np.array([[e["punti_casa"], e["punti_ospite"]] for e in eventi]) if n else np.zeros((0, 2))
    poss = np.zeros((n, 2))
    for k_, e in enumerate(eventi):
        k = 0 if e["lato"] == "casa" else 1
        if e["tipo"] in P.TIRI or e["tipo"] == "persa":
            poss[k_, k] += 1
        elif e["tipo"] in ("tl_fatto", "tl_sbagliato"):
            poss[k_, k] += P.FT
        elif e["tipo"] == "rimb_off":
            poss[k_, k] -= 1
    pc = poss.cumsum(axis=0)

    def prima(arr, idx):
        return arr[idx - 1] if idx > 0 else np.zeros(2)
    stints = []
    for lato, k in (("casa", 0), ("ospite", 1)):
        b = confini[lato] + [(n, fine, None)]
        for (i0, t0, q), (i1, t1, _) in itertools.pairwise(b):
            if t1 <= t0 and i1 <= i0:
                continue
            if t1 <= t0:                             # cambi a tempo fermo: nessun secondo in campo
                continue
            ds, dp = prima(punti, i1) - prima(punti, i0), prima(pc, i1) - prima(pc, i0)
            stints.append({"lato": lato, "inizio": t0, "fine": t1, "quintetto": ",".join(sorted(q)),
                           "punti_fatti": int(ds[k]), "punti_subiti": int(ds[1 - k]),
                           "poss_fatti": float(dp[k]), "poss_subiti": float(dp[1 - k])})
    err = max((abs(giocati.get(g, 0) / 60 - m) for g, m in minuti_box.items()), default=99)
    ok = err <= tolleranza and all(len(s["quintetto"].split(",")) == 5 for s in stints)
    if ok:
        return stints, {"quintetti_ok": True, "errore_minuti": round(float(err), 2), "metodo": "cambi"}
    # qualche uscita non registrata: la ricostruzione usata per l'LNP (solo chi entra), se va meglio
    base = {lato: {g["giocatore_id"] for g in box[lato]["giocatori"] if g["quintetto"]} for lato in ("casa", "ospite")}
    if all(len(v) == 5 for v in base.values()):
        solo_entrate = [e for e in eventi if e["tipo"] != "uscita"]
        st2, q2 = P.reconstruct_best(solo_entrate, base, minuti_box)
        if q2["errore_minuti"] < err:
            return st2, {"quintetti_ok": q2["quintetti_ok"], "errore_minuti": q2["errore_minuti"],
                         "metodo": "ricostruiti"}
    return stints, {"quintetti_ok": False, "errore_minuti": round(float(err), 2), "metodo": "cambi"}


# ------------------------------------------------------------------ aggiornamento

RUOLI_FIBA = {"PG": "Play", "G": "Guardia", "SG": "Guardia", "G/F": "Guardia/Ala", "GF": "Guardia/Ala",
              "F": "Ala", "SF": "Ala", "PF": "Ala/Centro", "F/C": "Ala/Centro", "FC": "Ala/Centro", "C": "Centro"}


def salva_foto(conn, fiba: dict, pno: dict[str, dict[int, str]]) -> int:
    """Foto (e numero e ruolo, se presenti) delle giocatrici dalle statistiche FIBA, solo per chi
    non ha ancora l'anagrafica. Restituisce quante ne ha salvate."""
    gia = {r[0] for r in conn.execute("SELECT giocatore_id FROM giocatori_info WHERE foto_url IS NOT NULL")}
    n = 0
    for k, lato in (("1", "casa"), ("2", "ospite")):
        for num, p in (((fiba.get("tm") or {}).get(k) or {}).get("pl") or {}).items():
            gid = pno.get(lato, {}).get(int(num))
            url = p.get("photoS") or p.get("photoT")      # S: 200x200, T: 75x75
            if not gid or not url or gid in gia:
                continue
            db.save_player_info(conn, gid, {"foto_url": url, "maglia": p.get("shirtNumber") or None,
                                            "ruolo": RUOLI_FIBA.get((p.get("playingPosition") or "").upper())})
            gia.add(gid)
            n += 1
    return n


def foto_stagione(conn, client, stagione: str) -> int:
    """Foto delle giocatrici delle partite già salvate (una richiesta FIBA per partita, solo per
    quelle con giocatrici ancora senza foto)."""
    righe = conn.execute(
        "SELECT p.partita_id, p.gameid, p.squadra_casa_id FROM partite p WHERE p.stagione = ? "
        "AND p.gameid LIKE 'lbf%' AND EXISTS (SELECT 1 FROM box_giocatore b LEFT JOIN giocatori_info i "
        "USING (giocatore_id) WHERE b.partita_id = p.partita_id AND i.foto_url IS NULL)", (stagione,)).fetchall()
    n = 0
    for pid, gameid, casa in righe:
        genius = str(gameid).rsplit("_", 1)[-1]
        if not genius.isdigit():
            continue
        try:
            fiba = _json(client, FIBA.format(genius))
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            log.warning("%s: statistiche FIBA non disponibili (%s)", gameid, exc)
            continue
        if not fiba or not fiba.get("tm"):
            continue
        box = {"casa": {"giocatori": []}, "ospite": {"giocatori": []}}
        for gid, nome, sq in conn.execute(
                "SELECT b.giocatore_id, g.nome, b.squadra_id FROM box_giocatore b JOIN giocatori g USING (giocatore_id) "
                "WHERE b.partita_id = ?", (pid,)):
            box["casa" if sq == casa else "ospite"]["giocatori"].append({"giocatore_id": gid, "nome": nome})
        n += salva_foto(conn, fiba, abbina(fiba, box))
    return n


def importa_partita(conn, client, g: dict) -> dict:
    """Scarica tabellino e cronaca di una partita giocata e la salva. Restituisce la qualità."""
    match = _json(client, f"{API}/matches/{g['lbf_id']}.json")
    if not match:
        raise ValueError("tabellino non disponibile")
    if not match.get("player_boxscores"):        # vittoria a tavolino (20-0): solo il risultato
        return {"tavolino": True}
    fiba = None
    if g.get("genius_id"):
        try:
            fiba = _json(client, FIBA.format(g["genius_id"]))
        except (requests.RequestException, ValueError) as exc:
            log.warning("%s: cronaca FIBA non disponibile (%s)", g["gameid"], exc)
    box = tabellino(match, fiba)
    if not g.get("palazzetto"):
        g["palazzetto"] = ((match.get("venue") or match["match"].get("venue")) or {}).get("name")
    for lato, chiave in (("casa", "punti_casa"), ("ospite", "punti_ospite")):
        somma, tot = sum(x["punti"] for x in box[lato]["giocatori"]), box[lato]["totali"]["punti"]
        if g[chiave] is not None and g[chiave] != tot:
            raise ValueError(f"punti {lato}: totale {tot}, calendario {g[chiave]}")
        if somma != tot:                 # qualche canestro attribuito male nel tabellino ufficiale
            log.warning("%s: punti %s delle giocatrici %d, totale ufficiale %d", g["gameid"], lato, somma, tot)
    db.save_partita(conn, g, box, f"{SITO}/it/{CAMPIONATI[g['campionato']][0]}/"
                                   f"{stagione_lbf(g['stagione'])}/{match['match']['slug']}")
    if fiba and fiba.get("tm"):
        salva_foto(conn, fiba, abbina(fiba, box))
    if not fiba or not fiba.get("pbp"):
        return {"cronaca": False}
    eventi, _ = cronaca(fiba, box)
    pid = db.partita_id(g["stagione"], g["gameid"])
    qual = P.quality(eventi, (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]))
    stints, q2 = quintetti(eventi, box)
    for s in stints:
        s["squadra_id"] = box[s["lato"]]["id"]
    qual |= {"zone_affidabili": True, "quintetti_ok": bool(q2["quintetti_ok"] and qual["punteggio_ok"]),
             "errore_minuti": q2["errore_minuti"]}
    db.save_pbp(conn, pid, box["casa"]["id"], box["ospite"]["id"], {"eventi": eventi}, stints, qual)
    return {"cronaca": True, **qual}


def aggiorna(conn, client, camp: str, stagione: str, giornate: set[int] | None = None) -> dict:
    stats = {"giornate": 0, "nuove": 0, "errori": [], "loghi": {}}
    db.upsert_campionato(conn, camp, stagione, config.CAMPIONATI.get(camp, camp))
    conn.commit()
    gia = db.downloaded_ids(conn)
    mancanti = 0
    for n in range(1, config.MAX_GIORNATE + 1):
        if giornate and n not in giornate:
            continue
        try:
            r = giornata(client, camp, stagione, n)
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            stats["errori"].append(f"{camp} giornata {n}: {exc}")
            continue
        if not r or not r.get("matches"):
            mancanti += 1
            if mancanti >= GIORNATE_MANCANTI_STOP:
                break
            continue
        mancanti = 0
        stats["giornate"] += 1
        partite = calendario(r, camp, stagione)
        for g in partite:
            stats["loghi"].update({k: v for k, v in g["loghi"].items() if v})
        db.save_calendario(conn, partite)
        conn.commit()
        for g in partite:
            pid = db.partita_id(stagione, g["gameid"])
            if g["stato"] != "finished" or pid in gia:
                continue
            try:
                q = importa_partita(conn, client, g)
            except (requests.RequestException, ValueError, KeyError, StopIteration) as exc:
                log.error("%s: %s", pid, exc)
                stats["errori"].append(f"{pid}: {exc}")
                continue
            gia.add(pid)
            if q.get("tavolino"):
                log.info("%s %d: %s – %s senza tabellino (a tavolino?)", camp, n, g["squadra_casa"], g["squadra_ospite"])
                continue
            stats["nuove"] += 1
            log.info("%s %d: %s %s-%s %s · cronaca %s", camp, n, g["squadra_casa"], g["punti_casa"],
                     g["punti_ospite"], g["squadra_ospite"],
                     ("quintetti esatti" if q.get("quintetti_ok") else "quintetti da verificare")
                     if q.get("cronaca") else "assente")
    return stats


def main(argv=None) -> int:
    from .update import parse_giornate
    ap = argparse.ArgumentParser(description="Aggiorna i campionati della Lega Basket Femminile")
    ap.add_argument("--campionati", default=",".join(CAMPIONATI))
    ap.add_argument("--giornate", default=None)
    ap.add_argument("--stagione", default=config.STAGIONE)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--foto", action="store_true", help="salva solo le foto delle giocatrici già importate")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = RateLimitedClient(min_interval=INTERVALLO_S)
    client.session.headers["Referer"] = SITO + "/"
    conn = db.connect(args.db)
    if args.foto:
        n = foto_stagione(conn, client, args.stagione)
        conn.close()
        log.info("Femminile %s: %d foto salvate", args.stagione, n)
        return 0
    errori = []
    for camp in [c.strip() for c in args.campionati.split(",") if c.strip() in CAMPIONATI]:
        s = aggiorna(conn, client, camp, args.stagione, parse_giornate(args.giornate))
        log.info("%s: %d giornate, %d partite nuove, %d errori", camp, s["giornate"], s["nuove"], len(s["errori"]))
        db.salva_loghi(conn, s["loghi"])
        errori += s["errori"]
    conn.close()
    log.info("Richieste HTTP effettuate: %d", client.n_requests)
    if errori:
        log.error("Partite non importate (%d):\n  %s", len(errori), "\n  ".join(errori))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
