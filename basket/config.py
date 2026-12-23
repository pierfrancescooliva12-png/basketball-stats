"""Configurazione: stagione, campionati, percorsi."""

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Percorsi sovrascrivibili (prove in locale): LNP_DB, LNP_CRONACA
DB_PATH = Path(os.environ.get("LNP_DB", ROOT / "data" / "lnp.sqlite"))
# Cronache (play-by-play): un file compresso per partita, scritto una volta e mai modificato,
# così il repository non cresce a ogni aggiornamento settimanale
CRONACA_DIR = Path(os.environ.get("LNP_CRONACA", ROOT / "data" / "cronaca"))
REPORTS_DIR = ROOT / "reports"
# Report già inviati agli abbonati (solo impronte, nessun indirizzo email): lo stesso report
# sulla stessa partita non parte due volte, anche se l'aggiornamento gira più volte
INVII_PATH = Path(os.environ.get("LNP_INVII", ROOT / "data" / "invii_report.json"))

BRAND = "ASSIST"
BRAND_TAGLINE = "Analisi Statistica e Scouting Integrato per Staff Tecnici"
SITO = "assistscouting.com"
CONTATTO = "info@assistscouting.com"      # contatti dei club e risposte alle mail automatiche
# indirizzo della piattaforma (su Render: APP_URL=https://app.assistscouting.com) e dove sono i Secrets
APP_URL = os.environ.get("APP_URL", "https://assist-scouting.streamlit.app").rstrip("/")
SU_RENDER = bool(os.environ.get("RENDER"))      # Render imposta RENDER=true nei suoi servizi
LOGO_DIR = ROOT / "assets" / "logo"

STAGIONE = "x2627"
STAGIONE_LABEL = "2026/27"

# Stagioni in archivio (per mercato e storico). Codice sito -> etichetta
STAGIONI = {"x2627": "2026/27", "x2526": "2025/26", "x2425": "2024/25"}

# codice lega sul sito -> nome leggibile
CAMPIONATI_LNP = {
    "ita2": "Serie A2",
    "ita3_a": "Serie B Nazionale - Girone A",
    "ita3_b": "Serie B Nazionale - Girone B",
}
# Lega Basket Femminile (basket/lbf.py): stessi dati e stessi report, medie separate
CAMPIONATI_LBF = {
    "lbf_a1": "Serie A1 Femminile",
    "lbf_a2_a": "Serie A2 Femminile - Girone A",
    "lbf_a2_b": "Serie A2 Femminile - Girone B",
}
# Lega Basket Serie A (basket/lba.py)
CAMPIONATI_LBA = {"lba": "Serie A"}
# Coppe europee (basket/euroleague.py)
CAMPIONATI_EURO = {"euroleague": "EuroLeague", "eurocup_a": "EuroCup - Gruppo A", "eurocup_b": "EuroCup - Gruppo B",
                   "eurocup_c": "EuroCup - Gruppo C", "eurocup_d": "EuroCup - Gruppo D"}
