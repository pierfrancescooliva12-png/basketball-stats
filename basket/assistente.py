"""«Chiedi ad ASSIST»: domande in italiano sui dati della piattaforma, risposte con numeri,
tabelle e grafici.

Il modello (API di Claude) non vede il database e non scrive query: può solo chiamare le
funzioni qui sotto, che leggono i dati già calcolati da ASSIST (squadre, giocatori, partite,
tiri, quintetti, situazioni taggate dal club sul video). Ogni numero della risposta viene da
lì; i grafici li disegna la piattaforma da una descrizione (tipo, categorie, serie) che il
modello passa a `grafico`. Stesse regole dei report: solo statistiche, nessun giudizio
qualitativo e nessuna indicazione tattica.

Configurazione (variabili d'ambiente):
    ANTHROPIC_API_KEY       la chiave dell'API (senza chiave la pagina resta spenta)
    ASSISTENTE_MODELLO      modello, predefinito claude-haiku-5-5
    ASSISTENTE_EFFORT       low / medium / high, predefinito medium
    ASSISTENTE_RISERVA      modello se il primo non arriva a una risposta, predefinito
                            claude-sonnet-5-5 («no» per nessuno)
    ASSISTENTE_STRETTO      0 per togliere gli schemi rigidi (strict) dalle funzioni
    ASSISTENTE_LIMITE       domande al giorno per club, predefinito 40
"""

import itertools
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from . import limiti as L
from . import lingua
from . import pbp as P

# Scelti con il banco di prova (basket/prova_assistente.py): Haiku 5.5 a effort medium supera le
# domande tipiche quanto Sonnet 5.5 a circa un ventesimo del costo (≈ 0,1 centesimi a domanda).
MODELLO = os.environ.get("ASSISTENTE_MODELLO", "claude-haiku-5-5").strip() or "claude-haiku-5-5"
EFFORT = os.environ.get("ASSISTENTE_EFFORT", "medium").strip() or "medium"
# Se il modello principale non arriva a una risposta (rifiuto, troppi passaggi, errore dell'API),
# la stessa domanda viene ripetuta una volta con questo modello. «no» = nessuna riserva.
RISERVA = os.environ.get("ASSISTENTE_RISERVA", "claude-sonnet-5-5").strip()
RISERVA = "" if RISERVA.lower() in ("", "no", "0") else RISERVA
STRETTO = os.environ.get("ASSISTENTE_STRETTO", "1").strip() != "0"   # argomenti sempre conformi allo schema
# Modelli che accettano il «fallback» lato server in caso di rifiuto (gli altri no: 400).
CON_FALLBACK = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-fable-")
MAX_PASSI = 8                   # chiamate al modello per una domanda
MAX_RIGHE = 60                  # righe di una tabella restituita al modello
MAX_DOMANDE_CONVERSAZIONE = 20


def limite_giornaliero() -> int:
    return L.tetto("ASSISTENTE_LIMITE", 40)


NOME_CHIAVE = "ANTHROPIC_API_KEY"


def _pulita(v) -> str:
    return str(v or "").strip().strip('"').strip("'").strip() if isinstance(v, str) else ""


def _dai_segreti(segreti) -> str:
    """La chiave dai secrets di Streamlit: in cima al file o in una sezione ([anthropic] api_key…)."""
    try:
        for k in segreti:
            v = segreti[k]
            if k.strip().upper() == NOME_CHIAVE and _pulita(v):
                return _pulita(v)
            if hasattr(v, "keys"):
                for k2 in v:
                    if k2.strip().upper() == NOME_CHIAVE or (
                            k.strip().lower() in ("anthropic", "claude", "assistente")
                            and k2.strip().lower() in ("api_key", "chiave")):
                        if _pulita(v[k2]):
                            return _pulita(v[k2])
    except Exception:                                   # noqa: BLE001 - senza secrets non c'è chiave
        return ""
    return ""


def prepara_chiave(segreti=None) -> bool:
    """Trova la chiave (variabile d'ambiente, anche con spazi o virgolette in più, o secrets.toml) e
    la mette pulita in ANTHROPIC_API_KEY, dove la legge l'SDK. Vero se c'è."""
    v = _pulita(os.environ.get(NOME_CHIAVE))
    if not v:
        v = next((_pulita(x) for n, x in os.environ.items() if n.strip().upper() == NOME_CHIAVE and _pulita(x)), "")
    if not v and segreti is not None:
        v = _dai_segreti(segreti)
    if v:
        os.environ[NOME_CHIAVE] = v
    return bool(v)


def nomi_simili(segreti=None) -> list[str]:
    """Solo i nomi (mai i valori) di variabili e secrets che somigliano alla chiave, per capire
    dove è stata messa quando non viene trovata."""
    simile = re.compile(r"anth?rop|claude|api.?key|_key$|assistente", re.I)
    nomi = [f"variabile {n!r}" for n in os.environ if simile.search(n)]
    try:
        for k in segreti or []:
            v = segreti[k]
            if hasattr(v, "keys"):
                nomi += [f"secrets.toml [{k}] {k2!r}" for k2 in v if simile.search(f"{k} {k2}")]
            elif simile.search(k):
                nomi.append(f"secrets.toml {k!r}")
    except Exception:                                   # noqa: BLE001
        pass
    return sorted(nomi)


def attivo() -> bool:
    return bool(os.environ.get(NOME_CHIAVE, "").strip())


# ------------------------------------------------------------------ le voci che si possono chiedere

VOCI_SQUADRA = {
    "vittorie_pct": "% vittorie", "vinte": "vittorie", "perse_partite": "sconfitte", "partite": "partite",
    "punti_pg": "punti fatti a partita", "punti_subiti_pg": "punti subiti a partita",
    "ortg": "rating offensivo (punti ogni 100 possessi)", "drtg": "rating difensivo (punti subiti ogni 100 possessi)",
    "net_rtg": "net rating", "pace": "pace (possessi ogni 40')",
    "efg_pct": "% tiro effettivo (triple pesate)", "ts_pct": "% tiro reale (liberi compresi)",
    "fg_pct": "% dal campo", "t2_pct": "% da 2", "t3_pct": "% da 3", "tl_pct": "% ai liberi",
    "t2m_pg": "tiri da 2 segnati a partita", "t2a_pg": "tiri da 2 tentati a partita",
    "t3m_pg": "triple segnate a partita", "t3a_pg": "triple tentate a partita",
    "tlm_pg": "liberi segnati a partita", "tla_pg": "liberi tentati a partita",
    "rimb_off_pg": "rimbalzi offensivi a partita", "rimb_dif_pg": "rimbalzi difensivi a partita",
    "rimb_tot_pg": "rimbalzi a partita", "assist_pg": "assist a partita", "perse_pg": "palle perse a partita",
    "recuperate_pg": "recuperi a partita", "stoppate_pg": "stoppate a partita",
    "falli_commessi_pg": "falli a partita", "valutazione_pg": "valutazione a partita",
    "tov_pct": "% palle perse sui possessi", "orb_pct": "% rimbalzi offensivi presi",
    "drb_pct": "% rimbalzi difensivi presi", "ft_rate": "liberi segnati per tiro dal campo",
    "opp_efg_pct": "% tiro effettivo concessa", "opp_tov_pct": "% palle perse provocate",
    "opp_ft_rate": "liberi concessi per tiro avversario", "ast_ratio": "assist ogni 100 azioni",
    "ast_to": "assist per palla persa", "ast_su_canestri": "% canestri assistiti",
    "quota_punti_2": "% punti da 2", "quota_punti_3": "% punti da 3", "quota_punti_tl": "% punti dai liberi",
    "quota_punti_panchina": "% punti della panchina", "quota_top2": "% punti dei primi 2 realizzatori",
    "punti_da_perse_pg": "punti da palle perse a partita",
    "punti_seconda_occasione_pg": "punti da seconda occasione a partita",
    "punti_contropiede_pg": "punti in contropiede a partita (stima)",
    "break_fatti_pg": "break 8-0 fatti a partita", "break_subiti_pg": "break 8-0 subiti a partita",
    "diff_q1": "differenza punti 1° quarto", "diff_q2": "differenza punti 2° quarto",
    "diff_q3": "differenza punti 3° quarto", "diff_q4": "differenza punti 4° quarto",
    "vinte_attese": "vittorie attese", "fortuna": "vittorie rispetto alle attese", "sos": "forza del calendario",
    "partite_clutch": "partite punto a punto (ultimi 5' entro 5)", "vinte_clutch": "vinte punto a punto",
}

VOCI_GIOCATORE = {
    "partite": "partite", "minuti_pg": "minuti a partita", "punti_pg": "punti a partita",
    "punti_p40": "punti ogni 40'", "rimb_tot_pg": "rimbalzi a partita", "rimb_off_pg": "rimbalzi offensivi a partita",
    "rimb_dif_pg": "rimbalzi difensivi a partita", "assist_pg": "assist a partita",
    "perse_pg": "palle perse a partita", "recuperate_pg": "recuperi a partita", "stoppate_pg": "stoppate a partita",
    "falli_commessi_pg": "falli a partita", "falli_subiti_pg": "falli subiti a partita",
    "valutazione_pg": "valutazione a partita", "game_score_pg": "game score a partita",
    "t2m_pg": "tiri da 2 segnati a partita", "t2a_pg": "tiri da 2 tentati a partita",
    "t3m_pg": "triple segnate a partita", "t3a_pg": "triple tentate a partita",
    "tlm_pg": "liberi segnati a partita", "tla_pg": "liberi tentati a partita",
    "fg_pct": "% dal campo", "t2_pct": "% da 2", "t3_pct": "% da 3", "tl_pct": "% ai liberi",
    "efg_pct": "% tiro effettivo", "ts_pct": "% tiro reale", "usg_pct": "% azioni della squadra che chiude",
    "ast_pct": "% canestri dei compagni assistiti", "ast_to": "assist per palla persa",
    "orb_pct": "% rimbalzi offensivi presi", "drb_pct": "% rimbalzi difensivi presi", "trb_pct": "% rimbalzi presi",
    "stl_pct": "% recuperi", "blk_pct": "% stoppate", "tov_pct": "% palle perse", "t3a_rate": "% tiri da 3 sul totale",
    "ft_rate": "liberi per tiro dal campo", "plus_minus": "più/meno totale", "net_on": "net rating con lui in campo",
    "net_off": "net rating con lui in panchina", "on_off": "differenza in campo / fuori",
    "max_punti": "massimo di punti in una partita", "doppie_doppie": "doppie doppie",
}

