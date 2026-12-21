"""Area del giocatore e della squadra: i link che lo staff dà ai giocatori e i materiali che pubblica.

Un link apre una pagina sola, senza nome utente e senza il resto della piattaforma:
- il link di un giocatore mostra il suo report individuale, quello che lo staff ha pubblicato per lui e
  quello che ha pubblicato per tutta la squadra;
- il link della squadra mostra solo i materiali per tutta la squadra.

Il link contiene un codice casuale lungo: chi lo ha entra, quindi va dato solo all'interessato. Nell'archivio
resta solo l'impronta del codice (come per gli accessi ricordati): dall'archivio il link non si ricostruisce,
per ridarlo se ne crea uno nuovo e il vecchio smette di funzionare. Ogni link ha una scadenza e si può revocare.

I video non si caricano sulla piattaforma: lo staff incolla l'indirizzo del video dove già lo tiene (YouTube
non in elenco, Google Drive, Vimeo…) e, se vuole, i momenti da guardare; ogni momento apre il video in quel punto.
"""

import hashlib
import math
import re
import secrets
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

GIORNI = 120                        # durata di un link, in giorni
TUTTI = "squadra"                   # destinatario: tutta la squadra (altrimenti l'id del giocatore)
TIPI = ("nota", "video", "link", "scouting", "post", "giochi")
NOMI_TIPO = {"nota": "Nota", "video": "Video", "link": "Documento o link", "scouting": "Scouting dell'avversaria",
             "post": "Report della partita", "giochi": "Giochi della lavagna"}
MAX_MOMENTI = 60


def nuovo_codice() -> str:
    return secrets.token_urlsafe(24)            # 192 bit: non si indovina


def impronta(codice: str) -> str:
    return hashlib.sha256(str(codice).encode()).hexdigest()


def indirizzo(base: str, codice: str, lingua: str | None = None) -> str:
    """Il link da dare al giocatore (base = indirizzo della piattaforma)."""
    q = {"area": codice}
    if lingua in ("it", "en"):
        q["lingua"] = lingua
    return f"{base.rstrip('/')}/?{urlencode(q)}"


def url_valido(url: str) -> str | None:
    """L'indirizzo ripulito se è un indirizzo web https (o http), altrimenti None."""
    url = (url or "").strip()
    if not url:
        return None
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc or "." not in p.netloc or " " in url:
        return None
    return url


def secondi(testo) -> int | None:
    """«1:02:30», «12:05», «75» → secondi dall'inizio del video."""
    t = str(testo).strip()
    if not re.fullmatch(r"\d{1,3}(:\d{1,2}){0,2}", t):
        return None
    s = 0
    for parte in t.split(":"):
        s = s * 60 + int(parte)
    return s


def orario(s) -> str:
    s = max(0, round(float(s)))
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"


def leggi_momenti(testo: str) -> list[dict]:
    """Una riga per momento: «12:05 Pick and roll, guarda il taglio» → [{t: 725, nota: …}], in ordine di tempo.
    Le righe senza un orario all'inizio si saltano."""
    out = []
    for riga in (testo or "").splitlines():
        m = re.match(r"^\s*(\d{1,3}(?::\d{1,2}){0,2})\s*[-–—·:]?\s*(.*)$", riga)
        if not m:
            continue
        t = secondi(m.group(1))
        if t is None:
            continue
        out.append({"t": t, "nota": m.group(2).strip()[:160]})
    return sorted(out, key=lambda x: x["t"])[:MAX_MOMENTI]


def scrivi_momenti(momenti: list[dict]) -> str:
    return "\n".join(f"{orario(m['t'])} {m.get('nota') or ''}".rstrip() for m in momenti)


def al_momento(url: str, t: int) -> str:
    """L'indirizzo del video aperto al secondo t, dove il sito lo permette (YouTube, Google Drive, Vimeo);
    altrimenti l'indirizzo com'è."""
    p = urlparse(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    t = max(0, int(t))
    if host in ("youtube.com", "youtu.be", "music.youtube.com"):
        q = {k: v[0] for k, v in parse_qs(p.query).items() if k not in ("t", "start")}
        q["t"] = f"{t}s"
        return urlunparse(p._replace(query=urlencode(q)))
    if host == "drive.google.com":
        q = {k: v[0] for k, v in parse_qs(p.query).items() if k != "t"}
        q["t"] = str(t)
        return urlunparse(p._replace(query=urlencode(q)))
    if host in ("vimeo.com", "player.vimeo.com"):
        return urlunparse(p._replace(fragment=f"t={t}s"))
    return url


def _pieno(v):
    """Il valore, o None se manca (None, vuoto o NaN delle tabelle)."""
    return None if v is None or v == "" or (isinstance(v, float) and math.isnan(v)) else v


def momenti_dai_tag(sit, giocatore: str | None = None) -> list[dict]:
    """I momenti dalle segnalazioni del video tagging di una partita (basket.situazioni.situazioni):
    il punto del video qualche secondo prima della segnalazione e, come nota, azione, schema, giocatore e
    nota dello staff. giocatore: solo le segnalazioni che lo nominano (nel testo libero scritto dallo staff)."""
    out = []
    cerca = (giocatore or "").strip().lower()
    for _, r in sit.iterrows():
        t = _pieno(r.get("t"))
        if t is None:
            continue
        chi = [str(r[k]).lower() for k in ("giocatore", "assist", "difensore") if _pieno(r.get(k))]
        if cerca and not any(cerca in c or c in cerca for c in chi):
            continue
        prima = _pieno(r.get("prima"))
        voci = [_pieno(r.get(k)) for k in ("azione", "schema", "giocatore", "nota")]
        out.append({"t": max(0, int(float(t) - float(8 if prima is None else prima))),
                    "nota": " · ".join(str(v) for v in voci if v)[:160]})
    return sorted(out, key=lambda x: x["t"])[:MAX_MOMENTI]


def cognome_per_tag(nome: str) -> str:
    """La parte del nome con cui lo staff di solito scrive il giocatore nei tag (il cognome)."""
    parti = [p for p in re.split(r"\s+", (nome or "").strip()) if p]
    if not parti:
        return ""
    maiuscole = [p for p in parti if p.isupper() and len(p) > 1]     # «ROSSI Mario»
    return (maiuscole[0] if maiuscole else parti[-1]).lower()


def messaggio(nome: str | None, link: str, squadra: str, inglese: bool = False) -> str:
    """Il messaggio da incollare su WhatsApp con il link (nome = giocatore; None = tutta la squadra)."""
    if inglese and nome:
        return (f"Hi, this is your personal page on ASSIST ({squadra}): {link}\n"
                "The link is personal: please don't forward it.")
    if inglese:
        return f"Hi all, this is the team page on ASSIST ({squadra}): {link}\nPlease keep the link inside the team."
    if nome:
        return (f"Ciao, questa è la tua pagina personale su ASSIST ({squadra}): {link}\n"
                "Il link è personale: non inoltrarlo.")
    return f"Ciao a tutti, questa è la pagina della squadra su ASSIST ({squadra}): {link}\nIl link resta in squadra."
