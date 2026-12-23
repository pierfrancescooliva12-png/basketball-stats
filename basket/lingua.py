"""Testi in inglese per i club dei campionati esteri.

Report e piattaforma sono scritti in italiano. Come per il femminile (:mod:`basket.genere`), invece
di duplicare ogni testo, la traduzione avviene nel momento in cui il testo entra nel PDF
(Paragraph, tabelle, scritte dei grafici e del canvas) o nella pagina: gli stessi agganci passano
da :func:`basket.genere.t`, che chiama :func:`traduci` quando la lingua attiva è l'inglese.

Il catalogo (``basket/traduzioni/en.json``) ha due tipi di voci:

- testi fissi: ``"Punti fatti": "Points scored"``;
- modelli con i numeri al posto giusto: ``"{n}° su {n} in campionato": "{n} of {n} in the league"``.
  I numeri del testo italiano diventano ``{n}`` e si rimettono, nell'ordine (o con ``{n0}``,
  ``{n1}``… per cambiarlo), nel testo inglese con il punto decimale e gli ordinali inglesi
  (``12°`` → ``12th``). ``{s}`` sta per un pezzo qualunque (es. il nome di una squadra), che a sua
  volta passa dal catalogo.

Un testo si cerca intero; se non c'è, lo si divide tra i tag HTML e poi sui separatori
(« · », a capo) e si traducono i pezzi. Quello che non è nel catalogo resta in italiano: con
``ASSIST_RACCOGLI=file`` i testi mancanti si annotano (già con ``{n}``) per completare il catalogo.

    with lingua.in_lingua("en"):
        pdf = build_pdf(...)
"""
from __future__ import annotations

import atexit
import contextlib
import json
import os
import re
from contextvars import ContextVar
from functools import cache, lru_cache
from pathlib import Path

from . import regolamento

LINGUE = ("it", "en")
_LINGUA: ContextVar[str] = ContextVar("lingua", default="it")
_CARTELLA = Path(__file__).with_name("traduzioni")

# un numero «da solo»: non dentro una parola o una sigla (3PA, U18, x2627, Q1)
_NUM = re.compile(r"(?<![\w.,])[-+−]?\d+(?:[.,]\d+)*(?:°|º|ª)?(?![\w°ºª])")
_SOLO_NUMERI = re.compile(r"^(?:[\s\-+−±()/:%x×°ºª.,\d]*\d[\s\-+−±()/:%x×°ºª.,\d]*|\d+(?:st|nd|rd|th))$")
_TAG = re.compile(r"(<[^>]+>)")
_SEPARATORI = re.compile(r"(\s+·\s+|\n|\s+\|\s+|;\s+)")
# fine di una frase (punto e spazio, poi maiuscola): per tradurre un testo del catalogo seguito da una nota
_FRASI = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«(])")
_GIORNATA = re.compile(r"^G\d+(?:\s|$)")
_ORDINALE_EN = re.compile(r"\b\d+(?:st|nd|rd|th)\b")
_NOME_PROPRIO = re.compile(r"^[^a-zà-ÿ]")
# un {s} non contiene separatori né la fine di un elemento di un elenco («X (10 punti), Y»)
_NON_NOME = re.compile(r"\s+·\s+|\n|\s+\|\s+|;\s+|\),\s")
_SEGNAPOSTO = re.compile(r"\{(n\d*|s|c)\}")   # {c}: il numero senza ordinale (6ª → 6)


def attiva() -> str:
    return _LINGUA.get()


def inglese() -> bool:
    return _LINGUA.get() == "en"


def imposta(lingua: str | None) -> None:
    """Imposta la lingua per il resto dell'esecuzione (pagine della piattaforma)."""
    from . import genere
    genere._installa()
    _LINGUA.set(lingua if lingua in LINGUE else "it")


@contextlib.contextmanager
def in_lingua(lingua: str | None):
    """Testi nella lingua indicata dentro il blocco."""
    from . import genere
    genere._installa()
    tok = _LINGUA.set(lingua if lingua in LINGUE else "it")
    try:
        yield
    finally:
        _LINGUA.reset(tok)


# ------------------------------------------------------------------ catalogo

