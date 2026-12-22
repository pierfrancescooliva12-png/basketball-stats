"""Controllo dell'inglese: nei report e nei testi per i club stranieri non deve restare italiano.

- ``parole_italiane(testo)``: i pezzi di testo con parole italiane (parole che in inglese non esistono).
- ``report_inglesi(ctx, sid)``: i PDF in inglese di una squadra (scouting, post-partita, mia squadra,
  report giocatore), come li riceve il club.
- ``controlla(ctx, sid)``: i problemi trovati in quei PDF e i testi che il catalogo non conosce.

Da riga di comando controlla una squadra per campionato straniero, ogni giorno un gruppo diverso
(``--tutti`` per tutti): ``python -m basket.controllo_inglese``. Esce con errore se trova italiano,
così il workflow lo segnala prima che un club riceva un report sbagliato."""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import io
import os
import re
import sys

from . import config, lingua

# parole italiane che in inglese non esistono (o non compaiono nei report): bastano a riconoscere
# un testo rimasto in italiano senza confonderlo con l'inglese o con i nomi
PAROLE = """
della delle dello degli nella nelle nello negli sul sulla sulle sugli alla alle allo agli
dal dalla dalle dagli col coi con che non più già perché quando ogni tutti tutte anche senza
contro dopo prima mentre oppure ancora sempre molto meno tra fra sono hanno essere stato stata
il gli una uno questa questo quella quello sue suoi sua suo loro tuo tua tue tuoi da di del dei
partita partite squadra squadre giocatore giocatori giocatrice giocatrici canestro canestri tiro
tiri rimbalzo rimbalzi perse persa palle palla falli fallo subiti subite vinte vinta vittoria
vittorie sconfitta sconfitte punti minuti stoppate stoppata recuperi recupero assistiti assistito
quintetto quintetti campionato avversaria avversarie avversari avversario trasferta casa quarto
quarti azione azioni contropiede seconde occasioni giornata stagione allenatore allenatori
sviluppo obiettivi obiettivo ultime ultimi primo secondo terzo medie percentuale
percentuali liberi realizzati segnati concessi attacco difesa tempi ora resa compresi bastano
rispetto margine vale fanno ruolo tacca gruppo fuori realizzazione creazione impatto profilo
""".split()  # noqa: SIM905

_LETTERE = "A-Za-zÀ-ÿ"
_parola = lambda ps, flag: re.compile(
    rf"(?<![{_LETTERE}])(" + "|".join(sorted(map(re.escape, ps), key=len, reverse=True))
    + rf")(?![{_LETTERE}'’-])", flag)
# le parole brevi solo in minuscolo (Da Silva, IL, DEL non sono italiano), le altre in ogni forma
_RX = _parola([p for p in PAROLE if len(p) > 3], re.IGNORECASE)
_BREVI = _parola([p for p in PAROLE if len(p) <= 3], 0)
_ACCENTI = re.compile(rf"(?<![{_LETTERE}])\w*[àèéìòù](?![{_LETTERE}])", re.IGNORECASE)   # più, è, già, perché


def parole_italiane(testo: str, nomi=()) -> list[str]:
    """Le righe del testo che contengono parole italiane (i nomi propri indicati non contano)."""
    if not testo:
        return []
    out = []
    for riga in re.split(r"[\r\n]+", testo):
        pulita = riga
        for n in nomi:
            if n in pulita:
                pulita = pulita.replace(n, " ")
        if _RX.search(pulita) or _BREVI.search(pulita) or _ACCENTI.search(pulita):
            out.append(re.sub(r"\s+", " ", riga).strip()[:160])
    return list(dict.fromkeys(out))


def testo_pdf(pdf: bytes) -> list[str]:
    """Il testo di ogni pagina del PDF."""
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(io.BytesIO(pdf))
    try:
        return [d[i].get_textpage().get_text_range() for i in range(len(d))]
    finally:
        d.close()