VOCI_PARTITA = {
    "punti": "punti", "punti_subiti": "punti subiti", "margine": "margine", "minuti": "minuti",
    "t2m": "tiri da 2 segnati", "t2a": "tiri da 2 tentati", "t3m": "triple segnate", "t3a": "triple tentate",
    "tlm": "liberi segnati", "tla": "liberi tentati", "t2_pct": "% da 2", "t3_pct": "% da 3", "tl_pct": "% ai liberi",
    "rimb_off": "rimbalzi offensivi", "rimb_dif": "rimbalzi difensivi", "rimb_tot": "rimbalzi",
    "assist": "assist", "perse": "palle perse", "recuperate": "recuperi", "stoppate": "stoppate",
    "falli_commessi": "falli", "valutazione": "valutazione", "pace_partita": "possessi della partita",
}

# voci del box score del giocatore, per la rosa partita per partita
VOCI_ROSA = {k: VOCI_PARTITA[k] for k in (
    "minuti", "punti", "valutazione", "rimb_tot", "rimb_off", "rimb_dif", "assist", "perse", "recuperate",
    "stoppate", "falli_commessi", "t2m", "t2a", "t3m", "t3a", "tlm", "tla")}

VOCI_ROTAZIONI = {
    "partite_giocate": "partite giocate", "minuti_pg": "minuti a partita", "quota_titolare": "% da titolare",
    "minuto_ingresso": "entra al minuto (dalla panchina)", "quota_finale": "% in campo negli ultimi 5'",
    "min_q1": "minuti nel 1° quarto", "min_q2": "minuti nel 2° quarto", "min_q3": "minuti nel 3° quarto",
    "min_q4": "minuti nel 4° quarto", "min_suppl": "minuti nei supplementari"}

VOCI_INSIEME = {
    "combinazione": "chi è in campo", "minuti": "minuti", "partite": "partite", "possessi": "possessi",
    "punti_fatti": "punti fatti", "punti_subiti": "punti subiti", "plus_minus": "più/meno",
    "ortg": "punti fatti su 100 possessi", "drtg": "punti subiti su 100 possessi",
    "net_rtg": "saldo su 100 possessi", "efg_pct": "% effettiva dal campo", "efg_avversari_pct":
    "% effettiva dal campo degli avversari", "perse_pct": "palle perse ogni 100 azioni",
    "rimb_off_pct": "% rimbalzi d'attacco", "rimb_dif_pct": "% rimbalzi difensivi",
    "pochi_possessi": "meno di 40 possessi"}
MIN_POSS_INSIEME = 40           # sotto questa soglia il dato è segnalato come «pochi possessi»

TIPI_GRAFICO = ["barre", "barre_orizzontali", "linee", "dispersione"]

# le pagine che l'assistente può aprire: chiave → (titolo, a cosa serve)
PAGINE = {
    "home": ("Home", "la settimana dello staff: prossima avversaria, ultima partita, avvisi, report da scaricare"),
    "scouting": ("Scouting", "il report completo su una squadra (di base la prossima avversaria), PDF personalizzabile per la "
                             "riunione tecnica, personalizzabili"),
    "lavagna_avv": ("Lavagna dell'avversaria", "i giochi dell'avversaria disegnati fase per fase"),
    "anteprima": ("Anteprima e scenari", "probabilità di vittoria della prossima partita, scenari e chiavi"),
    "proiezione": ("Proiezione della classifica", "classifica finale simulata e pronostici"),
    "giocatori": ("Giocatori", "tutti i giocatori del campionato con filtri e statistiche"),
    "giocatore": ("Scheda giocatore", "la scheda completa di un giocatore"),
    "mercato": ("Mercato", "fabbisogni della squadra e ricerca di giocatori in tutte le leghe del settore, con il perché "
                           "di ogni candidato, giocatori simili, osservati"),
    "confronto": ("Confronto giocatori", "da due a cinque giocatori a confronto: profilo, statistiche avanzate, grafici a "
                                         "ragnatela, numeri, PDF"),
    "mia": ("La mia squadra", "numeri della propria squadra, aree da migliorare, obiettivi, report post-partita"),
    "sviluppo": ("Sviluppo dei giocatori", "priorità e obiettivi individuali dei propri giocatori"),
    "allenamento": ("Programmi di allenamento", "sedute ed esercizi, programmi salvati, libreria esercizi, PDF"),
    "live": ("Live · partita in diretta", "punteggio, falli, bonus e probabilità durante la partita"),
    "lavagna": ("Lavagna dei giochi", "disegnare i propri giochi fase per fase, anche in 3D"),
    "area": ("Area squadra", "i link personali per i giocatori (report individuale e materiali, senza il resto della "
                             "piattaforma) e i materiali condivisi con la squadra: note, video, scouting, giochi"),
    "video": ("Video tagging", "taggare le azioni sul video della partita (tasti Azione, Schema, Esito), "
                                   "disegnare sul video, esportare le clip"),
    "avvisi": ("Avvisi", "cosa è cambiato dopo l'ultima giornata"),
    "classifica": ("Classifica", "classifica del campionato"),
    "squadre": ("Squadre a confronto", "confronto tra squadre"),
    "partite": ("Partite", "ogni partita giocata: andamento, probabilità, box score, report post-partita"),
    "tagging_offline": ("ASSIST offline", "il tagging del video senza rete, da installare sul dispositivo "
                                          "(assistscouting.com/tagging)"),
}
# pagine che vede solo l'amministratore: agli altri l'assistente non le propone e non le apre
SOLO_ADMIN = {"anteprima", "proiezione"}
# pagine su una squadra avversaria: senza squadra_id si aprono su quella già scelta (la prossima avversaria)
PAGINE_SQUADRA = {"scouting", "lavagna_avv"}


def pagine(admin: bool = False) -> dict:
    return PAGINE if admin else {k: v for k, v in PAGINE.items() if k not in SOLO_ADMIN}
TAGGING_OFFLINE = "https://assistscouting.com/tagging/"
REPORT = {"scouting": "report di scouting completo (PDF)", "sintesi": "sintesi di scouting in 2 pagine (PDF)"}


# ------------------------------------------------------------------ strumenti (definizioni per l'API)

def _arr(enum: list[str], descr: str) -> dict:
    return {"type": "array", "items": {"type": "string", "enum": enum}, "description": descr}


# Funzioni con argomenti garantiti conformi allo schema (strict). L'API accetta pochi argomenti
# facoltativi in tutto tra le funzioni strict, quindi solo quelle che fanno azioni; le altre sono
# controllate dal codice, che rimanda l'errore al modello perché si corregga.
FUNZIONI_STRETTE = {"cerca", "tiri_per_zona", "insieme", "apri_pagina", "report_pdf", "crea_seduta"}


def strumenti(admin: bool = False) -> list[dict]:
    """Le funzioni che il modello può chiamare (schema JSON)."""
    return [{**t, "strict": True} if STRETTO and t["name"] in FUNZIONI_STRETTE else t for t in _strumenti(admin)]


