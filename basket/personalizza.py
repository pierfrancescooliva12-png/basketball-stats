"""Report PDF personalizzati dallo staff: togliere o spostare sezioni, aggiungere note a ogni
sezione, una nota iniziale e sezioni scritte dallo staff.

Le sezioni si riconoscono dai titoli che i report già hanno: un capitolo (pdf_stile.Capitolo)
apre una sezione di primo livello, un titolo h2 una sezione di secondo livello. Così ogni
report diventa personalizzabile con una riga prima di doc.build:

    el = PZ.applica(el, personalizza, S, W)

Le opzioni (dizionario, salvabile in JSON):
    escluse:        id delle sezioni da togliere (un capitolo tolto porta via le sue sezioni)
    ordine:         id nell'ordine voluto (si ordinano tra loro le sezioni dello stesso livello)
    note:           {id: testo} note dello staff, in fondo all'apertura della sezione
    nota_iniziale:  testo in prima pagina
    aggiunte:       [{titolo, testo, dopo}] sezioni scritte dallo staff; dopo = id di una sezione,
                    "inizio" o "fine"
L'elenco delle sezioni trovate (anche quelle tolte) torna in opzioni["_sezioni"], per l'editor.
"""

import html
import re
import unicodedata

from reportlab.lib import colors
from reportlab.platypus import KeepInFrame, KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle

ARANCIO = colors.HexColor("#ff7a1a")
FONDO = colors.HexColor("#fff4ea")
INIZIO, FINE = "inizio", "fine"


def _testo_titolo(x) -> tuple[int, str] | None:
    """(livello, titolo) se il flowable apre una sezione, altrimenti None."""
    from . import pdf_stile as ST
    if isinstance(x, ST.Capitolo):
        return 1, x.titolo
    if isinstance(x, Paragraph) and getattr(x.style, "name", "") == "h2":
        return 2, re.sub(r"<[^>]+>", "", x.text)
    if isinstance(x, KeepTogether) and x._content:
        return _testo_titolo(x._content[0])
    if isinstance(x, Table) and getattr(x, "_cellvalues", None):
        # tabelle di impaginazione che si aprono con un titolo (due colonne affiancate)
        c = x._cellvalues[0][0]
        c = c[0] if isinstance(c, (list, tuple)) and c else c
        if isinstance(c, Paragraph) and getattr(c.style, "name", "") == "h2":
            return 2, re.sub(r"<[^>]+>", "", c.text)
    return None


def slug(titolo: str) -> str:
    """Id stabile di una sezione: le prime parole del titolo, senza numeri né accenti (i titoli
    con il nome della squadra o il numero di minuti restano uguali da un report all'altro)."""
    t = unicodedata.normalize("NFKD", titolo.split(" · ")[0]).encode("ascii", "ignore").decode().lower()
    parole = [p for p in re.split(r"[^a-z]+", t) if p][:4]
    return "-".join(parole) or "sezione"


class _Nodo:
    def __init__(self, id_: str, titolo: str, livello: int, padre=None):
        self.id, self.titolo, self.livello, self.padre = id_, titolo, livello, padre
        self.testa: list = []
        self.figli: list["_Nodo"] = []


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def nota(testo: str, S, W, titolo: str = "Nota dello staff") -> list:
    """Riquadro con la nota dello staff (bordo arancio a sinistra)."""
    if not str(testo or "").strip():
        return []
    corpo = [Paragraph(f'<font color="#c2410c"><b>{_esc(titolo.upper())}</b></font>', S["small"]),
             Paragraph(_esc(testo.strip()), S["body"])]
    t = Table([[corpo]], colWidths=[W - 4])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), FONDO),
                           ("LINEBEFORE", (0, 0), (0, -1), 2.5, ARANCIO),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return [Spacer(1, 4), t, Spacer(1, 6)]


def aggiunta(a: dict, S, W) -> list:
    """Una sezione scritta dallo staff: titolo e testo."""
    titolo, testo = str(a.get("titolo") or "").strip(), str(a.get("testo") or "").strip()
    if not titolo and not testo:
        return []
    out = [Paragraph(_esc(titolo or "Note dello staff"), S["h2"])]
    out += [Paragraph(_esc(p), S["body"]) for p in testo.split("\n\n") if p.strip()]
    return out + [Spacer(1, 6)]


def _albero(el: list, opz: dict, ids: dict, S, W, livello_base: int = 0) -> _Nodo:
    radice = _Nodo("", "", livello_base)
    aperto = radice
    for x in el:
        if isinstance(x, KeepInFrame) and x._content:
            # il contenuto di una pagina fissa (prima pagina, sintesi) si personalizza al suo interno
            x._content = _applica(list(x._content), opz, ids, S, W, livello_base=aperto.livello)
        t = _testo_titolo(x)
        if t is None:
            aperto.testa.append(x)
            continue
        liv, titolo = t
        liv = max(liv, livello_base + 1)
        while aperto is not radice and aperto.livello >= liv:
            aperto = aperto.padre
        base = slug(titolo)
        id_, n = base, 2
        while id_ in ids:
            id_, n = f"{base}-{n}", n + 1
        nodo = _Nodo(id_, titolo, liv, aperto)
        ids[id_] = nodo
        # i salti pagina che precedono il titolo appartengono alla nuova sezione
        prec = _ultimo(radice)
        salti = []
        while prec.testa and isinstance(prec.testa[-1], PageBreak):
            salti.insert(0, prec.testa.pop())
        nodo.testa = salti + [x]
        aperto.figli.append(nodo)
        aperto = nodo
        opz.setdefault("_sezioni", []).append(
            {"id": id_, "titolo": html.unescape(re.sub(r"\s+", " ", titolo)).strip(), "livello": liv,
             "padre": aperto.padre.id if aperto.padre is not radice else ""})
    return radice


