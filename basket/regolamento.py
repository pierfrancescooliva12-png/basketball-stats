"""Regole di gioco che cambiano da un campionato all'altro: cronometro di tiro e tempi.

Di base valgono le regole FIBA: 24 secondi (14 dopo un rimbalzo offensivo), quattro quarti, cronometro
di gioco fermo dopo un canestro negli ultimi 2 minuti. La NCAA maschile gioca con 30 secondi (20 dopo
un rimbalzo offensivo), due tempi da 20 minuti (in archivio ogni tempo vale due periodi da 10) e ferma
il cronometro dopo un canestro solo nell'ultimo minuto.

I calcoli leggono le regole dal campionato (:func:`di_campionato`). I testi di report e piattaforma sono
scritti per le regole FIBA («cronometro dei 24», «3° quarto»): invece di duplicarli, dove valgono altre
regole si adattano nel momento in cui il testo entra nel PDF o nella pagina, come per il femminile
(:mod:`basket.genere`) e per l'inglese (:mod:`basket.lingua`). La scelta vale per il thread che sta
generando il report o la pagina (ContextVar).
"""

import contextlib
import re
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache

from . import config


@dataclass(frozen=True)
class Regole:
    cronometro: int = 24          # secondi del cronometro di tiro
    riparte: int = 14             # secondi dopo un rimbalzo offensivo
    fermo: int = 120              # ultimi secondi di partita con il cronometro di gioco fermo dopo un canestro
    tempi: int = 4                # 4 quarti; 2 = due tempi da 20' (in archivio quattro periodi da 10')

    @property
    def blocco(self) -> int:
        """Secondi di ognuna delle tre fasce dell'azione."""
        return self.cronometro // 3

    def fasce(self, trattino: str = "–") -> list[str]:
        """Le tre fasce come si leggono sul cronometro: 24–16, 15–8, 7–0."""
        c, b = self.cronometro, self.blocco
        return [f"{c}{trattino}{c - b}", f"{c - b - 1}{trattino}{c - 2 * b}", f"{c - 2 * b - 1}{trattino}0"]


FIBA = Regole()
REGOLE = {"ncaam": Regole(cronometro=30, riparte=20, fermo=60, tempi=2)}

_ATTIVE: ContextVar[Regole] = ContextVar("regole", default=FIBA)


def di_campionato(campionato: str | None) -> Regole:
    """Le regole del campionato (config: ``"regole": "ncaam"``); FIBA se non indicato."""
    return REGOLE.get((config.CAMPIONATI_GENIUS.get(campionato) or {}).get("regole"), FIBA)


def di_squadra(ctx, squadra_id) -> Regole:
    """Le regole del campionato in cui gioca la squadra."""
    try:
        bs = ctx.bs
        c = bs.loc[bs["squadra_id"] == int(squadra_id), "campionato_id"]
        return di_campionato(c.iloc[0]) if len(c) else FIBA
    except Exception:  # noqa: BLE001  (contesto senza dati: regole di base)
        return FIBA


def attive() -> Regole:
    return _ATTIVE.get()


def diverse() -> bool:
    """I testi vanno adattati (regole diverse da quelle FIBA)?"""
    return _ATTIVE.get() != FIBA


def imposta(campionato: str | None) -> None:
    """Regole del campionato per il resto dell'esecuzione (pagine della piattaforma)."""
    from . import genere
    genere._installa()
    _ATTIVE.set(di_campionato(campionato))


@contextlib.contextmanager
def con(regole: Regole):
    """Testi adattati alle regole indicate dentro il blocco."""
    from . import genere
    genere._installa()
    tok = _ATTIVE.set(regole)
    try:
        yield
    finally:
        _ATTIVE.reset(tok)


# ------------------------------------------------------------------ periodi

def segmento(periodo: int, regole: Regole | None = None, inglese: bool = False, corto: bool = False) -> str | None:
    """Con due tempi da 20': il nome del periodo da 10' («1° tempo (20'–10')», corto «1T 20–10»).
    None se si gioca in quarti o per i supplementari."""
    r = regole or _ATTIVE.get()
    if r.tempi != 2 or not 1 <= int(periodo) <= 4:
        return None
    tempo, prima = (int(periodo) + 1) // 2, int(periodo) % 2 == 1
    if corto:
        return (f"H{tempo}" if inglese else f"{tempo}T") + (" 20–10" if prima else " 10–0")
    minuti = "(20'–10')" if prima else "(10'–0')"
    return (f"{'1st' if tempo == 1 else '2nd'} half {minuti}" if inglese else f"{tempo}° tempo {minuti}")


# ------------------------------------------------------------------ testi

@cache
def _cronometro(r: Regole) -> list[tuple[str, str]]:
    """Le espressioni sul cronometro di tiro scritte per i 24 secondi e la loro versione per le regole r."""
    c = r.cronometro
    coppie = [(", ".join(FIBA.fasce(t)), ", ".join(r.fasce(t))) for t in ("-", "–")]
    coppie += [("{}, {} e {}".format(*FIBA.fasce("-")), "{}, {} e {}".format(*r.fasce("-")))]
    coppie += [(f"blocchi di {FIBA.blocco} secondi", f"blocchi di {r.blocco} secondi"),
               ("ronometro dei 24", f"ronometro dei {c}"), ("ronometro 24", f"ronometro {c}"),
               ("oltre i 24 secondi", f"oltre i {c} secondi"), ("entro 24 secondi", f"entro {c} secondi"),
               ("24 ripartiti", f"{c} ripartiti"), ("i 24 no", f"i {c} no"), ("i 24 partono", f"i {c} partono"),
               ("riparte da 14", f"riparte da {r.riparte}"), ("ripartono da 14", f"ripartono da {r.riparte}"),
               ('(3", 5", 8", 24")', f'(3", 5", 10", {c}")')]
    return [(da, a) for da, a in coppie if da != a]


