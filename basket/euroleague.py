"""EuroLeague ed EuroCup nello stesso database dell'LNP.

Fonte: le API pubbliche di Euroleague Basketball. Il calendario viene da api-live.euroleague.net
(v2: partite, risultati, loghi, rose con foto e anagrafica); per ogni partita giocata tabellino,
cronaca azione per azione (con i cambi: chi entra e chi esce) e tiri con le coordinate vengono da
live.euroleague.net/api (Boxscore, PlayByPlay, Points).

Le partite si salvano nel formato delle LNP (calendario, partite, box score, cronaca e quintetti),
quindi report e piattaforma funzionano senza modifiche. I quintetti vengono dai cambi registrati,
come per la Serie A e il femminile (lbf.quintetti).

Esempi:
    python -m basket.euroleague                                   # EuroLeague ed EuroCup, stagione in corso
    python -m basket.euroleague --campionati eurocup --giornate 1-3 --db /tmp/prova.sqlite
"""

import argparse
import logging
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from . import config, db, nomi
from . import lbf as F
from . import pbp as P
from .client import RateLimitedClient
from .genius import dalla_fonte

log = logging.getLogger("basket.euroleague")

API = "https://api-live.euroleague.net/v2"
LIVE = "https://live.euroleague.net/api"
INTERVALLO_S = 1.0
ROMA = ZoneInfo("Europe/Rome")
# campionato ASSIST -> (codice della competizione, nome, sito per i link alle partite)
COMPETIZIONI = {
    "euroleague": ("E", "EuroLeague", "https://www.euroleaguebasketball.net/euroleague"),
    "eurocup": ("U", "EuroCup", "https://www.euroleaguebasketball.net/eurocup"),
}
BASE_SQUADRE = 700_000_000          # LNP fino a qualche milione, Serie A da 800 milioni, LBF da 900
_ALFABETO = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def codice_stagione(camp: str, stagione: str) -> str:
    """x2627 -> E2026 (EuroLeague) / U2026 (EuroCup)."""
    return f"{COMPETIZIONI[camp][0]}{2000 + int(stagione[1:3])}"


def squadra_id(camp: str, codice: str) -> int:
    """Un numero stabile per il club: il codice (fino a 4 lettere o cifre) in base 36, separato per
    competizione (lo stesso codice può indicare club diversi in EuroLeague ed EuroCup)."""
    n = 0
    for c in codice.strip().upper()[:4].ljust(4, "0"):
        n = n * 36 + (_ALFABETO.index(c) if c in _ALFABETO else 0)
    return BASE_SQUADRE + (0 if COMPETIZIONI[camp][0] == "E" else 10_000_000) + n


def giocatore_id(player_id: str) -> str:
    """P011157 -> ELP011157 (lo stesso giocatore ha lo stesso codice in EuroLeague ed EuroCup)."""
    return "EL" + player_id.strip()


def nome_leggibile(s: str) -> str:
    """«MOTLEY, JOHNATHAN» -> «Johnathan Motley» (con McX, O'X e trattini)."""
    if not s:
        return ""
    cognome, _, nome = s.partition(",")
    out = f"{nome.strip()} {cognome.strip()}".strip().title()
    out = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), out)
    return re.sub(r"\b(Iv|Iii|Ii)\b", lambda m: m.group(1).upper(), out)


# ------------------------------------------------------------------ lettura

def _json(client: RateLimitedClient, url: str, params: dict | None = None):
    r = client.get(url, params=params)
    if r.status_code in (404, 204) or not r.content:
        return None
    r.raise_for_status()
    return r.json()


def partite_stagione(client, camp: str, stagione: str) -> list[dict]:
    d = _json(client, f"{API}/competitions/{COMPETIZIONI[camp][0]}/seasons/{codice_stagione(camp, stagione)}/games")
    return (d or {}).get("data") or []


