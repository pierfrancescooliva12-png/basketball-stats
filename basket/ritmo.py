"""Limite di ritmo per utenza: troppe pagine in poco tempo mettono l'utenza in pausa.

Una «vista» è una pagina aperta su una squadra, un campionato o un giocatore diverso da prima. Uno staff
ne apre poche decine in una giornata; un programma che copia la piattaforma (anche guidando il browser
di una persona con l'accesso) ne apre centinaia. Sopra una soglia l'utenza si ferma per un po' e
l'amministratore riceve un avviso: vale per qualsiasi strumento, senza doverlo riconoscere.

Il conteggio è in memoria, uno per processo (la piattaforma gira in un processo solo): a un riavvio
riparte da zero. Gli avvisi invece restano nell'archivio (Archivio.registra_ritmo).
"""

import threading
import time
from collections import deque

# (finestra in secondi, viste oltre le quali scatta la pausa, pausa in secondi)
FINESTRE = ((5 * 60, 40, 15 * 60), (60 * 60, 150, 60 * 60), (24 * 3600, 500, 12 * 3600))


class Ritmo:
    def __init__(self, finestre=FINESTRE, orologio=time.time):
        self.finestre = tuple(finestre)
        self.orologio = orologio
        self._viste: dict[str, deque] = {}
        self._pausa: dict[str, float] = {}
        self._blocco = threading.Lock()

    def pausa(self, utente: str) -> int:
        """Secondi di pausa che restano all'utenza (0: può usare la piattaforma)."""
        with self._blocco:
            fino = self._pausa.get(utente)
            if fino is None:
                return 0
            resto = fino - self.orologio()
            if resto <= 0:
                del self._pausa[utente]
                return 0
            return int(resto) + 1

    def vista(self, utente: str) -> dict | None:
        """Conta una vista. Se con questa l'utenza supera una soglia la mette in pausa e restituisce
        {"viste", "secondi", "pausa"}; altrimenti None."""
        adesso = self.orologio()
        with self._blocco:
            if self._pausa.get(utente, 0) > adesso:
                return None
            viste = self._viste.setdefault(utente, deque())
            viste.append(adesso)
            lunga = max(f[0] for f in self.finestre)
            while viste and viste[0] <= adesso - lunga:
                viste.popleft()
            for secondi, massimo, pausa in self.finestre:
                n = sum(1 for t in viste if t > adesso - secondi)
                if n > massimo:
                    self._pausa[utente] = adesso + pausa
                    viste.clear()                      # dopo la pausa si riparte da zero
                    return {"viste": n, "secondi": secondi, "pausa": pausa}
        return None

    def riprendi(self, utente: str):
        """Toglie la pausa (l'amministratore, dalla pagina Amministrazione)."""
        with self._blocco:
            self._pausa.pop(utente, None)
            self._viste.pop(utente, None)


def durata(secondi: int) -> str:
    """«5 minuti», «1 ora», «12 ore»."""
    if secondi % 3600 == 0:
        ore = secondi // 3600
        return "1 ora" if ore == 1 else f"{ore} ore"
    minuti = max(1, round(secondi / 60))
    return "1 minuto" if minuti == 1 else f"{minuti} minuti"


def testo(scatto: dict) -> str:
    """L'avviso da tenere nell'archivio: «41 pagine in 5 minuti · pausa di 15 minuti»."""
    return f"{scatto['viste']} pagine in {durata(scatto['secondi'])} · pausa di {durata(scatto['pausa'])}"


REGISTRO = Ritmo()        # quello della piattaforma