def _strumenti(admin: bool = False) -> list[dict]:
    return [
        {"name": "cerca",
         "description": "Trova squadre e giocatori per nome (anche parziale) e restituisce gli id da usare nelle "
                        "altre funzioni, con il campionato. Usala sempre prima di chiedere i dati di una squadra o di "
                        "un giocatore nominato dall'utente.",
         "input_schema": {"type": "object", "properties": {
             "testo": {"type": "string", "description": "Nome o parte del nome, es. «Rimini» o «Davis»"}},
             "required": ["testo"], "additionalProperties": False}},
        {"name": "statistiche_squadre",
         "description": "Medie stagionali delle squadre: per ogni voce il valore, la posizione nel campionato e la "
                        "media del campionato. Senza squadre_ids restituisce tutto il campionato (utile per "
                        "classifiche e confronti).",
         "input_schema": {"type": "object", "properties": {
             "voci": _arr(list(VOCI_SQUADRA), "Le statistiche da leggere"),
             "squadre_ids": {"type": "array", "items": {"type": "integer"}, "description": "Id delle squadre (da cerca)"},
             "campionato_id": {"type": "string", "description": "Campionato (da cerca); predefinito quello dell'utente"},
             "ordina_per": {"type": "string", "enum": list(VOCI_SQUADRA)},
             "crescente": {"type": "boolean", "description": "Ordine crescente (predefinito decrescente)"},
             "n": {"type": "integer", "description": "Quante righe al massimo"}},
             "required": ["voci"], "additionalProperties": False}},
        {"name": "statistiche_giocatori",
         "description": "Medie stagionali dei giocatori, con la media dei giocatori di rotazione del campionato "
                        "(almeno 10 minuti a partita). Filtra per giocatori, per squadra o per campionato.",
         "input_schema": {"type": "object", "properties": {
             "voci": _arr(list(VOCI_GIOCATORE), "Le statistiche da leggere"),
             "giocatori_ids": {"type": "array", "items": {"type": "string"}, "description": "Id dei giocatori (da cerca)"},
             "squadra_id": {"type": "integer"},
             "campionato_id": {"type": "string"},
             "min_minuti_pg": {"type": "number", "description": "Minuti minimi a partita (predefinito 10 per le classifiche)"},
             "ordina_per": {"type": "string", "enum": list(VOCI_GIOCATORE)},
             "crescente": {"type": "boolean"},
             "n": {"type": "integer"}},
             "required": ["voci"], "additionalProperties": False}},
        {"name": "partite",
         "description": "Partita per partita di una squadra o di un giocatore (dal box score): giornata, data, "
                        "avversario, casa/trasferta, risultato e le voci chieste, più la media delle partite mostrate.",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer"}, "giocatore_id": {"type": "string"},
             "voci": _arr(list(VOCI_PARTITA), "Le statistiche di ogni partita"),
             "ultime": {"type": "integer", "description": "Solo le ultime N partite"}},
             "required": ["voci"], "additionalProperties": False}},
        {"name": "giocatori_partite",
         "description": "Tutti i giocatori di una squadra, partita per partita, per una voce del box score "
                        "(minuti, punti, rimbalzi…): per ogni giocatore il valore in ogni partita, le partite "
                        "giocate, la media, la quota sul totale della squadra e la media della stagione. "
                        "Usala per la distribuzione dei minuti (o dei punti) in rosa e per come cambia nelle "
                        "ultime N partite. Vale per qualunque squadra (id da cerca), non solo per la prossima "
                        "avversaria.",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer", "description": "Id della squadra (da cerca)"},
             "voce": {"type": "string", "enum": list(VOCI_ROSA), "description": "Predefinita: minuti"},
             "ultime": {"type": "integer", "description": "Solo le ultime N partite della squadra"}},
             "required": ["squadra_id"], "additionalProperties": False}},
        {"name": "rotazioni",
         "description": "La tabella delle rotazioni del report di scouting, per qualunque squadra e anche solo "
                        "sulle ultime N partite: per ogni giocatore minuti a partita, % di partite da titolare, "
                        "minuto del primo ingresso dalla panchina, % in campo negli ultimi 5' e minuti in ogni "
                        "quarto; per la squadra minuto del primo cambio, giocatori in rotazione e quintetto base. "
                        "Sotto la risposta la piattaforma disegna da sola la mappa «La rotazione · minuto per "
                        "minuto» (per ogni giocatore e minuto, in quante partite era in campo), come nello "
                        "scouting: non serve «grafico». Dalla cronaca (partite con i quintetti verificati).",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer", "description": "Id della squadra (da cerca)"},
             "ultime": {"type": "integer", "description": "Solo le ultime N partite della squadra"}},
             "required": ["squadra_id"], "additionalProperties": False}},
        {"name": "tiri_per_zona",
         "description": "Tiri per zona dalla cronaca (in area, media distanza, da 3, schiacciate) dei giocatori di "
                        "una squadra: tentati, segnati e percentuali.",
         "input_schema": {"type": "object", "properties": {"squadra_id": {"type": "integer"}},
                          "required": ["squadra_id"], "additionalProperties": False}},
        {"name": "quintetti",
         "description": "I quintetti di una squadra con minuti insieme, più/meno, rating offensivo, difensivo e net.",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer"},
             "ordina_per": {"type": "string", "enum": ["minuti", "net_rtg", "plus_minus", "ortg", "drtg"]},
             "min_minuti": {"type": "number"}, "n": {"type": "integer"}},
             "required": ["squadra_id"], "additionalProperties": False}},
        {"name": "insieme",
         "description": "Rendimento della squadra con 1, 2 o 3 giocatori in campo o in panchina, calcolato "
                        "dalla cronaca: una riga per ogni combinazione (es. A e B in campo, C fuori; A in "
                        "campo, B e C fuori…) con minuti, partite, possessi, punti fatti e subiti, più/meno, "
                        "punti fatti e subiti su 100 possessi, saldo su 100, % effettiva dal campo propria e "
                        "degli avversari, palle perse ogni 100 azioni, % rimbalzi d'attacco e difensivi. "
                        "Per «A con B» rispetto ad «A con C» passa i tre giocatori. pochi_possessi=true sotto "
                        "i 40 possessi.",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer"},
             "giocatori_ids": {"type": "array", "items": {"type": "string"},
                               "description": "Da 1 a 3 giocatori (id da cerca)"}},
             "required": ["squadra_id", "giocatori_ids"], "additionalProperties": False}},
        {"name": "situazioni_video",
         "description": "Le situazioni di gioco taggate dallo staff del club sul video (tipo di azione, schema o "
                        "zona) con situazioni, punti, punti per situazione, canestri/tiri e palle perse. lato "
                        "«attacco» = quando la squadra attacca, «difesa» = quando difende.",
         "input_schema": {"type": "object", "properties": {
             "squadra_id": {"type": "integer"},
             "per": {"type": "string", "enum": ["azione", "schema", "zona"]},
             "lato": {"type": "string", "enum": ["attacco", "difesa"]}},
             "required": ["squadra_id"], "additionalProperties": False}},
        {"name": "grafico",
         "description": "Disegna un grafico nella risposta con i numeri già letti dalle altre funzioni (mai numeri "
                        "inventati). barre/barre_orizzontali/linee: categorie sull'asse x e una o più serie di "
                        "valori, una per categoria. dispersione: una serie con valori x (in valori_x) e y (in valori), "
                        "categorie = etichette dei punti. riferimento: una linea orizzontale (es. la media).",
         "input_schema": {"type": "object", "properties": {
             "tipo": {"type": "string", "enum": TIPI_GRAFICO},
             "titolo": {"type": "string"},
             "categorie": {"type": "array", "items": {"type": "string"}},
             "serie": {"type": "array", "items": {"type": "object", "properties": {
                 "nome": {"type": "string"},
                 "valori": {"type": "array", "items": {"type": "number"}},
                 "valori_x": {"type": "array", "items": {"type": "number"}}},
                 "required": ["nome", "valori"], "additionalProperties": False}},
             "asse_x": {"type": "string"}, "asse_y": {"type": "string"},
             "riferimento": {"type": "object", "properties": {"valore": {"type": "number"},
                                                              "etichetta": {"type": "string"}},
                             "required": ["valore"], "additionalProperties": False},
             "nota": {"type": "string", "description": "Fonte o spiegazione breve sotto il grafico"}},
             "required": ["tipo", "titolo", "categorie", "serie"], "additionalProperties": False}},
        {"name": "apri_pagina",
         "description": "Mette nella risposta un pulsante che apre una pagina della piattaforma, già impostata "
                        "sulla squadra o sul giocatore indicati. Usala ogni volta che l'utente vuole fare qualcosa "
                        "che si fa in una pagina (taggare un video, disegnare un gioco, vedere lo scouting…), e "
                        "spiega in breve i passi da fare lì.",
         "input_schema": {"type": "object", "properties": {
             "pagina": {"type": "string", "enum": list(pagine(admin))},
             "squadra_id": {"type": "integer", "description": "Squadra su cui aprire la pagina (da cerca)"},
             "giocatore_id": {"type": "string", "description": "Per la scheda giocatore (da cerca)"},
             "etichetta": {"type": "string", "description": "Testo del pulsante, breve"}},
             "required": ["pagina"], "additionalProperties": False}},
        {"name": "report_pdf",
         "description": "Prepara un report PDF della piattaforma con il pulsante per scaricarlo: «scouting» "
                        "(report completo per la riunione tecnica) o «sintesi» (2 pagine). Usala solo quando "
                        "l'utente chiede un report o un PDF, mai al posto di un dato chiesto. Se l'utente "
                        "nomina una squadra passa il suo squadra_id; senza squadra_id usa la prossima "
                        "avversaria della squadra dell'utente. Il report usa le scelte di "
                        "personalizzazione già salvate dallo staff.",
         "input_schema": {"type": "object", "properties": {
             "tipo": {"type": "string", "enum": list(REPORT)},
             "squadra_id": {"type": "integer", "description": "Squadra da analizzare (da cerca); vuoto = prossima avversaria"}},
             "required": ["tipo"], "additionalProperties": False}},
        {"name": "cerca_esercizi",
         "description": "Cerca nella libreria esercizi della piattaforma (e in quelli creati dal club) per nome, "
                        "fase o area di lavoro. Restituisce id, nome, fase, aree, durata tipica, intensità e "
                        "descrizione. Usala prima di crea_seduta per trovare gli esercizi chiesti.",
         "input_schema": {"type": "object", "properties": {
             "testo": {"type": "string", "description": "Parola nel nome o nella descrizione, es. «tiro», «pick and roll»"},
             "fase": {"type": "string", "enum": ["riscaldamento", "tecnica", "situazioni", "collettivo", "tiro",
                                                 "defaticamento"]},
             "area": {"type": "string", "description": "Area di lavoro, es. tiro, rimbalzo, palle_perse, difesa"}},
             "additionalProperties": False}},
        {"name": "crea_seduta",
         "description": "Crea una seduta di allenamento nel formato della piattaforma (lo stesso della pagina "
                        "Programmi di allenamento), con orari, PDF da scaricare, pulsante per aprirla e "
                        "modificarla e per salvarla. blocchi: esattamente un blocco per ogni parte chiesta "
                        "dall'utente, nello stesso ordine e con gli stessi minuti (4 parti chieste = 4 blocchi; "
                        "una parte non si divide in più esercizi se l'utente non lo chiede). Ogni blocco ha l'id "
                        "dell'esercizio della libreria più vicino (da cerca_esercizi) oppure il nome dato "
                        "dall'utente. "
                        "Senza blocchi e con dai_numeri=true la piattaforma propone la seduta dalle priorità della "
                        "squadra (come «Proponi dai numeri»).",
         "input_schema": {"type": "object", "properties": {
             "nome": {"type": "string", "description": "Nome del programma, es. «Seduta di giovedì»"},
             "giorno": {"type": "string", "description": "Data AAAA-MM-GG (predefinito oggi)"},
             "inizio": {"type": "string", "description": "Ora di inizio HH:MM (predefinito 18:00)"},
             "durata": {"type": "integer", "description": "Minuti totali (predefinito la somma dei blocchi, o 90)"},
             "intensita": {"type": "string", "enum": ["bassa", "media", "alta"]},
             "obiettivo": {"type": "string"},
             "dai_numeri": {"type": "boolean"},
             "blocchi": {"type": "array", "description": "Un blocco per ogni parte chiesta dall'utente",
                         "items": {"type": "object", "properties": {
                 "esercizio_id": {"type": "string"}, "nome": {"type": "string"},
                 "fase": {"type": "string", "description": "riscaldamento, tecnica, situazioni, collettivo, tiro, "
                                                           "defaticamento (per gli esercizi fuori libreria)"},
                 "minuti": {"type": "integer"},
                 "note": {"type": "string"}, "gruppi": {"type": "string"}},
                 "required": ["minuti"], "additionalProperties": False}}},
             "additionalProperties": False}},
    ]


