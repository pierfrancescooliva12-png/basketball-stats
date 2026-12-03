"""Nessuna richiesta a servizi esterni dai browser dei visitatori per i caratteri (GDPR: l'indirizzo
IP non va a Google senza consenso), e caratteri ospitati davvero presenti."""

import re
import subprocess
from pathlib import Path

R = Path(__file__).resolve().parent.parent


def test_niente_google_fonts():
    file = subprocess.run(["git", "ls-files"], cwd=R, capture_output=True, text=True).stdout.split()
    trovati = [f for f in file if f.endswith((".py", ".html", ".js", ".css", ".toml"))
               and not f.startswith("tests/")
               and re.search(r"fonts\.(googleapis|gstatic)\.com", (R / f).read_text(errors="ignore"))]
    assert not trovati, trovati


def test_caratteri_ospitati():
    for cartella, prefisso in ((R / "sito" / "fonts", ""), (R / "static" / "fonts", "/app/static/fonts/")):
        css = (cartella / "fonts.css").read_text()
        urls = re.findall(r"url\(([^)]+)\)", css)
        assert urls and (cartella / "LICENZE.txt").exists()
        for u in urls:
            assert u.startswith(prefisso) and (cartella / u[len(prefisso):]).exists(), u