# Altri campionati con le statistiche FIBA LiveStats (basket/genius.py). Per aggiungerne uno
# basta una scheda qui e il suo calendario: codice -> {"nome", "famiglia", "femminile", "dettagliata"}.
# «calendario_intero»: la fonte dà sempre tutta la stagione, quindi le partite da giocare che
# spariscono (All-Star, esibizioni) si tolgono dal calendario.
# «famiglia» raggruppa i campionati dello stesso paese (es. prima e seconda serie).
CAMPIONATI_GENIUS: dict[str, dict] = {
    "plk": {"nome": "PLK (Polonia)", "famiglia": "pol", "calendario": "plk"},
    # la cronaca argentina non ha il tipo di tiro, di palla persa e di fallo
    "arg": {"nome": "Liga Nacional (Argentina)", "famiglia": "arg", "calendario": "arg", "dettagliata": False},
    "arg2": {"nome": "Liga Argentina (Argentina)", "famiglia": "arg", "calendario": "arg", "dettagliata": False},
    "argf": {"nome": "Liga Femenina (Argentina)", "famiglia": "argf", "calendario": "arg", "dettagliata": False,
             "femminile": True},
    "isr": {"nome": "Winner League (Israele)", "famiglia": "isr", "calendario": "isr"},
    "bbl": {"nome": "BBL (Germania)", "famiglia": "ger", "calendario": "bbl"},
    "proa": {"nome": "ProA (Germania)", "famiglia": "ger", "calendario": "proa"},
    "prob_nord": {"nome": "ProB Nord (Germania)", "famiglia": "ger", "calendario": "prob"},
    "prob_sued": {"nome": "ProB Süd (Germania)", "famiglia": "ger", "calendario": "prob"},
    "aba": {"nome": "ABA League (Lega adriatica)", "famiglia": "aba", "calendario": "aba"},
    "aba2": {"nome": "ABA League 2 (Lega adriatica)", "famiglia": "aba", "calendario": "aba"},
    "nbb": {"nome": "NBB (Brasile)", "famiglia": "nbb", "calendario": "nbb"},
    "bleague": {"nome": "B.League Premier (Giappone)", "famiglia": "bleague", "calendario": "bleague",
                "calendario_intero": True},
    "bone": {"nome": "B.League B.ONE (Giappone)", "famiglia": "bleague", "calendario": "bleague",
             "calendario_intero": True},
    "gbl": {"nome": "Stoiximan GBL (Grecia)", "famiglia": "gbl", "calendario": "gbl"},
    "lnb": {"nome": "LNB Betclic Élite (Francia)", "famiglia": "lnb", "calendario": "lnb"},
    "lnb2": {"nome": "LNB Élite 2 (Francia)", "famiglia": "lnb", "calendario": "lnb"},
    # Austria: stesso servizio Sportradar della LNB, con il codice sito della federazione
    "bnxt": {"nome": "BNXT League (Paesi Bassi e Belgio)", "famiglia": "bnxt", "calendario": "bnxt"},
    "atsl": {"nome": "Superliga (Austria)", "famiglia": "aut", "calendario": "lnb"},
    "atslf": {"nome": "Damen Superliga (Austria)", "famiglia": "autf", "calendario": "lnb", "femminile": True},
    "atb2l": {"nome": "Basketball Zweite Liga (Austria)", "famiglia": "aut", "calendario": "lnb"},
    "fikl": {"nome": "Korisliiga (Finlandia)", "famiglia": "fin", "calendario": "lnb"},
    "fi1a": {"nome": "I-divisioona A (Finlandia)", "famiglia": "fin", "calendario": "lnb"},
    "bgnbl": {"nome": "NBL (Bulgaria)", "famiglia": "bul", "calendario": "lnb"},
    "mneckl": {"nome": "Prva liga CKL (Montenegro)", "famiglia": "mne", "calendario": "lnb"},
    "lvlbl2": {"nome": "LBL2 Ramirent NBL (Lettonia)", "famiglia": "lva", "calendario": "lnb"},
    "hunnb1": {"nome": "NB I/A (Ungheria)", "famiglia": "hun", "calendario": "hun", "calendario_intero": True,
               "dettagliata": False},
    "hunnb1f": {"nome": "NB I/A femminile (Ungheria)", "famiglia": "hun", "calendario": "hun", "femminile": True,
                "calendario_intero": True, "dettagliata": False},
    "fiklf": {"nome": "Naisten Korisliiga (Finlandia)", "famiglia": "finf", "calendario": "lnb", "femminile": True},
    "slb": {"nome": "Super League Basketball (Inghilterra)", "famiglia": "slb", "calendario": "slb"},
    "enbl": {"nome": "ENBL (Nord Europa)", "famiglia": "enbl", "calendario": "enbl"},
    "nznbl": {"nome": "NBL (Nuova Zelanda)", "famiglia": "nznbl", "calendario": "nznbl"},
    "lub": {"nome": "LUB (Uruguay)", "famiglia": "lub", "calendario": "lub"},
    "ibl": {"nome": "IBL (Indonesia)", "famiglia": "ibl", "calendario": "ibl"},
    "sbl": {"nome": "Basketligan (Svezia)", "famiglia": "sbl", "calendario": "sbl"},
    "sbld": {"nome": "Basketligan femminile (Svezia)", "famiglia": "sbld", "calendario": "sbld", "femminile": True},
    "wbbl": {"nome": "WBBL (Regno Unito)", "famiglia": "wbbl", "calendario": "wbbl", "femminile": True},
    "nbl1": {"nome": "NBL Division One (Inghilterra)", "famiglia": "nbl1", "calendario": "nbl1"},
    "bsn": {"nome": "BSN (Porto Rico)", "famiglia": "bsn", "calendario": "bsn"},
    # la cronaca ACB non ha le coordinate dei tiri né il tipo di tiro e di palla persa
    "acb": {"nome": "Liga Endesa (Spagna)", "famiglia": "esp", "calendario": "acb", "dettagliata": False},
    # campionati della federazione: cronaca senza tipo di tiro e di palla persa, ma con la posizione dei tiri
    "primerafeb": {"nome": "Primera FEB (Spagna)", "famiglia": "esp", "calendario": "feb", "dettagliata": False},
    "segundafeb_oeste": {"nome": "Segunda FEB Oeste (Spagna)", "famiglia": "esp", "calendario": "feb",
                         "dettagliata": False},
    "segundafeb_este": {"nome": "Segunda FEB Este (Spagna)", "famiglia": "esp", "calendario": "feb",
                        "dettagliata": False},
    "lfendesa": {"nome": "Liga Femenina Endesa (Spagna)", "famiglia": "espf", "calendario": "feb",
                 "dettagliata": False, "femminile": True},
    "lfchallenge": {"nome": "LF Challenge (Spagna)", "famiglia": "espf", "calendario": "feb",
                    "dettagliata": False, "femminile": True},
    "lnbm": {"nome": "Liga Națională (Romania)", "famiglia": "rom", "calendario": "rom"},
    "lnbf": {"nome": "Liga Națională feminină (Romania)", "famiglia": "romf", "calendario": "rom",
             "femminile": True},
    # calendario dal gestionale della federazione (basketplan.ch), partite dal file FIBA LiveStats
    "suisbl": {"nome": "SB League (Svizzera)", "famiglia": "sui", "calendario": "sui"},
    "suisblf": {"nome": "SB League Women (Svizzera)", "famiglia": "suif", "calendario": "sui", "femminile": True},
}
# NCAA Division I maschile e femminile (basket.ncaa): una conference per campionato, con tutte le partite delle
# sue squadre (anche fuori conference). codice -> (gruppo di ESPN, nome)
NCAA_CONFERENZE = {
    "acc": (2, "ACC"), "big12": (8, "Big 12"), "bigeast": (4, "Big East"), "big10": (7, "Big Ten"),
    "sec": (23, "SEC"), "a10": (3, "Atlantic 10"), "american": (62, "American"), "mwc": (44, "Mountain West"),
    "wcc": (29, "WCC"), "mvc": (18, "Missouri Valley"), "aeast": (1, "America East"), "asun": (46, "Atlantic Sun"),
    "bigsky": (5, "Big Sky"), "bigsouth": (6, "Big South"), "bigwest": (9, "Big West"), "caa": (10, "CAA"),
    "cusa": (11, "Conference USA"), "horizon": (45, "Horizon"), "ivy": (12, "Ivy League"),
    "metro": (13, "Metro"), "mac": (14, "MAC"), "meac": (16, "MEAC"), "nec": (19, "NEC"),
    "ovc": (20, "Ohio Valley"), "pac12": (21, "Pac-12"), "patriot": (22, "Patriot League"),
    "socon": (24, "SoCon"), "southland": (25, "Southland"), "swac": (26, "SWAC"), "summit": (49, "Summit League"),
    "sunbelt": (27, "Sun Belt"), "uac": (30, "UAC"),
}
NCAA_GRUPPI_F = {"summit": 47}          # femminile: gli stessi gruppi, tranne la Summit League
for _c, (_gruppo, _nome) in NCAA_CONFERENZE.items():
    CAMPIONATI_GENIUS[f"ncaam_{_c}"] = {"nome": f"NCAA MBB · {_nome} (Stati Uniti)", "famiglia": f"ncaam_{_c}",
                                        "calendario": "ncaa", "lega": "ncaam", "gruppo": _gruppo, "tempi": 2,
                                        "regole": "ncaam"}
