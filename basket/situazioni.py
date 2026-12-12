"""Efficienza delle situazioni segnalate dallo staff sul video.

Ogni segnalazione della lavagna sul video ha un tipo di azione (pick and roll centrale, transizione…), uno
schema con il nome scelto dal club (Horns 45…) o entrambi, e il tempo di gioco (quarto e secondi) letto dal
cronometro. Dalla cronaca della partita si ricava come è finito quel possesso: canestro da 2 o da 3, liberi,
tiro sbagliato con rimbalzo difensivo, palla persa. Sommando le situazioni si vede quanto rende ogni tipo di
azione e ogni schema, quando attaccate voi e quando attaccano gli avversari.
"""

import pandas as pd

from . import regolamento
from .tiri import durata_periodo, inizio_periodo

CANESTRI = {"tiro2_fatto": 2, "tiro3_fatto": 3}
# esiti scritti dallo staff nella lavagna sul video (valgono quando la cronaca non dice come è finita l'azione)
ESITI_STAFF = {"2": ("canestro", 2, 1, 1), "3": ("canestro", 3, 1, 1), "x": ("tiro sbagliato", 0, 1, 0),
               "p": ("palla persa", 0, 0, 0), "f": ("liberi", 1, 0, 0), "o": ("altro", 0, 0, 0)}
NOMI_ESITO = {"2": "Canestro da 2", "3": "Canestro da 3", "x": "Tiro sbagliato", "p": "Palla persa",
              "f": "Fallo con liberi", "o": "Altro"}
ZONE = ["Vicino al canestro", "Pitturato", "Media sinistra", "Media centrale", "Media destra",
        "Angolo sinistro da 3", "45° sinistro da 3", "Frontale da 3", "45° destro da 3", "Angolo destro da 3"]
COLONNE = ["partita_id", "id", "azione", "schema", "con_tempo", "attacco", "esito", "punti", "tiri", "canestri",
           "fonte", "periodo", "gs", "t", "prima", "dopo", "video", "giocatore", "difensore", "assist", "cron24",
           "zona", "x", "y", "nota", "sotto"]
SBAGLIATI = {"tiro2_sbagliato", "tiro3_sbagliato"}
PRIMA, FINESTRA = 3, 24        # secondi di gioco: la segnalazione arriva durante l'azione, il tiro entro 24"
# fasce del cronometro di tiro che si possono indicare nella scheda dell'azione (24" e 30")
FASCE_CRONOMETRO = {f for r in (regolamento.FIBA, *regolamento.REGOLE.values()) for f in r.fasce("-")}