def campionato(comp: str, m: dict) -> str:
    """Il campionato ASSIST della partita: l'EuroCup gioca la regular season in gironi, che come le
    A2 femminili sono campionati separati (classifiche e obiettivi per girone)."""
    if comp != "eurocup":
        return comp
    g = re.fullmatch(r"Group ([A-Z])", ((m.get("group") or {}).get("name") or "").strip())
    return f"eurocup_{g.group(1).lower()}" if g else "eurocup"


def _nome(club: dict) -> str:
    """Il nome abbreviato ufficiale («Partizan», non «Partizan Mozzart Bet Belgrade»): con il nome
    completo il nome breve di ASSIST darebbe la città, uguale per più club (Belgrado, Istanbul)."""
    nome = (club.get("abbreviatedName") or club.get("name") or club["code"]).strip()
    return nomi.FISSI.get(nome, nome)        # «Milan» → «Olimpia Milano», come nel resto della piattaforma


def calendario(partite: list[dict], camp: str, stagione: str) -> list[dict]:
    """Le partite della regular season (playoff e final four per ora restano fuori, come per la Serie A)."""
    out = []
    for m in partite:
        if (m.get("phaseType") or {}).get("code") != "RS":
            continue
        if m["local"]["club"].get("isVirtual") or m["road"]["club"].get("isVirtual"):
            continue
        utc = m.get("utcDate")
        inizio = datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(ROMA) if utc else None
        finita = bool(m.get("played"))
        casa, ospite = m["local"]["club"], m["road"]["club"]
        id_c, id_o = squadra_id(camp, casa["code"]), squadra_id(camp, ospite["code"])
        out.append({
            "gameid": f"{camp}_{m['gameCode']}", "codice": int(m["gameCode"]), "competizione": camp,
            "campionato": campionato(camp, m), "stagione": stagione, "giornata": int(m.get("round") or 0),
            "data": inizio.date().isoformat() if inizio else None,
            "ora": inizio.strftime("%H:%M") if inizio else None,
            "squadra_casa_id": id_c, "squadra_casa": _nome(casa), "codice_casa": casa["code"].strip(),
            "squadra_ospite_id": id_o, "squadra_ospite": _nome(ospite), "codice_ospite": ospite["code"].strip(),
            "punti_casa": m["local"].get("score") if finita else None,
            "punti_ospite": m["road"].get("score") if finita else None,
            "palazzetto": (m.get("venue") or {}).get("name"), "stato": "finished" if finita else "ready",
            "stream_url": None,
            "loghi": {id_c: (casa.get("images") or {}).get("crest"), id_o: (ospite.get("images") or {}).get("crest")},
        })
    return out


# ------------------------------------------------------------------ tabellino

def _minuti(s) -> float | None:
    """«14:08» -> 14.13; «DNP» o vuoto -> None (non è entrato)."""
    if not s or ":" not in str(s):
        return None
    mm, ss = str(s).split(":")[:2]
    return round(int(mm) + int(ss) / 60, 2)


def _riga(r: dict) -> dict:
    g = lambda k: int(r.get(k) or 0)
    return {"minuti": _minuti(r.get("Minutes")) or 0, "punti": g("Points"),
            "t2m": g("FieldGoalsMade2"), "t2a": g("FieldGoalsAttempted2"),
            "t3m": g("FieldGoalsMade3"), "t3a": g("FieldGoalsAttempted3"),
            "tlm": g("FreeThrowsMade"), "tla": g("FreeThrowsAttempted"),
            "rimb_off": g("OffensiveRebounds"), "rimb_dif": g("DefensiveRebounds"), "rimb_tot": g("TotalRebounds"),
            "assist": g("Assistances"), "perse": g("Turnovers"), "recuperate": g("Steals"),
            "stoppate": g("BlocksFavour"), "stoppate_subite": g("BlocksAgainst"),
            "falli_commessi": g("FoulsCommited"), "falli_subiti": g("FoulsReceived"), "valutazione": g("Valuation")}


