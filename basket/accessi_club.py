"""Riepilogo giornaliero degli accessi dei club, per l'amministratore (e per il suo widget).

Legge dall'archivio utenze e registro delle attività e manda un'email privata con, per ogni
utenza di club: ultimo accesso, accessi di oggi, degli ultimi 7 giorni e in totale, pagine aperte
negli ultimi 7 giorni. In fondo all'email gli stessi dati in JSON, tra due righe di marcatori,
per chi li legge in automatico.

Gira in GitHub Actions (accessi_club.yml) con ARCHIVIO_URL e i segreti SMTP_*. L'email va a
ACCESSI_A, altrimenti all'account SMTP stesso. Nei log (pubblici) nessun nome né indirizzo.

    python -m basket.accessi_club           # manda l'email
    python -m basket.accessi_club --prova   # stampa solo quante utenze ci sono
"""
from __future__ import annotations

import argparse
import json
import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
OGGETTO = "ASSIST · accessi dei club"
INIZIO, FINE = "----- DATI ACCESSI (JSON) -----", "----- FINE DATI -----"


def _quando(testo) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(testo).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def riepilogo(utenti: list[dict], attivita: list[dict], adesso: datetime) -> dict:
    """Per ogni utenza di club (non gli amministratori): accessi e pagine. ``utenti``: username,
    club, ruolo, attivo, creato_il; ``attivita``: utente, tipo, quando."""
    oggi = adesso.astimezone(ROMA).date()
    da7 = adesso - timedelta(days=7)
    per = {}
    for u in utenti:
        if u.get("ruolo") == "admin" or not u.get("club"):
            continue
        per[u["username"]] = {"utente": u["username"], "club": u["club"], "attivo": bool(u.get("attivo", 1)),
                              "creato": str(u.get("creato_il") or "")[:10], "ultimo": None,
                              "oggi": 0, "sett": 0, "totale": 0, "pagine7": 0}
    avvisi = []
    for a in attivita:
        r = per.get(a.get("utente"))
        q = _quando(a.get("quando"))
        if a.get("tipo") == "ritmo":      # utenza messa in pausa per troppe pagine in poco tempo (ultime 24 ore)
            if q is not None and q >= adesso - timedelta(days=1):
                avvisi.append({"utente": a.get("utente"), "dettaglio": a.get("pagina") or "",
                               "quando": q.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            continue
        if r is None or q is None:
            continue
        if a.get("tipo") == "accesso":
            r["totale"] += 1
            r["sett"] += q >= da7
            r["oggi"] += q.astimezone(ROMA).date() == oggi
            if r["ultimo"] is None or q > _quando(r["ultimo"]):
                r["ultimo"] = q.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif a.get("tipo") == "pagina" and q >= da7:
            r["pagine7"] += 1
    # chi è entrato più di recente per primo, chi non è mai entrato in fondo
    righe = sorted(per.values(), key=lambda r: r["ultimo"] or "", reverse=True)
    return {"at": adesso.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "utenze": len(righe),
            "attive_oggi": sum(r["oggi"] > 0 for r in righe),
            "attive_sett": sum(r["sett"] > 0 for r in righe),
            "club": righe,
            "avvisi": sorted(avvisi, key=lambda x: x["quando"], reverse=True)}


def testo(dati: dict) -> str:
    def ora(s):
        q = _quando(s)
        return q.astimezone(ROMA).strftime("%d/%m %H:%M") if q else "mai"
    righe = [(f"Utenze dei club: {dati['utenze']} · attive oggi: {dati['attive_oggi']} · "
              f"negli ultimi 7 giorni: {dati['attive_sett']}"), ""]
    if dati.get("avvisi"):
        righe.append("ATTENZIONE · utenze messe in pausa nelle ultime 24 ore per troppe pagine in poco tempo:")
        righe += [f"- {x['utente']}: {x['dettaglio']} ({ora(x['quando'])})" for x in dati["avvisi"]]
        righe.append("")
    for r in dati["club"]:
        righe.append(f"- {r['club']} ({r['utente']}): ultimo accesso {ora(r['ultimo'])}, "
                     f"oggi {r['oggi']}, 7 giorni {r['sett']}, totale {r['totale']}, pagine 7 giorni {r['pagine7']}")
    righe += ["", INIZIO, json.dumps(dati, ensure_ascii=False), FINE]
    return "\n".join(righe) + "\n"


def _leggi():
    from sqlalchemy import text

    from .note import Archivio, normalizza_url
    arch = Archivio(normalizza_url(os.environ["ARCHIVIO_URL"]))
    with arch.engine.connect() as c:
        utenti = [dict(r) for r in c.execute(text(
            "SELECT username, club, ruolo, attivo, creato_il FROM utenti")).mappings()]
        attivita = [dict(r) for r in c.execute(text(
            "SELECT utente, tipo, quando, pagina FROM attivita WHERE tipo IN ('accesso', 'pagina', 'ritmo')"
        )).mappings()]
    return utenti, attivita


def manda(corpo: str) -> None:
    m = EmailMessage()
    m["From"] = os.environ.get("MITTENTE") or os.environ.get("SMTP_USER", "")
    m["To"] = os.environ.get("ACCESSI_A") or os.environ["SMTP_USER"]
    m["Subject"] = OGGETTO
    m.set_content(corpo)
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=60) as s:
        s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        s.send_message(m)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Riepilogo degli accessi dei club per l'amministratore")
    ap.add_argument("--prova", action="store_true", help="senza email: stampa solo i totali")
    a = ap.parse_args(argv)
    utenti, attivita = _leggi()
    dati = riepilogo(utenti, attivita, datetime.now(timezone.utc))
    print(f"Utenze dei club: {dati['utenze']}, attive oggi {dati['attive_oggi']}, "
          f"negli ultimi 7 giorni {dati['attive_sett']}")
    if not a.prova:
        manda(testo(dati))
        print("Email inviata.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
