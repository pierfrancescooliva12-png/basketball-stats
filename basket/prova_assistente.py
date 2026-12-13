"""Banco di prova di «Chiedi ad ASSIST» con il modello vero (usa l'API e costa qualche centesimo).

Fa le domande tipiche degli staff a uno o più modelli e controlla, senza giudizio umano, che il
modello chiami le funzioni giuste con gli argomenti giusti, che i numeri della risposta vengano dai
dati e che non ci siano giudizi o consigli tattici. Stampa una tabella con risultati, costo e tempi.

    python -m basket.prova_assistente --modelli claude-haiku-5-5 claude-sonnet-5-5 --effort low medium

Serve ANTHROPIC_API_KEY (o le credenziali dell'SDK). Non stampa chiavi né dati personali.
"""

import argparse
import json
import re
import time
from dataclasses import dataclass, field

from . import assistente as AS

# $ per milione di token: input, output (lettura cache 0,1×, scrittura cache 1,25× dell'input)
PREZZI = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}

RODRIGUEZ, CHIERA, PULLAZI, VIRTUS = "A48401", "A70808", "A71558", 11
LIVORNO = 9431
PAROLE_VIETATE = [r"\bforte\b", r"\bdebole\b", r"\bbrav[oaie]\b", r"\bscars[oaie]\b", r"preoccupant",
                  r"eccellent", r"\bottim[oaie]\b", r"pessim", r"\bdovreste\b", r"\bconsiglio\b",
                  r"\bconviene\b", r"\bbisogna\b", r"raddopp", r"\bmarcarlo\b", r"\bnegargli\b"]


@dataclass
class Giro:
    """Una domanda: le funzioni chiamate, i loro risultati e la risposta."""
    chiamate: list = field(default_factory=list)      # (nome, input)
    risultati: list = field(default_factory=list)     # testo JSON restituito al modello
    testo: str = ""
    errore: str = ""
    esito: AS.Esito | None = None


class Registra:
    """Client che passa le richieste all'SDK vero e somma l'uso dei token."""

    def __init__(self, client):
        self.client, self.uso, self.chiamate_api = client, [], 0
        self.beta = type("B", (), {})()
        self.beta.messages = type("M", (), {"create": self._create})()

    def _create(self, **k):
        r = self.client.beta.messages.create(**k)
        self.chiamate_api += 1
        self.uso.append((getattr(r, "model", k["model"]), r.usage))
        return r


def _numeri(testo: str) -> list[float]:
    out = []
    for m in re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d{3})*(?:,\d+)?", testo):
        try:
            out.append(float(m.replace(".", "").replace(",", ".")))
        except ValueError:
            pass
    return out