def tabellino(bs: dict, g: dict) -> dict:
    """Il box score nel formato di scraper.parse_boxscore (per lato giocatori, totali, riga «Squadra»)."""
    stats = bs["Stats"]
    codici = [((s.get("PlayersStats") or [{}])[0].get("Team") or "").strip() for s in stats]
    i_casa = 1 if codici[1] == g["codice_casa"] and codici[0] != g["codice_casa"] else 0
    box = {}
    for lato, s in (("casa", stats[i_casa]), ("ospite", stats[1 - i_casa])):
        giocatori = []
        for r in s.get("PlayersStats") or []:
            if _minuti(r.get("Minutes")) is None or not (r.get("Player_ID") or "").strip():
                continue
            giocatori.append({"giocatore_id": giocatore_id(r["Player_ID"]), "nome": nome_leggibile(r.get("Player")),
                              "numero": str(r.get("Dorsal")).strip() or None, "quintetto": bool(r.get("IsStarter")),
                              "oer": None, **_riga(r)})
        t = s.get("tmr") or {}
        sq = {"rimb_off": int(t.get("OffensiveRebounds") or 0), "rimb_dif": int(t.get("DefensiveRebounds") or 0),
              "perse": int(t.get("Turnovers") or 0)}
        tot = _riga(s.get("totr") or {})
        tot["minuti"] = _minuti((s.get("totr") or {}).get("Minutes")) or 200.0
        # i totali ASSIST comprendono la riga «Squadra»
        tot["rimb_off"] = sum(x["rimb_off"] for x in giocatori) + sq["rimb_off"]
        tot["rimb_dif"] = sum(x["rimb_dif"] for x in giocatori) + sq["rimb_dif"]
        tot["rimb_tot"] = tot["rimb_off"] + tot["rimb_dif"]
        tot["perse"] = sum(x["perse"] for x in giocatori) + sq["perse"]
        box[lato] = {"id": g["squadra_casa_id" if lato == "casa" else "squadra_ospite_id"],
                     "giocatori": giocatori, "totali": tot, "riga_squadra": sq}
    quarti = bs.get("ByQuarter") or []
    if len(quarti) == 2:
        q_c, q_o = quarti[i_casa], quarti[1 - i_casa]
        chiavi = [k for k in q_c if k.startswith(("Quarter", "Extra"))]
        box["parziali"] = [{"periodo": n, "casa": int(q_c.get(k) or 0), "ospite": int(q_o.get(k) or 0)}
                           for n, k in enumerate(chiavi, start=1) if q_c.get(k) is not None]
    else:
        box["parziali"] = []
    return box


# ------------------------------------------------------------------ cronaca

TIPI = {"2FGM": "tiro2_fatto", "2FGA": "tiro2_sbagliato", "3FGM": "tiro3_fatto", "3FGA": "tiro3_sbagliato",
        "FTM": "tl_fatto", "FTA": "tl_sbagliato", "O": "rimb_off", "D": "rimb_dif", "AS": "assist",
        "TO": "persa", "ST": "recupero", "FV": "stoppata", "AG": "stoppata_subita",
        "CM": "fallo", "OF": "fallo", "RV": "fallo_subito", "IN": "cambio", "OUT": "uscita", "TOUT": "timeout"}
QUARTI = ("FirstQuarter", "SecondQuarter", "ThirdQuarter", "ForthQuarter", "ExtraTime")


def _tipo(codice: str) -> tuple[str | None, str | None]:
    """(tipo ASSIST, sottotipo) dal codice della cronaca EuroLeague."""
    if codice in TIPI:
        return TIPI[codice], ("offensive" if codice == "OF" else None)
    if codice.startswith("CMU"):                      # antisportivo (flagrant, disruptive)
        return "fallo", "unsportsmanlike"
    if codice.startswith("CMD"):                      # da espulsione
        return "fallo", "disqualifying"
    if codice.startswith(("CMT", "CMTI")) or codice in ("C", "B", "CMB"):
        return "fallo_tecnico", "technical"
    return None, None


