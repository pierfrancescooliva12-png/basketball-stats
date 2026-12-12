"""Controllo di funzionamento di ASSIST: avvisa per email quando qualcosa non va.

Controlla:
- che l'ultimo aggiornamento dei dati riuscito non sia troppo vecchio (risultati non aggiornati);
- che gli ultimi aggiornamenti non siano tutti falliti;
- che le verifiche giornaliere (test e inglese dei report) girino e passino;
- che sito e piattaforma rispondano.

Gira in GitHub Actions (controllo.yml), avviato dal programma su Cloudflare e, come riserva, da
GitHub. Usa solo la libreria standard: parte in pochi secondi. L'avviso va a ALLARME_A (altrimenti
all'indirizzo dei contatti) con i segreti SMTP_*; un avviso uguale non si ripete prima di 12 ore.
Nei log (pubblici) nessun indirizzo email.

    python -m basket.controllo_servizio            # controlla, avvisa, esce con 1 se c'è un problema
    python -m basket.controllo_servizio --prova    # controlla e stampa, senza email
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import smtplib
import sys
import urllib.error
import urllib.request
from email.message import EmailMessage

from . import config

API = "https://api.github.com"
ORE_AGGIORNAMENTO = 8        # oltre queste ore senza un aggiornamento riuscito: avviso
ORE_VERIFICHE = 30           # verifiche giornaliere: almeno una ogni 30 ore
ORE_RIPETIZIONE = 12         # lo stesso avviso non si ripete prima di queste ore
INDIRIZZI = {"sito": "https://assistscouting.com",
             "piattaforma": "https://app.assistscouting.com/_stcore/health"}


def _quando(testo: str) -> dt.datetime:
    return dt.datetime.fromisoformat(testo.replace("Z", "+00:00"))


def _ore(da: dt.datetime, ora: dt.datetime) -> float:
    return (ora - da).total_seconds() / 3600


def _github(percorso: str) -> dict:
    req = urllib.request.Request(f"{API}/repos/{os.environ['GITHUB_REPOSITORY']}/{percorso}", headers={
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "assist-controllo"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def esecuzioni(workflow: str, **filtri) -> list[dict]:
    """Le ultime esecuzioni di un workflow sul ramo principale (le più recenti prima)."""
    q = "&".join([f"{k}={v}" for k, v in filtri.items()] + ["branch=main", "per_page=10"])
    return _github(f"actions/workflows/{workflow}/runs?{q}").get("workflow_runs", [])


def risponde(url: str) -> int | None:
    """Il codice HTTP (None se non risponde)."""
    req = urllib.request.Request(url, headers={"User-Agent": "assist-controllo"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def problemi_aggiornamenti(riusciti: list[dict], conclusi: list[dict], ora: dt.datetime) -> list[str]:
    out = []
    if not riusciti:
        out.append("Nessun aggiornamento dei dati riuscito tra gli ultimi registrati.")
    else:
        ore = _ore(_quando(riusciti[0]["updated_at"]), ora)
        if ore > ORE_AGGIORNAMENTO:
            out.append(f"L'ultimo aggiornamento dei dati riuscito è di {ore:.0f} ore fa: i risultati "
                       "sulla piattaforma possono non essere aggiornati.")
    ultimi = [r for r in conclusi if r.get("conclusion") in ("success", "failure")][:3]
    if len(ultimi) == 3 and all(r["conclusion"] == "failure" for r in ultimi):
        out.append("Gli ultimi 3 aggiornamenti dei dati sono falliti (alcune partite non importate).")
    return out


def problemi_verifiche(conclusi: list[dict], ora: dt.datetime) -> list[str]:
    recenti = [r for r in conclusi if _ore(_quando(r["updated_at"]), ora) <= ORE_VERIFICHE]
    if not recenti:
        return [f"Le verifiche giornaliere (test e inglese dei report) non girano da più di {ORE_VERIFICHE} ore."]
    if recenti[0].get("conclusion") == "failure":
        return ["Le ultime verifiche giornaliere sono fallite: test o report in inglese da sistemare."]
    return []


def problemi_online(codici: dict[str, int | None]) -> list[str]:
    return [f"{nome.capitalize()} non risponde ({'nessuna risposta' if c is None else f'HTTP {c}'})."
            for nome, c in codici.items() if c != 200]


def da_avvisare(precedenti: list[dict], ora: dt.datetime) -> bool:
    """Si manda l'email se il controllo precedente era andato bene, o se l'ultimo avviso è vecchio."""
    conclusi = [r for r in precedenti if r.get("status") == "completed"]
    if not conclusi or conclusi[0].get("conclusion") != "failure":
        return True
    ultimo_ok = next((r for r in conclusi if r.get("conclusion") == "success"), None)
    falliti = [r for r in conclusi if r.get("conclusion") == "failure"
               and (ultimo_ok is None or _quando(r["created_at"]) > _quando(ultimo_ok["created_at"]))]
    primo = min(_quando(r["created_at"]) for r in falliti)
    # dall'inizio del problema: avviso subito (fatto dal primo controllo fallito), poi ogni 12 ore
    return int(_ore(primo, ora) // ORE_RIPETIZIONE) > int(_ore(primo, _quando(conclusi[0]["created_at"])) // ORE_RIPETIZIONE)


def manda(problemi: list[str]) -> None:
    dest = os.environ.get("ALLARME_A") or config.CONTATTO
    m = EmailMessage()
    m["From"] = os.environ.get("MITTENTE") or os.environ.get("SMTP_USER", "")
    m["To"], m["Subject"] = dest, "ASSIST · qualcosa non funziona"
    righe = "\n".join(f"- {p}" for p in problemi)
    run = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions"
    m.set_content(f"Il controllo automatico di ASSIST ha trovato questi problemi:\n\n{righe}\n\n"
                  f"Dettagli delle esecuzioni: {run}\n")
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=60) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        s.send_message(m)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Controllo di funzionamento di ASSIST")
    ap.add_argument("--prova", action="store_true", help="solo controllo, senza email")
    a = ap.parse_args(argv)
    ora = dt.datetime.now(dt.UTC)
    problemi: list[str] = []
    try:
        problemi += problemi_aggiornamenti(esecuzioni("update.yml", status="success"),
                                          esecuzioni("update.yml", status="completed"), ora)
        problemi += problemi_verifiche(esecuzioni("verifiche.yml", status="completed"), ora)
    except (urllib.error.URLError, KeyError, TimeoutError) as e:
        problemi.append(f"Non riesco a leggere lo stato degli aggiornamenti da GitHub ({type(e).__name__}).")
    problemi += problemi_online({nome: risponde(url) for nome, url in INDIRIZZI.items()})
    if not problemi:
        print("Tutto in ordine.")
        return 0
    for p in problemi:
        print(f"::error::{p}")
    if a.prova or not os.environ.get("SMTP_HOST"):
        return 1
    try:
        avvisare = da_avvisare(esecuzioni("controllo.yml"), ora)
    except (urllib.error.URLError, KeyError, TimeoutError):
        avvisare = True
    if avvisare:
        manda(problemi)
        print("Avviso inviato per email.")
    else:
        print("Avviso già inviato di recente: nessuna nuova email.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
