"""Componenti di Streamlit (guida, lavagna, video): registrati subito, e la guida che non si carica non
lascia avvisi tecnici nella pagina (il 22/12 un club ha visto «Your app is having trouble loading…»)."""
import ast
import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]


def test_ogni_componente_si_registra_all_avvio():
    con_componente = {p.stem for p in (RADICE / "dashboard").glob("*.py")
                      if "declare_component(" in p.read_text(encoding="utf-8")}
    albero = ast.parse((RADICE / "streamlit_app.py").read_text(encoding="utf-8"))
    importati = {n.name for nodo in albero.body if isinstance(nodo, ast.ImportFrom) and nodo.module == "dashboard"
                 for n in nodo.names}
    assert con_componente and con_componente <= importati


def test_guida_che_non_si_carica_senza_avviso():
    css = (RADICE / "dashboard" / "ui.py").read_text(encoding="utf-8")
    assert re.search(r'\[class\*="st-key-guida_"\] \[data-testid="stAlert"\] \{display: none;\}', css)
    # la regola vale finché il componente ha una chiave che comincia per «guida_»
    assert 'key=f"guida_{chiave}"' in (RADICE / "dashboard" / "guida.py").read_text(encoding="utf-8")