VALORE = {"tiro2_fatto": 2, "tiro3_fatto": 3, "tl_fatto": 1}


def _secondi(e: dict, periodo: int) -> int:
    """Secondi dall'inizio della partita: MARKERTIME è il tempo che resta nel periodo."""
    durata, inizio = (600, (periodo - 1) * 600) if periodo <= 4 else (300, 2400 + (periodo - 5) * 300)
    t = (e.get("MARKERTIME") or "").strip()
    if ":" not in t:
        return inizio
    mm, ss = (int(x) for x in t.split(":")[:2])
    return inizio + durata - min(mm * 60 + ss, durata)


def coordinate(x_cm, y_cm) -> tuple[float | None, float | None]:
    """Coordinate EuroLeague (centimetri dal canestro: x lungo la larghezza, y verso metà campo) ->
    percentuale del campo come le statistiche FIBA (x lungo i 28 metri, y lungo i 15)."""
    if x_cm is None or y_cm is None:
        return None, None
    return round((157.5 + float(y_cm)) / 2800 * 100, 2), round(50 + float(x_cm) / 1500 * 100, 2)


def cronaca(pbp: dict, punti: dict | None, box: dict, g: dict) -> list[dict]:
    """Gli eventi nel formato ASSIST, in ordine cronologico, con x, y dei tiri e i cambi in uscita."""
    casa_a = (pbp.get("CodeTeamA") or "").strip() != g["codice_ospite"]
    lato_di = {(pbp.get("CodeTeamA") or "").strip(): "casa" if casa_a else "ospite",
               (pbp.get("CodeTeamB") or "").strip(): "ospite" if casa_a else "casa"}
    noti = {lato: {x["giocatore_id"] for x in box[lato]["giocatori"]} for lato in ("casa", "ospite")}
    tiri = {r.get("NUM_ANOT"): r for r in ((punti or {}).get("Rows") or [])}
    azioni = []
    for k, nome in enumerate(QUARTI, start=1):
        for e in pbp.get(nome) or []:
            per = k if k <= 4 else 5 + max(0, (int(e.get("MINUTE") or 41) - 41) // 5)
            azioni.append((_secondi(e, per), int(e.get("NUMBEROFPLAY") or 0), per, e))
    azioni.sort(key=lambda a: (a[0], a[1]))
    # punteggio dai canestri registrati: POINTS_A/B a volte arriva fuori ordine negli ultimi secondi
    eventi, punteggio = [], {"casa": 0, "ospite": 0}
    for sec, num, per, e in azioni:
        tipo, sotto = _tipo((e.get("PLAYTYPE") or "").strip())
        lato = lato_di.get((e.get("CODETEAM") or "").strip())
        if tipo is None or lato is None:
            continue
        punteggio[lato] += VALORE.get(tipo, 0)
        gid = giocatore_id(e["PLAYER_ID"]) if (e.get("PLAYER_ID") or "").strip() else None
        if gid not in noti[lato]:
            gid = None
        zona, x, y, situazioni = None, None, None, []
        if tipo.startswith("tiro"):
            t = tiri.get(num) or {}
            x, y = coordinate(t.get("COORD_X"), t.get("COORD_Y"))
            if tipo.startswith("tiro3"):
                zona = "tre"
            else:
                zona = "area" if F._in_area(x, y) else "fuori_area"
                if zona == "area":
                    situazioni.append("pointsinthepaint")
            for chiave, nome in (("FASTBREAK", "fastbreak"), ("SECOND_CHANCE", "secondchance"),
                                 ("POINTS_OFF_TURNOVER", "fromturnover")):
                if str(t.get(chiave) or "0") == "1":
                    situazioni.append(nome)
        casa_pt, ospite_pt = punteggio["casa"], punteggio["ospite"]
        eventi.append({"n": len(eventi), "periodo": per, "secondi": sec, "lato": lato, "giocatore_id": gid,
                       "tipo": tipo, "zona": zona, "di_squadra": gid is None,
                       "punti_casa": casa_pt, "punti_ospite": ospite_pt, "x": x, "y": y,
                       "sotto": sotto, "situazioni": ",".join(situazioni) or None})
    return eventi


# ------------------------------------------------------------------ aggiornamento

def importa_partita(conn, client, g: dict) -> dict:
    cs = codice_stagione(g["competizione"], g["stagione"])
    q = {"gamecode": g["codice"], "seasoncode": cs}
    bs = _json(client, f"{LIVE}/Boxscore", q)
    if not bs or len(bs.get("Stats") or []) != 2:
        raise ValueError("tabellino non disponibile")
    box = tabellino(bs, g)
    for lato, chiave in (("casa", "punti_casa"), ("ospite", "punti_ospite")):
        somma, tot = sum(x["punti"] for x in box[lato]["giocatori"]), box[lato]["totali"]["punti"]
        if g[chiave] is not None and g[chiave] != tot:
            raise ValueError(f"punti {lato}: totale {tot}, calendario {g[chiave]}")
        if somma != tot:
            log.warning("%s: punti %s dei giocatori %d, totale ufficiale %d", g["gameid"], lato, somma, tot)
    # la cronaca si scarica prima di salvare: se il sito non risponde la partita resta da
    # importare e si riprova all'aggiornamento successivo
    pbp = _json(client, f"{LIVE}/PlayByPlay", q)
    punti = _json(client, f"{LIVE}/Points", q)
    sito = COMPETIZIONI[g["competizione"]][2]
    db.save_partita(conn, g, box, f"{sito}/game-center/{cs[1:]}-{int(cs[1:]) + 1 - 2000}/x/{cs}/{g['codice']}/")
    if not pbp or not any(pbp.get(k) for k in QUARTI):
        return {"cronaca": False}
    eventi = cronaca(pbp, punti, box, g)
    pid = db.partita_id(g["stagione"], g["gameid"])
    qual = P.quality(eventi, (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]))
    stints, q2 = F.quintetti(eventi, box)
    for s in stints:
        s["squadra_id"] = box[s["lato"]]["id"]
    qual |= {"zone_affidabili": bool(punti and punti.get("Rows")),
             "quintetti_ok": bool(q2["quintetti_ok"] and qual["punteggio_ok"]), "errore_minuti": q2["errore_minuti"]}
    db.save_pbp(conn, pid, box["casa"]["id"], box["ospite"]["id"], {"eventi": eventi}, stints, qual)
    return {"cronaca": True, **qual}