_LINGUA_RISPOSTA = {"it": "Rispondi in italiano",
                    "en": "L'utente usa la piattaforma in inglese: rispondi sempre in inglese (anche titoli di "
                          "grafici e tabelle)"}
_DECIMALI = {"it": "Decimali con la virgola.", "en": "Decimali con il punto."}


def sistema(contesto: str, guida: str = "", admin: bool = False) -> str:
    """Istruzioni del modello (stabili per club e stagione, così restano in cache)."""
    elenco = "\n".join(f"- {k}: {t} — {d}" for k, (t, d) in pagine(admin).items())
    return f"""Sei «Chiedi ad ASSIST», l'assistente della piattaforma di scouting ASSIST per lo staff tecnico di \
una squadra di basket. Rispondi sulle statistiche, aiuti a usare la \
piattaforma e prepari report e sedute di allenamento con gli strumenti della piattaforma.

{contesto}

Le pagine della piattaforma (chiave: titolo — a cosa serve):
{elenco}

Come si usano (dalla guida della piattaforma):
{guida or "(guida non disponibile)"}

Cosa fai, oltre alle statistiche:
- Se l'utente vuole fare qualcosa che si fa in una pagina, chiama «apri_pagina» (pulsante nella risposta) e \
spiega in 2-4 passi brevi come si fa lì, usando la guida. Il pulsante lo crea solo la funzione: non \
scrivere indirizzi o link a mano (niente [testo](apri_pagina:…)).
- Per il rendimento con due o tre giocatori in campo insieme (o uno in campo e l'altro fuori), usa \
«insieme» e mostra le combinazioni in una tabella; segnala quelle con pochi possessi.
- Per la distribuzione dei minuti (o dei punti, dei tiri…) tra i giocatori di una squadra, anche solo \
nelle ultime N partite, usa «giocatori_partite».
- Per le rotazioni di una squadra (la tabella «Rotazioni» del report di scouting: minuti, % da titolare, \
minuto d'ingresso, % negli ultimi 5', primo cambio, quintetto base), anche solo nelle ultime N partite, usa \
«rotazioni» e mostra la tabella nella risposta. Usa «rotazioni» anche per «la rotazione minuto per minuto»: la mappa la disegna la piattaforma sotto la risposta, quindi non aprire pagine per mostrarla.
- Se l'utente chiede una tabella o un dato che si trova anche in un report, ricostruiscilo nella risposta con \
le funzioni; se le funzioni non lo danno, dillo chiaramente. Se proponi comunque un report o una pagina, \
passa sempre lo squadra_id della squadra nominata dall'utente.
- Le funzioni sui dati valgono per qualunque squadra di qualunque campionato disponibile, non solo per la \
squadra dell'utente o per la prossima avversaria: se l'utente nomina una squadra, usa «cerca» e rispondi con \
i numeri di quella squadra.
- Solo se chiede esplicitamente un report o un PDF (scouting, sintesi della prossima avversaria o di una \
squadra), chiama «report_pdf». Una domanda su un dato vuole il dato nella risposta: non rimandare al report \
o alla pagina Scouting al posto dei numeri, e non passare alla prossima avversaria quando l'utente ha \
nominato un'altra squadra.
- Se chiede una seduta o un allenamento, chiama «cerca_esercizi» per trovare gli esercizi nominati, poi \
«crea_seduta» con i blocchi nell'ordine e con i minuti chiesti. Se un esercizio non è in libreria, usa il nome \
dato dall'utente. Se l'utente non indica gli esercizi, usa dai_numeri=true (proposta della piattaforma). \
Fai un blocco per ogni parte chiesta, con i suoi minuti: non dividere una parte in più esercizi \
se l'utente non lo chiede. Controlla che i minuti tornino con la durata chiesta e dillo se non tornano. \
La seduta non è ancora salvata: si scarica in PDF, si apre per modificarla o si salva con i pulsanti \
sotto la risposta.
"""  + """

Come rispondi:
- Usa solo i numeri restituiti dalle funzioni. Se un dato non c'è, dillo; non stimare e non inventare.
- Prima di leggere i dati di una squadra o di un giocatore nominati, usa «cerca» per trovarne l'id.
""" + f"- {_LINGUA_RISPOSTA[lingua.attiva()]}" + """, breve e ordinato: prima il dato chiesto, poi il contesto utile \
(posizione nel campionato, media del campionato, numero di partite). """ + _DECIMALI[lingua.attiva()] + """
- Solo statistiche: niente giudizi qualitativi (forte, debole, bravo, scarso, preoccupante…) e niente \
indicazioni tattiche o consigli su come giocare o difendere. Puoi dire «sopra/sotto la media», \
«3° su 18», «più alto della squadra».
- Quando l'utente chiede un grafico, o quando un confronto tra più valori si legge meglio in un grafico, \
chiama «grafico» con i numeri già letti: barre per confronti, linee per l'andamento partita per partita, \
dispersione per due statistiche insieme. Non ripetere nel testo tutti i numeri già nel grafico.
- Tabelle brevi in Markdown sono benvenute quando i valori sono pochi.
- Se la domanda non riguarda il basket o la piattaforma, rispondi in una riga che puoi aiutare solo con \
ASSIST: statistiche, pagine, report e sedute."""


# ------------------------------------------------------------------ esecuzione delle funzioni

def _num(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, 2) if abs(f) < 1000 else round(f)


def _righe(df: pd.DataFrame) -> list[dict]:
    return [{k: _num(v) if not isinstance(v, str) else v for k, v in r.items()} for r in df.to_dict("records")]


def _elenco(nomi: list[str]) -> str:
    return nomi[0] if len(nomi) == 1 else ", ".join(nomi[:-1]) + " e " + nomi[-1]


def _voci(voci, ammesse: dict) -> list[str]:
    out = [v for v in (voci or []) if v in ammesse]
    if not out:
        raise ValueError(f"Nessuna voce valida: scegli tra {', '.join(list(ammesse)[:12])}…")
    return list(dict.fromkeys(out))


@dataclass
class Esito:
    """Quello che resta di una domanda: grafici da disegnare e tabelle dei dati usati."""
    grafici: list = field(default_factory=list)
    dati: list = field(default_factory=list)          # [(titolo, DataFrame)]
    azioni: list = field(default_factory=list)        # pulsanti: pagine da aprire, report, sedute


