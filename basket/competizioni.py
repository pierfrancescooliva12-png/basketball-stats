"""Stesso club in più competizioni della stessa stagione (campionato e coppa europea).

Ogni competizione ha la sua squadra (squadra_id diverso) e i report restano separati, ognuno
confrontato con la media della sua lega. Qui si collegano le squadre dello stesso club e si
prepara il confronto «Campionato vs coppa»: ritmo, rating, Four Factors e minuti dei giocatori
in ognuna. Solo statistiche, senza giudizi."""

from __future__ import annotations

import re
import unicodedata

import pandas as pd

from . import config

# club italiani nelle coppe: un'espressione sul nome della squadra, valida in campionato e in coppa
CLUB = {
    "olimpia-milano": r"\bmilan",
    "virtus-bologna": r"virtus.*bologna",
    "reyer-venezia": r"venezia|venice",
    "trento": r"trent",
    "tortona": r"derthona|tortona",
    "napoli": r"napoli",
    "maxima-roma": r"maxima",
    "bc-roma": r"^(bc )?roma$",
    "brescia": r"brescia",
    "reggio-emilia": r"reggio",
    "sassari": r"sassari",
    "trieste": r"trieste",
}
CAMPIONATI = set(config.CAMPIONATI_LBA)
COPPE = set(getattr(config, "CAMPIONATI_EURO", {}))


def _club(nome: str) -> str | None:
    n = (nome or "").lower()
    for chiave, regola in CLUB.items():
        if re.search(regola, n):
            return chiave
    return None


def collegate(profile: pd.DataFrame, squadra_id: int) -> list[int]:
    """Le squadre dello stesso club nelle altre competizioni della stagione (campionato ↔ coppa),
    dal profilo delle squadre della stagione (campionato_id, squadra_id, squadra)."""
    p = profile.set_index("squadra_id")
    if squadra_id not in p.index:
        return []
    camp = p.at[squadra_id, "campionato_id"]
    if camp in CAMPIONATI:
        altre = COPPE
    elif camp in COPPE:
        altre = CAMPIONATI
    else:
        return []
    club = _club(p.at[squadra_id, "squadra"])
    if club is None:
        return []
    return [int(s) for s, r in p.iterrows()
            if s != squadra_id and r["campionato_id"] in altre and _club(r["squadra"]) == club]


SUFFISSI = {"jr", "sr", "ii", "iii", "iv"}


def _parole(nome: str) -> list[str]:
    """Parole del nome senza accenti, minuscole, senza Jr / II; iniziali staccate (R. J.) unite (rj)."""
    n = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    unite = []
    for p in re.findall(r"[a-z]+", n.replace(".", " ").replace("'", "")):
        if len(p) == 1 and unite and len(unite[-1]) <= 2:
            unite[-1] += p
        else:
            unite.append(p)
    return [p for p in unite if p not in SUFFISSI]


def _chiave_nome(nome: str) -> str:
    """Nome confrontabile tra le fonti: parole in ordine alfabetico."""
    return " ".join(sorted(_parole(nome)))


def _stesso(a: str, b: str) -> bool:
    """Stesso giocatore scritto in modo diverso: un nome contiene l'altro (secondo nome in più) o stesso
    cognome e stessa iniziale del nome (Charlie / Charles)."""
    pa, pb = _parole(a), _parole(b)
    if not pa or not pb:
        return False
    if set(pa) <= set(pb) or set(pb) <= set(pa):
        return True
    return pa[-1] == pb[-1] and pa[0][0] == pb[0][0]


def _oreb(r, opp=False) -> float | None:
    o, d = (r["opp_rimb_off"], r["rimb_dif"]) if opp else (r["rimb_off"], r["opp_rimb_dif"])
    return 100 * o / (o + d) if (o + d) else None


VOCI = [  # (etichetta, funzione sul profilo, decimali, meglio alto)
    ("Partite", lambda r: r["partite"], 0, None),
    ("Vittorie %", lambda r: r["vittorie_pct"], 0, True),
    ("Ritmo (possessi a partita)", lambda r: r["pace"], 1, None),
    ("Punti a partita", lambda r: r["punti_pg"], 1, True),
    ("Punti subiti a partita", lambda r: r["punti_subiti_pg"], 1, False),
    ("Rating offensivo", lambda r: r["ortg"], 1, True),
    ("Rating difensivo", lambda r: r["drtg"], 1, False),
    ("Net rating", lambda r: r["net_rtg"], 1, True),
    ("eFG%", lambda r: r["efg_pct"], 1, True),
    ("Palle perse % (TOV%)", lambda r: r["tov_pct"], 1, False),
    ("Rimbalzi offensivi %", lambda r: _oreb(r), 1, True),
    ("Tiri liberi ogni 100 tiri (FT rate)", lambda r: 100 * r["ft_rate"], 1, True),
    ("eFG% concessa", lambda r: r["opp_efg_pct"], 1, False),
    ("Palle perse provocate %", lambda r: r["opp_tov_pct"], 1, True),
    ("Rimbalzi offensivi concessi %", lambda r: _oreb(r, opp=True), 1, False),
    ("FT rate concesso", lambda r: 100 * r["opp_ft_rate"], 1, False),
]