def aggiorna(conn, client, camp: str, stagione: str, giornate: set[int] | None = None) -> dict:
    stats = {"giornate": 0, "nuove": 0, "errori": [], "loghi": {}}
    try:
        partite = calendario(partite_stagione(client, camp, stagione), camp, stagione)
    except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
        stats["errori"].append(f"{camp} {stagione}: calendario non disponibile ({exc})")
        return stats
    if not partite:
        return stats
    for c in sorted({g["campionato"] for g in partite}):
        db.upsert_campionato(conn, c, stagione, config.CAMPIONATI.get(c, COMPETIZIONI[camp][1]))
    if giornate:
        partite = [g for g in partite if g["giornata"] in giornate]
    stats["giornate"] = len({g["giornata"] for g in partite})
    for g in partite:
        stats["loghi"].update({k: v for k, v in g["loghi"].items() if v})
    db.save_calendario(conn, partite)
    conn.commit()
    gia = db.downloaded_ids(conn)
    for g in partite:
        pid = db.partita_id(stagione, g["gameid"])
        if g["stato"] != "finished" or pid in gia:
            continue
        try:
            q = importa_partita(conn, client, g)
        except (requests.RequestException, RuntimeError, ValueError, KeyError, StopIteration) as exc:
            if dalla_fonte(exc):                   # si riprova al prossimo aggiornamento
                log.warning("%s: %s (in attesa della fonte)", pid, exc)
                continue
            log.error("%s: %s", pid, exc)
            stats["errori"].append(f"{pid}: {exc}")
            continue
        gia.add(pid)
        stats["nuove"] += 1
        log.info("%s %d: %s %s-%s %s · %s", COMPETIZIONI[camp][1], g["giornata"], g["squadra_casa"],
                 g["punti_casa"], g["punti_ospite"], g["squadra_ospite"],
                 ("quintetti esatti" if q.get("quintetti_ok") else "quintetti da verificare")
                 if q.get("cronaca") else "cronaca assente")
    return stats


