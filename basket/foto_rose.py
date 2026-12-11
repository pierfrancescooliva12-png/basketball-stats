"""Foto dei giocatori dalle rose pubblicate dai siti delle leghe, per chi in archivio non ce l'ha.

Le partite salvano già le foto quando la fonte delle statistiche le ha; per alcune leghe la fonte
non le ha (o non per tutti), ma il sito della lega le pubblica nella pagina della squadra:

- Lega Basket Femminile: la rosa di ogni squadra (``rm/v1/teams/<squadra>.json``) con il codice
  della giocatrice, lo stesso da cui nasce il codice ASSIST, e la foto;
- Israele (Winner League): la pagina della squadra sul sito della lega, con nome e foto di ognuno.

    python -m basket.foto_rose                    # tutte le leghe
    python -m basket.foto_rose --leghe lbf

Le richieste si fanno solo per le leghe con giocatori ancora senza foto.
"""
from __future__ import annotations

import argparse
import html
import logging
import re
import unicodedata
from collections.abc import Callable

import requests

from . import config, db

log = logging.getLogger(__name__)

# lega -> (campionati, funzione che restituisce la rosa: elenco di {"id"| "nome", "foto"})
ROSE: dict[str, tuple[tuple[str, ...], Callable]] = {}


def rosa(lega: str, campionati: tuple[str, ...]):
    def registra(fn):
        ROSE[lega] = (campionati, fn)
        return fn
    return registra


# ------------------------------------------------------------------ abbinamento per nome

_SUFFISSI = {"jr", "sr", "ii", "iii", "iv"}


def chiave(nome: str) -> str:
    """«Ömer  Yurtseven Jr.» -> «omer yurtseven»: minuscole, senza accenti, punteggiatura e suffissi."""
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    parole = [p for p in re.sub(r"[^a-z ]+", " ", re.sub(r"['.]", "", s)).split() if p not in _SUFFISSI]
    return " ".join(parole)


def _corta(k: str) -> str:
    """«madison teonie christiana scott» -> «madison scott» (primo nome e cognome)."""
    p = k.split()
    return f"{p[0]} {p[-1]}" if len(p) > 1 else k


def _iniziale(k: str) -> str:
    """«itai shnaps» -> «i shnaps» (per le traslitterazioni diverse: Itai/Iati, Jaylen/Jalen)."""
    p = k.split()
    return f"{p[0][0]} {p[-1]}" if len(p) > 1 else k


def abbina(senza: dict[str, str], voci: list[dict]) -> dict[str, str]:
    """Codice ASSIST -> foto, per i giocatori ``senza`` (codice -> nome) che compaiono nelle ``voci``
    (con il codice o con il nome). Per nome: prima il nome intero, poi primo nome e cognome, poi
    iniziale e cognome; un nome che corrisponde a più voci con foto diverse non si abbina."""
    out = {}
    per_id = {v["id"]: v["foto"] for v in voci if v.get("id") and v.get("foto")}
    indici: list[dict[str, set]] = [{}, {}, {}]
    for v in voci:
        if v.get("nome") and v.get("foto"):
            k = chiave(v["nome"])
            indici[0].setdefault(k, set()).add(v["foto"])
            indici[1].setdefault(_corta(k), set()).add(v["foto"])
            indici[2].setdefault(_iniziale(k), set()).add(v["foto"])
    for gid, nome in senza.items():
        if gid in per_id:
            out[gid] = per_id[gid]
            continue
        k = chiave(nome)
        for indice, kk in zip(indici, (k, _corta(k), _iniziale(k)), strict=True):
            foto = indice.get(kk)
            if foto:
                if len(foto) == 1:
                    out[gid] = next(iter(foto))
                break
    return out


# ------------------------------------------------------------------ leghe

@rosa("lbf", ("lbf_a1", "lbf_a2_a", "lbf_a2_b"))
def rosa_lbf(client, stagione: str) -> list[dict]:
    from . import lbf
    r = client.get(f"{lbf.SITO}/it/squadre")
    r.raise_for_status()
    voci = []
    for slug in dict.fromkeys(re.findall(r'href="/it/squadre/([a-z0-9-]+)"', r.text)):
        d = lbf._json(client, f"{lbf.API}/teams/{slug}.json") or {}
        for x in d.get("current_roster") or []:
            p = x.get("player") or {}
            if p.get("id") and p.get("photo_url"):
                voci.append({"id": "LBF" + p["id"].replace("-", "")[:16], "foto": p["photo_url"],
                             "nome": f"{p.get('first_name') or ''} {p.get('last_name') or ''}"})
    return voci


