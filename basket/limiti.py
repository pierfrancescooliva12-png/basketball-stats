"""Limiti giornalieri per club sui servizi che si pagano a consumo (assistente, analisi delle clip):
un club, o un'utenza rubata, non può far crescere il conto oltre un tetto noto.

Il conteggio sta nell'archivio del club (tabella video_dati), una chiave per servizio e giorno."""

import os
from datetime import date


def tetto(variabile: str, predefinito: int) -> int:
    """Il limite al giorno, dalla variabile d'ambiente se c'è."""
    try:
        return max(1, int(os.environ.get(variabile, str(predefinito))))
    except ValueError:
        return predefinito


def chiave(servizio: str, giorno: date | None = None) -> str:
    return f"{servizio}:uso:{(giorno or date.today()).isoformat()}"


def usate(archivio, club: str, servizio: str) -> int:
    try:
        return int((archivio.video_dati(club, chiave(servizio)) or {}).get("domande", 0))
    except Exception:
        return 0


def conta(archivio, club: str, servizio: str):
    try:
        archivio.set_video_dati(club, chiave(servizio), {"domande": usate(archivio, club, servizio) + 1})
    except Exception:
        pass
