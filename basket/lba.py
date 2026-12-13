"""Lega Basket Serie A (maschile) nello stesso database dell'LNP.

Fonte: il sito della LBA (www.legabasket.it/api/championships/...), che pubblica per ogni partita
calendario, tabellino e cronaca azione per azione, con i cambi (chi entra e chi esce) e le coordinate
dei tiri nello stesso sistema delle statistiche FIBA (percentuale del campo).

Le partite si salvano nel formato delle LNP (calendario, partite, box score, cronaca e quintetti),
quindi report e piattaforma funzionano senza modifiche. I quintetti vengono dai cambi registrati,
come per il femminile (lbf.quintetti).

Esempi:
    python -m basket.lba                              # stagione in corso
    python -m basket.lba --stagione x2526 --giornate 1-5
"""

import argparse
import logging
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from . import config, db
from . import lbf as F
from . import pbp as P
from .client import RateLimitedClient
from .genius import dalla_fonte

log = logging.getLogger("basket.lba")

SITO = "https://www.legabasket.it"
API = SITO + "/api/championships"
INTERVALLO_S = 1.0
ROMA = ZoneInfo("Europe/Rome")
CAMPIONATO = "lba"
CAMPIONATI = {CAMPIONATO: "Serie A"}
GIORNATE_MAX = 40
GIORNATE_MANCANTI_STOP = 2
BASE_SQUADRE = 800_000_000         # gli id squadra LBA non si sovrappongono a quelli LNP


def squadra_id(team_id) -> int:
    return BASE_SQUADRE + int(team_id)


def giocatore_id(player_id) -> str:
    return f"LBA{int(player_id)}"


# ------------------------------------------------------------------ lettura

def _json(client: RateLimitedClient, url: str, params: dict | None = None) -> dict | None:
    r = client.get(url, params=params)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def competizione(client, stagione: str) -> int | None:
    """Id della regular season della stagione (x2627 -> anno 2026)."""
    anno = 2000 + int(stagione[1:3])
    d = _json(client, f"{API}/get-championships", {"items": 1000, "cs_id": 1}) or {}
    for c in d.get("competitions", []):
        if c.get("year") == anno and c.get("ctype_code") == "RS":
            return int(c["id"])
    return None


def giornata(client, comp: int, n: int) -> list[dict]:
    d = _json(client, f"{API}/get-championships-calendar-by-id", {"id": comp, "d": n}) or {}
    return d.get("matches") or []


def calendario(partite: list[dict], stagione: str, cdn: str = "https://lba-media.s3.eu-south-1.amazonaws.com") \
        -> list[dict]:
    out = []
    for m in partite:
        inizio = datetime.fromisoformat(m["match_datetime"]).astimezone(ROMA) if m.get("match_datetime") else None
        finita = str(m.get("game_status")) == "2"
        out.append({
            "gameid": f"{CAMPIONATO}_{m['id']}", "lba_id": int(m["id"]), "campionato": CAMPIONATO,
            "stagione": stagione, "giornata": int(m["number"]),
            "data": inizio.date().isoformat() if inizio else None,
            "ora": inizio.strftime("%H:%M") if inizio else None,
            "squadra_casa_id": squadra_id(m["h_team_id"]), "squadra_casa": m["h_team_name"],
            "squadra_ospite_id": squadra_id(m["v_team_id"]), "squadra_ospite": m["v_team_name"],
            "punti_casa": m.get("home_final_score") if finita else None,
            "punti_ospite": m.get("visitor_final_score") if finita else None,
            "palazzetto": m.get("plant_name"), "stato": "finished" if finita else "ready", "stream_url": None,
            "loghi": {squadra_id(m["h_team_id"]): f"{cdn}/{m['home_logo_key']}" if m.get("home_logo_key") else None,
                      squadra_id(m["v_team_id"]): f"{cdn}/{m['v_logo_key']}" if m.get("v_logo_key") else None},
        })
    return out


# ------------------------------------------------------------------ tabellino