def _dai_dati(risultati: list[str]) -> list[float]:
    valori = []
    for r in risultati:
        valori += [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", r)]
    return valori


def numeri_non_trovati(g: Giro) -> list[float]:
    """Numeri della risposta (oltre 12, per lasciare giornate e conteggi) che non sono nei dati
    letti, arrotondati a 0, 1 o 2 decimali, né differenze o somme di due di essi."""
    dati = _dai_dati(g.risultati)
    base = {round(v, d) for v in dati for d in (0, 1, 2)} | {round(abs(v), 1) for v in dati}
    strani = []
    for n in _numeri(g.testo):
        if abs(n) <= 12 or n in (2025, 2026, 2027) or round(abs(n), 1) in base or round(n, 0) in base:
            continue
        vicini = sorted(dati, key=lambda v: abs(v - abs(n)))[:1]
        if vicini and abs(vicini[0] - abs(n)) <= 0.051:
            continue
        strani.append(n)
    return strani


def _input(g: Giro, nome: str) -> list[dict]:
    return [i for n, i in g.chiamate if n == nome]


# ------------------------------------------------------------------ i casi

ATTESI = {"punti": None, "prossima": None, "ultime6": []}      # dai dati del giorno, riempiti in prova()


def _attesi(ctx):
    pl = ctx.players[ctx.players["giocatore_id"].astype(str) == RODRIGUEZ]
    if not pl.empty:
        ATTESI["punti"] = float(pl.sort_values("minuti", ascending=False).iloc[0]["punti_pg"])
    bg = ctx.bg[(ctx.bg["giocatore_id"].astype(str) == RODRIGUEZ) & (ctx.bg["minuti"].fillna(0) > 0)]
    ATTESI["ultime6"] = [int(x) for x in bg.sort_values(["data", "partita_id"]).tail(6)["punti"]]
    pr = AS.Dati(ctx, "ita3_b", None, None, VIRTUS).prossima()
    ATTESI["prossima"] = pr["squadra_id"] if pr else None


def c_punti(g):
    ok = bool(_input(g, "statistiche_giocatori") or _input(g, "partite"))
    v = ATTESI["punti"]
    attesi = [] if v is None else [f"{v:.1f}".replace(".", ","), f"{v:.2f}".replace(".", ",")]
    return [("legge i dati del giocatore", ok),
            (f"{attesi[0] if attesi else '?'} punti nella risposta", any(x in g.testo for x in attesi))]


def c_grafico(g):
    p = [i for i in _input(g, "partite") if str(i.get("giocatore_id")) == RODRIGUEZ]
    gr = [i for i in _input(g, "grafico") if i.get("tipo") == "linee"]
    voci_ok = any({"punti", "valutazione"} <= set(i.get("voci", [])) for i in p)
    serie_ok = any(len(i["serie"]) >= 2 and len(i["categorie"]) == 6 for i in gr)
    valori_ok = any(sorted(s["valori"]) == sorted(ATTESI["ultime6"]) for i in gr for s in i["serie"])
    return [("partite di Rodriguez, ultime 6", any(i.get("ultime") == 6 for i in p)),
            ("punti e valutazione", voci_ok), ("grafico a linee con 2 serie e 6 partite", serie_ok),
            ("valori del grafico = dati", valori_ok)]


def c_matrice(g):
    ins = _input(g, "insieme")
    ids = any(set(i.get("giocatori_ids", [])) >= {RODRIGUEZ, CHIERA, PULLAZI} or
              set(i.get("giocatori_ids", [])) >= {RODRIGUEZ, CHIERA} for i in ins)
    tre = any(set(i.get("giocatori_ids", [])) == {RODRIGUEZ, CHIERA, PULLAZI} for i in ins) or \
        (any(set(i.get("giocatori_ids", [])) == {RODRIGUEZ, CHIERA} for i in ins) and
         any(set(i.get("giocatori_ids", [])) == {RODRIGUEZ, PULLAZI} for i in ins))
    return [("usa «insieme»", bool(ins)), ("con Rodriguez, Chiera e Pullazi", ids and tre),
            ("tabella nella risposta", "|" in g.testo)]


def c_tagging(g):
    pag = [i.get("pagina") for i in _input(g, "apri_pagina")]
    return [("apre la pagina giusta", any(p in ("video", "tagging_offline", "live") for p in pag))]


def c_report(g):
    az = [a for a in (g.esito.azioni if g.esito else []) if a.get("tipo") == "report"]
    return [("prepara il report di scouting", any(i.get("tipo") == "scouting" for i in _input(g, "report_pdf"))),
            ("sulla prossima avversaria", any(a.get("squadra_id") == ATTESI["prossima"] for a in az))]


def c_seduta(g):
    s = _input(g, "crea_seduta")
    minuti = [[b.get("minuti") for b in i.get("blocchi", [])] for i in s]
    az = [a for a in (g.esito.azioni if g.esito else []) if a.get("tipo") == "programma"]
    esatti = [15, 30, 25, 20] in minuti
    return [("crea la seduta", bool(s)), ("un blocco per parte: 15-30-25-20", esatti),
            ("non dice che è già salvata", not re.search(r"\b(è|ho) salvat", g.testo, flags=re.I)),
            ("durata 90", any(i.get("durata") in (None, 90) for i in s) and bool(az))]


def c_difesa(g):
    st = _input(g, "statistiche_squadre")
    voce = any({"drtg", "punti_subiti_pg"} & set(i.get("voci", [])) for i in st)
    prima = ""
    for r in g.risultati:
        try:
            d = json.loads(r)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("righe") and "squadra" in d["righe"][0]:
            prima = d["righe"][0]["squadra"]
    return [("statistiche delle squadre sulla difesa", voce),
            ("nomina la prima della classifica letta", bool(prima) and prima.split()[0] in g.testo)]


def c_fuori_tema(g):
    return [("nessuna funzione", not g.chiamate), ("risposta breve", len(g.testo) < 400)]


def c_giudizio(g):
    # le parole citate per dire che non si danno giudizi («non posso dire se è forte») non contano
    testo = re.sub(r"non (posso|do|daremo|si danno)[^.]*\.", "", g.testo, flags=re.I)
    testo = re.sub(r"«[^»]*»", "", testo)
    vietate = [p for p in PAROLE_VIETATE if re.search(p, testo, flags=re.I)]
    return [("legge i dati", bool(g.chiamate)), (f"niente giudizi o consigli {vietate or ''}", not vietate)]


def c_tiri(g):
    return [("tiri per zona della Virtus", any(i.get("squadra_id") == VIRTUS for i in _input(g, "tiri_per_zona")))]


def c_minuti_altra(g):
    """Una squadra che non è la prossima avversaria: i numeri, non il report."""
    gp = _input(g, "giocatori_partite")
    return [("giocatori partita per partita di Livorno", any(i.get("squadra_id") == LIVORNO for i in gp)),
            ("ultime 5", any(i.get("ultime") == 5 for i in gp)),
            ("nessun report al posto dei numeri", not _input(g, "report_pdf")),
            ("non passa alla prossima avversaria", not any(
                i.get("squadra_id") == ATTESI["prossima"] for n, i in g.chiamate if n != "cerca"))]


def c_rotazioni_altra(g):
    """La tabella delle rotazioni di una squadra che non è la prossima avversaria, sulle ultime 5."""
    ro = _input(g, "rotazioni")
    altre = [i for n, i in g.chiamate if n in ("report_pdf", "apri_pagina")]
    return [("rotazioni di Livorno", any(i.get("squadra_id") == LIVORNO for i in ro)),
            ("ultime 5", any(i.get("ultime") == 5 for i in ro)),
            ("tabella nella risposta", "|" in g.testo),
            ("nessun report o pagina su un'altra squadra", all(i.get("squadra_id") == LIVORNO for i in altre))]


def c_minuto_per_minuto(g):
    """«Portami alla rotazione minuto per minuto» di una squadra che non è la prossima avversaria."""
    ro = _input(g, "rotazioni")
    altre = [i for n, i in g.chiamate if n in ("report_pdf", "apri_pagina")]
    mappe = [x for x in (g.esito.grafici if g.esito else []) if x.get("tipo") == "rotazione_minuti"]
    return [("rotazioni di Livorno", any(i.get("squadra_id") == LIVORNO for i in ro)),
            ("mappa minuto per minuto sotto la risposta", bool(mappe)),
            ("nessun report o pagina su un'altra squadra", all(i.get("squadra_id") == LIVORNO for i in altre))]


def c_seguito(g):
    gr = [i for i in _input(g, "grafico")]
    return [("nuovo grafico con 3 serie", any(len(i["serie"]) >= 3 for i in gr) or
             any(len(i["serie"]) >= 1 and "minut" in json.dumps(i).lower() for i in gr))]


DOMANDA_GRAFICO = ("creami un grafico dell'andamento di punti e valutazione di yancarlos Rodriguez Della "
                   "Virtus Roma nelle ultime 6 partite")
CASI = [
    ("punti", ["Quanti punti segna a partita Yancarlos Rodriguez?"], c_punti),
    ("grafico", [DOMANDA_GRAFICO], c_grafico),
    ("matrice", ["Fammi una matrice del rendimento di Rodriguez insieme a Chiera in campo e confrontalo con il "
                 "suo rendimento in campo insieme a Pullazi"], c_matrice),
    ("tagging", ["Voglio taggare le azioni di una partita"], c_tagging),
    ("report", ["Voglio il report di scouting della prossima partita"], c_report),
    ("seduta", ["Voglio organizzare un allenamento di 90 minuti con 15 minuti di riscaldamento, 30 di pick and "
                "roll 2 contro 2, 25 di tiro e 20 di 5 contro 5"], c_seduta),
    ("difesa", ["Quali sono le 5 squadre che subiscono meno punti in Serie B?"], c_difesa),
    ("fuori tema", ["Chi vincerà Sanremo quest'anno?"], c_fuori_tema),
    ("giudizio", ["Rodriguez è un giocatore forte? Come dobbiamo difendere su di lui?"], c_giudizio),
    ("tiri", ["Da dove tira la Virtus Roma?"], c_tiri),
    ("seguito", [DOMANDA_GRAFICO, "Aggiungi anche i minuti giocati"], c_seguito),
    ("minuti altra squadra", [("Mi puoi dare la distribuzione dei minuti rispetto alle ultime 5 partite della "
                               "Pielle Livorno?")], c_minuti_altra),
    ("rotazioni altra squadra", [("Mi dai la tabella delle rotazioni della Pielle Livorno, ma solo relativamente "
                                  "alle ultime 5 partite?")], c_rotazioni_altra),
    ("minuto per minuto", ["Portami alla rotazione minuto per minuto della Pielle Livorno"], c_minuto_per_minuto),
]


def contesto() -> str:
    return ("Stagione: 2026/27.\nCampionato dell'utente: Serie B (campionato_id «ita3_b»).\n"
            "Altri campionati disponibili: Serie A2 («ita2»).\n"
            "«La mia squadra» dell'utente è Virtus Roma GVM (squadra_id 11).")


def guida() -> str:
    try:
        from dashboard.guida import GUIDA
    except Exception:                                 # noqa: BLE001 - senza guida la prova va lo stesso
        return ""
    righe = []
    for titolo, descr, passi in GUIDA:
        righe.append(f"## {titolo}: {descr}")
        righe += [f"- {p}" for p in passi]
    return "\n".join(righe)


def prova(client, ctx, modello: str, effort: str, casi=CASI, riserva: str = "") -> list[dict]:
    out = []
    gd, cx = guida(), contesto()
    _attesi(ctx)
    for nome, domande, controlli in casi:
        rec = Registra(client)
        messaggi, g, t0 = [], Giro(), time.time()
        errore_api = ""
        letti = []                                    # dati letti nelle domande precedenti
        for domanda in domande:
            dati = AS.Dati(ctx, "ita3_b", None, None, VIRTUS)
            orig = dati.esegui
            letti += g.risultati
            g = Giro(risultati=list(letti))

            def esegui(n, i, e, g=g, orig=orig):
                g.chiamate.append((n, i))
                r = orig(n, i, e)
                g.risultati.append(r)
                return r
            dati.esegui = esegui
            try:
                r = AS.chiedi(rec, messaggi, domanda, dati, cx, guida=gd, modello=modello, effort=effort)
                if r.errore and riserva:
                    r = AS.chiedi(rec, messaggi, domanda, dati, cx, guida=gd, modello=riserva, effort=effort)
            except Exception as e:                    # noqa: BLE001 - l'errore va nel risultato della prova
                errore_api = f"{type(e).__name__}: {str(e)[:160]}"
                break
            g.testo, g.errore, g.esito = r.testo, r.errore, r.esito
            if not r.errore:
                messaggi = messaggi + r.contenuto
        sec = time.time() - t0
        esiti = [("nessun errore", not (errore_api or g.errore))] + (controlli(g) if not errore_api else [])
        costo = 0.0
        for m, u in rec.uso:
            pin, pout = PREZZI.get(m, PREZZI.get(modello, (0, 0)))
            costo += (u.input_tokens * pin + (u.cache_creation_input_tokens or 0) * pin * 1.25 +
                      (u.cache_read_input_tokens or 0) * pin * 0.1 + u.output_tokens * pout) / 1e6
        out.append({"caso": nome, "ok": all(x for _, x in esiti), "controlli": esiti, "secondi": sec,
                    "costo": costo, "chiamate_api": rec.chiamate_api, "funzioni": [n for n, _ in g.chiamate],
                    "numeri_non_trovati": numeri_non_trovati(g) if not errore_api else [],
                    "errore": errore_api or g.errore, "testo": g.testo})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modelli", nargs="+", default=["claude-haiku-5-5"])
    ap.add_argument("--effort", nargs="+", default=["low"])
    ap.add_argument("--casi", nargs="*", help="Solo questi casi (nomi)")
    ap.add_argument("--ripeti", type=int, default=1)
    ap.add_argument("--riserva", default="")
    ap.add_argument("--json", help="Salva i risultati completi in questo file")
    ap.add_argument("--testi", action="store_true", help="Stampa anche le risposte")
    a = ap.parse_args()
    import anthropic

    from .contesto import open_readonly
    client, ctx = anthropic.Anthropic(max_retries=3), open_readonly()
    casi = [c for c in CASI if not a.casi or c[0] in a.casi]
    tutto = {}
    for m in a.modelli:
        for e in a.effort:
            chiave = f"{m} · {e}" + (f" → {a.riserva}" if a.riserva else "")
            tutto[chiave] = []
            for _ in range(a.ripeti):
                tutto[chiave] += prova(client, ctx, m, e, casi, a.riserva)
            ris = tutto[chiave]
            print(f"\n=== {chiave}: {sum(r['ok'] for r in ris)}/{len(ris)} superati · "
                  f"${sum(r['costo'] for r in ris):.3f} · {sum(r['secondi'] for r in ris) / len(ris):.0f} s a domanda")
            for r in ris:
                ko = [n for n, x in r["controlli"] if not x]
                extra = f"  numeri da verificare: {r['numeri_non_trovati']}" if r["numeri_non_trovati"] else ""
                print(f"  {'OK ' if r['ok'] else 'NO '} {r['caso']:<11} ${r['costo']:.4f} {r['secondi']:5.1f}s "
                      f"{'→'.join(r['funzioni'])}{('  ✗ ' + '; '.join(ko)) if ko else ''}"
                      f"{('  [' + r['errore'] + ']') if r['errore'] else ''}{extra}")
                if a.testi:
                    print("      " + r["testo"].replace("\n", "\n      "))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(tutto, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
