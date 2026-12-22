"""I file creati al clic (PDF) escono nella lingua della pagina che li ha chiesti.

Streamlit chiama la funzione del pulsante in un altro thread, dove la lingua torna all'italiano:
il 22/12 il report individuale chiesto dalla piattaforma in inglese usciva in italiano."""

import contextvars
from concurrent.futures import ThreadPoolExecutor

import pytest

from basket import genere, lingua, regolamento
from dashboard import lingua_ui


def _fuori_dalla_pagina(fn):
    with ThreadPoolExecutor(1) as ex:
        return ex.submit(fn).result()


def _stato():
    return lingua.attiva(), lingua._NOMI.get() is not None, genere.attivo(), regolamento.attive().cronometro


def _pagina(fn):
    """Una pagina di un club NCAA: inglese, nomi dei giocatori, regole del maschile (30 secondi)."""
    def corpo():
        lingua.imposta("en")
        lingua.imposta_nomi(["Duke Blue Devils"])
        genere._ATTIVO.set(True)
        regolamento._ATTIVE.set(regolamento.REGOLE["ncaam"])
        return fn()
    return contextvars.copy_context().run(corpo)


@pytest.mark.parametrize("come", ["posizione", "nome"])
def test_il_file_creato_al_clic_ha_la_lingua_della_pagina(come):
    ricevuto = {}

    def pulsante(label, data=None, **k):
        ricevuto["data"] = data
    avvolto = lingua_ui._avvolgi_download(pulsante)
    _pagina(lambda: avvolto("PDF", _stato) if come == "posizione" else avvolto("PDF", data=_stato))
    assert _fuori_dalla_pagina(_stato) == ("it", False, False, 24)              # il problema
    assert _fuori_dalla_pagina(ricevuto["data"]) == ("en", True, True, 30)


def test_il_clic_non_cambia_la_lingua_degli_altri():
    crea = _pagina(lambda: lingua_ui.al_clic(_stato))
    with ThreadPoolExecutor(1) as ex:                 # lo stesso thread serve poi un'altra richiesta
        assert ex.submit(crea).result()[0] == "en"
        assert ex.submit(crea).result()[0] == "en"    # due clic di fila
        assert ex.submit(_stato).result() == ("it", False, False, 24)


def test_i_file_gia_pronti_non_cambiano():
    ricevuto = {}
    lingua_ui._avvolgi_download(lambda label, data, **k: ricevuto.update(data=data))("PDF", b"%PDF")
    assert ricevuto["data"] == b"%PDF"


def test_streamlit_usa_il_pulsante_avvolto():
    from streamlit.delta_generator import DeltaGenerator
    lingua_ui.installa()
    f, trovato = DeltaGenerator.download_button, False
    while f is not None:
        trovato = trovato or f.__code__.co_qualname.startswith("_avvolgi_download")
        f = getattr(f, "__wrapped__", None)
    assert trovato