@cache
def _catalogo(lingua: str = "en") -> tuple[dict, list]:
    """(testi fissi, modelli con {s} compilati come espressioni regolari)."""
    voci: dict[str, str] = {}
    for f in sorted(_CARTELLA.glob(f"{lingua}*.json")):
        voci.update(json.loads(f.read_text(encoding="utf-8")))
    fissi = {k: v for k, v in voci.items() if "{s}" not in k}
    modelli = []
    for k, v in voci.items():
        if "{s}" in k:
            parti = re.split(r"(\{n\d*\}|\{s\})", k)
            rx = "".join("(.+?)" if p == "{s}" else f"({_NUM.pattern})" if p.startswith("{n") else re.escape(p)
                         for p in parti)
            modelli.append((re.compile("^" + rx + "$"), [p for p in parti if p in ("{s}",) or p.startswith("{n")], v))
    modelli.sort(key=lambda m: -len(m[0].pattern))       # prima i più specifici
    return fissi, modelli


@cache
def _gia_inglesi(lingua: str = "en") -> frozenset:
    """Le traduzioni del catalogo, con i numeri come {n}: un testo già tradotto non va ritradotto."""
    voci: dict[str, str] = {}
    for f in sorted(_CARTELLA.glob(f"{lingua}*.json")):
        voci.update(json.loads(f.read_text(encoding="utf-8")))
    return frozenset(re.sub(r"\{(?:n\d*|c)\}", "{n}", v) for v in voci.values())


@cache
def _componenti(lingua: str = "en") -> dict:
    f = _CARTELLA / f"componenti_{lingua}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def voci_componenti() -> dict | None:
    """Testi dei componenti HTML (lavagna, video tagging, tocchi) nella lingua attiva:
    None in italiano. Il componente li sostituisce nella pagina (dashboard/traduttore_dom.js)."""
    if not inglese():
        return None
    voci = _componenti("en")
    if regolamento.diverse():                    # es. NCAA maschile: periodi al posto dei quarti
        voci = {k: regolamento.dopo(v) for k, v in voci.items()}
    return voci


def ricarica() -> None:
    _catalogo.cache_clear()
    _gia_inglesi.cache_clear()
    _componenti.cache_clear()


# ------------------------------------------------------------------ numeri