def _riga(r: dict) -> dict:
    g = lambda k: int(r.get(k) or 0)
    return {"minuti": round((r.get("sec") or 0) / 60, 2), "punti": g("pun"),
            "t2m": g("t2_r"), "t2a": g("t2_t"), "t3m": g("t3_r"), "t3a": g("t3_t"),
            "tlm": g("tl_r"), "tla": g("tl_t"), "rimb_off": g("rimbalzi_o"), "rimb_dif": g("rimbalzi_d"),
            "rimb_tot": g("rimbalzi_t"), "assist": g("ass"), "perse": g("palle_p"), "recuperate": g("palle_r"),
            "stoppate": g("stoppate_dat"), "stoppate_subite": g("stoppate_sub"), "falli_commessi": g("falli_c"),
            "falli_subiti": g("falli_sf"), "valutazione": g("val_lega")}


def _cognome(s: str) -> str:
    """Cognome in maiuscolo del tabellino LBA in forma leggibile (MCGRUDER -> McGruder)."""
    t = (s or "").strip().title()
    return re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), t)


def nomi_cronaca(pbp: dict | None) -> dict[str, str]:
    """giocatore_id -> nome scritto come nella cronaca (maiuscole corrette, es. «Della Valle»)."""
    out = {}
    for a in ((pbp or {}).get("pbp") or {}).get("actions") or []:
        pid, cog = a.get("player_id"), (a.get("player_surname") or "").strip()
        if pid and cog and not cog.isupper():
            out[giocatore_id(pid)] = f"{(a.get('player_name') or '').strip()} {cog}".strip()
    return out


def tabellino(scores: dict, match: dict) -> dict:
    """Il box score nel formato di scraper.parse_boxscore (per lato giocatori, totali, riga «Squadra»)."""
    s = scores["scores"]
    box = {}
    for k, lato, tid in (("ht", "casa", match["h_team_id"]), ("vt", "ospite", match["v_team_id"])):
        giocatori = [{"giocatore_id": giocatore_id(r["player_id"]),
                      "nome": f"{(r.get('player_name') or '').strip()} {_cognome(r.get('player_surname'))}".strip(),
                      "numero": str(r.get("player_num")) if r.get("player_num") is not None else None,
                      "quintetto": str(r.get("sf")) == "1", "oer": r.get("val_oer"), **_riga(r)}
                     for r in s[k]["rows"]]
        sq_raw = s[k].get("team") or {}
        sq = {"rimb_off": int(sq_raw.get("rimbalzi_o") or 0), "rimb_dif": int(sq_raw.get("rimbalzi_d") or 0),
              "perse": int(sq_raw.get("palle_p") or 0)}
        tot = _riga(s[k]["totals"])
        tot["minuti"] = round((s[k]["totals"].get("sec") or 12000) / 60, 2)
        box[lato] = {"id": squadra_id(tid), "giocatori": giocatori, "totali": tot, "riga_squadra": sq}
    box["parziali"] = []
    for i, q in enumerate(("q1", "q2", "q3", "q4"), start=1):
        box["parziali"].append({"periodo": i, "casa": match.get(f"{q}_hs") or 0, "ospite": match.get(f"{q}_vs") or 0})
    if match.get("ot_hs") or match.get("ot_vs"):
        box["parziali"].append({"periodo": 5, "casa": match["ot_hs"], "ospite": match["ot_vs"]})
    return box


# ------------------------------------------------------------------ cronaca

TIPI = {"2 punti segnato": "tiro2_fatto", "2 punti sbagliato": "tiro2_sbagliato",
        "3 punti segnato": "tiro3_fatto", "3 punti sbagliato": "tiro3_sbagliato",
        "Tiro libero segnato": "tl_fatto", "Tiro libero sbagliato": "tl_sbagliato",
        "Rimbalzo offensivo": "rimb_off", "Rimbalzo difensivo": "rimb_dif",
        "Rimbalzi offensivi di squadra": "rimb_off", "Rimbalzi difensivi di squadra": "rimb_dif",
        "Assist": "assist", "Palla persa": "persa", "Palla persa di squadra": "persa",
        "Palle perse di squadra": "persa",
        "Palla recuperata": "recupero", "Stoppata": "stoppata", "Stoppata subita": "stoppata_subita",
        "Fallo commesso": "fallo", "Fallo Subito": "fallo_subito", "Ingresso": "cambio", "Uscita": "uscita",
        "Time Out": "timeout"}
FALLI_TECNICI = {"tecnico", "tecnico categoria 1", "tecnico categoria 2", "tecnico allenatore", "tecnico squadra",
                 "espulsione", "espulsione allenatore"}