def _da_solo(m: re.Match) -> bool:
    """Il nome del periodo è tutto il testo (cella di una tabella, etichetta di un grafico): forma corta."""
    return m.start() == 0 and m.end() == len(m.string)


_QUARTI_IT = [
    (re.compile(r"\bdel 4° quarto\b"), "del 2° tempo"),
    (re.compile(r"\b(Primi \d+' )del 3° quarto\b"), r"\1del 2° tempo"),
    (re.compile(r"\bnel 1° quarto\b"), "nei primi 10'"),
    (re.compile(r"\bnel 4° quarto\b"), "negli ultimi 10'"),
    (re.compile(r"\bQuarto per quarto\b"), "Periodo per periodo"),
    (re.compile(r"\b([Pp])er quarto\b"), r"\1er periodo"),
    (re.compile(r"\b(in|di) ogni quarto\b"), r"\1 ogni periodo"),
    (re.compile(r"\b(di quel|del|[Ff]ine) quarto\b"), lambda m: m.group(0).replace("quarto", "periodo")),
    (re.compile(r"\b(i|gli altri) quarti\b"), lambda m: m.group(0).replace("quarti", "periodi")),
    (re.compile(r"\bmetà quarto\b"), "metà periodo"),
    (re.compile(r"^Quarti$"), "Periodi"),
    (re.compile(r"\bdel terzo quarto\b"), "del secondo tempo"),
    (re.compile(r"\bQuarto (migliore|peggiore):"), r"Periodo \1:"),
    (re.compile(r"^Quarto$"), "Periodo"),
    (re.compile(r"\b([1-4])° quarto\b"), lambda m: segmento(int(m.group(1)), corto=_da_solo(m))),
    (re.compile(r"\bQ([1-4])\b"), lambda m: segmento(int(m.group(1)), corto=True)),
]
_ORDINALI_EN = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
_QUARTI_EN = [
    (re.compile(r"\bof the 4th quarter\b"), "of the 2nd half"),
    (re.compile(r"\b(First \d+' )of the 3rd quarter\b"), r"\1of the 2nd half"),
    (re.compile(r"\bin the 1st quarter\b"), "in the first 10'"),
    (re.compile(r"\bin the 4th quarter\b"), "in the last 10'"),
    (re.compile(r"\bof the third quarter\b"), "of the second half"),
    (re.compile(r"\bQuarter by quarter\b"), "Period by period"),
    (re.compile(r"\b([Bb]y|per|each|that) quarter\b"), r"\1 period"),
    (re.compile(r"\b(of the|the) quarters?\b(?! of)"), lambda m: m.group(0).replace("quarter", "period")),
    (re.compile(r"\b(Best|Worst) quarter:"), r"\1 period:"),
    (re.compile(r"\b(other|[Aa]ll) quarters\b"), r"\1 periods"),
    (re.compile(r"\b([Ee])nd([ -])of([ -])quarter\b"), r"\1nd\2of\3period"),
    (re.compile(r"\b(Filter|and|[Cc]hoose the|F1–F5|side,) quarter\b"), r"\1 period"),
    (re.compile(r"\bmid-quarter\b"), "mid-period"),
    (re.compile(r"^Quarter(s?)$"), r"Period\1"),
    (re.compile(r"^quarter\b(?! of)"), "period"),
    (re.compile(r"\b(1st|2nd|3rd|4th) quarter\b"),
     lambda m: segmento(_ORDINALI_EN[m.group(1)], inglese=True, corto=_da_solo(m))),
    (re.compile(r"\bQ([1-4])\b"), lambda m: segmento(int(m.group(1)), inglese=True, corto=True)),
]


# le fasce scritte da sole («24–16"», «24–16 (stima)», «(15–8)»): non un punteggio con la lineetta
_FASCIA = re.compile(r'(?<![\d–])(24–16|15–8|7–0)(?="| \(stima\)|, stima\)|\)|$)')


def prima(testo, inglese: bool = False):
    """Il testo italiano di partenza adattato alle regole attive: i numeri del cronometro di tiro e, se il
    testo resta in italiano, i nomi dei periodi (in inglese si adattano dopo la traduzione: :func:`dopo`)."""
    r = _ATTIVE.get()
    if r == FIBA or not isinstance(testo, str) or not testo:
        return testo
    if r.cronometro != FIBA.cronometro and any(x in testo for x in ("24", "blocchi di", "14", "15–8", "7–0")):
        for da, a in _cronometro(r):
            if da in testo:
                testo = testo.replace(da, a)
        if "–" in testo:
            fasce = dict(zip(FIBA.fasce(), r.fasce(), strict=True))
            testo = _FASCIA.sub(lambda m: fasce[m.group(1)], testo)
    if r.tempi == 2 and not inglese and ("uarto" in testo or "Q" in testo):
        for rx, a in _QUARTI_IT:
            testo = rx.sub(a, testo)
    return testo


def dopo(testo):
    """Il testo già in inglese adattato alle regole attive: i nomi dei periodi."""
    r = _ATTIVE.get()
    if r.tempi != 2 or not isinstance(testo, str) or not testo or not ("uarter" in testo or "Q" in testo):
        return testo
    for rx, a in _QUARTI_EN:
        testo = rx.sub(a, testo)
    return testo