def report_inglesi(ctx, sid: int) -> dict[str, bytes]:
    """I PDF in inglese della squadra: scouting (prossima avversaria o, senza, un'altra squadra del
    campionato), post-partita dell'ultima partita, mia squadra e report di un giocatore."""
    from . import invio_email as I
    from . import mercato
    from . import sviluppo as SV
    from .contesto import con_avversaria, del_gruppo
    from .report_extra import build_post_partita
    from .report_giocatore import build as build_giocatore
    from .report_mia import build_mia_squadra
    from .report_pdf import build_pdf
    ctx = del_gruppo(ctx, sid, I._GRUPPI)
    out: dict[str, bytes] = {}
    mie = ctx.bs[ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if not mie.empty:
        out["post-partita"] = build_post_partita(ctx, sid, mie.iloc[-1]["partita_id"], lingua="en")
    out["mia squadra"] = build_mia_squadra(ctx, sid, foto=False, lingua="en")
    avv = None
    try:
        g = I.stato_squadra(ctx, sid, dt.datetime.now(I.ROMA).replace(tzinfo=None))["prossima"]
        if g:
            avv = g["ospite_id"] if g["casa_id"] == sid else g["casa_id"]
    except Exception:  # noqa: BLE001
        avv = None
    if avv is None and not mie.empty:
        avv = int(mie.iloc[-1]["avversario_id"]) if "avversario_id" in mie.columns else None
    if avv is not None:
        suo = con_avversaria(ctx, sid, avv, I._GRUPPI)
        if avv in set(suo.bs["squadra_id"]):
            out["scouting"] = build_pdf(suo, avv, sid, foto=False, lingua="en")
    try:
        with lingua.in_lingua("en"):
            g0 = SV.squadra(ctx, sid, foto=False)[0]
            out["giocatore"] = build_giocatore(ctx, sid, g0["giocatore_id"], mercato.season_lines(ctx.conn),
                                               foto=False, g=g0)
    except (IndexError, KeyError):
        pass
    return out


def _nomi_da_togliere(conn) -> list[str]:
    """Squadre, giocatori e palazzetti che contengono parole italiane o lettere accentate (Andrés,
    Élan, Arène…): nel controllo non contano."""
    nomi: list[str] = []
    for sql in ("SELECT DISTINCT nome FROM squadre", "SELECT DISTINCT nome FROM giocatori",
                "SELECT DISTINCT palazzetto FROM partite WHERE palazzetto IS NOT NULL"):
        try:
            nomi += [r[0] for r in conn.execute(sql)]
        except Exception:  # noqa: BLE001, S112 - una tabella in meno non ferma il controllo
            continue
    interi = [n for n in nomi if isinstance(n, str)]
    nomi += [p for n in interi for p in n.split() if len(p) > 3]   # cognomi, città
    # un nome lungo va a capo nel PDF: la particella resta in fondo alla riga («… Alves da» / «Silva»)
    # o in testa a quella dopo, quindi contano anche le coppie con la parola accanto
    for n in interi:
        pezzi = n.split()
        for i, pz in enumerate(pezzi):
            if _BREVI.fullmatch(pz):
                nomi += [" ".join(pezzi[max(i - 1, 0):i + 1]), " ".join(pezzi[i:i + 2])]
    return [n for n in set(nomi) if isinstance(n, str)
            and (_RX.search(n) or _BREVI.search(n) or _ACCENTI.search(n))]


@functools.lru_cache(maxsize=1)
def _nomi_ordinati() -> list[str]:
    from . import db
    return sorted(_nomi_da_togliere(db.connect(config.DB_PATH, readonly=True)), key=len, reverse=True)


def controlla(ctx, sid: int) -> list[str]:
    """I problemi d'inglese nei report della squadra: «report · pagina N · …frammento…»."""
    sid = int(sid)
    nomi = _nomi_ordinati()
    problemi = []
    with lingua.raccogli():
        pdf_per_report = report_inglesi(ctx, sid)
        mancanti = lingua.mancanti()
    for nome, pdf in pdf_per_report.items():
        for i, pagina in enumerate(testo_pdf(pdf), 1):
            for f in parole_italiane(pagina, nomi):
                problemi.append(f"{nome} · pagina {i} · {f}")
    # i testi che il catalogo non conosce e che sono in italiano (anche se nel PDF finiscono spezzati)
    for testo in mancanti:
        for f in parole_italiane(testo.replace("{n}", "1").replace("{s}", " "), nomi):
            problemi.append(f"senza traduzione · {f}")
    return list(dict.fromkeys(problemi))


def avvisa(pdf: bytes, etichetta: str) -> int:
    """Prima dell'invio: quante righe in italiano ha un report in inglese. Se ce ne sono lo segnala nel
    log del workflow (solo il nome del report, non il testo: può contenere note dello staff); non ferma
    mai l'invio."""
    try:
        nomi = _nomi_ordinati()
        n = sum(len(parole_italiane(p, nomi)) for p in testo_pdf(pdf))
    except Exception:  # noqa: BLE001 - il controllo non deve mai bloccare un invio
        return 0
    if n:
        print(f"::warning::Report in inglese «{etichetta}» con {n} righe in italiano: "
              "da correggere (python -m basket.controllo_inglese)")
    return n


def squadre_da_controllare(conn, tutti: bool = False, oggi: dt.date | None = None, quanti: int = 4,
                           stagione: str = config.STAGIONE) -> list[tuple]:
    """Una squadra per campionato straniero, quella con più partite: (campionato, squadra_id, nome).
    Senza ``tutti`` ogni giorno un gruppo diverso di campionati, così in pochi giorni si passano tutti."""
    righe = conn.execute(
        "SELECT p.campionato_id, b.squadra_id, COUNT(*) AS n FROM partite p "
        "JOIN box_squadra b ON b.partita_id = p.partita_id WHERE p.stagione = ? "
        "GROUP BY p.campionato_id, b.squadra_id", (stagione,)).fetchall()
    migliore: dict[str, tuple[int, int]] = {}
    for camp, sid, n in righe:
        if lingua.di_campionato(camp) == "en" and (camp not in migliore or n > migliore[camp][1]):
            migliore[camp] = (int(sid), n)
    camp = sorted(migliore)
    if not tutti and camp:
        giorno = (oggi or dt.datetime.now(dt.UTC).date()).toordinal()
        inizio = (giorno * quanti) % len(camp)
        camp = [camp[(inizio + k) % len(camp)] for k in range(min(quanti, len(camp)))]
    nomi = dict(conn.execute("SELECT squadra_id, nome FROM squadre").fetchall())
    return [(c, migliore[c][0], nomi.get(migliore[c][0], str(migliore[c][0]))) for c in camp]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tutti", action="store_true", help="tutti i campionati stranieri, non solo quelli del giorno")
    ap.add_argument("--quanti", type=int, default=4, help="campionati controllati al giorno")
    args = ap.parse_args(argv)
    from . import db
    from .contesto import Contesto
    if not config.DB_PATH.exists():
        print("Database non trovato: controllo saltato")
        return 0
    # l'elenco prima del contesto: il contesto limita la connessione ai campionati che carica
    squadre = squadre_da_controllare(db.connect(config.DB_PATH, readonly=True), args.tutti, quanti=args.quanti)
    ctx = Contesto(db.connect(config.DB_PATH, readonly=True), config.STAGIONE)
    trovati = errori = 0
    for camp, sid, nome in squadre:
        try:
            problemi = controlla(ctx, sid)
        except Exception as e:  # noqa: BLE001  (un report che non si genera è un problema da segnalare)
            print(f"::error::{camp} · {nome}: report non generato ({type(e).__name__}: {e})")
            errori += 1
            continue
        trovati += len(problemi)
        print(f"{camp} · {nome}: {'nessun testo italiano' if not problemi else f'{len(problemi)} testi in italiano'}")
        for p in problemi[:30]:
            print(f"::error::{camp} · {nome} · {p}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### Controllo dell'inglese\n\n{trovati} testi in italiano trovati nei report in inglese; "
                    f"{errori} squadre con report non generati.\n")
    return 1 if trovati or errori else 0


if __name__ == "__main__":
    sys.exit(main())