def _secondi(a: dict) -> tuple[int, int]:
    """(periodo, secondi dall'inizio della partita): minute e seconds sono il tempo trascorso nel periodo."""
    per = int(a.get("period") or 1)
    dentro = int(a.get("minute") or 0) * 60 + int(a.get("seconds") or 0)
    if per <= 4:
        return per, (per - 1) * 600 + min(dentro, 600)
    return per, 2400 + (per - 5) * 300 + min(dentro, 300)


def _punteggio(s) -> tuple[int, int] | None:
    try:
        c, o = (int(x) for x in str(s).split("-"))
        return c, o
    except (TypeError, ValueError):
        return None


def cronaca(pbp: dict, box: dict) -> list[dict]:
    """Gli eventi nel formato ASSIST, in ordine cronologico, con x, y dei tiri e i cambi in uscita."""
    ht = pbp["pbp"]["ht_id"]
    noti = {lato: {g["giocatore_id"] for g in box[lato]["giocatori"]} for lato in ("casa", "ospite")}
    azioni = sorted(pbp["pbp"]["actions"], key=lambda a: (_secondi(a)[1], a.get("order") or 0))
    eventi, punti = [], (0, 0)
    for a in azioni:
        tipo = TIPI.get(a.get("description"))
        if tipo is None or a.get("team_id") is None:
            continue
        lato = "casa" if a["team_id"] == ht else "ospite"
        q = [x for x in (a.get("action_1_qualifier_description"), a.get("action_2_qualifier_description")) if x]
        if tipo == "fallo" and any(x in FALLI_TECNICI for x in q):
            tipo = "fallo_tecnico"
        gid = giocatore_id(a["player_id"]) if a.get("player_id") else None
        if gid not in noti[lato]:
            gid = None
        zona = None
        if tipo.startswith("tiro3"):
            zona = "tre"
        elif tipo.startswith("tiro2"):
            zona = "schiacciata" if a.get("dunk") or "Schiacciata" in q else \
                "area" if a.get("in_area") else "fuori_area"
        punti = _punteggio(a.get("score")) or punti
        situazioni = ["fastbreak"] if "contropiede" in q else []
        if a.get("in_area") and tipo.startswith("tiro2"):
            situazioni.append("pointsinthepaint")
        per, sec = _secondi(a)
        eventi.append({"n": len(eventi), "periodo": per, "secondi": sec, "lato": lato, "giocatore_id": gid,
                       "tipo": tipo, "zona": zona, "di_squadra": gid is None,
                       "punti_casa": punti[0], "punti_ospite": punti[1],
                       "x": a.get("x") if tipo.startswith("tiro") else None,
                       "y": a.get("y") if tipo.startswith("tiro") else None,
                       "sotto": q[0] if q else None, "situazioni": ",".join(situazioni) or None})
    return eventi


# ------------------------------------------------------------------ aggiornamento

def importa_partita(conn, client, g: dict) -> dict:
    match = (_json(client, f"{API}/get-championships-matches-by-id", {"id": g["lba_id"]}) or {}).get("match")
    scores = _json(client, f"{API}/get-championships-matches-scores-by-id", {"id": g["lba_id"]})
    if not match or not scores or not (scores.get("scores") or {}).get("ht"):
        raise ValueError("tabellino non disponibile")
    box = tabellino(scores, match)
    for lato, chiave in (("casa", "punti_casa"), ("ospite", "punti_ospite")):
        somma, tot = sum(x["punti"] for x in box[lato]["giocatori"]), box[lato]["totali"]["punti"]
        if g[chiave] is not None and g[chiave] != tot:
            raise ValueError(f"punti {lato}: totale {tot}, calendario {g[chiave]}")
        if somma != tot:
            log.warning("%s: punti %s dei giocatori %d, totale ufficiale %d", g["gameid"], lato, somma, tot)
    # la cronaca si scarica prima di salvare: se il sito non risponde la partita resta da
    # importare e si riprova all'aggiornamento successivo
    pbp = _json(client, f"{API}/get-championships-matches-play-by-play", {"id": g["lba_id"]})
    nomi = nomi_cronaca(pbp)
    for lato in ("casa", "ospite"):
        for x in box[lato]["giocatori"]:
            x["nome"] = nomi.get(x["giocatore_id"], x["nome"])
    db.save_partita(conn, g, box, f"{SITO}/game/{g['lba_id']}")
    if not pbp or not (pbp.get("pbp") or {}).get("actions"):
        return {"cronaca": False}
    eventi = cronaca(pbp, box)
    pid = db.partita_id(g["stagione"], g["gameid"])
    qual = P.quality(eventi, (box["casa"]["totali"]["punti"], box["ospite"]["totali"]["punti"]))
    stints, q2 = F.quintetti(eventi, box)
    for s in stints:
        s["squadra_id"] = box[s["lato"]]["id"]
    qual |= {"zone_affidabili": True, "quintetti_ok": bool(q2["quintetti_ok"] and qual["punteggio_ok"]),
             "errore_minuti": q2["errore_minuti"]}
    db.save_pbp(conn, pid, box["casa"]["id"], box["ospite"]["id"], {"eventi": eventi}, stints, qual)
    return {"cronaca": True, **qual}