def _ultimo(n: _Nodo) -> _Nodo:
    while n.figli:
        n = n.figli[-1]
    return n


def _ordina(figli: list, ordine: list) -> list:
    if not ordine:
        return figli
    pos = {k: i for i, k in enumerate(ordine)}
    # chi non è nell'elenco resta dove era rispetto ai vicini
    return sorted(figli, key=lambda f: (pos.get(f.id, None) is None, pos.get(f.id, 0), figli.index(f)))


def _appiattisci(nodo: _Nodo, opz: dict, S, W) -> list:
    escluse = set(opz.get("escluse") or [])
    out = list(nodo.testa)
    if nodo.id:
        nt = nota((opz.get("note") or {}).get(nodo.id, ""), S, W)
        if out and isinstance(out[-1], KeepInFrame):
            out[-1]._content = list(out[-1]._content) + nt
        else:
            out += nt
    for f in _ordina(nodo.figli, opz.get("ordine") or []):
        if f.id in escluse:
            continue
        out += _appiattisci(f, opz, S, W)
        for a in opz.get("aggiunte") or []:
            if a.get("dopo") == f.id:
                out += aggiunta(a, S, W)
    return out


def _applica(el, opz, ids, S, W, livello_base=0) -> list:
    return _appiattisci(_albero(el, opz, ids, S, W, livello_base), opz, S, W)


def _pulisci(el: list) -> list:
    """Niente pagine vuote: un salto pagina subito dopo un altro, o in fondo, si toglie."""
    out = []
    for x in el:
        if isinstance(x, PageBreak) and (not out or isinstance(out[-1], PageBreak)):
            continue
        out.append(x)
    while out and isinstance(out[-1], PageBreak):
        out.pop()
    return out


def _numera(el: list) -> list:
    """Capitoli rinumerati nell'ordine in cui restano, e sommario della prima pagina aggiornato."""
    from . import pdf_stile as ST
    capitoli = [x for x in el if isinstance(x, ST.Capitolo)]
    for i, c in enumerate(capitoli, start=1):
        c.n = i
    for x in el:
        if isinstance(x, ST.Sommario):
            x.capitoli = [c.titolo for c in capitoli]
    return el


def iniziale(el: list, opz: dict | None, S, W) -> list:
    """La nota iniziale in prima pagina: dentro la pagina fissa se c'è (si restringe), altrimenti
    dopo la testata."""
    testo = (opz or {}).get("nota_iniziale", "")
    if not str(testo or "").strip():
        return el
    blocco = nota(testo, S, W)
    for x in el:
        if isinstance(x, KeepInFrame):
            x._content = blocco + list(x._content)
            return el
    return el[:1] + blocco + el[1:]


def applica(el: list, opz: dict | None, S, W) -> list:
    """Il report con le scelte dello staff. Senza opzioni il report resta com'è, ma l'elenco
    delle sezioni viene comunque registrato in opz["_sezioni"] (se opz è un dizionario)."""
    if opz is None:
        return el
    opz["_sezioni"] = []
    ids: dict = {}
    radice = _albero(list(el), opz, ids, S, W)
    testa = iniziale(radice.testa, opz, S, W)
    radice.testa = []
    corpo = _appiattisci(radice, opz, S, W)
    inizio = [f for a in opz.get("aggiunte") or [] if a.get("dopo") == INIZIO for f in aggiunta(a, S, W)]
    fine = [f for a in opz.get("aggiunte") or []
            if a.get("dopo") == FINE or (a.get("dopo") not in ids and a.get("dopo") != INIZIO)
            for f in aggiunta(a, S, W)]
    if inizio and testa and isinstance(testa[-1], KeepInFrame):
        testa[-1]._content = list(testa[-1]._content) + inizio
        inizio = []
    return _numera(_pulisci(testa + inizio + corpo + fine))


# ------------------------------------------------------------------ scelte salvate dallo staff
# Nell'archivio del club (tabella video_dati): il modello del club per tipo di report (quali
# sezioni e in che ordine) e la bozza di un report preciso (note, sezioni aggiunte e scelte
# fatte per quella squadra o partita). La bozza vale sopra il modello.

CAMPI = ("escluse", "ordine", "note", "nota_iniziale", "aggiunte")


def chiave_modello(tipo: str) -> str:
    return f"report:modello:{tipo}"


def chiave_bozza(tipo: str, riferimento) -> str:
    return f"report:bozza:{tipo}:{riferimento}"


def pulite(opz: dict | None) -> dict:
    """Solo i campi delle scelte (senza l'elenco delle sezioni registrato da applica)."""
    return {k: opz[k] for k in CAMPI if (opz or {}).get(k)}


def salvate(archivio, club: str | None, tipo: str, riferimento) -> dict:
    """Le scelte da applicare a un report: il modello del club, poi la bozza di quel report."""
    if archivio is None or not club:
        return {}
    try:
        modello = archivio.video_dati(club, chiave_modello(tipo)) or {}
        bozza = archivio.video_dati(club, chiave_bozza(tipo, riferimento)) or {}
    except Exception:                       # senza archivio il report resta quello standard
        return {}
    out = {k: modello[k] for k in ("escluse", "ordine") if modello.get(k)}
    out.update(pulite(bozza))
    return out


def salva_bozza(archivio, club: str, tipo: str, riferimento, opz: dict):
    archivio.set_video_dati(club, chiave_bozza(tipo, riferimento), pulite(opz))


def salva_modello(archivio, club: str, tipo: str, opz: dict):
    archivio.set_video_dati(club, chiave_modello(tipo), {k: v for k, v in pulite(opz).items()
                                                        if k in ("escluse", "ordine")})