def esito(ev: pd.DataFrame, periodo: int, gs: float) -> dict | None:
    """Fine del possesso in corso al secondo di gioco gs del periodo (cronaca di una sola partita, con le
    colonne periodo, secondi dall'inizio della partita, squadra_id, tipo). {squadra: chi attaccava,
    punti, esito: "canestro" | "liberi" | "tiro sbagliato" | "palla persa", tiri, canestri}; None se nella
    cronaca non c'è una fine del possesso vicina."""
    if ev.empty:
        return None
    squadre = [int(x) for x in pd.unique(ev[["squadra_casa_id", "squadra_ospite_id"]].values.ravel())] \
        if "squadra_casa_id" in ev else [int(x) for x in ev["squadra_id"].dropna().unique()]
    altra = lambda s: next((x for x in squadre if x != s), None)  # noqa: E731
    t0 = inizio_periodo(periodo) + gs
    finestra = (regolamento.di_campionato(ev["campionato_id"].iloc[0]).cronometro if "campionato_id" in ev
                else FINESTRA)                      # 30 secondi dove il cronometro di tiro è di 30
    fine = min(t0 + finestra, inizio_periodo(periodo) + durata_periodo(periodo))
    q = ev[(ev["periodo"] == periodo) & (ev["secondi"] >= t0 - PRIMA) & (ev["secondi"] <= fine)].sort_values("n")
    tiri = {}                   # tiri sbagliati nel possesso, per squadra (si continua dopo un rimbalzo offensivo)
    for r in q.itertuples():
        tipo, sq = r.tipo, (int(r.squadra_id) if pd.notna(r.squadra_id) else None)
        if sq is None:
            continue
        if tipo in CANESTRI:
            # libero aggiuntivo dopo il canestro con fallo (stesso secondo, stessa squadra)
            extra = int(((q["secondi"] == r.secondi) & (q["squadra_id"] == sq) & (q["tipo"] == "tl_fatto")).sum())
            return {"squadra": sq, "punti": CANESTRI[tipo] + extra, "esito": "canestro",
                    "tiri": tiri.get(sq, 0) + 1, "canestri": 1, "tre": tipo == "tiro3_fatto"}
        if tipo in SBAGLIATI:
            tiri[sq] = tiri.get(sq, 0) + 1
        elif tipo == "rimb_dif":
            att = altra(sq)
            return {"squadra": att, "punti": 0, "esito": "tiro sbagliato" if tiri.get(att) else "palla persa",
                    "tiri": tiri.get(att, 0), "canestri": 0, "tre": False}
        elif tipo == "persa":
            return {"squadra": sq, "punti": 0, "esito": "palla persa", "tiri": tiri.get(sq, 0), "canestri": 0,
                    "tre": False}
        elif tipo in ("tl_fatto", "tl_sbagliato"):
            stessi = q[(q["secondi"] == r.secondi) & (q["squadra_id"] == sq) & q["tipo"].isin(["tl_fatto", "tl_sbagliato"])]
            return {"squadra": sq, "punti": int((stessi["tipo"] == "tl_fatto").sum()), "esito": "liberi",
                    "tiri": tiri.get(sq, 0), "canestri": 0, "tre": False}
    if tiri:                    # tiro sbagliato senza rimbalzo scritto (fine del periodo): possesso finito
        att = max(tiri, key=tiri.get)
        return {"squadra": att, "punti": 0, "esito": "tiro sbagliato", "tiri": tiri[att], "canestri": 0, "tre": False}
    return None


def _testo(v) -> str | None:
    v = str(v).strip()[:40] if v not in (None, "") else ""
    return v or None


def situazioni(memorie: dict, ev: pd.DataFrame, mia: int, tutte: bool = False) -> pd.DataFrame:
    """Una riga per segnalazione, nelle partite della squadra mia (tutte=True: anche quelle senza cronaca).
    memorie: {partita_id: dati salvati dalla lavagna sul video}. L'esito viene dalla cronaca; se la cronaca non
    lo dice, da quello scritto dallo staff (colonna fonte: "cronaca", "staff" o None)."""
    righe = []
    for pid, m in memorie.items():
        e = ev[ev["partita_id"] == pid]
        nostra = not e.empty and mia in (int(e["squadra_casa_id"].iloc[0]), int(e["squadra_ospite_id"].iloc[0]))
        if not nostra and not tutte:
            continue
        for s in (m or {}).get("segnalazioni", []) or []:
            azione, schema = s.get("azione") or s.get("et"), s.get("schema")
            if not (azione or schema):
                continue
            p, gs = s.get("p"), s.get("gs")
            x = esito(e, int(p), float(gs)) if nostra and p is not None and gs is not None else None
            lato = s.get("lato") if s.get("lato") in ("A", "D") else None
            r = {"partita_id": pid, "id": s.get("id"), "azione": azione, "schema": schema, "con_tempo": p is not None,
                 "attacco": None, "esito": None, "punti": 0, "tiri": 0, "canestri": 0, "fonte": None,
                 "periodo": p, "gs": gs, "t": s.get("t"), "prima": s.get("prima"), "dopo": s.get("dopo"),
                 "video": s.get("fp"), "giocatore": _testo(s.get("gioc")), "difensore": _testo(s.get("dif")),
                 "assist": _testo(s.get("ass")), "cron24": s.get("cron") if s.get("cron") in FASCE_CRONOMETRO else None,
                 "zona": ZONE[s["zona"]] if isinstance(s.get("zona"), int) and 0 <= s["zona"] < len(ZONE) else None,
                 "x": s.get("x"), "y": s.get("y"), "nota": _testo(s.get("nota")),
                 "sotto": tuple(dict.fromkeys(t for t in (_testo(v) for v in (s.get("sotto") or [])
                                                          if isinstance(s.get("sotto"), list)) if t))}
            if x is not None:
                r.update(attacco="noi" if x["squadra"] == mia else "loro", esito=x["esito"], punti=x["punti"],
                         tiri=x["tiri"], canestri=x["canestri"], fonte="cronaca")
            elif s.get("esito") in ESITI_STAFF:
                es, pt, tiri, can = ESITI_STAFF[s["esito"]]
                r.update(attacco={"A": "noi", "D": "loro"}.get(lato), esito=es, punti=pt, tiri=tiri, canestri=can,
                         fonte="staff")
            righe.append(r)
    return pd.DataFrame(righe, columns=COLONNE)