def aggiorna(conn, client, stagione: str, giornate: set[int] | None = None) -> dict:
    stats = {"giornate": 0, "nuove": 0, "errori": [], "loghi": {}}
    comp = competizione(client, stagione)
    if comp is None:
        stats["errori"].append(f"{stagione}: regular season non trovata sul sito LBA")
        return stats
    db.upsert_campionato(conn, CAMPIONATO, stagione, config.CAMPIONATI.get(CAMPIONATO, "Serie A"))
    conn.commit()
    gia = db.downloaded_ids(conn)
    mancanti = 0
    for n in range(1, GIORNATE_MAX + 1):
        if giornate and n not in giornate:
            continue
        try:
            partite = calendario(giornata(client, comp, n), stagione)
        except (requests.RequestException, RuntimeError, ValueError, KeyError) as exc:
            stats["errori"].append(f"giornata {n}: {exc}")
            continue
        if not partite:
            mancanti += 1
            if mancanti >= GIORNATE_MANCANTI_STOP:
                break
            continue
        mancanti = 0
        stats["giornate"] += 1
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
            except (requests.RequestException, RuntimeError, ValueError, KeyError, StopIteration) as exc:
                if dalla_fonte(exc):                   # si riprova al prossimo aggiornamento
                    log.warning("%s: %s (in attesa della fonte)", pid, exc)
                    continue
                log.error("%s: %s", pid, exc)
                stats["errori"].append(f"{pid}: {exc}")
                continue
            gia.add(pid)
            stats["nuove"] += 1
            log.info("Serie A %d: %s %s-%s %s · %s", n, g["squadra_casa"], g["punti_casa"], g["punti_ospite"],
                     g["squadra_ospite"], ("quintetti esatti" if q.get("quintetti_ok") else
                                          "quintetti da verificare") if q.get("cronaca") else "cronaca assente")
    return stats


RUOLI = {"Playmaker": "Play", "Play": "Play", "Guardia": "Guardia", "Ala": "Ala", "Centro": "Centro",
         "Play/Guardia": "Play/Guardia", "Guardia/Ala": "Guardia/Ala", "Ala/Centro": "Ala/Centro",
         "Ala grande": "Ala/Centro", "Ala Grande": "Ala/Centro"}


def info_giocatore(d: dict) -> dict:
    """Anagrafica e foto dalla scheda del giocatore sul sito LBA (get-player-by-id)."""
    p, cdn = d.get("player") or {}, d.get("cdn_url") or "https://lba-media.s3.eu-south-1.amazonaws.com"
    ruolo = p.get("player_role_description")
    return {"data_nascita": p.get("birth_date"), "nazionalita": p.get("player_alpha3"),
            "altezza_cm": p.get("height") or None, "peso_kg": p.get("weight") or None,
            "societa": p.get("team_name"), "ruolo": RUOLI.get(ruolo, ruolo),
            "maglia": p.get("player_number") or None,
            "foto_url": f"{cdn}/{p['photo_picture_key']}" if p.get("photo_picture_key") else None}


