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
    ASSISTENTE_MODELLO      modello, predefinito claude-opus-5-5
    ASSISTENTE_EFFORT       low / medium / high, predefinito medium
    ASSISTENTE_LIMITE       domande al giorno per club, predefinito 40
"""

import json
import math
import os
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

MODELLO = os.environ.get("ASSISTENTE_MODELLO", "claude-opus-5-5").strip() or "claude-opus-5-5"
EFFORT = os.environ.get("ASSISTENTE_EFFORT", "medium").strip() or "medium"
MAX_PASSI = 8                   # chiamate al modello per una domanda
MAX_RIGHE = 60                  # righe di una tabella restituita al modello
MAX_DOMANDE_CONVERSAZIONE = 20


def limite_giornaliero() -> int:
    try:
        return max(1, int(os.environ.get("ASSISTENTE_LIMITE", "40")))
    except ValueError:
        return 40


def attivo() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


# ------------------------------------------------------------------ le voci che si possono chiedere

VOCI_SQUADRA = {
    "vittorie_pct": "% vittorie", "vinte": "vittorie", "perse_partite": "sconfitte", "partite": "partite",
    "punti_pg": "punti fatti a partita", "punti_subiti_pg": "punti subiti a partita",
    "ortg": "rating offensivo (punti ogni 100 possessi)", "drtg": "rating difensivo (punti subiti ogni 100 possessi)",
    "net_rtg": "net rating", "pace": "ritmo (possessi ogni 40')",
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

TIPI_GRAFICO = ["barre", "barre_orizzontali", "linee", "dispersione"]


# ------------------------------------------------------------------ strumenti (definizioni per l'API)

def _arr(enum: list[str], descr: str) -> dict:
    return {"type": "array", "items": {"type": "string", "enum": enum}, "description": descr}


def strumenti() -> list[dict]:
    """Le funzioni che il modello può chiamare (schema JSON)."""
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
    ]


def sistema(contesto: str) -> str:
    """Istruzioni del modello (stabili per club e stagione, così restano in cache)."""
    return f"""Sei «Chiedi ad ASSIST», l'assistente statistico della piattaforma di scouting ASSIST per lo staff \
tecnico di una squadra di basket italiana (Serie A2, Serie B Nazionale).

{contesto}

Come rispondi:
- Usa solo i numeri restituiti dalle funzioni. Se un dato non c'è, dillo; non stimare e non inventare.
- Prima di leggere i dati di una squadra o di un giocatore nominati, usa «cerca» per trovarne l'id.
- Rispondi in italiano, breve e ordinato: prima il dato chiesto, poi il contesto utile (posizione nel \
campionato, media del campionato, numero di partite). Decimali con la virgola.
- Solo statistiche: niente giudizi qualitativi (forte, debole, bravo, scarso, preoccupante…) e niente \
indicazioni tattiche o consigli su come giocare o difendere. Puoi dire «sopra/sotto la media», \
«3° su 18», «più alto della squadra».
- Quando l'utente chiede un grafico, o quando un confronto tra più valori si legge meglio in un grafico, \
chiama «grafico» con i numeri già letti: barre per confronti, linee per l'andamento partita per partita, \
dispersione per due statistiche insieme. Non ripetere nel testo tutti i numeri già nel grafico.
- Tabelle brevi in Markdown sono benvenute quando i valori sono pochi.
- Se la domanda non riguarda il basket o i dati della piattaforma, rispondi in una riga che puoi aiutare \
solo con le statistiche di ASSIST."""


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


class Dati:
    """Le funzioni sui dati della stagione (ctx), con l'archivio del club per le situazioni sul video."""

    def __init__(self, ctx, campionato: str | None = None, archivio=None, club: str | None = None):
        self.ctx, self.camp, self.archivio, self.club = ctx, campionato, archivio, club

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
        fn = {"statistiche_squadre": self.statistiche_squadre, "statistiche_giocatori": self.statistiche_giocatori,
              "partite": self.partite, "tiri_per_zona": self.tiri_per_zona, "quintetti": self.quintetti,
              "situazioni_video": self.situazioni_video}.get(nome)
        if fn is None:
            raise ValueError(f"Funzione sconosciuta: {nome}")
        risultato, tabella = fn(**argomenti)
        esito.dati.append((_titolo_dati(nome, risultato), tabella))
        return json.dumps(risultato, ensure_ascii=False)


def _titolo_dati(nome: str, risultato: dict) -> str:
    base = {"statistiche_squadre": "Statistiche delle squadre", "statistiche_giocatori": "Statistiche dei giocatori",
            "partite": "Partita per partita", "tiri_per_zona": "Tiri per zona", "quintetti": "Quintetti",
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


def chiedi(client, messaggi: list, domanda: str, dati: Dati, contesto: str, avanzamento=None) -> Risposta:
    """Una domanda: ciclo modello → funzioni → modello finché il modello risponde.

    messaggi: la conversazione finora (formato API); non viene modificata. La risposta riporta i
    nuovi messaggi da aggiungere (domanda, risposte del modello con i blocchi di ragionamento
    intatti, risultati delle funzioni). avanzamento(testo): per mostrare cosa sta facendo."""
    nuovi = [{"role": "user", "content": domanda}]
    esito = Esito()
    testo, errore = "", ""
    for _ in range(MAX_PASSI):
        r = client.beta.messages.create(
            model=MODELLO, max_tokens=16000,
            system=sistema(contesto), tools=strumenti(), messages=messaggi + nuovi,
            output_config={"effort": EFFORT}, cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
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
    return Risposta(testo=testo, esito=esito, contenuto=nuovi, errore=errore)


ETICHETTE = {"cerca": "Cerco squadre e giocatori…", "statistiche_squadre": "Leggo le statistiche delle squadre…",
             "statistiche_giocatori": "Leggo le statistiche dei giocatori…", "partite": "Leggo le partite…",
             "tiri_per_zona": "Leggo i tiri per zona…", "quintetti": "Leggo i quintetti…",
             "situazioni_video": "Leggo le situazioni taggate sul video…", "grafico": "Preparo il grafico…"}


# ------------------------------------------------------------------ limite di domande

def chiave_uso(giorno: date | None = None) -> str:
    return f"assistente:uso:{(giorno or date.today()).isoformat()}"


def domande_oggi(archivio, club: str) -> int:
    try:
        return int((archivio.video_dati(club, chiave_uso()) or {}).get("domande", 0))
    except Exception:
        return 0


def conta_domanda(archivio, club: str):
    try:
        archivio.set_video_dati(club, chiave_uso(), {"domande": domande_oggi(archivio, club) + 1})
    except Exception:
        pass