# la femminile si gioca in quattro quarti da 10 minuti
for _c, (_gruppo, _nome) in NCAA_CONFERENZE.items():
    CAMPIONATI_GENIUS[f"ncaaw_{_c}"] = {"nome": f"NCAA WBB · {_nome} (Stati Uniti)",
                                        "famiglia": f"ncaaw_{_c}", "calendario": "ncaa", "lega": "ncaaw",
                                        "gruppo": NCAA_GRUPPI_F.get(_c, _gruppo), "femminile": True}
# campionati che si giocano in due tempi da 20 minuti (in archivio ogni tempo vale due periodi da 10):
# il bonus dei falli lì vale per tempo, non per periodo
A_TEMPI = {k for k, v in CAMPIONATI_GENIUS.items() if v.get("tempi") == 2}
# campionati con squadre «ospiti»: contengono anche le partite contro squadre di altri campionati,
# che non entrano in classifiche, medie e graduatorie (tabella «iscritte»)
CON_OSPITI = {k for k, v in CAMPIONATI_GENIUS.items() if v.get("calendario") == "ncaa"}
# campionati le cui cronache la piattaforma scarica solo quando si apre il loro gruppo (sono
# migliaia di file: all'avvio allungherebbero i tempi oltre il limite di Render)
CRONACHE_A_RICHIESTA = frozenset(CON_OSPITI)
CAMPIONATI = (CAMPIONATI_LNP | CAMPIONATI_LBA | CAMPIONATI_LBF | CAMPIONATI_EURO
              | {k: v["nome"] for k, v in CAMPIONATI_GENIUS.items()})