def _ordinale(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def numero(testo: str) -> str:
    """Un numero scritto all'italiana scritto all'inglese: 88,4 → 88.4; 12° → 12th."""
    s = testo.strip()
    if s.endswith(("°", "º", "ª")):
        cifre = s[:-1].lstrip("+")
        return _ordinale(int(cifre)) if cifre.isdigit() else s
    if "," in s:
        s = s.replace(".", "").replace(",", ".")       # 1.234,5 → 1234.5
    return s


def _numeri_inglesi(testo: str) -> str:
    return _NUM.sub(lambda m: numero(m.group(0)), testo)


def _riempi(modello: str, numeri: list[str], pezzi: list[str] | None = None, nomi: bool = False) -> str:
    seq = iter(numeri)
    pz = iter(pezzi or [])

    def sost(m):
        k = m.group(1)
        if k == "s":
            p = next(pz, "")
            return p if nomi else traduci_pezzo(p)
        if k == "n":
            return numero(next(seq, ""))
        if k == "c":
            return next(seq, "").strip().rstrip("°ºª")
        i = int(k[1:])
        return numero(numeri[i]) if i < len(numeri) else ""
    return _SEGNAPOSTO.sub(sost, modello)


# ------------------------------------------------------------------ traduzione

_MANCANTI: set[str] = set()
# nomi propri (squadre, giocatori) del report in corso: nel testo diventano {s} e restano com'è
_NOMI: ContextVar[re.Pattern | None] = ContextVar("nomi", default=None)
_PREFISSO = re.compile(r"^(?:&nbsp;|\s|[•·›»\-–*#]|\d{1,2}\.\s)+")
_SUFFISSO = re.compile(r"(?:\s|\*\*|\*|_)+$")


_RACCOGLI = {"attivo": False}


@contextlib.contextmanager
def raccogli():
    """Dentro il blocco i testi senza traduzione si annotano (``mancanti()``), anche senza ASSIST_RACCOGLI."""
    prima = _RACCOGLI["attivo"]
    _RACCOGLI["attivo"] = True
    _MANCANTI.clear()
    try:
        yield
    finally:
        _RACCOGLI["attivo"] = prima


def _annota(testo: str) -> None:
    if not (_RACCOGLI["attivo"] or os.environ.get("ASSIST_RACCOGLI")) or not re.search(r"[A-Za-zÀ-ÿ]{2}", testo):
        return
    if re.fullmatch(r"[A-Z]{2}|G\d+ .*", testo):     # sigle dei giocatori, nomi accorciati nei grafici
        return
    rx = _NOMI.get()
    if rx is not None:
        testo = rx.sub("{s}", testo)
        if not re.search(r"[A-Za-zÀ-ÿ]{2}", testo.replace("{s}", "")):
            return                                   # solo nomi
    _MANCANTI.add(_NUM.sub("{n}", testo))


@lru_cache(maxsize=8)
def _rx_nomi(nomi: frozenset) -> re.Pattern | None:
    ordinati = sorted(nomi, key=len, reverse=True)
    return re.compile(r"(?<![\w'])(?:" + "|".join(re.escape(n) for n in ordinati) + r")(?![\w'])") if nomi else None


def _pulisci(nomi) -> frozenset:
    return frozenset(str(n).strip() for n in nomi if n and len(str(n).strip()) > 1)


def imposta_nomi(nomi) -> None:
    """Come con_nomi, per tutta la richiesta in corso (piattaforma)."""
    _NOMI.set(_rx_nomi(_pulisci(nomi)))


@contextlib.contextmanager
def con_nomi(nomi):
    """I nomi propri (squadre, giocatori) da riconoscere nei testi dentro il blocco."""
    rx = _rx_nomi(_pulisci(nomi))
    tok = _NOMI.set(rx)
    try:
        yield
    finally:
        _NOMI.reset(tok)


def nomi_del_contesto(ctx, squadre) -> list[str]:
    """Squadre (nome intero e breve) e giocatori (nome intero e cognome) dei campionati delle squadre."""
    from .nomi import nome_breve
    out: list[str] = []
    try:
        bs = ctx.bs
        ids = {int(x) for x in squadre if x is not None}
        camp = set(bs.loc[bs["squadra_id"].isin(ids), "campionato_id"])
        stesse = bs[bs["campionato_id"].isin(camp)]
        sq = set(stesse["squadra"]) | set(stesse["avversario"])
        out += list(sq) + [nome_breve(n) for n in sq]
        bg = ctx.bg
        col = "campionato_id" if "campionato_id" in bg.columns else None
        g = bg[bg[col].isin(camp)] if col else bg[bg["squadra_id"].isin(ids)]
        nomi = {ctx.nomi_giocatori.get(x) for x in set(g["giocatore_id"])} - {None}
        out += list(nomi) + [n.split()[-1] for n in nomi if " " in n]
    except Exception:  # noqa: BLE001  (contesto senza dati: nessun nome)
        return out
    return out


_PAESI = {"giappone": "Japan", "grecia": "Greece", "francia": "France", "germania": "Germany",
          "polonia": "Poland", "israele": "Israel", "brasile": "Brazil", "inghilterra": "England", "regno unito": "United Kingdom",
          "lega adriatica": "Adriatic League", "argentina": "Argentina", "spagna": "Spain",
          "turchia": "Turkey", "lituania": "Lithuania", "australia": "Australia", "corea": "Korea",
          "filippine": "Philippines", "porto rico": "Puerto Rico", "canada": "Canada", "europa": "Europe",
          "svezia": "Sweden", "nuova zelanda": "New Zealand", "uruguay": "Uruguay", "indonesia": "Indonesia",
          "nord europa": "Northern Europe", "spagna femminile": "Spain, women", "italia": "Italy",
          "serbia": "Serbia", "croazia": "Croatia", "slovenia": "Slovenia", "montenegro": "Montenegro",
          "cechia": "Czechia", "ungheria": "Hungary", "finlandia": "Finland", "danimarca": "Denmark",
          "austria": "Austria", "portogallo": "Portugal", "belgio": "Belgium", "olanda": "Netherlands",
          "paesi bassi": "Netherlands", "paesi bassi e belgio": "Netherlands and Belgium", "svizzera": "Switzerland", "norvegia": "Norway", "estonia": "Estonia",
          "lettonia": "Latvia", "romania": "Romania", "bulgaria": "Bulgaria", "slovacchia": "Slovakia",
          "cipro": "Cyprus", "stati uniti": "United States", "messico": "Mexico", "cile": "Chile", "cina": "China", "taiwan": "Taiwan"}
_RX_PAESI = re.compile(r"\((" + "|".join(sorted(_PAESI, key=len, reverse=True)) + r")\)", re.IGNORECASE)


_RX_FEMMINILE = re.compile(r"\bfemminile\b", re.IGNORECASE)


def _paesi(testo: str) -> str:
    """«B.League B.ONE (Giappone)» -> «B.League B.ONE (Japan)», anche in maiuscolo."""
    def sost(m):
        en = _PAESI[m.group(1).lower()]
        return "(" + (en.upper() if m.group(1).isupper() else en) + ")"
    fuori = _RX_PAESI.sub(sost, testo)
    if fuori != testo:                               # nome di una lega: «X femminile (Paese)» -> «X Women (Country)»
        fuori = _RX_FEMMINILE.sub(lambda m: "WOMEN" if m.group(0).isupper() else "Women", fuori)
    return fuori


def _cerca(testo: str) -> str | None:
    fissi, modelli = _catalogo("en")
    if _ORDINALE_EN.search(testo) and testo not in fissi:
        # un pezzo già passato dall'inglese («12th su 18»): si torna a «12°» per trovare il modello
        testo = _ORDINALE_EN.sub(lambda m: m.group(0)[:-2] + "°", testo)
    if testo in fissi:
        return fissi[testo]
    gia = _gia_inglesi("en")
    generico = _NUM.sub("{n}", _ORDINALE_EN.sub("{n}", testo))
    rx = _NOMI.get()
    if testo in gia or generico in gia or (rx is not None and rx.sub("{s}", generico) in gia):
        return _numeri_inglesi(testo)                # già in inglese: solo i numeri
    numeri = _NUM.findall(testo)
    if numeri:
        chiave = _NUM.sub("{n}", testo)
        if chiave in fissi:
            return _riempi(fissi[chiave], numeri)
    for rx, ordine, en in modelli:
        m = rx.match(testo)
        if m:
            gruppi = m.groups()
            if any(o == "{s}" and (not _NOME_PROPRIO.match(g) or _NON_NOME.search(g))
                   for g, o in zip(gruppi, ordine, strict=False)):
                continue                             # {s} è un nome: non inizia in minuscolo, non è un elenco
            pezzi = [g for g, o in zip(gruppi, ordine, strict=False) if o == "{s}"]
            nums = [g for g, o in zip(gruppi, ordine, strict=False) if o != "{s}"]
            return _riempi(en, nums, pezzi)
    rx = _NOMI.get()
    if rx is not None:
        nomi = rx.findall(testo)
        if nomi:
            if not re.search(r"[A-Za-zÀ-ÿ]{2}", rx.sub("", testo)):
                return _numeri_inglesi(testo)        # solo nomi: restano com'è (i numeri all'inglese)
            senza = rx.sub("{s}", testo)
            chiave = _NUM.sub("{n}", senza)
            if chiave in fissi:
                return _riempi(fissi[chiave], _NUM.findall(senza), nomi, nomi=True)
    con_paesi = _paesi(testo)
    if con_paesi != testo and not _SEPARATORI.search(testo):
        return con_paesi                             # solo «Nome (Paese)»: il resto si divide sui separatori
    return None


def _cerca_maiuscole(testo: str) -> str | None:
    """Lo stesso testo del catalogo con l'iniziale maiuscola («Resa dal campo…») o tutto in maiuscolo
    («IL TUO PROFILO»): si traduce la forma del catalogo e si rimettono le maiuscole."""
    lettere = [c for c in testo if c.isalpha()]
    if not lettere:
        return None
    if all(c.isupper() for c in lettere) and len(lettere) > 1:
        for forma in (testo.capitalize(), testo.lower()):
            trovato = _cerca(forma)
            if trovato is not None:
                return trovato.upper()
        return None
    if testo[:1].isupper():
        trovato = _cerca(testo[:1].lower() + testo[1:])
        if trovato is not None:
            return trovato[:1].upper() + trovato[1:]
    return None


def traduci_pezzo(testo: str) -> str:
    """Un pezzo di testo senza tag: intero, poi diviso sui separatori."""
    if not testo or not testo.strip():
        return testo
    sx = _PREFISSO.match(testo)
    sx = sx.group(0) if sx else ""
    dx = _SUFFISSO.search(testo[len(sx):])
    dx = dx.group(0) if dx else ""
    nucleo = testo[len(sx):len(testo) - len(dx)].strip()
    if not nucleo:
        return testo
    if _SOLO_NUMERI.match(nucleo):
        return sx + _numeri_inglesi(nucleo) + dx
    if _GIORNATA.match(nucleo):                      # G12 Boca → R12 Boca (giornata → round)
        return sx + "R" + nucleo[1:] + dx
    trovato = _cerca(nucleo)
    if trovato is None:
        trovato = _cerca_maiuscole(nucleo)
    if trovato is not None:
        return sx + trovato + dx
    frasi = _FRASI.split(nucleo)
    # testo del catalogo con una nota aggiunta in fondo: prima dei separatori solo se il testo del
    # catalogo li contiene (altrimenti i separatori lo spezzerebbero), dopo in ogni caso
    for con_separatori in (True, False):
        for i in range(len(frasi) - 1, 0, -1):
            testa = " ".join(frasi[:i])
            if con_separatori and not _SEPARATORI.search(testa):
                continue
            trovato = _cerca(testa) or _cerca_maiuscole(testa)
            if trovato is not None:
                return sx + trovato + " " + traduci_pezzo(" ".join(frasi[i:])) + dx
        if con_separatori:
            parti = _SEPARATORI.split(nucleo)
            if len(parti) > 1:
                return sx + "".join(p if i % 2 else traduci_pezzo(p) for i, p in enumerate(parti)) + dx
    _annota(nucleo)
    return sx + _numeri_inglesi(nucleo) + dx


def traduci(testo):
    """Il testo in inglese (ogni altro tipo di valore resta com'è)."""
    if not isinstance(testo, str) or not testo:
        return testo
    altre = regolamento.diverse()                    # cronometro di tiro e tempi diversi da quelli FIBA
    if altre:
        testo = regolamento.prima(testo, inglese=True)
    if "<" in testo and ">" in testo:
        out = "".join(p if p.startswith("<") and p.endswith(">") else traduci_pezzo(p)
                      for p in _TAG.split(testo))
    else:
        out = traduci_pezzo(testo)
    return regolamento.dopo(out) if altre else out


def esatto(testo):
    """Solo un testo che è nel catalogo così com'è (per i testi scritti dagli utenti: niente pezzi
    tradotti a metà); altrimenti resta com'è."""
    if not inglese() or not isinstance(testo, str):
        return testo
    out = _catalogo("en")[0].get(testo.strip())
    if out is None:
        return testo
    return regolamento.dopo(out) if regolamento.diverse() else out


def t(testo):
    """traduci(testo) solo se l'inglese è attivo."""
    return traduci(testo) if inglese() else testo


# ------------------------------------------------------------------ raccolta dei testi mancanti

def mancanti() -> list[str]:
    return sorted(_MANCANTI)


@atexit.register
def _salva_mancanti() -> None:
    dove = os.environ.get("ASSIST_RACCOGLI")
    if not dove or not _MANCANTI:
        return
    p = Path(dove)
    gia = set(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else set()
    p.write_text(json.dumps(sorted(gia | _MANCANTI), ensure_ascii=False, indent=0), encoding="utf-8")


# ------------------------------------------------------------------ lingua di un club

def di_campionato(campionato: str | None) -> str:
    """Lingua dei club di un campionato: italiano per i campionati italiani, inglese per gli altri."""
    from . import config
    italiani = (set(config.CAMPIONATI_LNP) | set(config.CAMPIONATI_LBA) | set(config.CAMPIONATI_LBF))
    if not campionato or campionato in italiani:
        return "it"
    if campionato in config.CAMPIONATI_EURO:          # coppe: dipende dal club, non dalla coppa
        return "it"
    return "en"