RUOLI = {"Guard": "Guardia", "Forward": "Ala", "Center": "Centro"}


def info_giocatore(p: dict) -> dict:
    """Anagrafica e foto dalla rosa della stagione (v2 people)."""
    per = p.get("person") or {}
    nascita = (per.get("birthDate") or "")[:10] or None
    return {"data_nascita": nascita, "nazionalita": (per.get("country") or {}).get("code"),
            "altezza_cm": per.get("height") or None, "peso_kg": per.get("weight") or None,
            "societa": (p.get("club") or {}).get("name"), "ruolo": RUOLI.get(p.get("positionName"), p.get("positionName")),
            "maglia": p.get("dorsal") or None,
            "foto_url": (p.get("images") or {}).get("headshot") or (per.get("images") or {}).get("headshot")}


def anagrafica(conn, client, camp: str, stagione: str) -> int:
    """Anagrafica e foto dei giocatori della competizione che non l'hanno ancora."""
    d = _json(client, f"{API}/competitions/{COMPETIZIONI[camp][0]}/seasons/{codice_stagione(camp, stagione)}/people",
              {"personType": "J"}) or {}
    mancanti = {r[0] for r in conn.execute(
        "SELECT g.giocatore_id FROM giocatori g LEFT JOIN giocatori_info i USING (giocatore_id) "
        "WHERE g.giocatore_id LIKE 'ELP%' AND (i.giocatore_id IS NULL OR i.foto_url IS NULL)").fetchall()}
    n = 0
    for p in d.get("data") or []:
        gid = giocatore_id("P" + str((p.get("person") or {}).get("code") or "").strip())
        if gid in mancanti:
            db.save_player_info(conn, gid, info_giocatore(p))
            mancanti.discard(gid)
            n += 1
    return n


def main(argv=None) -> int:
    from .update import parse_giornate
    ap = argparse.ArgumentParser(description="Aggiorna EuroLeague ed EuroCup")
    ap.add_argument("--campionati", default=",".join(COMPETIZIONI))
    ap.add_argument("--giornate", default=None)
    ap.add_argument("--stagione", default=config.STAGIONE)
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = RateLimitedClient(min_interval=INTERVALLO_S)
    client.session.headers["Referer"] = "https://www.euroleaguebasketball.net/"
    conn = db.connect(args.db)
    errori = []
    for camp in [c.strip() for c in args.campionati.split(",") if c.strip() in COMPETIZIONI]:
        s = aggiorna(conn, client, camp, args.stagione, parse_giornate(args.giornate))
        db.salva_loghi(conn, s["loghi"])
        try:
            n = anagrafica(conn, client, camp, args.stagione)
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            log.warning("%s: rose non disponibili (%s)", camp, exc)
            n = 0
        log.info("%s %s: %d giornate, %d partite nuove, %d errori, anagrafica di %d giocatori",
                 COMPETIZIONI[camp][1], args.stagione, s["giornate"], s["nuove"], len(s["errori"]), n)
        errori += s["errori"]
    conn.close()
    log.info("Richieste HTTP %d", client.n_requests)
    if errori:
        log.error("Partite non importate (%d):\n  %s", len(errori), "\n  ".join(errori))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