def riepilogo(sit: pd.DataFrame, per: list[str], attacco: str) -> pd.DataFrame:
    """Efficienza per tipo di azione, per schema o per entrambi (per = ["azione"], ["schema"] o tutti e due),
    solo per le situazioni con un esito e chi attaccava ("noi" o "loro"). per può contenere "sotto": le
    sotto-situazioni segnate dentro l'azione (un'azione con più sotto-situazioni conta in ognuna)."""
    d = sit[(sit["attacco"] == attacco) & (sit["esito"] != "altro")]
    if "sotto" in per:
        d = d.explode("sotto")
    d = d.dropna(subset=per)
    cols = per + ["situazioni", "punti", "punti_per_situazione", "canestri", "tiri", "perc_tiro", "perse", "liberi",
                  "partite"]
    if d.empty:
        return pd.DataFrame(columns=cols)
    g = d.groupby(per, dropna=True)
    out = pd.DataFrame({
        "situazioni": g.size(), "punti": g["punti"].sum(), "canestri": g["canestri"].sum(), "tiri": g["tiri"].sum(),
        "perse": g["esito"].apply(lambda x: int((x == "palla persa").sum())),
        "liberi": g["esito"].apply(lambda x: int((x == "liberi").sum())),
        "partite": g["partita_id"].nunique()}).reset_index()
    out["punti_per_situazione"] = out["punti"] / out["situazioni"]
    out["perc_tiro"] = (100 * out["canestri"] / out["tiri"].where(out["tiri"] > 0)).round(1)
    return out.sort_values(["situazioni", "punti_per_situazione"], ascending=False)[cols]


def memorie_club(archivio, club: str) -> dict:
    """{partita_id: dati della lavagna sul video} salvati dal club."""
    return {k.split(":", 1)[1]: v for k, v in archivio.video_dati_tutti(club, "partita:").items()}


def righe_report(sit: pd.DataFrame, attacco: str = "noi") -> list[list[str]]:
    """Righe per i report PDF: livello, nome, situazioni, punti ogni 100, canestri/tiri, palle perse."""
    righe = []
    for livello, per in (("Azione", ["azione"]), ("Schema", ["schema"])):
        for r in riepilogo(sit, per, attacco).itertuples():
            righe.append([livello, str(getattr(r, per[0])), str(int(r.situazioni)),
                          f"{100 * r.punti_per_situazione:.0f}", f"{int(r.canestri)}/{int(r.tiri)}", str(int(r.perse))])
    return righe


def per_report(archivio, club: str, ctx, sid: int, nostri: bool) -> dict:
    """Dati delle situazioni per i PDF (situazioni_pdf.dati), con i rating della squadra come riferimento."""
    from . import situazioni_pdf as SP
    sit = situazioni(memorie_club(archivio, club), ctx.ev, sid)
    if sit.empty:
        return {}
    pf = ctx.profile[ctx.profile["squadra_id"] == sid]
    att, dif = (float(pf["ortg"].iloc[0]), float(pf["drtg"].iloc[0])) if not pf.empty else (None, None)
    return SP.dati(sit, att, dif, nostri)


def per_partita(archivio, club: str, ctx, sid: int, pid: str) -> dict:
    """Le situazioni segnalate in una partita, viste dalla squadra sid (per il report post-partita)."""
    from . import situazioni_pdf as SP
    m = archivio.video_dati(club, f"partita:{pid}")
    if not m:
        return {}
    sit = situazioni({pid: m}, ctx.ev, sid, tutte=True)
    return SP.dati(sit, nostri=True) if not sit.empty else {}
