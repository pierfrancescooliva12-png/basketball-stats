"""Visione di squadra per la prima pagina del report prepartita: record e posizione, le statistiche a cui
prestare attenzione sul loro attacco e sulla loro difesa, ritmo e saldo. Solo dati, posizioni in campionato e
medie: nessun giudizio e nessuna indicazione su come giocare."""

import re

_TAG = re.compile(r"<[^>]+>")


def _gruppo(consigli: dict, prefisso: str) -> list[str]:
    for k, v in consigli.items():
        if k.startswith(prefisso):
            return [_TAG.sub("", x) for x in v]
    return []


def azione(consiglio: str) -> str:
    """Dall'indicazione "Situazione (dato): punto di attenzione. Pericolosi: ..." tiene il punto
    di attenzione (o, se non c'è, la situazione)."""
    x = re.sub(r"^\w[\w ]*· ", "", consiglio).split(". Pericolosi")[0]
    m = re.search(r"\):\s*(.+)$", x)
    x = (m.group(1) if m else x).strip().rstrip(".")
    return x[:1].upper() + x[1:]


def squadra(ctx, sid: int, mia: int | None = None, report=None) -> dict:
    """{sintesi, dove, in_difesa, in_attacco, ritmo, da_ricordare, attenzione}: dove = spaccato.dove_spiccano."""
    from . import scouting
    r = report or scouting.build_report(ctx.conn, sid, ctx.stagione)
    prof = ctx.profile.set_index("squadra_id")
    camp = prof.loc[sid, "campionato_id"]
    lega = ctx.profile[ctx.profile["campionato_id"] == camp]
    if mia is not None and (mia == sid or mia not in set(lega["squadra_id"])):
        mia = None
    from . import attenzione as AT
    from . import nazionale as NZ
    naz = NZ.ranghi_ctx(ctx, sid)                    # leghe a conference: anche la posizione su tutta la lega
    voci = AT.squadra(r.profilo, naz)
    f = prof.loc[sid]
    chi = f"{r.squadra}: {r.record}" + (f", {r.posizione}° posto" if r.posizione else "") + " · " + \
        f"{f['punti_pg']:.1f} punti fatti e {f['punti_subiti_pg']:.1f} subiti a partita".replace(".", ",")
    if ctx.clutch_teams is not None and not ctx.clutch_teams.empty and sid in set(ctx.clutch_teams["squadra_id"]):
        c = ctx.clutch_teams.set_index("squadra_id").loc[sid]
        voci["ritmo"].append(f"Finali punto a punto (ultimi 5' con scarto entro 5): {c['record_clutch']} in "
                             f"{int(c['partite_clutch'])} partite")
    partite = int(prof.loc[sid, "partite"])
    from . import spaccato as SP
    try:
        from . import momenti_lega as ML
        bs = ctx.bs_confronto
        dove = SP.dove_spiccano(bs, ctx.bg, ctx.ev, ctx.stints, sid, nomi=ctx.nomi_giocatori,
                                lega_momenti=ML.tabella(ctx), naz=NZ.sul_campione(SP.riepilogo(bs, None), sid))
    except Exception:
        dove = []
    return {"riga": prof.loc[sid].to_dict(), "naz": naz, "sintesi": chi + ".", "dove": dove, "in_difesa": voci["attacco"][:5],
            "in_attacco": voci["difesa"][:5], "ritmo": voci["ritmo"][:4], "da_ricordare": [],
            "attenzione": "Inizio stagione: valori su poche partite, da confermare." if partite < 6 else ""}


VOCI_SEMAFORO = [("Offensive rating", "Offensive rating (ORtg)", "punti ogni 100 possessi"),
                 ("Defensive rating", "Defensive rating (DRtg)", "punti subiti ogni 100 possessi"),
                 ("eFG%", "eFG%", "% al tiro, triple pesate"),
                 ("3P%", "3P%", "percentuale da 3"),
                 ("TOV%", "TOV%", "a partita"),
                 ("OREB%", "OREB%", "a partita"),
                 ("DREB%", "DREB%", "a partita"),
                 ("Pace", "Pace (possessi/40')", "possessi per 40'")]

# Valore mostrato da allenatore (a partita) al posto della percentuale; la posizione in
# campionato resta quella della voce avanzata, che tiene conto del numero di possessi.
A_PARTITA = {"TOV%": lambda f: f.get("perse_pg"),
             "OREB%": lambda f: f.get("rimb_off_pg"),
             "DREB%": lambda f: f.get("rimb_dif_pg"),
             "eFG%": lambda f: 100 * (f["t2m_pg"] + f["t3m_pg"]) / (f["t2a_pg"] + f["t3a_pg"])
             if f.get("t2a_pg") else None}


def semaforo(profilo, squadra=None, naz=None) -> list[dict]:
    """Otto voci chiave con il valore e la posizione in campionato (senza giudizio). Con squadra
    (riga del profilo) per palle perse e rimbalzi c'è anche il numero a partita. Con naz
    (nazionale.ranghi) anche la posizione su tutta la lega ("naz": «226° su 365 in NCAA MBB»)."""
    pr = profilo.set_index("Metrica")
    out = []
    for etichetta, metrica, spiega in VOCI_SEMAFORO:
        if metrica not in pr.index:
            continue
        x = pr.loc[metrica]
        try:
            pos, n = (int(v) for v in str(x["Posizione"]).split("/"))
        except ValueError:
            continue
        giudizio, tipo = "", "neutro"          # solo la posizione: nessun giudizio
        valore = x["Valore"]
        if squadra is not None and metrica in A_PARTITA and metrica != "eFG%":
            try:
                v = A_PARTITA[metrica](squadra)
                if v is not None and v == v:
                    spiega = f"% · {v:.1f} a partita".replace(".", ",")
            except (KeyError, ZeroDivisionError, TypeError):
                pass
        from .nazionale import testo
        out.append({"etichetta": etichetta, "valore": valore, "posizione": pos, "squadre": n,
                    "giudizio": giudizio, "tipo": tipo, "spiega": spiega,
                    "naz": testo(naz, metrica, "metriche")})
    return out