def squadre_israele(testo: str) -> list[dict]:
    """Nome e foto dei giocatori nella pagina di una squadra del sito della lega israeliana."""
    from . import israele
    voci = []
    for src, alt in re.findall(r'href="player\.asp\?PlayerId=\d+[^"]*">\s*<div[^>]*>\s*<img src="([^"]+)" alt="([^"]+)"',
                               testo):
        if "default_player" in src:
            continue
        url = src if src.startswith("http") else israele.SITO + "/" + src.lstrip("/")
        voci.append({"nome": html.unescape(alt), "foto": url})
    return voci


@rosa("isr", ("isr",))
def rosa_israele(client, stagione: str) -> list[dict]:
    from . import israele
    r = client.get(f"{israele.SITO}/ws/ws.asmx/Games", params={
        "league_id": 0, "team_uid": 0, "cYear": israele._anno(stagione), "board_id": israele.TABELLONE,
        "board_round": 0, "team_id": 0, "game_id": 0})
    r.raise_for_status()
    squadre = {str(g.get(k)) for g in r.json().get("games") or [] for k in ("team1", "team2") if g.get(k)}
    voci = []
    for tid in sorted(squadre):
        rt = client.get(f"{israele.SITO}/team.asp", params={"TeamId": tid, "lang": "en"})
        if rt.status_code == 200:
            voci += squadre_israele(rt.text)
    return voci


# ------------------------------------------------------------------ archivio

def senza_foto(conn, campionati: tuple[str, ...], stagione: str) -> dict[str, str]:
    """Codice -> nome dei giocatori dei campionati, con minuti in stagione, ancora senza foto."""
    segni = ",".join("?" * len(campionati))
    righe = conn.execute(
        f"SELECT DISTINCT b.giocatore_id, g.nome FROM box_giocatore b JOIN partite p USING (partita_id) "
        f"JOIN giocatori g USING (giocatore_id) LEFT JOIN giocatori_info i USING (giocatore_id) "
        f"WHERE p.campionato_id IN ({segni}) AND p.stagione = ? AND COALESCE(i.foto_url, '') = ''",
        (*campionati, stagione)).fetchall()
    return {gid: nome for gid, nome in righe}


def salva(conn, foto: dict[str, str]) -> None:
    for gid, url in foto.items():
        if conn.execute("SELECT 1 FROM giocatori_info WHERE giocatore_id = ?", (gid,)).fetchone():
            conn.execute("UPDATE giocatori_info SET foto_url = ? WHERE giocatore_id = ?", (url, gid))
        else:
            db.save_player_info(conn, gid, {"foto_url": url})
    conn.commit()


def completa(conn, client, stagione: str, leghe: list[str] | None = None) -> dict[str, tuple[int, int]]:
    """Per ogni lega: (foto trovate, giocatori che ne erano senza)."""
    esiti = {}
    for lega, (campionati, fn) in ROSE.items():
        if leghe and lega not in leghe:
            continue
        senza = senza_foto(conn, campionati, stagione)
        if not senza:
            esiti[lega] = (0, 0)
            continue
        try:
            voci = fn(client, stagione)
        except (requests.RequestException, ValueError, KeyError) as exc:
            log.warning("%s: rose non lette (%s)", lega, exc)
            continue
        foto = abbina(senza, voci)
        salva(conn, foto)
        esiti[lega] = (len(foto), len(senza))
        log.info("%s: foto trovate per %d giocatori su %d che ne erano senza", lega, len(foto), len(senza))
    return esiti


def main(argv=None) -> int:
    from .client import RateLimitedClient
    ap = argparse.ArgumentParser(description="Foto dei giocatori dalle rose dei siti delle leghe")
    ap.add_argument("--leghe", default="", help="es. lbf,isr (vuoto = tutte)")
    ap.add_argument("--stagione", default=config.STAGIONE)
    ap.add_argument("--db", default=str(config.DB_PATH))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = db.connect(args.db)
    completa(conn, RateLimitedClient(min_interval=1.0), args.stagione,
             [x.strip() for x in args.leghe.split(",") if x.strip()] or None)
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