FEMMINILI = set(CAMPIONATI_LBF) | {k for k, v in CAMPIONATI_GENIUS.items() if v.get("femminile")}
# campionati fuori dall'LNP: i loro giocatori si confrontano solo con il proprio campionato
FUORI_LNP = set(CAMPIONATI) - set(CAMPIONATI_LNP)
# Categoria del mercato giocatori: i gironi dello stesso livello stanno insieme. Un campionato
# che non è qui ha come categoria il suo nome senza «- Girone …» / «- Gruppo …».
CATEGORIE = {"ita2": "A2", "ita3_a": "B Nazionale", "ita3_b": "B Nazionale", "lba": "Serie A",
             "lbf_a1": "A1 Femminile", "lbf_a2_a": "A2 Femminile", "lbf_a2_b": "A2 Femminile",
             "euroleague": "EuroLeague", "eurocup_a": "EuroCup", "eurocup_b": "EuroCup",
             "eurocup_c": "EuroCup", "eurocup_d": "EuroCup",
             "prob_nord": "ProB (Germania)", "prob_sued": "ProB (Germania)",
             "segundafeb_oeste": "Segunda FEB (Spagna)", "segundafeb_este": "Segunda FEB (Spagna)"}
# Leghe divise in conference: nei menu la lega è una sola voce e la conference si sceglie a parte
LEGHE = {"ncaam": "NCAA MBB (Stati Uniti)", "ncaaw": "NCAA WBB (Stati Uniti)"}
CATEGORIE |= {c: LEGHE[CAMPIONATI_GENIUS[c]["lega"]] for c in CON_OSPITI}      # le conference insieme
# La lega intera (tutte le conference insieme, ogni partita una volta sola) è un campionato «virtuale»
# con il codice della lega: non è in archivio, lo compone db.lega_intera dai tabellini delle conference.
# Serve alle classifiche e alle graduatorie nazionali; le analisi sulla cronaca restano per conference.
CAMPIONATI |= LEGHE
FEMMINILI |= {k for k in LEGHE if any(v.get("lega") == k and v.get("femminile") for v in CAMPIONATI_GENIUS.values())}
A_TEMPI |= {k for k in LEGHE if any(v.get("lega") == k and v.get("tempi") == 2 for v in CAMPIONATI_GENIUS.values())}
FUORI_LNP |= set(LEGHE)


def lega(campionato_id: str) -> str | None:
    """La lega a conference di un campionato («ncaam», «ncaaw»), anche per la lega intera; None per
    gli altri campionati."""
    if campionato_id in LEGHE:
        return campionato_id
    v = CAMPIONATI_GENIUS.get(campionato_id) or {}
    return v.get("lega") if v.get("lega") in LEGHE else None


def conferenze(lega_id: str) -> tuple[str, ...]:
    """I campionati (le conference) di una lega."""
    return tuple(k for k, v in CAMPIONATI_GENIUS.items() if v.get("lega") == lega_id)


def scheda(campionato_id: str) -> dict:
    """La scheda di un campionato (CAMPIONATI_GENIUS); per la lega intera quella delle sue conference
    (regole, tempi, femminile). Vuota per gli altri campionati."""
    if campionato_id in LEGHE:
        prima = next((v for v in CAMPIONATI_GENIUS.values() if v.get("lega") == campionato_id), {})
        return {k: v for k, v in prima.items() if k in ("lega", "regole", "tempi", "femminile", "dettagliata")}
    return CAMPIONATI_GENIUS.get(campionato_id) or {}


def conferenza(campionato_id: str) -> str:
    """Il nome della conference di un campionato NCAA («ACC»; «Tutte» per la lega intera); per gli
    altri il nome del campionato."""
    if campionato_id in LEGHE:
        return "Tutte"
    codice = str(campionato_id).split("_", 1)[-1]
    if lega(campionato_id) and codice in NCAA_CONFERENZE:
        return NCAA_CONFERENZE[codice][1]
    return CAMPIONATI.get(campionato_id, str(campionato_id))