def anagrafica(conn, client, massimo: int = 120) -> int:
    """Anagrafica e foto dei giocatori di Serie A che non l'hanno ancora (prima la stagione in corso)."""
    righe = conn.execute(
        "SELECT g.giocatore_id FROM giocatori g LEFT JOIN giocatori_info i USING (giocatore_id) "
        "WHERE g.giocatore_id LIKE 'LBA%' AND i.giocatore_id IS NULL "
        "ORDER BY EXISTS (SELECT 1 FROM box_giocatore b JOIN partite p USING (partita_id) "
        "                 WHERE b.giocatore_id = g.giocatore_id AND p.stagione = ?) DESC, g.giocatore_id "
        "LIMIT ?", (config.STAGIONE, massimo)).fetchall()
    n = 0
    for (gid,) in righe:
        try:
            d = _json(client, f"{SITO}/api/players/get-player-by-id", {"id": gid[3:]})
        except (RuntimeError, requests.RequestException, ValueError) as e:
            log.warning("%s: scheda non disponibile (%s)", gid, e)
            continue
        if d and d.get("player"):
            db.save_player_info(conn, gid, info_giocatore(d))
            n += 1
    return n


def correggi_nomi(conn, client, stagione: str) -> int:
    """Riscrive i nomi dei giocatori LBA già salvati con le maiuscole della cronaca."""
    righe = conn.execute(
        "SELECT DISTINCT gameid FROM partite WHERE stagione = ? AND campionato_id = ?",
        (stagione, CAMPIONATO)).fetchall()
    n = 0
    for (gid,) in righe:
        lba_id = str(gid).split("_")[-1]
        try:
            pbp = _json(client, f"{API}/get-championships-matches-play-by-play", {"id": lba_id})
        except (RuntimeError, requests.RequestException, ValueError) as e:
            log.warning("%s: cronaca non disponibile (%s)", gid, e)
            continue
        for g_id, nome in nomi_cronaca(pbp).items():
            n += conn.execute("UPDATE giocatori SET nome = ? WHERE giocatore_id = ? AND nome != ?",
                              (nome, g_id, nome)).rowcount
    conn.commit()
    return n


def main(argv=None) -> int:
    from .update import parse_giornate
    ap = argparse.ArgumentParser(description="Aggiorna la Lega Basket Serie A")
    ap.add_argument("--giornate", default=None)
    ap.add_argument("--stagione", default=config.STAGIONE)
    ap.add_argument("--db", default=str(config.DB_PATH))
    ap.add_argument("--nomi", action="store_true", help="corregge solo le maiuscole dei nomi già salvati")
    ap.add_argument("--foto", action="store_true", help="solo anagrafica e foto dei giocatori che non le hanno")
    ap.add_argument("--anagrafica", type=int, default=120, help="massimo giocatori di cui scaricare scheda e foto")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = RateLimitedClient(min_interval=INTERVALLO_S)
    client.session.headers["Referer"] = SITO + "/"
    conn = db.connect(args.db)
    if args.foto:
        n = anagrafica(conn, client, 2000)
        conn.close()
        log.info("Serie A: anagrafica e foto di %d giocatori", n)
        return 0
    if args.nomi:
        n = correggi_nomi(conn, client, args.stagione)
        conn.close()
        log.info("Serie A %s: %d nomi corretti", args.stagione, n)
        return 0
    try:
        s = aggiorna(conn, client, args.stagione, parse_giornate(args.giornate))
    except RuntimeError as e:
        if not str(e).startswith("Impossibile scaricare"):
            raise
        # sito della lega che non risponde nemmeno per l'elenco delle giornate: si riprova al
        # prossimo aggiornamento senza far fallire l'esito
        conn.close()
        log.warning("Serie A: sito della lega non raggiungibile, si riprova al prossimo aggiornamento (%s)", e)
        return 0
    db.salva_loghi(conn, s["loghi"])
    if args.anagrafica:
        log.info("Serie A: anagrafica e foto di %d giocatori", anagrafica(conn, client, args.anagrafica))
    conn.close()
    log.info("Serie A: %d giornate, %d partite nuove, %d errori · richieste HTTP %d",
             s["giornate"], s["nuove"], len(s["errori"]), client.n_requests)
    # sito della lega che non risponde (errori 500, tempi scaduti): si riprova al prossimo
    # aggiornamento, come per le altre leghe, senza far fallire l'esito
    fonte = [e for e in s["errori"] if "Impossibile scaricare" in e]
    errori = [e for e in s["errori"] if e not in fonte]
    if fonte:
        log.warning("Giornate in attesa del sito della lega (%d), si riprova al prossimo aggiornamento:\n  %s",
                    len(fonte), "\n  ".join(fonte))
    if errori:
        log.error("Partite non importate (%d):\n  %s", len(errori), "\n  ".join(errori))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