def _valore(f, r):
    try:
        v = f(r)
    except (KeyError, TypeError, ZeroDivisionError):
        return None
    return None if v is None or pd.isna(v) else float(v)


def confronto(profile: pd.DataFrame, squadra_id: int, altra_id: int) -> list[dict]:
    """Una riga per voce: valore della squadra e media della sua lega, nelle due competizioni."""
    p = profile.set_index("squadra_id")
    righe = []
    for etichetta, f, d, alto in VOCI:
        riga = {"voce": etichetta, "decimali": d, "meglio_alto": alto}
        for lato, sid in (("a", squadra_id), ("b", altra_id)):
            lega = profile[profile["campionato_id"].isin(lega_di(p.at[sid, "campionato_id"], profile))]
            medie = [v for v in (_valore(f, r) for _, r in lega.iterrows()) if v is not None]
            riga[lato] = _valore(f, p.loc[sid])
            riga[f"media_{lato}"] = sum(medie) / len(medie) if medie and etichetta != "Partite" else None
        righe.append(riga)
    return righe


def minuti(players: pd.DataFrame, squadra_id: int, altra_id: int, n: int = 14) -> pd.DataFrame:
    """Chi gioca di più in ognuna: minuti e punti a partita nelle due competizioni, per giocatore
    (lo stesso giocatore nelle due fonti con abbina)."""
    cols = ["giocatore_id", "giocatore", "partite", "minuti_pg", "punti_pg"]
    a = players[players["squadra_id"] == squadra_id][cols].drop_duplicates("giocatore_id")
    b = players[players["squadra_id"] == altra_id][cols].drop_duplicates("giocatore_id")
    coppie = abbina(players, squadra_id, altra_id)
    a = a.assign(chiave=a["giocatore_id"])
    b = b.assign(chiave=b["giocatore_id"].map({h: g for g, h in coppie.items()}).fillna(b["giocatore_id"]))
    m = a.drop(columns="giocatore_id").merge(b.drop(columns="giocatore_id"), on="chiave", how="outer",
                                             suffixes=("_a", "_b"))
    m["giocatore"] = m["giocatore_a"].fillna(m["giocatore_b"])
    m["ordine"] = m[["minuti_pg_a", "minuti_pg_b"]].fillna(0).max(axis=1)
    return (m.sort_values("ordine", ascending=False).head(n)
            [["giocatore", "partite_a", "minuti_pg_a", "punti_pg_a", "partite_b", "minuti_pg_b", "punti_pg_b"]]
            .reset_index(drop=True))


def abbina(players: pd.DataFrame, sid_a: int, sid_b: int) -> dict[str, str]:
    """Stesso giocatore nelle due squadre del club: {giocatore_id in A: giocatore_id in B}. Prima il nome
    identico, poi un solo candidato scritto in modo diverso (secondo nome, Jr, Charlie / Charles)."""
    a = players[players["squadra_id"] == sid_a].drop_duplicates("giocatore_id")
    b = players[players["squadra_id"] == sid_b].drop_duplicates("giocatore_id")
    ka = {g: _chiave_nome(n) for g, n in zip(a["giocatore_id"], a["giocatore"])}
    kb = {_chiave_nome(n): g for g, n in zip(b["giocatore_id"], b["giocatore"])}
    out = {g: kb[k] for g, k in ka.items() if k in kb}
    nomi_a = {g: n for g, n in zip(a["giocatore_id"], a["giocatore"]) if g not in out}
    nomi_b = {g: n for g, n in zip(b["giocatore_id"], b["giocatore"]) if g not in set(out.values())}
    for g, n in nomi_a.items():
        cand = [h for h, m in nomi_b.items() if _stesso(n, m)]
        if len(cand) == 1 and sum(_stesso(x, nomi_b[cand[0]]) for x in nomi_a.values()) == 1:
            out[g] = cand[0]
    return out