def categoria(campionato_id: str) -> str:
    if campionato_id in CATEGORIE:
        return CATEGORIE[campionato_id]
    nome = CAMPIONATI.get(campionato_id, str(campionato_id))
    return re.split(r"\s+-\s+(?:Girone|Gruppo|Group|Conference)\b", nome)[0]


# cronaca con il tipo di tiro, di palla persa e di fallo (Le azioni nel dettaglio)
CRONACA_DETTAGLIATA = (set(CAMPIONATI_LBA) | set(CAMPIONATI_LBF)
                       | {k for k, v in CAMPIONATI_GENIUS.items() if v.get("dettagliata", True)})

# Gruppi di campionati che la piattaforma tiene in memoria insieme: si apre solo il gruppo del
# campionato scelto, così la memoria non cresce con il numero di leghe. Un club in campionato e
# in coppa resta nello stesso gruppo (Serie A con EuroLeague ed EuroCup).
FAMIGLIE = {
    "lnp": tuple(CAMPIONATI_LNP),
    "lba": tuple(CAMPIONATI_LBA) + tuple(CAMPIONATI_EURO),
    "lbf": tuple(CAMPIONATI_LBF),
}
for _k, _v in CAMPIONATI_GENIUS.items():
    _f = _v.get("famiglia", _k)
    FAMIGLIE[_f] = FAMIGLIE.get(_f, ()) + (_k,)


def famiglia(campionato_id: str) -> str:
    """Il gruppo di un campionato (un campionato sconosciuto fa gruppo a sé)."""
    for nome, camps in FAMIGLIE.items():
        if campionato_id in camps:
            return nome
    return campionato_id


def campionati_famiglia(nome: str) -> tuple[str, ...]:
    """I campionati di un gruppo. «gruppo+squadra» (famiglia_con) ha gli stessi campionati del gruppo."""
    nome = nome.split("+")[0]
    return FAMIGLIE.get(nome, (nome,))


def famiglia_con(campionato_id: str, squadra_id: int) -> str:
    """Il gruppo di un campionato con ospiti a cui si aggiunge una squadra di un altro campionato
    (un'avversaria fuori conference della NCAA, con tutta la sua stagione: db.aggiungi_squadra)."""
    return f"{famiglia(campionato_id)}+{int(squadra_id)}"

SITE_BASE = "https://www.legapallacanestro.com"
DOMINO_URL = "https://lnpstat.domino.it/getstatisticsfiles"

# Intervallo minimo tra le richieste: il robots.txt di legapallacanestro.com chiede
# "Crawl-delay: 10" (10 secondi), che va rispettato
MIN_INTERVAL_S = 10.0

# I termini di LNP Pass vietano i link diretti ai contenuti senza consenso scritto:
# i pulsanti verso le partite su LNP Pass restano disattivati finché non c'è un accordo
LINK_LNP_PASS = False
USER_AGENT = (
    "basketball-stats/1.0 (analisi statistica personale; "
    "https://github.com/pierfrancescooliva12-png/basketball-stats)"
)

# Limite di sicurezza sul numero di giornate da esplorare
MAX_GIORNATE = 60

# Zone della classifica per la simulazione della stagione: etichetta -> (da, a) posizioni.
# Valori indicativi: aggiornarli con la formula ufficiale del campionato.
ZONE_CLASSIFICA = {
    "ita2": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8),
             "Ultimi 3": (18, 20)},
    "ita3_a": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8),
               "Ultimi 3": (16, 18)},
    "ita3_b": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8),
               "Ultimi 3": (16, 18)},
    "lba": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8), "Ultima": (16, 16)},
    "lbf_a1": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8), "Ultime 2": (11, 12)},
    "lbf_a2_a": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8), "Ultime 2": (9, 10)},
    "lbf_a2_b": {"1° posto": (1, 1), "Prime 4": (1, 4), "Prime 8": (1, 8), "Ultime 2": (9, 10)},
    "euroleague": {"1° posto": (1, 1), "Prime 6 (playoff)": (1, 6), "Prime 10 (play-in)": (1, 10),
                   "Ultima": (20, 20)},
    **{c: {"1° posto": (1, 1), "Prime 2": (1, 2), "Prime 4": (1, 4), "Prime 6": (1, 6)}
       for c in ("eurocup_a", "eurocup_b", "eurocup_c", "eurocup_d")},
}
