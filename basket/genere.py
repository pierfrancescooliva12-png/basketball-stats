"""Testi al femminile per i campionati femminili.

I report e la piattaforma sono scritti al maschile («Giocatore», «con lui in campo»). Invece di
duplicare ogni testo, per le squadre femminili le parole si volgono al femminile nel momento in
cui il testo entra nel PDF (Paragraph, tabelle, scritte dei grafici) o nella pagina.

La scelta vale per il thread che sta generando il report o la pagina (ContextVar), quindi due
report generati insieme, uno maschile e uno femminile, non si influenzano.

    with genere.femminile(squadra_femminile):
        pdf = build_pdf(...)
"""

import contextlib
import re
from contextvars import ContextVar

from . import config

_ATTIVO: ContextVar[bool] = ContextVar("femminile", default=False)

# dall'espressione più lunga alla più corta: prima gli articoli con il nome, poi le parole da sole
_SOSTITUZIONI = [
    ("tutti i giocatori", "tutte le giocatrici"),
    ("il miglior marcatore", "la miglior marcatrice"),
    ("del giocatore", "della giocatrice"), ("dal giocatore", "dalla giocatrice"),
    ("al giocatore", "alla giocatrice"), ("nel giocatore", "nella giocatrice"),
    ("il giocatore", "la giocatrice"), ("un giocatore", "una giocatrice"),
    ("lo stesso giocatore", "la stessa giocatrice"), ("quel giocatore", "quella giocatrice"),
    ("dei giocatori", "delle giocatrici"), ("ai giocatori", "alle giocatrici"),
    ("dai giocatori", "dalle giocatrici"), ("nei giocatori", "nelle giocatrici"),
    ("sui giocatori", "sulle giocatrici"), ("i giocatori", "le giocatrici"),
    ("gli stessi giocatori", "le stesse giocatrici"), ("altri giocatori", "altre giocatrici"),
    ("dei compagni", "delle compagne"), ("ai compagni", "alle compagne"),
    ("dai compagni", "dalle compagne"), ("i compagni", "le compagne"),
    ("un compagno", "una compagna"), ("il compagno", "la compagna"),
    ("senza di lui", "senza di lei"), ("di lui", "di lei"),
    ("giocatori", "giocatrici"), ("giocatore", "giocatrice"),
    ("marcatori", "marcatrici"), ("marcatore", "marcatrice"),
    ("compagni", "compagne"), ("compagno", "compagna"),
    ("lui", "lei"),
]


def _maiuscola(da: str, a: str) -> str:
    return a[0].upper() + a[1:] if da[:1].isupper() else a


_RE = re.compile(r"\b(" + "|".join(re.escape(d) for d, _ in _SOSTITUZIONI) + r")\b", re.IGNORECASE)
_MAPPA = {d: a for d, a in _SOSTITUZIONI}


def volgi(testo):
    """Il testo volto al femminile (ogni altro tipo di valore resta com'è)."""
    if not isinstance(testo, str) or not testo:
        return testo
    return _RE.sub(lambda m: _maiuscola(m.group(0), _MAPPA[m.group(0).lower()]), testo)


def attivo() -> bool:
    return _ATTIVO.get()


def t(testo):
    """volgi(testo) solo se il femminile è attivo."""
    return volgi(testo) if _ATTIVO.get() else testo


def imposta(femm: bool) -> None:
    """Imposta il genere per il resto dell'esecuzione (pagine della piattaforma)."""
    _installa()
    _ATTIVO.set(bool(femm))


@contextlib.contextmanager
def femminile(femm: bool = True):
    """Testi al femminile dentro il blocco (se femm)."""
    _installa()
    tok = _ATTIVO.set(bool(femm))
    try:
        yield
    finally:
        _ATTIVO.reset(tok)


def di_squadra(ctx, squadra_id) -> bool:
    """La squadra gioca in un campionato femminile?"""
    try:
        bs = ctx.bs
        c = bs.loc[bs["squadra_id"] == int(squadra_id), "campionato_id"]
        return bool(len(c)) and c.iloc[0] in config.FEMMINILI
    except Exception:  # noqa: BLE001  (contesto senza dati: maschile)
        return False


# ------------------------------------------------------------------ aggancio a ReportLab

_INSTALLATO = False


def _installa() -> None:
    """Una volta sola: Paragraph, Table, le scritte dei grafici e del canvas passano da t()."""
    global _INSTALLATO
    if _INSTALLATO:
        return
    _INSTALLATO = True
    from reportlab.graphics import shapes
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, Table

    init_p = Paragraph.__init__

    def par(self, text, *a, **k):
        init_p(self, t(text), *a, **k)
    Paragraph.__init__ = par

    init_t = Table.__init__

    def tab(self, data, *a, **k):
        if _ATTIVO.get() and data is not None:
            data = [[t(c) for c in riga] for riga in data]
        init_t(self, data, *a, **k)
    Table.__init__ = tab

    init_s = shapes.String.__init__

    def stringa(self, x, y, text, *a, **k):
        init_s(self, x, y, t(text), *a, **k)
    shapes.String.__init__ = stringa

    for nome in ("drawString", "drawCentredString", "drawRightString"):
        orig = getattr(canvas.Canvas, nome)

        def scrivi(self, x, y, text, *a, _orig=orig, **k):
            return _orig(self, x, y, t(text), *a, **k)
        setattr(canvas.Canvas, nome, scrivi)


def report(fn):
    """Decoratore per i builder dei report (ctx, squadra_id/sid, ...): testi al femminile se la
    squadra gioca in un campionato femminile."""
    import functools
    import inspect
    firma = inspect.signature(fn)

    @functools.wraps(fn)
    def avvolto(*a, **k):
        b = firma.bind_partial(*a, **k)
        sid = b.arguments.get("squadra_id", b.arguments.get("sid"))
        with femminile(sid is not None and di_squadra(b.arguments.get("ctx"), sid)):
            return fn(*a, **k)
    return avvolto