def giocatore_in(ctx, gid: str, sid: int) -> list[tuple[str, int]]:
    """Il giocatore nelle competizioni del suo club: [(giocatore_id, squadra_id)], prima la squadra data,
    poi le stesse persone nelle squadre collegate (calcolato una volta per contesto)."""
    cache = ctx.__dict__.setdefault("_cache_giocatore_in", {})
    if (gid, sid) not in cache:
        parti = [(gid, sid)]
        for altra in collegate(ctx.profile, sid):
            h = abbina(ctx.players, sid, altra).get(gid)
            if h is not None:
                parti.append((h, altra))
        cache[(gid, sid)] = parti
    return cache[(gid, sid)]


def nome_competizione(camp: str) -> str:
    """Il nome della competizione (l'EuroCup senza il girone)."""
    return "EuroCup" if camp.startswith("eurocup") else config.CAMPIONATI.get(camp, camp)


def lega_di(camp: str, profile: pd.DataFrame) -> list[str]:
    """I campionati della stessa lega: per l'EuroCup tutti i gironi insieme."""
    if camp.startswith("eurocup"):
        return [c for c in profile["campionato_id"].unique() if str(c).startswith("eurocup")]
    return [camp]


def e_tra(a: str, b: str) -> str:
    """«Serie A e Eurocup» → «Serie A ed EuroCup» davanti a vocale."""
    return f"{a} {'ed' if b[:1].lower() in 'aeiou' else 'e'} {b}"


# ------------------------------------------------------------------ PDF

def pdf(ctx, squadra_id: int, S, W) -> list:
    """Pagina «Campionato vs coppa» dello scouting, se il club gioca anche l'altra competizione."""
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, Spacer, TableStyle

    from . import pdf_stile as ST
    from .analisi_gioco import _it, _tabella_gruppi

    prof = ctx.profile
    altre = collegate(prof, squadra_id)
    if not altre:
        return []
    altra = altre[0]
    p = prof.set_index("squadra_id")
    ca, cb = p.at[squadra_id, "campionato_id"], p.at[altra, "campionato_id"]
    na, nb = nome_competizione(ca), nome_competizione(cb)
    el = [PageBreak(), Paragraph(e_tra(na, nb), S["h2"]),
          Paragraph(f"Le stesse voci nelle due competizioni della stagione. Ogni valore è confrontato con la "
                    f"media della sua lega: in blu se migliore di almeno il 3%, in rosso se peggiore. "
                    f"Il resto del report riguarda solo {na}.", S["body"]), Spacer(1, 2 * mm)]
    righe, celle = [], []
    for i, r in enumerate(confronto(prof, squadra_id, altra)):
        d = r["decimali"]
        righe.append([r["voce"], _it(r["a"], d), _it(r["media_a"], d), _it(r["b"], d), _it(r["media_b"], d)])
        for col, v, m in ((1, r["a"], r["media_a"]), (3, r["b"], r["media_b"])):
            if r["meglio_alto"] is None or v is None or not m or abs(v - m) / abs(m) < 0.03:
                continue
            meglio = (v > m) == r["meglio_alto"]
            celle.append(("TEXTCOLOR", (col, i + 2), (col, i + 2), ST.BLU if meglio else ST.ROSSO))
    larg = [W - 4 * 26 * mm] + [26 * mm] * 4
    t = _tabella_gruppi([("", 1), (na, 2), (nb, 2)], ["Voce", "Squadra", "Media lega", "Squadra", "Media lega"],
                        righe, larg)
    if celle:
        t.setStyle(TableStyle(celle))
    el += [t, Spacer(1, 4 * mm), Paragraph("Chi gioca di più in ognuna", S["h2"]),
           Paragraph("Partite, minuti e punti a partita in ogni competizione. «–» se il giocatore non ha giocato "
                     "in quella competizione.", S["body"])]
    m = minuti(ctx.players, squadra_id, altra)
    rows = [[g.giocatore, _it(g.partite_a, 0), _it(g.minuti_pg_a, 1), _it(g.punti_pg_a, 1),
             _it(g.partite_b, 0), _it(g.minuti_pg_b, 1), _it(g.punti_pg_b, 1)] for g in m.itertuples()]
    el.append(_tabella_gruppi([("", 1), (na, 3), (nb, 3)],
                              ["Giocatore", "Partite", "Minuti", "Punti", "Partite", "Minuti", "Punti"],
                              rows, [W - 6 * 20 * mm] + [20 * mm] * 6))
    return el
