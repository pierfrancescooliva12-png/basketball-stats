"""Prova delle pagine della piattaforma: le apre tutte come le vede un club e segnala gli errori.

Per un club italiano e per uno o più club stranieri (ogni giorno campionati diversi, come
``basket.controllo_inglese``) apre una per una le pagine della piattaforma con lo strumento di prova
di Streamlit, senza browser, e segnala:

- le pagine che vanno in errore (eccezioni e riquadri di errore);
- per i club stranieri, i testi rimasti in italiano.

Da riga di comando: ``python -m dashboard.controllo_pagine`` (``--club "Nome"`` per un club preciso).
Esce con errore se trova problemi, così le verifiche giornaliere lo segnalano prima che lo veda un club.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

from basket import config, controllo_inglese, db, lingua

APP = Path(__file__).resolve().parent.parent / "streamlit_app.py"
# pagine che aprono strumenti interattivi senza contenuto da controllare (lavagne e video: componenti
# HTML) restano comunque nella prova: devono almeno aprirsi senza errori
ATTESA = 600


def club_da_provare(conn, quanti_esteri: int = 2, stagione: str = config.STAGIONE) -> list[tuple[str, str]]:
    """(campionato, nome della squadra): una squadra di A2 e le squadre straniere del giorno.
    Solo squadre il cui nome è unico, perché il club si riconosce dal nome."""
    nomi = [r[0] for r in conn.execute("SELECT nome FROM squadre")]
    unici = {n for n in nomi if nomi.count(n) == 1}
    scelte = []
    riga = conn.execute(
        "SELECT s.nome, COUNT(*) AS n FROM partite p JOIN box_squadra b ON b.partita_id = p.partita_id "
        "JOIN squadre s ON s.squadra_id = b.squadra_id WHERE p.stagione = ? AND p.campionato_id = 'ita2' "
        "GROUP BY s.squadra_id ORDER BY n DESC, s.nome", (stagione,)).fetchall()
    italiana = next((n for n, _ in riga if n in unici), None)
    if italiana:
        scelte.append(("ita2", italiana))
    for camp, _sid, nome in controllo_inglese.squadre_da_controllare(conn, quanti=quanti_esteri,
                                                                     stagione=stagione):
        if nome in unici:
            scelte.append((camp, nome))
    return scelte


_CODICE = re.compile(r"<(style|script)\b.*?</\1>", re.DOTALL | re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")


def _visibile(testo: str) -> str:
    """Il testo che si legge: senza stili, script e tag HTML."""
    return _TAG.sub(" ", _CODICE.sub(" ", testo)).strip()


def _testi(nodo) -> list[str]:
    """Tutti i testi visibili di un elemento e dei suoi figli (testi, etichette, titoli)."""
    out = []
    # i menu a scelta: il valore lo ricalcola lo strumento di prova fuori dalla pagina (quindi senza
    # traduzione), conta solo l'etichetta; le opzioni sono nel messaggio inviato al browser
    scelta = hasattr(nodo, "options")
    if scelta:
        try:
            out += [_visibile(o) for o in nodo.proto.options if isinstance(o, str) and _visibile(o)]
        except Exception:  # noqa: BLE001, S110 - non tutti i menu hanno le opzioni nel messaggio
            pass
    for attr in (("label",) if scelta else ("value", "label", "body")):
        try:
            v = getattr(nodo, attr)
        except Exception:  # noqa: BLE001, S112 - non tutti gli elementi hanno tutti gli attributi
            continue
        if isinstance(v, str) and _visibile(v):
            out.append(_visibile(v))
    figli = getattr(nodo, "children", None)
    if isinstance(figli, dict):
        for f in figli.values():
            out += _testi(f)
    return out


def _app(nome: str):
    """La piattaforma come la apre il club ``nome`` (accesso già fatto)."""
    from streamlit.testing.v1 import AppTest

    from basket import ritmo

    # la prova apre decine di pagine in pochi minuti con la stessa utenza: senza azzerare il conteggio
    # scatterebbe il limite di ritmo e le ultime pagine mostrerebbero solo «Utenza in pausa»
    ritmo.REGISTRO = ritmo.Ritmo()
    at = AppTest.from_file(str(APP), default_timeout=ATTESA)
    at.secrets["utenti"] = {"prova": {"password_hash": "x", "club": nome}}
    at.session_state["utente"] = {"username": "prova", "club": nome, "ruolo": "club",
                                  "fonte": "secrets", "cambio": False}
    at.session_state["_email_chiesta"] = True
    return at


def prova_club(nome: str, inglese: bool) -> list[str]:
    """Apre tutte le pagine come il club ``nome``: i problemi trovati («pagina · problema»)."""
    problemi: list[str] = []
    nomi = controllo_inglese._nomi_ordinati() if inglese else []
    at = _app(nome)
    at.run()
    pagine = {h: info.get("url_pathname") or "home" for h, info in at._registered_pages.items()}
    if not pagine:
        return ["home · la piattaforma non si apre (nessuna pagina registrata)"]
    for h, pagina in pagine.items():
        inizio = time.time()
        # ogni pagina in una sessione nuova aperta direttamente su di lei (come un link condiviso):
        # rieseguire la stessa sessione fa rileggere allo strumento di prova i menu già tradotti,
        # e con l'inglese non li ritrova. Le pagine sono funzioni: switch_page() accetta solo file.
        at = _app(nome)
        at._page_hash = h
        try:
            at.run()
        except Exception as e:  # noqa: BLE001 - una pagina che non risponde è un problema da segnalare
            problemi.append(f"{pagina} · non risponde ({type(e).__name__}: {str(e)[:200]})")
            continue
        for e in at.exception:
            problemi.append(f"{pagina} · errore: {str(e.value)[:300]}")
        for e in at.error:
            problemi.append(f"{pagina} · riquadro di errore: {str(e.value)[:300]}")
        if inglese:
            visti = set()
            for testo in _testi(at.main) + _testi(at.sidebar):
                for f in controllo_inglese.parole_italiane(testo, nomi):
                    if f not in visti:
                        visti.add(f)
                        problemi.append(f"{pagina} · in italiano: {f}")
        print(f"   {pagina}: {round(time.time() - inizio)} s", flush=True)
    return problemi


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--club", action="append", help="nome di un club da provare (anche più volte)")
    ap.add_argument("--esteri", type=int, default=2, help="club stranieri provati al giorno")
    args = ap.parse_args(argv)
    if not config.DB_PATH.exists():
        print("Database non trovato: prova saltata")
        return 0
    conn = db.connect(config.DB_PATH, readonly=True)
    if args.club:
        scelte = []
        for nome in args.club:
            r = conn.execute("SELECT p.campionato_id FROM partite p JOIN squadre s ON s.squadra_id IN "
                             "(p.squadra_casa_id, p.squadra_ospite_id) WHERE s.nome = ? LIMIT 1",
                             (nome,)).fetchone()
            scelte.append((r[0] if r else "", nome))
    else:
        scelte = club_da_provare(conn, args.esteri)
    conn.close()
    trovati = 0
    righe = []
    for camp, nome in scelte:
        inglese = lingua.di_campionato(camp) == "en"
        print(f"{camp} · {nome} ({'inglese' if inglese else 'italiano'})", flush=True)
        try:
            problemi = prova_club(nome, inglese)
        except Exception as e:  # noqa: BLE001
            problemi = [f"prova non eseguita ({type(e).__name__}: {e})"]
        trovati += len(problemi)
        righe.append(f"- {camp} · {nome}: {len(problemi)} problemi")
        print(f"{camp} · {nome}: {'nessun problema' if not problemi else f'{len(problemi)} problemi'}")
        for p in problemi[:40]:
            print(f"::error::{camp} · {nome} · {p}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Prova delle pagine\n\n" + "\n".join(righe) + "\n")
    return 1 if trovati else 0


if __name__ == "__main__":
    sys.exit(main())