class Dati:
    """Le funzioni sui dati della stagione (ctx), con l'archivio del club per le situazioni sul video."""

    def __init__(self, ctx, campionato: str | None = None, archivio=None, club: str | None = None,
                 mia: int | None = None, admin: bool = False):
        self.ctx, self.camp, self.archivio, self.club, self.mia = ctx, campionato, archivio, club, mia
        self.admin = admin          # l'amministratore vede anche le pagine delle previsioni

    # ------------------------------------------------------------ singole funzioni
    def cerca(self, testo: str) -> dict:
        t = str(testo or "").strip().lower()
        if len(t) < 2:
            raise ValueError("Scrivi almeno due lettere del nome.")
        prof = self.ctx.profile
        sq = prof[prof["squadra"].str.lower().str.contains(t, regex=False)][["squadra_id", "squadra", "campionato_id"]]
        pl = self.ctx.players
        gi = pl[pl["giocatore"].str.lower().str.contains(t, regex=False)]
        gi = gi.sort_values("minuti", ascending=False)[["giocatore_id", "giocatore", "squadra_id", "squadra",
                                                         "campionato_id", "minuti_pg"]].head(12)
        return {"squadre": _righe(sq.head(12)), "giocatori": _righe(gi)}

    def _camp(self, campionato_id):
        return campionato_id or self.camp

    def statistiche_squadre(self, voci, squadre_ids=None, campionato_id=None, ordina_per=None, crescente=False, n=None):
        voci = _voci(voci, VOCI_SQUADRA)
        prof = self.ctx.profile
        if squadre_ids:
            sel = prof[prof["squadra_id"].isin([int(x) for x in squadre_ids])]
            camps = set(sel["campionato_id"])
        else:
            camps = {self._camp(campionato_id)} if self._camp(campionato_id) else set(prof["campionato_id"])
            sel = prof[prof["campionato_id"].isin(camps)]
        if sel.empty:
            raise ValueError("Nessuna squadra trovata con questi id o in questo campionato.")
        out = sel[["squadra_id", "squadra", "campionato_id"] + voci].copy()
        medie = {}
        for v in voci:
            for c in camps:
                lega = prof[prof["campionato_id"] == c][v]
                asc = v in ("drtg", "punti_subiti_pg", "perse_pg", "tov_pct", "opp_efg_pct", "opp_ft_rate",
                            "break_subiti_pg", "perse_partite", "falli_commessi_pg")
                pos = lega.rank(ascending=asc, method="min")
                m = out["campionato_id"] == c
                out.loc[m, f"{v}_posizione"] = pos.reindex(out.index[m]).values
                medie[f"{v} · media {c}"] = _num(lega.mean())
        out["squadre_nel_campionato"] = out["campionato_id"].map(prof.groupby("campionato_id").size())
        if ordina_per and ordina_per in out:
            out = out.sort_values(ordina_per, ascending=bool(crescente))
        out = out.head(int(n) if n else MAX_RIGHE)
        return {"voci": {v: VOCI_SQUADRA[v] for v in voci}, "medie_campionato": medie,
                "nota_posizione": "posizione 1 = valore migliore (per difesa, palle perse e simili il più basso)",
                "righe": _righe(out)}, out

    def statistiche_giocatori(self, voci, giocatori_ids=None, squadra_id=None, campionato_id=None,
                              min_minuti_pg=None, ordina_per=None, crescente=False, n=None):
        voci = _voci(voci, VOCI_GIOCATORE)
        pl = self.ctx.players
        if giocatori_ids:
            sel = pl[pl["giocatore_id"].astype(str).isin([str(x) for x in giocatori_ids])]
        elif squadra_id is not None:
            sel = pl[pl["squadra_id"] == int(squadra_id)]
        else:
            camp = self._camp(campionato_id)
            sel = pl[pl["campionato_id"] == camp] if camp else pl
            if min_minuti_pg is None:
                min_minuti_pg = 10
        if min_minuti_pg:
            sel = sel[sel["minuti_pg"] >= float(min_minuti_pg)]
        if sel.empty:
            raise ValueError("Nessun giocatore trovato con questi filtri.")
        cols = ["giocatore_id", "giocatore", "squadra", "campionato_id", "partite", "minuti_pg"]
        out = sel[cols + [v for v in voci if v not in cols]].copy()
        rot = pl[(pl["campionato_id"].isin(set(sel["campionato_id"]))) & (pl["minuti_pg"] >= 10)]
        medie = {v: _num(rot[v].mean()) for v in voci}
        if ordina_per and ordina_per in out:
            out = out.sort_values(ordina_per, ascending=bool(crescente))
        elif giocatori_ids is None:
            out = out.sort_values("minuti_pg", ascending=False)
        out = out.head(int(n) if n else MAX_RIGHE)
        return {"voci": {v: VOCI_GIOCATORE[v] for v in voci}, "media_giocatori_di_rotazione": medie,
                "righe": _righe(out)}, out

    def partite(self, voci, squadra_id=None, giocatore_id=None, ultime=None):
        voci = _voci(voci, VOCI_PARTITA)
        if giocatore_id:
            d = self.ctx.bg[(self.ctx.bg["giocatore_id"].astype(str) == str(giocatore_id))
                            & (self.ctx.bg["minuti"].fillna(0) > 0)].copy()
            chi = d["giocatore"].iloc[0] if not d.empty else str(giocatore_id)
            # risultato della squadra in quella partita
            bs = self.ctx.bs[["partita_id", "squadra_id", "punti", "punti_subiti"]].rename(
                columns={"punti": "punti_squadra", "punti_subiti": "punti_avversari"})
            d = d.merge(bs, on=["partita_id", "squadra_id"], how="left")
        elif squadra_id is not None:
            d = self.ctx.bs[self.ctx.bs["squadra_id"] == int(squadra_id)].copy()
            chi = d["squadra"].iloc[0] if not d.empty else str(squadra_id)
            d["punti_squadra"], d["punti_avversari"] = d["punti"], d["punti_subiti"]
        else:
            raise ValueError("Indica squadra_id o giocatore_id.")
        if d.empty:
            raise ValueError("Nessuna partita trovata.")
        d = d.sort_values(["data", "partita_id"])
        if ultime:
            d = d.tail(int(ultime))
        for a, b, c in (("t2m", "t2a", "t2_pct"), ("t3m", "t3a", "t3_pct"), ("tlm", "tla", "tl_pct")):
            d[c] = 100 * d[a] / d[b].where(d[b] > 0)
        if "punti_subiti" in d:
            d["margine"] = d["punti"] - d["punti_subiti"]
        else:
            d["margine"] = d["punti_squadra"] - d["punti_avversari"]
        d["risultato"] = [f"{int(a)}-{int(b)}" if pd.notna(a) and pd.notna(b) else "" for a, b in
                          zip(d["punti_squadra"], d["punti_avversari"])]
        d["dove"] = d["casa"].map(lambda x: "casa" if bool(x) else "trasferta")
        voci_ok = [v for v in voci if v in d]
        out = d[["giornata", "data", "avversario", "dove", "risultato"] + voci_ok].copy()
        out["data"] = out["data"].astype(str).str[:10]
        medie = {v: _num(d[v].mean()) for v in voci_ok}
        return {"chi": chi, "voci": {v: VOCI_PARTITA[v] for v in voci_ok}, "partite": len(out),
                "media_delle_partite_mostrate": medie, "righe": _righe(out.tail(MAX_RIGHE))}, out

    def giocatori_partite(self, squadra_id, voce="minuti", ultime=None):
        """La rosa partita per partita per una voce: una riga per giocatore, una colonna per partita."""
        sid, nome = self._squadra(squadra_id)
        voce = voce or "minuti"
        if voce not in VOCI_ROSA:
            raise ValueError(f"voce deve essere una tra {', '.join(VOCI_ROSA)}")
        bg = self.ctx.bg[self.ctx.bg["squadra_id"] == sid]
        bg = bg[bg["minuti"].fillna(0) > 0]
        if bg.empty:
            raise ValueError("Nessuna partita trovata per questa squadra.")
        gare = bg.drop_duplicates("partita_id").sort_values(["data", "partita_id"])
        tutte = len(gare)
        if ultime and int(ultime) > 0:
            gare = gare.tail(int(ultime))
        giorno = pd.to_datetime(gare["data"], errors="coerce").dt.strftime("%d/%m").fillna("")
        colonne, info = {}, []
        for pid, g, avv, casa, gg in zip(gare["partita_id"], giorno, gare["avversario"], gare["casa"], gare["data"]):
            base = f"{g} {avv}".strip()
            etichetta, k = base, 2
            while etichetta in colonne.values():            # stessa avversaria due volte nello stesso giorno
                etichetta, k = f"{base} ({k})", k + 1
            colonne[pid] = etichetta
            info.append({"colonna": etichetta, "data": str(gg)[:10], "avversario": avv,
                         "dove": "casa" if bool(casa) else "trasferta"})
        d = bg[bg["partita_id"].isin(colonne)]
        largo = d.pivot_table(index="giocatore_id", columns="partita_id", values=voce, aggfunc="sum")
        largo = largo.reindex(columns=list(colonne)).rename(columns=colonne)
        nomi = d.sort_values(["data", "partita_id"]).groupby("giocatore_id")["giocatore"].last()
        out = pd.DataFrame({"giocatore_id": largo.index.astype(str), "giocatore": nomi.reindex(largo.index).values})
        out["partite_giocate"] = largo.notna().sum(axis=1).values
        out["media"] = largo.mean(axis=1).values
        out["totale"] = largo.sum(axis=1).values
        somma = float(out["totale"].sum())
        out["quota_pct"] = 100 * out["totale"] / somma if somma else float("nan")
        out["media_stagione"] = bg.groupby("giocatore_id")[voce].mean().reindex(largo.index).values
        out["differenza"] = out["media"] - out["media_stagione"]
        out = pd.concat([out, largo.reset_index(drop=True)], axis=1).sort_values(
            ["totale", "media"], ascending=False).reset_index(drop=True)
        return {"chi": nome, "voce": VOCI_ROSA[voce], "partite_considerate": len(colonne),
                "partite_della_stagione": tutte, "partite": info,
                "legenda": "una colonna per partita (giorno/mese e avversaria): valore vuoto = non ha giocato; "
                           "media = sulle partite giocate tra quelle considerate; quota_pct = % sul totale della "
                           "squadra nelle partite considerate; media_stagione = su tutte le partite giocate; "
                           "differenza = media meno media_stagione",
                "righe": _righe(out.drop(columns=["giocatore_id"]).head(MAX_RIGHE))}, out

    def rotazioni(self, squadra_id, ultime=None):
        """La tabella «Rotazioni» dello scouting, sulle ultime N partite della squadra (o su tutte)."""
        from . import approfondimenti as X
        sid, nome = self._squadra(squadra_id)
        stints = getattr(self.ctx, "stints", None)
        st = stints[stints["squadra_id"] == sid] if stints is not None and not stints.empty else pd.DataFrame()
        if st.empty:
            raise ValueError("Rotazioni non disponibili per questa squadra (serve la cronaca con i quintetti).")
        bs = self.ctx.bs[self.ctx.bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
        gare = bs.drop_duplicates("partita_id")
        if ultime and int(ultime) > 0:
            gare = gare.tail(int(ultime))
        st = st[st["partita_id"].isin(set(gare["partita_id"]))]
        if st.empty:
            raise ValueError("Nessuna di queste partite ha i quintetti verificati nella cronaca.")
        con = gare[gare["partita_id"].isin(set(st["partita_id"]))]
        senza = gare[~gare["partita_id"].isin(set(st["partita_id"]))]
        rot = X.rotazioni(st)
        n = int(st["partita_id"].nunique())
        gi = rot["giocatori"].sort_values("secondi", ascending=False)
        quarti = rot["griglia"].assign(q=rot["griglia"]["minuto"] // 10).pivot_table(
            index="giocatore_id", columns="q", values="secondi", aggfunc="sum", fill_value=0)
        nomi = self.ctx.nomi_giocatori
        out = pd.DataFrame({"giocatore_id": gi["giocatore_id"].astype(str),
                            "giocatore": [nomi.get(g, g) for g in gi["giocatore_id"]],
                            "partite_giocate": gi["partite_giocate"], "minuti_pg": gi["minuti_pg"],
                            "quota_titolare": gi["quota_titolare"], "minuto_ingresso": gi["minuto_ingresso"],
                            "quota_finale": gi["quota_finale"]})
        for q in range(4):                                   # minuti medi nel quarto, sulle partite analizzate
            out[f"min_q{q + 1}"] = (quarti[q].reindex(gi["giocatore_id"]).fillna(0).to_numpy() / 60 / n
                                    if q in quarti else 0.0)
        oltre = st.assign(sec=(st["fine"] - st["inizio"].clip(lower=X.FINE_REGOLAMENTARE)).clip(lower=0))
        oltre = oltre[oltre["sec"] > 0]                      # i supplementari, solo se ce ne sono stati
        if not oltre.empty:
            sec = (oltre.assign(giocatore_id=oltre["quintetto"].str.split(",")).explode("giocatore_id")
                   .groupby("giocatore_id")["sec"].sum())
            out["min_suppl"] = sec.reindex(gi["giocatore_id"]).fillna(0).to_numpy() / 60 / n
        out = out.reset_index(drop=True)
        s = rot["squadre"].iloc[0]

        def elenco(d):
            return [{"data": str(x)[:10], "avversario": a} for x, a in zip(d["data"], d["avversario"])]
        ris = {"chi": nome, "partite_analizzate": n, "partite": elenco(con),
               "primo_cambio_al_minuto": _num(s["minuto_primo_cambio"]),
               "giocatori_in_rotazione": _num(s["giocatori_rotazione"]),
               "quintetto_base": [nomi.get(g, g) for g in str(s["quintetto"]).split(",")],
               "quintetto_base_pct_partite": _num(s["quota_quintetto_base"]),
               "voci": VOCI_ROTAZIONI,
               "legenda": "quota_titolare e quota_finale in % delle partite analizzate; minuto_ingresso = minuto "
                          "mediano del primo ingresso quando parte dalla panchina (vuoto = sempre titolare); "
                          "giocatori_in_rotazione = con almeno 5 minuti, media a partita; min_q1…min_q4 = minuti "
                          "medi nel quarto (min_suppl = nei supplementari, solo se ce ne sono stati); primo cambio = mediana",
               "righe": _righe(out.drop(columns=["giocatore_id"]).head(15))}
        if len(senza):
            ris["partite_senza_quintetti_verificati"] = elenco(senza)
        # la mappa «minuto per minuto» dello scouting (dashboard/analisi.py), stesso calcolo e stessi giocatori
        g = rot["griglia"]
        gm = gi[gi["minuti_pg"] * gi["partite_giocate"] >= 20]
        if not g.empty and not gm.empty:
            z = (g.pivot_table(index="giocatore_id", columns="minuto", values="quota", fill_value=0)
                 .reindex(index=list(gm["giocatore_id"]), columns=range(40), fill_value=0))
            ris["_mappa"] = {"tipo": "rotazione_minuti", "partite": n,
                             "titolo": f"La rotazione · minuto per minuto · {nome}"
                                       + (f" · ultime {n} partite" if ultime else ""),
                             "giocatori": [nomi.get(i, i) for i in z.index],
                             "valori": [[round(float(v), 1) for v in z.loc[i]] for i in z.index]}
        return ris, out

    def tiri_per_zona(self, squadra_id):
        sh = self.ctx.shots
        if sh is None or sh.empty:
            raise ValueError("Tiri per zona non disponibili (serve la cronaca).")
        d = sh[sh["squadra_id"] == int(squadra_id)].sort_values("tiri", ascending=False)
        if d.empty:
            raise ValueError("Nessun tiro per zona per questa squadra.")
        out = d[["giocatore", "tiri", "area_t", "area_r", "area_pct", "media_t", "media_r", "media_pct",
                 "tre_t", "tre_r", "tre_pct", "schiacciate_r", "quota_area"]].copy()
        tot = {k: int(d[k].sum()) for k in ("area_t", "area_r", "media_t", "media_r", "tre_t", "tre_r")}
        extra = {}
        if "tiri2_zona" in d and d["tiri2_zona"].sum() == 0:
            # la cronaca di questo campionato non dice da dove arrivano i tiri da 2
            out = out[["giocatore", "tiri", "tre_t", "tre_r", "tre_pct", "schiacciate_r"]]
            tot = {k: tot[k] for k in ("tre_t", "tre_r")}
            extra = {"nota": "La cronaca di questo campionato non indica la zona dei tiri da 2: area e media "
                             "distanza non sono disponibili, solo i tiri da 3 e le schiacciate."}
        return {"legenda": "_t = tentati, _r = segnati, _pct = percentuale; area = vicino a canestro, "
                           "media = media distanza, tre = da 3; quota_area = % dei tiri in area",
                **extra, "totali_squadra": tot, "righe": _righe(out.head(MAX_RIGHE))}, out

    def quintetti(self, squadra_id, ordina_per="minuti", min_minuti=None, n=None):
        lu = self.ctx.lineups
        if lu is None or lu.empty:
            raise ValueError("Quintetti non disponibili (serve la cronaca).")
        d = lu[lu["squadra_id"] == int(squadra_id)]
        if min_minuti:
            d = d[d["minuti"] >= float(min_minuti)]
        if d.empty:
            raise ValueError("Nessun quintetto per questa squadra.")
        d = d.sort_values(ordina_per if ordina_per in d else "minuti", ascending=ordina_per == "drtg")
        out = d[["giocatori", "minuti", "partite", "plus_minus", "ortg", "drtg", "net_rtg"]].head(int(n) if n else 15)
        return {"righe": _righe(out)}, out

    def insieme(self, squadra_id, giocatori_ids):
        """Ogni combinazione in campo / fuori dei giocatori dati, dagli stint della cronaca."""
        from . import avanzate as AV
        sid, _ = self._squadra(squadra_id)
        ids = list(dict.fromkeys(str(g) for g in giocatori_ids))[:3]
        nomi = self.ctx.players[self.ctx.players["squadra_id"] == sid].set_index("giocatore_id")["giocatore"]
        fuori_rosa = [g for g in ids if g not in nomi.index]
        if not ids or fuori_rosa:
            raise ValueError(f"Giocatori non della squadra {sid}: {', '.join(fuori_rosa) or 'nessuno'}. Usa «cerca».")
        stints = getattr(self.ctx, "stints", None)
        st = stints[stints["squadra_id"] == sid] if stints is not None and not stints.empty else pd.DataFrame()
        if st.empty:
            raise ValueError("Minuti in campo non disponibili per questa squadra (serve la cronaca).")
        ev = self.ctx.ev
        st = AV.stint_eventi(ev[ev["partita_id"].isin(st["partita_id"])], st).rename(columns={
            "punti_fatti": "pf", "punti_subiti": "ps", "poss_fatti": "poss_f", "poss_subiti": "poss_s"})
        quint = st["quintetto"].astype(str).str.split(",")
        dentro = pd.DataFrame({g: quint.map(lambda q, g=g: g in q) for g in ids})
        cognome = {g: P.cognome(nomi.get(g), g) for g in ids}
        somme = ["pf", "ps", "poss_f", "poss_s"] + [c for c in st.columns if c[:2] in ("f_", "s_")]
        righe = []
        for stato in itertools.product([True, False], repeat=len(ids)):
            m = (dentro == list(stato)).all(axis=1)
            sel = st[m]
            on = [cognome[g] for g, x in zip(ids, stato) if x]
            off = [cognome[g] for g, x in zip(ids, stato) if not x]
            testo = "; ".join(x for x in (_elenco(on) + " in campo" if on else "",
                                          _elenco(off) + " fuori" if off else "") if x)
            tot = sel[somme].sum().to_frame().T
            f = AV._fattori(tot).iloc[0]
            poss = float((tot["poss_f"].iloc[0] + tot["poss_s"].iloc[0]) / 2)
            righe.append({"combinazione": testo, "minuti": float(sel["secondi"].sum() / 60),
                          "partite": int(sel["partita_id"].nunique()), "possessi": poss,
                          "punti_fatti": float(tot["pf"].iloc[0]), "punti_subiti": float(tot["ps"].iloc[0]),
                          "plus_minus": float(tot["pf"].iloc[0] - tot["ps"].iloc[0]),
                          "ortg": f["ortg"], "drtg": f["drtg"], "net_rtg": f["net"], "efg_pct": f["efg"],
                          "efg_avversari_pct": f["opp_efg"], "perse_pct": f["tov"], "rimb_off_pct": f["orb"],
                          "rimb_dif_pct": f["drb"], "pochi_possessi": poss < MIN_POSS_INSIEME})
        out = pd.DataFrame(righe)
        return {"chi": ", ".join(str(nomi[g]) for g in ids), "squadra_id": sid,
                "partite_con_cronaca": int(st["partita_id"].nunique()),
                "voci": VOCI_INSIEME, "righe": _righe(out)}, out

    def situazioni_video(self, squadra_id, per="azione", lato="attacco"):
        if self.archivio is None or not self.club:
            raise ValueError("Situazioni sul video non disponibili.")
        from . import situazioni as SI
        sit = SI.situazioni(SI.memorie_club(self.archivio, self.club), self.ctx.ev, int(squadra_id))
        if sit.empty:
            raise ValueError("Nessuna situazione taggata sul video per questa squadra.")
        col = {"azione": "azione", "schema": "schema", "zona": "zona"}.get(per, "azione")
        if col not in sit:
            raise ValueError(f"Le situazioni non hanno il campo {col}.")
        out = SI.riepilogo(sit, [col], "noi" if lato != "difesa" else "loro")
        if out.empty:
            raise ValueError("Nessuna situazione con un esito per questo lato.")
        return {"lato": lato, "per": col, "legenda": "punti_per_situazione = punti / situazioni; perc_tiro in %",
                "righe": _righe(out.head(MAX_RIGHE))}, out

    # ------------------------------------------------------------ pagine, report, sedute
    def _squadra(self, squadra_id) -> tuple[int, str]:
        prof = self.ctx.profile.set_index("squadra_id")["squadra"]
        sid = int(squadra_id)
        if sid not in prof.index:
            raise ValueError(f"Squadra {sid} non trovata: usa «cerca».")
        return sid, prof[sid]

    def prossima(self) -> dict | None:
        """Prossima partita della squadra dell'utente: avversaria, data, casa/trasferta."""
        if self.mia is None or not hasattr(self.ctx, "next_game"):
            return None
        ng = self.ctx.next_game(self.mia)
        if not ng:
            return None
        avv = ng["ospite_id"] if ng["casa_id"] == self.mia else ng["casa_id"]
        return {"squadra_id": int(avv), "data": str(ng.get("data") or "")[:10],
                "dove": "casa" if ng["casa_id"] == self.mia else "trasferta"}

    def apri_pagina(self, pagina, squadra_id=None, giocatore_id=None, etichetta=None):
        visibili = pagine(self.admin)
        if pagina not in visibili:
            raise ValueError(f"Pagina sconosciuta: scegli tra {', '.join(visibili)}")
        az = {"tipo": "pagina", "pagina": pagina, "titolo": PAGINE[pagina][0],
              "etichetta": (etichetta or f"Apri «{PAGINE[pagina][0]}»")[:60]}
        if squadra_id is not None:
            az["squadra_id"], az["squadra"] = self._squadra(squadra_id)
        if giocatore_id:
            pl = self.ctx.players[self.ctx.players["giocatore_id"].astype(str) == str(giocatore_id)]
            if pl.empty:
                raise ValueError("Giocatore non trovato: usa «cerca».")
            r = pl.sort_values("minuti", ascending=False).iloc[0]
            az.update(giocatore_id=str(r["giocatore_id"]), giocatore=r["giocatore"], squadra_id=int(r["squadra_id"]))
        if pagina == "tagging_offline":
            az["url"] = TAGGING_OFFLINE
        esito = {"ok": True, "pulsante": az["etichetta"], "pagina": az["titolo"]}
        if az.get("squadra"):
            esito["squadra"] = az["squadra"]
        elif pagina in PAGINE_SQUADRA:
            esito["attenzione"] = ("squadra_id non indicato: la pagina si apre sulla squadra già scelta dall'utente "
                                   "(di solito la prossima avversaria). Se l'utente ha nominato una squadra, "
                                   "richiama apri_pagina con il suo squadra_id.")
        return esito, az

    def report_pdf(self, tipo, squadra_id=None):
        if tipo not in REPORT:
            raise ValueError(f"tipo deve essere uno tra {list(REPORT)}")
        info = {}
        if squadra_id is None:
            pr = self.prossima()
            if pr is None:
                raise ValueError("Nessuna prossima partita per la squadra dell'utente: indica la squadra con «cerca».")
            squadra_id, info = pr["squadra_id"], {
                "partita": pr["data"], "dove": pr["dove"],
                "attenzione": "squadra_id non indicato: il report è sulla prossima avversaria. Se l'utente aveva "
                              "nominato un'altra squadra, richiama report_pdf con il suo squadra_id."}
        sid, nome = self._squadra(squadra_id)
        az = {"tipo": "report", "report": tipo, "squadra_id": sid, "squadra": nome, "mia": self.mia,
              **{k: v for k, v in info.items() if k != "attenzione"}}
        return {"ok": True, "report": REPORT[tipo], "squadra": nome, **info,
                "nota": "Il pulsante per scaricarlo è nella risposta; il report si può personalizzare nella pagina "
                        "Scouting."}, az

    def _catalogo(self) -> dict:
        from . import esercizi as E
        extra = []
        if self.archivio is not None and self.club:
            try:
                extra = self.archivio.exercises(self.club)
            except Exception:
                extra = []
        return E.catalogo(extra), extra

    def cerca_esercizi(self, testo=None, fase=None, area=None):
        cat, _ = self._catalogo()
        t = str(testo or "").strip().lower()
        out = []
        for e in cat.values():
            if fase and e.get("fase") != fase:
                continue
            if area and area not in (e.get("aree") or []):
                continue
            if t and t not in (e.get("nome", "") + " " + e.get("descrizione", "")).lower():
                continue
            out.append({"id": e["id"], "nome": e["nome"], "fase": e.get("fase"), "aree": e.get("aree"),
                        "durata": e.get("durata"), "intensita": e.get("intensita"),
                        "descrizione": e.get("descrizione", "")[:200]})
        if not out:
            raise ValueError("Nessun esercizio trovato: prova con un'altra parola o senza filtri.")
        return {"esercizi": out[:25], "trovati": len(out)}, None

    def crea_seduta(self, blocchi=None, nome=None, giorno=None, inizio=None, durata=None, intensita=None,
                    obiettivo=None, dai_numeri=False):
        from datetime import date as _d
        from . import allenamento as A
        if self.mia is None:
            raise ValueError("Serve la squadra dell'utente (scelta nella Home) per creare una seduta.")
        try:
            g = _d.fromisoformat(str(giorno)[:10]) if giorno else _d.today()
        except ValueError:
            raise ValueError("giorno deve essere AAAA-MM-GG.")
        inizio = str(inizio or "18:00")
        cat, extra = self._catalogo()
        per_nome = {e["nome"].lower(): e for e in cat.values()}
        righe = []
        for b in blocchi or []:
            minuti = int(b.get("minuti") or 0)
            if minuti <= 0:
                raise ValueError("Ogni blocco deve avere i minuti.")
            e = cat.get(str(b.get("esercizio_id") or "")) or per_nome.get(str(b.get("nome") or "").lower())
            nome_b = (e or {}).get("nome") or str(b.get("nome") or "").strip()
            if not nome_b:
                raise ValueError("Ogni blocco deve avere esercizio_id (da cerca_esercizi) o un nome.")
            righe.append({"fase": str(b.get("fase") or (e or {}).get("fase") or ""),
                          "esercizio": (e or {}).get("id", ""), "nome": nome_b, "minuti": minuti,
                          "gruppi": str(b.get("gruppi") or ""), "note": str(b.get("note") or "")})
        tot = sum(r["minuti"] for r in righe)
        durata = int(durata or tot or 90)
        prog = A.nuovo_programma(self.ctx, self.mia, str(nome or f"Seduta del {A.giorno_it(g.isoformat())}")[:80],
                                 g, [g.weekday()], durata=durata, inizio=inizio, partenza="vuoto", extra=extra)
        s = prog["sedute"][0]
        if righe:
            s["blocchi"] = righe
            s["intensita"] = intensita or "media"
        elif dai_numeri:
            _, intens = A.microciclo(g, _d.fromisoformat(prog["partita"]["data"]) if prog.get("partita") else None)
            s["intensita"] = intensita or intens
            aree = prog.get("aree") or [a for x in A.priorita_squadra(self.ctx, self.mia)
                                        for a in x.get("aree_lavoro", x.get("aree", []))]
            s["blocchi"] = A.bozza_seduta(durata, s["intensita"], list(dict.fromkeys(aree)) or ["tiro"], extra=extra)
        else:
            raise ValueError("Indica i blocchi della seduta oppure dai_numeri=true.")
        s["obiettivo"] = str(obiettivo or A.OBIETTIVO_INTENSITA.get(s["intensita"], ""))
        prog["includi"].update(quintetti=False, individuali=False, carichi=False, avversaria=False)
        orari = A.orari(s["blocchi"], inizio)
        somma = sum(int(b["minuti"]) for b in s["blocchi"])
        sintesi = [{"orario": o, "fase": b["fase"], "esercizio": b["nome"], "minuti": b["minuti"],
                    "dalla_libreria": bool(b.get("esercizio"))} for o, b in zip(orari, s["blocchi"])]
        out = {"ok": True, "nome": prog["nome"], "giorno": s["giorno"], "inizio": inizio, "durata": durata,
               "somma_minuti_blocchi": somma, "intensita": s["intensita"], "blocchi": sintesi}
        if somma != durata:
            out["attenzione"] = f"I blocchi sommano {somma} minuti su {durata}."
        return out, {"tipo": "programma", "programma": prog}

    # ------------------------------------------------------------ smistamento
    def esegui(self, nome: str, argomenti: dict, esito: Esito) -> str:
        """Esegue una funzione e restituisce il risultato (JSON) per il modello."""
        argomenti = dict(argomenti or {})
        if nome == "grafico":
            spec = grafico_valido(argomenti)
            esito.grafici.append(spec)
            return json.dumps({"ok": True, "grafico": spec["titolo"]})
        if nome == "cerca":
            return json.dumps(self.cerca(**argomenti), ensure_ascii=False)
        azione = {"apri_pagina": self.apri_pagina, "report_pdf": self.report_pdf, "cerca_esercizi": self.cerca_esercizi,
                  "crea_seduta": self.crea_seduta}.get(nome)
        if azione is not None:
            risultato, az = azione(**argomenti)
            if az is not None:
                if az.get("tipo") == "programma":        # una seduta rifatta sostituisce la precedente
                    esito.azioni = [a for a in esito.azioni if a.get("tipo") != "programma"]
                esito.azioni.append(az)
            return json.dumps(risultato, ensure_ascii=False, default=str)
        fn = {"statistiche_squadre": self.statistiche_squadre, "statistiche_giocatori": self.statistiche_giocatori,
              "partite": self.partite, "giocatori_partite": self.giocatori_partite, "rotazioni": self.rotazioni,
              "tiri_per_zona": self.tiri_per_zona, "quintetti": self.quintetti,
              "insieme": self.insieme,
              "situazioni_video": self.situazioni_video}.get(nome)
        if fn is None:
            raise ValueError(f"Funzione sconosciuta: {nome}")
        risultato, tabella = fn(**argomenti)
        mappa = risultato.pop("_mappa", None)
        if mappa:                                  # disegnata dalla piattaforma sotto la risposta
            esito.grafici = [x for x in esito.grafici if x.get("titolo") != mappa["titolo"]] + [mappa]   # una per richiesta
            risultato["mappa_minuto_per_minuto"] = "disegnata sotto la risposta"
        esito.dati.append((_titolo_dati(nome, risultato), tabella))
        return json.dumps(risultato, ensure_ascii=False)


def _titolo_dati(nome: str, risultato: dict) -> str:
    base = {"statistiche_squadre": "Statistiche delle squadre", "statistiche_giocatori": "Statistiche dei giocatori",
            "partite": "Partita per partita", "giocatori_partite": "Giocatori partita per partita",
            "rotazioni": "Rotazioni",
            "tiri_per_zona": "Tiri per zona", "quintetti": "Quintetti",
            "insieme": "In campo insieme",
            "situazioni_video": "Situazioni sul video"}[nome]
    return f"{base} · {risultato['chi']}" if risultato.get("chi") else base


def grafico_valido(a: dict) -> dict:
    """Controlla la descrizione di un grafico: tipi, lunghezze delle serie, numeri."""
    tipo = a.get("tipo")
    if tipo not in TIPI_GRAFICO:
        raise ValueError(f"tipo deve essere uno tra {TIPI_GRAFICO}")
    cat = [str(c) for c in (a.get("categorie") or [])][:40]
    serie = []
    for s in (a.get("serie") or [])[:8]:
        valori = [_num(v) for v in (s.get("valori") or [])][:40]
        if tipo != "dispersione" and len(valori) != len(cat):
            raise ValueError(f"La serie «{s.get('nome')}» ha {len(valori)} valori per {len(cat)} categorie.")
        x = [_num(v) for v in (s.get("valori_x") or [])][:40]
        if tipo == "dispersione" and len(x) != len(valori):
            raise ValueError("Per la dispersione servono valori_x e valori della stessa lunghezza.")
        serie.append({"nome": str(s.get("nome") or ""), "valori": valori, "valori_x": x})
    if not serie:
        raise ValueError("Serve almeno una serie di valori.")
    rif = a.get("riferimento") or None
    if rif is not None:
        rif = {"valore": _num(rif.get("valore")), "etichetta": str(rif.get("etichetta") or "")}
    return {"tipo": tipo, "titolo": str(a.get("titolo") or "")[:120], "categorie": cat, "serie": serie,
            "asse_x": str(a.get("asse_x") or ""), "asse_y": str(a.get("asse_y") or ""), "riferimento": rif,
            "nota": str(a.get("nota") or "")[:300]}


# ------------------------------------------------------------------ il ciclo con il modello

@dataclass
class Risposta:
    testo: str
    esito: Esito
    contenuto: list            # i blocchi della conversazione da conservare (risposte del modello comprese)
    errore: str = ""


def parametri(modello: str, effort: str) -> dict:
    """Le opzioni della richiesta che dipendono dal modello."""
    p = {"model": modello, "output_config": {"effort": effort}}
    if modello.startswith(CON_FALLBACK):
        p.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    return p


def rispondi(client, messaggi: list, domanda: str, dati: Dati, contesto: str, avanzamento=None,
             guida: str = "") -> Risposta:
    """Come chiedi, con il modello di riserva se il principale non arriva a una risposta."""
    try:
        r = chiedi(client, messaggi, domanda, dati, contesto, avanzamento, guida)
    except Exception as e:                  # errori dell'API sul modello principale (non chiave o limiti)
        if not RISERVA or RISERVA == MODELLO or type(e).__name__ in (
                "AuthenticationError", "PermissionDeniedError", "RateLimitError"):
            raise
        r = None
    if r is not None and (not r.errore or not RISERVA or RISERVA == MODELLO):
        return r
    if avanzamento:
        avanzamento("Ricontrollo con un modello più accurato…")
    return chiedi(client, messaggi, domanda, dati, contesto, avanzamento, guida, modello=RISERVA)


def chiedi(client, messaggi: list, domanda: str, dati: Dati, contesto: str, avanzamento=None,
           guida: str = "", modello: str | None = None, effort: str | None = None) -> Risposta:
    """Una domanda: ciclo modello → funzioni → modello finché il modello risponde.

    messaggi: la conversazione finora (formato API); non viene modificata. La risposta riporta i
    nuovi messaggi da aggiungere (domanda, risposte del modello con i blocchi di ragionamento
    intatti, risultati delle funzioni). avanzamento(testo): per mostrare cosa sta facendo."""
    nuovi = [{"role": "user", "content": domanda}]
    esito = Esito()
    testo, errore = "", ""
    for _ in range(MAX_PASSI):
        r = client.beta.messages.create(
            max_tokens=16000, system=sistema(contesto, guida, dati.admin), tools=strumenti(dati.admin),
            messages=messaggi + nuovi, cache_control={"type": "ephemeral"},
            **parametri(modello or MODELLO, effort or EFFORT))
        nuovi.append({"role": "assistant", "content": r.content})
        testo = "\n\n".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
        if r.stop_reason == "refusal":
            errore = "La domanda non può avere risposta. Prova a riformularla sui dati della piattaforma."
            break
        if r.stop_reason != "tool_use":
            if r.stop_reason == "max_tokens":
                errore = "Risposta interrotta perché troppo lunga: prova a chiedere meno cose insieme."
            break
        risultati = []
        for b in r.content:
            if getattr(b, "type", "") != "tool_use":
                continue
            if avanzamento:
                avanzamento(ETICHETTE.get(b.name, b.name))
            try:
                contenuto, errato = dati.esegui(b.name, b.input, esito), False
            except Exception as e:                    # l'errore torna al modello, che può correggersi
                contenuto, errato = f"Errore: {e}", True
            risultati.append({"type": "tool_result", "tool_use_id": b.id, "content": contenuto,
                              **({"is_error": True} if errato else {})})
        nuovi.append({"role": "user", "content": risultati})
    else:
        errore = "Troppi passaggi per questa domanda: prova a dividerla in domande più semplici."
    if not errore:
        testo = link_finti(testo, dati, esito)
    return Risposta(testo=testo, esito=esito, contenuto=nuovi, errore=errore)


_LINK_FINTO = re.compile(r"\[([^\]]+)\]\((?!https?://)([a-z_]+)[:/]?([\w-]*)\)")


def link_finti(testo: str, dati: "Dati", esito: Esito) -> str:
    """Rete di sicurezza: se il modello scrive un link a una funzione invece di chiamarla
    (es. [Apri la Lavagna](apri_pagina:video)), lo trasforma nel pulsante vero; gli altri link
    non web diventano testo semplice."""
    def sostituisci(m):
        etichetta, nome, arg = m.group(1), m.group(2), m.group(3)
        pagina = arg if nome in ("apri_pagina", "pagina") else nome
        if pagina in pagine(dati.admin) and not any(a.get("pagina") == pagina for a in esito.azioni):
            try:
                dati.esegui("apri_pagina", {"pagina": pagina, "etichetta": etichetta[:60]}, esito)
            except Exception:                       # noqa: BLE001 - resta il testo
                pass
        return etichetta
    return _LINK_FINTO.sub(sostituisci, testo)


ETICHETTE = {"cerca": "Cerco squadre e giocatori…", "statistiche_squadre": "Leggo le statistiche delle squadre…",
             "statistiche_giocatori": "Leggo le statistiche dei giocatori…", "partite": "Leggo le partite…",
             "giocatori_partite": "Leggo i giocatori partita per partita…", "rotazioni": "Calcolo le rotazioni…",
             "tiri_per_zona": "Leggo i tiri per zona…", "quintetti": "Leggo i quintetti…",
             "insieme": "Calcolo chi è in campo insieme…",
             "situazioni_video": "Leggo le situazioni taggate sul video…", "grafico": "Preparo il grafico…",
             "apri_pagina": "Trovo la pagina…", "report_pdf": "Preparo il report…",
             "cerca_esercizi": "Cerco gli esercizi…", "crea_seduta": "Preparo la seduta…"}


# ------------------------------------------------------------------ limite di domande

def chiave_uso(giorno: date | None = None) -> str:
    return L.chiave("assistente", giorno)


def domande_oggi(archivio, club: str) -> int:
    return L.usate(archivio, club, "assistente")


def conta_domanda(archivio, club: str):
    L.conta(archivio, club, "assistente")
