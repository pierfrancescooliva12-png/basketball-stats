"""Analisi del gioco di una squadra, dalle partite della stagione (idee degli staff di Agrigento,
Piombino e di Pietro):

- ff_matrice(): i Four Factors in una tabella vinte/perse × casa/trasferta;
- ritmo_partite(): il ritmo di ogni partita rispetto al ritmo medio della squadra e dell'avversaria
  (chi lo ha imposto) e la sua variabilità;
- azioni(): le azioni ricostruite dalla cronaca, con l'evento che le apre;
- flusso(): punti per azione dopo una palla persa, un recupero, un rimbalzo offensivo, un fallo
  subito… in attacco e in difesa, anche nei finali punto a punto;
- parziali(): i parziali da almeno 8-0 fatti e subiti, come iniziano e cosa succede durante;
- quando_segna(): come va la squadra quando un giocatore segna tanto o poco;
- coppie_ruolo(): le coppie di esterni/ali e di lunghi in campo insieme;
- chi_serve_chi(): la matrice degli assist tra i giocatori.

Sono statistiche descrittive (stime dalla cronaca dove indicato): nessuna indicazione tattica.
"""

import pandas as pd

from . import analysis as A

# ------------------------------------------------------------------ Four Factors in matrice

VOCI_FF = [("efg_pct", "Tiro dal campo % (triple pesate)", 1), ("tov_pct", "Palle perse %", 1),
           ("orb_pct", "Rimbalzi offensivi %", 1), ("ft_rate", "Liberi segnati per tiro", 2),
           ("opp_efg_pct", "Tiro concesso %", 1), ("opp_tov_pct", "Palle perse forzate %", 1),
           ("drb_pct", "Rimbalzi difensivi %", 1), ("opp_ft_rate", "Liberi concessi per tiro", 2)]
GRUPPI_FF = [("Vinte in casa", 1, 1), ("Vinte in trasferta", 1, 0), ("Perse in casa", 0, 1),
             ("Perse in trasferta", 0, 0)]


def ff_matrice(bs: pd.DataFrame, sid: int) -> pd.DataFrame:
    """Una riga per voce (partite, net rating, ritmo e gli otto Four Factors), una colonna per
    gruppo (vinte/perse × casa/trasferta) più la stagione. Valori calcolati sulle somme delle
    partite con box score completo; NaN dove il gruppo non ha partite."""
    g = bs[(bs["squadra_id"] == sid) & bs["affidabile"]]
    if g.empty:
        return pd.DataFrame()
    colonne = {}
    for nome, vinta, casa in GRUPPI_FF + [("Stagione", None, None)]:
        x = g if vinta is None else g[(g["vinta"].astype(int) == vinta) & (g["casa"].astype(int) == casa)]
        if x.empty:
            colonne[nome] = {"partite": 0}
            continue
        r = A.team_ratings(x.sum(numeric_only=True).to_frame().T).iloc[0]
        colonne[nome] = {"partite": len(x), "net_rtg": r["net_rtg"], "pace": r["pace"],
                         **{c: r[c] for c, _, _ in VOCI_FF}}
    righe = [("partite", "Partite", 0), ("net_rtg", "Net rating", 1), ("pace", "Ritmo (possessi per 40')", 1)] + VOCI_FF
    out = pd.DataFrame([{"voce": lab, "colonna": c, "decimali": d,
                         **{k: v.get(c) for k, v in colonne.items()}} for c, lab, d in righe])
    return out


# ------------------------------------------------------------------ ritmo imposto o subito

SOGLIA_RITMO = 1.5      # possessi: sotto questa differenza tra i due ritmi medi non si dice chi lo ha imposto


def ritmo_partite(bs: pd.DataFrame, sid: int) -> tuple[pd.DataFrame, dict]:
    """(una riga per partita, riepilogo). Per partita: avversaria, ritmo della partita, ritmo medio
    stagionale della squadra e dell'avversaria (escluse le partite tra le due) e a quale dei due si è
    avvicinata la partita. Riepilogo: partite imposte/subite, ritmo medio, deviazione standard,
    ritmo nelle vinte e nelle perse."""
    b = bs[bs["affidabile"] & bs["pace_partita"].notna()]
    g = b[b["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if g.empty:
        return pd.DataFrame(), {}
    tot = b.groupby("squadra_id").agg(somma=("pace_partita", "sum"), n=("pace_partita", "size"))
    righe = []
    for x in g.itertuples():
        def media_senza(squadra, pace=x.pace_partita):
            t = tot.loc[squadra] if squadra in tot.index else None
            if t is None or t["n"] <= 1:
                return None
            return float((t["somma"] - pace) / (t["n"] - 1))
        noi, loro = media_senza(sid), media_senza(x.avversario_id)
        esito = None
        if noi is not None and loro is not None and abs(noi - loro) >= SOGLIA_RITMO:
            esito = "imposto" if abs(x.pace_partita - noi) < abs(x.pace_partita - loro) else "subito"
        righe.append({"partita_id": x.partita_id, "data": x.data, "giornata": x.giornata, "avversario": x.avversario,
                      "casa": bool(x.casa), "vinta": bool(x.vinta), "ritmo": float(x.pace_partita),
                      "media_squadra": noi, "media_avversaria": loro, "esito": esito,
                      "margine": int(x.punti - x.punti_subiti), "punti": int(x.punti),
                      "punti_subiti": int(x.punti_subiti)})
    d = pd.DataFrame(righe)
    r = {"partite": len(d), "imposto": int((d["esito"] == "imposto").sum()),
         "subito": int((d["esito"] == "subito").sum()), "media": float(d["ritmo"].mean()),
         "dev": float(d["ritmo"].std()) if len(d) > 1 else 0.0,
         "min": float(d["ritmo"].min()), "max": float(d["ritmo"].max()),
         "vinte": float(d[d["vinta"]]["ritmo"].mean()) if d["vinta"].any() else None,
         "perse": float(d[~d["vinta"]]["ritmo"].mean()) if (~d["vinta"]).any() else None,
         "dev_lega": float(b.groupby("squadra_id")["pace_partita"].std().mean())}
    return d, r


# ------------------------------------------------------------------ azioni dalla cronaca

ORIGINI = {"recupero": "Dopo un recupero", "persa_avv": "Dopo una palla persa avversaria senza recupero",
           "rimbalzo_off": "Dopo un rimbalzo offensivo", "rimbalzo_dif": "Dopo un rimbalzo difensivo",
           "canestro_subito": "Dopo un canestro subito (rimessa)", "inizio_periodo": "Inizio del periodo",
           "altro": "Altre (cronaca incompleta)"}
TIRI = {"tiro2_fatto", "tiro2_sbagliato", "tiro3_fatto", "tiro3_sbagliato"}


def azioni(ev: pd.DataFrame) -> pd.DataFrame:
    """Le azioni di ogni partita ricostruite dalla cronaca: una riga per azione con squadra in attacco,
    evento che la apre (origine), punti, se contiene un fallo subito, se è nel finale punto a punto
    (ultimi 5' con scarto entro 5), istante e periodo. Un rimbalzo offensivo apre un'azione nuova
    (la seconda occasione), come nelle statistiche dei punti da seconda occasione."""
    cols = ["campionato_id", "partita_id", "squadra_id", "avversario_id", "origine", "punti", "fallo",
            "clutch", "periodo", "inizio", "perse", "tiri_sbagliati"]
    if ev is None or ev.empty:
        return pd.DataFrame(columns=cols)
    righe = []
    for pid, g in ev.groupby("partita_id", sort=False):
        squadre = [s for s in pd.unique(g[["squadra_id", "avversario_id"]].to_numpy().ravel()) if pd.notna(s)][:2]
        if len(squadre) < 2:
            continue
        altra = {squadre[0]: squadre[1], squadre[1]: squadre[0]}
        camp = g["campionato_id"].iloc[0]
        cur, periodo = None, None

        def apri(sq, origine, e, camp=camp, pid=pid, altra=altra):
            nonlocal cur
            if cur is not None and cur["giocate"]:          # le azioni senza tiri, liberi o perse non contano
                righe.append(cur)
            cur = {"campionato_id": camp, "partita_id": pid, "squadra_id": sq, "avversario_id": altra[sq],
                   "origine": origine, "punti": 0, "fallo": False, "clutch": bool(getattr(e, "clutch", False)),
                   "periodo": int(e.periodo), "inizio": int(e.secondi or 0), "perse": 0, "tiri_sbagliati": 0,
                   "giocate": 0}
        for e in g.itertuples():
            sq = e.squadra_id
            if sq not in altra:
                continue
            t = int(e.secondi or 0)
            if e.periodo != periodo:
                periodo = e.periodo
                apri(sq, "inizio_periodo", e)
                cur["squadra_id"], cur["avversario_id"] = None, None
            tipo = e.tipo
            if cur["squadra_id"] is None and tipo in TIRI | {"persa", "tl_fatto", "tl_sbagliato", "rimb_off"}:
                cur["squadra_id"], cur["avversario_id"] = sq, altra[sq]
            giocata = tipo in TIRI or tipo in ("tl_fatto", "tl_sbagliato", "persa")
            if cur["squadra_id"] == sq and giocata:
                cur["giocate"] += 1
                giocata = False                                 # già contata
            if tipo == "rimb_dif":
                apri(sq, "rimbalzo_dif", e)
            elif tipo == "recupero":
                if cur["squadra_id"] == sq and cur["origine"] == "persa_avv" and cur["inizio"] == t:
                    cur["origine"] = "recupero"
                else:
                    apri(sq, "recupero", e)
            elif tipo == "persa":
                if cur["squadra_id"] == sq:
                    cur["perse"] += 1
                    apri(altra[sq], "persa_avv", e)
                elif not (cur["squadra_id"] == altra[sq] and cur["origine"] == "recupero" and cur["inizio"] == t):
                    apri(altra[sq], "persa_avv", e)            # (il recupero registrato prima della persa)
            elif tipo == "rimb_off":
                apri(sq, "rimbalzo_off", e)
            elif tipo == "fallo" and cur["squadra_id"] == altra[sq]:
                cur["fallo"] = True                            # fallo della difesa sull'azione
            elif tipo in ("tiro2_sbagliato", "tiro3_sbagliato") and cur["squadra_id"] == sq:
                cur["tiri_sbagliati"] += 1
            if e.punti and e.punti > 0:
                if cur["squadra_id"] != sq:
                    # liberi dopo un canestro (and-one) o cronaca senza il cambio di possesso
                    ultimo = righe[-1] if righe else None
                    if cur["punti"] == 0 and cur["inizio"] == t and ultimo and ultimo["squadra_id"] == sq \
                            and ultimo["partita_id"] == pid:
                        cur = righe.pop()
                    else:
                        apri(sq, "altro", e)
                cur["punti"] += int(e.punti)
                cur["giocate"] += 1 if giocata else 0
                apri(altra[sq], "canestro_subito", e)
        if cur is not None and cur["giocate"]:
            righe.append(cur)
            cur = None
    d = pd.DataFrame(righe)
    if d.empty:
        return pd.DataFrame(columns=cols)
    return d[d["squadra_id"].notna()][cols].reset_index(drop=True)


def _ppp(x: pd.DataFrame) -> tuple[float | None, int]:
    return (float(x["punti"].mean()) if len(x) else None), len(x)


def flusso(az: pd.DataFrame, sid: int) -> pd.DataFrame:
    """Per ogni evento che apre un'azione: azioni a partita e punti per azione della squadra (in
    attacco) e dell'avversaria (concessi), nella stagione e nei finali punto a punto, con la media
    del campionato. Più due righe: le azioni con un fallo subito e tutte le azioni."""
    if az is None or az.empty:
        return pd.DataFrame()
    mine = az[az["partita_id"].isin(az[az["squadra_id"] == sid]["partita_id"])]
    if mine.empty:
        return pd.DataFrame()
    camp = mine["campionato_id"].iloc[0]
    lega = az[az["campionato_id"] == camp]
    partite = max(mine["partita_id"].nunique(), 1)
    att, dif = mine[mine["squadra_id"] == sid], mine[mine["squadra_id"] != sid]
    out = []
    filtri = [(k, ORIGINI[k], lambda x, k=k: x["origine"] == k) for k in
              ("recupero", "persa_avv", "rimbalzo_off", "rimbalzo_dif", "canestro_subito")]
    filtri += [("fallo", "Azioni con un fallo subito", lambda x: x["fallo"]),
               ("tutte", "Tutte le azioni", lambda x: x["punti"] >= 0)]
    for k, nome, f in filtri:
        a, d, lg = att[f(att)], dif[f(dif)], lega[f(lega)]
        pa, na = _ppp(a)
        pd_, nd = _ppp(d)
        pl, _ = _ppp(lg)
        ca, nca = _ppp(a[a["clutch"]])
        cd, ncd = _ppp(d[d["clutch"]])
        out.append({"chiave": k, "voce": nome, "azioni_pg": na / partite, "ppp": pa, "azioni_conc_pg": nd / partite,
                    "ppp_conc": pd_, "ppp_lega": pl, "clutch_n": nca, "clutch_ppp": ca, "clutch_conc_n": ncd,
                    "clutch_conc_ppp": cd})
    return pd.DataFrame(out)


# ------------------------------------------------------------------ parziali

SOGLIA_PARZIALE = 8


def parziali(ev: pd.DataFrame, az: pd.DataFrame, sid: int, soglia: int = SOGLIA_PARZIALE) -> dict:
    """I parziali da almeno `soglia` punti a zero fatti e subiti da sid: quanti a partita, punti medi,
    in che quarto iniziano, da quale azione nasce il primo canestro, i punti da palle perse e cosa fa
    la squadra che lo subisce durante il parziale (palle perse, tiri sbagliati, timeout)."""
    if ev is None or ev.empty:
        return {}
    pids = set(ev[ev["squadra_id"] == sid]["partita_id"])
    if not pids:
        return {}
    e_all = ev[ev["partita_id"].isin(pids)]
    a_all = az[az["partita_id"].isin(pids)] if az is not None and not az.empty else pd.DataFrame()
    runs = []
    for pid, g in e_all.groupby("partita_id", sort=False):
        punti = g[g["punti"] > 0]
        chi, tot, t0, t_prima, prima = None, 0, None, 0, None
        seq = list(punti.itertuples())
        for i, e in enumerate(seq + [None]):
            if e is None or e.squadra_id != chi:
                if chi is not None and tot >= soglia:
                    runs.append({"partita_id": pid, "squadra_id": chi, "punti": tot, "da": t_prima,
                                 "inizio": t0, "fine": seq[i - 1].secondi, "periodo": int(prima.periodo)})
                if e is None:
                    break
                t_prima = seq[i - 1].secondi if i > 0 else 0       # ultimo canestro dell'altra squadra
                chi, tot, t0, prima = e.squadra_id, 0, e.secondi, e
            tot += int(e.punti)
    if not runs:
        return {"partite": len(pids), "fatti": [], "subiti": []}
    r = pd.DataFrame(runs)
    out = {"partite": len(pids)}
    for lato, mask in (("fatti", r["squadra_id"] == sid), ("subiti", r["squadra_id"] != sid)):
        x = r[mask]
        righe = []
        for run in x.itertuples():
            g = e_all[(e_all["partita_id"] == run.partita_id) & (e_all["secondi"] > run.da)
                      & (e_all["secondi"] <= run.fine)]
            vittima = g[g["squadra_id"] != run.squadra_id]
            az_run = a_all[(a_all["partita_id"] == run.partita_id) & (a_all["squadra_id"] == run.squadra_id)
                           & (a_all["inizio"] > run.da) & (a_all["inizio"] <= run.fine)] if not a_all.empty \
                else pd.DataFrame()
            prima_az = az_run[az_run["punti"] > 0].head(1) if not az_run.empty else pd.DataFrame()
            righe.append({"punti": run.punti, "periodo": run.periodo,
                          "origine": prima_az["origine"].iloc[0] if not prima_az.empty else None,
                          "punti_da_perse": int(az_run[az_run["origine"].isin(["recupero", "persa_avv"])]["punti"].sum())
                          if not az_run.empty else 0,
                          "perse": int((vittima["tipo"] == "persa").sum()),
                          "tiri_sbagliati": int(vittima["tipo"].isin(["tiro2_sbagliato", "tiro3_sbagliato"]).sum()),
                          "timeout": bool((vittima["tipo"] == "timeout").any())})
        out[lato] = righe
    return out


def parziali_tabella(p: dict) -> list[tuple[str, str, str]]:
    """Le voci dei parziali in parole: (voce, fatti, subiti)."""
    if not p or "fatti" not in p:
        return []
    n = max(p["partite"], 1)

    def it(v, d=1):
        return "–" if v is None else f"{v:.{d}f}".replace(".", ",")

    def col(righe, fn, d=1, pct=False, conta=False):
        if not righe:
            return it(0, d) if conta else "–"
        v = fn(pd.DataFrame(righe))
        return "–" if v is None or pd.isna(v) else (it(v, 0) + "%" if pct else it(v, d))
    voci = [("Parziali a partita", lambda x: len(x) / n, 2, False),
            ("Punti medi del parziale", lambda x: x["punti"].mean(), 1, False),
            ("Iniziano nel 1° tempo (%)", lambda x: 100 * (x["periodo"] <= 2).mean(), 0, True),
            ("Iniziano nel 4° quarto o supplementari (%)", lambda x: 100 * (x["periodo"] >= 4).mean(), 0, True),
            ("Primo canestro dopo una palla persa avversaria (%)",
             lambda x: 100 * x["origine"].isin(["recupero", "persa_avv"]).mean(), 0, True),
            ("Primo canestro dopo un rimbalzo difensivo (%)", lambda x: 100 * (x["origine"] == "rimbalzo_dif").mean(), 0, True),
            ("Primo canestro dopo un rimbalzo offensivo (%)", lambda x: 100 * (x["origine"] == "rimbalzo_off").mean(), 0, True),
            ("Punti da palle perse nel parziale (%)", lambda x: 100 * x["punti_da_perse"].sum() / max(x["punti"].sum(), 1), 0, True),
            ("Palle perse di chi subisce, per parziale", lambda x: x["perse"].mean(), 1, False),
            ("Tiri sbagliati di chi subisce, per parziale", lambda x: x["tiri_sbagliati"].mean(), 1, False),
            ("Timeout di chi subisce durante il parziale (%)", lambda x: 100 * x["timeout"].mean(), 0, True)]
    return [(nome, col(p["fatti"], fn, d, pct, i == 0), col(p["subiti"], fn, d, pct, i == 0))
            for i, (nome, fn, d, pct) in enumerate(voci)]


# ------------------------------------------------------------------ quando segna X

def quando_segna(bg: pd.DataFrame, bs: pd.DataFrame, sid: int, n: int = 6, partite_min: int = 6) -> pd.DataFrame:
    """Per i migliori marcatori: la soglia (punti segnati nella metà delle partite giocate, arrotondati) e
    come va la squadra quando il giocatore arriva almeno alla soglia e quando resta sotto: partite,
    record, margine medio. Più le partite in cui non ha giocato."""
    g = bg[(bg["squadra_id"] == sid)]
    sq = bs[bs["squadra_id"] == sid].set_index("partita_id")
    if g.empty or sq.empty:
        return pd.DataFrame()
    giocate = g[g["minuti"] > 0]
    top = (giocate.groupby(["giocatore_id", "giocatore"])
           .agg(partite=("partita_id", "nunique"), punti=("punti", "mean")).reset_index())
    top = top[top["partite"] >= partite_min].sort_values("punti", ascending=False).head(n)
    righe = []
    for p in top.itertuples():
        mie = giocate[giocate["giocatore_id"] == p.giocatore_id].set_index("partita_id")
        mie = mie[mie.index.isin(sq.index)]
        soglia = int(round(mie["punti"].median()))
        sopra, sotto = mie.index[mie["punti"] >= soglia], mie.index[mie["punti"] < soglia]
        assenti = sq.index.difference(mie.index)

        def lato(idx):
            x = sq.loc[idx]
            if x.empty:
                return 0, "–", None
            v = int(x["vinta"].sum())
            return len(x), f"{v}-{len(x) - v}", float((x["punti"] - x["punti_subiti"]).mean())
        n1, r1, m1 = lato(sopra)
        n2, r2, m2 = lato(sotto)
        n3, r3, m3 = lato(assenti)
        righe.append({"giocatore": p.giocatore, "punti_pg": p.punti, "soglia": soglia,
                      "sopra_n": n1, "sopra_record": r1, "sopra_margine": m1,
                      "sotto_n": n2, "sotto_record": r2, "sotto_margine": m2,
                      "assente_n": n3, "assente_record": r3, "assente_margine": m3,
                      "differenza": None if m1 is None or m2 is None else m1 - m2})
    return pd.DataFrame(righe)


# ------------------------------------------------------------------ coppie e chi serve chi

MINUTI_COPPIA = 30.0


def coppie_ruolo(ctx, sid: int, n: int = 5) -> dict[str, pd.DataFrame]:
    """Le coppie in campo insieme per almeno MINUTI_COPPIA minuti, divise tra esterni e ali (due
    giocatori del perimetro) e lunghi (due lunghi): minuti, punti fatti e subiti, net rating."""
    from . import allenamento as AL
    from . import scheda_giocatori as SG
    from .sviluppo import _gruppi_lega
    cp = AL.coppie(ctx.lineups, sid)
    if cp.empty:
        return {}
    pl = ctx.players[ctx.players["squadra_id"] == sid][["giocatore_id", "giocatore"]].drop_duplicates("giocatore_id")
    pl = pl.assign(gruppo=_gruppi_lega(pl, SG.anagrafica(ctx.conn)).to_numpy())
    gruppo, nomi = dict(zip(pl["giocatore_id"], pl["gruppo"])), dict(zip(pl["giocatore_id"], pl["giocatore"]))
    cp = cp[cp["minuti"] >= MINUTI_COPPIA].copy()
    cp["ga"], cp["gb"] = cp["a"].map(gruppo), cp["b"].map(gruppo)
    cp["coppia"] = [f"{nomi.get(a, a)} · {nomi.get(b, b)}" for a, b in zip(cp["a"], cp["b"])]
    perimetro = cp["ga"].isin(["esterni", "ali"]) & cp["gb"].isin(["esterni", "ali"])
    lunghi = (cp["ga"] == "lunghi") & (cp["gb"] == "lunghi")
    return {"Esterni e ali": cp[perimetro].sort_values("minuti", ascending=False).head(n),
            "Lunghi": cp[lunghi].sort_values("minuti", ascending=False).head(n)}


def chi_serve_chi(assists: pd.DataFrame, bs: pd.DataFrame, sid: int, n: int = 6) -> tuple[pd.DataFrame, float | None]:
    """(matrice assistente × realizzatore dei canestri assistiti tra i giocatori più coinvolti, quota
    degli assist del tabellino che la cronaca collega a un canestro)."""
    if assists is None or assists.empty:
        return pd.DataFrame(), None
    a = assists[assists["squadra_id"] == sid]
    if a.empty:
        return pd.DataFrame(), None
    da = a.groupby("da")["canestri"].sum().sort_values(ascending=False).head(n).index
    ricevono = a.groupby("a")["canestri"].sum().sort_values(ascending=False).head(n).index
    m = (a[a["da"].isin(da) & a["a"].isin(ricevono)]
         .pivot_table(index="da", columns="a", values="canestri", aggfunc="sum", fill_value=0)
         .reindex(index=da, columns=ricevono, fill_value=0))
    box = bs[bs["squadra_id"] == sid]["assist"].sum()
    copertura = float(a["canestri"].sum() / box) if box else None
    return m, copertura


# ------------------------------------------------------------------ sezioni del report di scouting

def _tabella_gruppi(gruppi: list[tuple[str, int]], sotto: list[str], righe: list[list], larghezze: list):
    """Tabella con l'intestazione su due righe: i gruppi [(etichetta, colonne)] sopra e le voci sotto."""
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    from .report_pdf import GRIGIO, INK, _table
    testa = []
    span, c = [], 0
    for lab, n in gruppi:
        testa += [lab] + [""] * (n - 1)
        if n > 1:
            span.append(("SPAN", (c, 0), (c + n - 1, 0)))
        c += n
    t = _table([testa, sotto] + righe, larghezze)
    t.setStyle(TableStyle(span + [("ALIGN", (1, 0), (-1, 0), "CENTER"), ("LINEBELOW", (0, 0), (-1, 0), 0.35, GRIGIO),
                                  ("FONTNAME", (0, 1), (-1, 1), "Sans-Medium"), ("FONTSIZE", (0, 1), (-1, 1), 6.6),
                                  ("TEXTCOLOR", (0, 1), (-1, 1), GRIGIO), ("LINEBELOW", (0, 1), (-1, 1), 0.7, INK),
                                  ("BACKGROUND", (0, 1), (-1, 1), colors.white),
                                  ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _it(v, d=1, segno=False) -> str:
    if v is None or pd.isna(v):
        return "–"
    s = f"{v:+.{d}f}" if segno else f"{v:.{d}f}"
    return s.replace(".", ",")


def pdf_partita(ctx, sid: int, S, W, nome: str) -> list:
    """Le sezioni dell'analisi della partita per il report di scouting: Four Factors in matrice, ritmo
    imposto o subito, punti per azione dopo ogni evento, parziali e rotazione minuto per minuto."""
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, TableStyle

    from . import grafici_pdf as GR
    from .nomi import nome_breve
    from .report_pdf import GRIGIO, _table
    el = []
    # Four Factors in matrice
    m = ff_matrice(ctx.bs, sid)
    if not m.empty:
        gruppi = [g for g, _, _ in GRUPPI_FF] + ["Stagione"]
        rows = [["Voce"] + [g.replace(" in ", "\n") for g in gruppi]]
        for x in m.itertuples():
            rows.append([x.voce] + [_it(m.loc[x.Index, g], x.decimali, segno=x.colonna == "net_rtg")
                                    for g in gruppi])
        t = _table(rows, [W - 5 * 24 * mm] + [24 * mm] * 5)
        t.setStyle(TableStyle([("FONTNAME", (0, 1), (-1, 1), "Sans-Semi"), ("TEXTCOLOR", (5, 1), (5, -1), GRIGIO),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        el += [KeepTogether([Paragraph("Four Factors · vinte e perse, in casa e in trasferta", S["h2"]), t,
                             Paragraph("Valori calcolati sulle somme delle partite di ogni gruppo (box score "
                                       "completo). Con poche partite in un gruppo il valore è indicativo.", S["small"])])]
    # ritmo imposto o subito
    d, r = ritmo_partite(ctx.bs, sid)
    if not d.empty:
        # senza ritmo abituale dell'avversaria (una sola partita in archivio, squadra ospite): solo il punto
        righe = [(f"G{int(x.giornata)} {nome_breve(x.avversario)[:8]}", x.ritmo,
                  None if pd.isna(x.media_avversaria) else x.media_avversaria,
                  f"{'V' if x.vinta else 'P'} {x.punti}-{x.punti_subiti}", bool(x.vinta))
                 for x in d.tail(16).itertuples()]
        media_sq = float(d["media_squadra"].dropna().iloc[-1]) if d["media_squadra"].notna().any() else r["media"]
        testo = (f"Ritmo medio {_it(r['media'])} possessi per 40', da {_it(r['min'])} a {_it(r['max'])}; deviazione "
                 f"standard {_it(r['dev'])} (media delle squadre del campionato {_it(r['dev_lega'])}). Nelle vinte "
                 f"{_it(r['vinte'])}, nelle perse {_it(r['perse'])}. Partite in cui il ritmo è stato più vicino al "
                 f"loro abituale: {r['imposto']}; più vicino a quello dell'avversaria: {r['subito']}; "
                 f"{r['partite'] - r['imposto'] - r['subito']} con ritmi abituali troppo simili per dirlo.")
        el += [KeepTogether([Paragraph("Il ritmo partita per partita · imposto o subito", S["h2"]),
                             Paragraph(testo, S["body"]), Spacer(1, 4), GR.ritmo_partite(righe, media_sq, W, nome),
                             Paragraph("Ritmo abituale: media stagionale, escluse le partite tra le due squadre. "
                                       f"Imposto o subito solo quando i due ritmi abituali differiscono di almeno "
                                       f"{_it(SOGLIA_RITMO)} possessi. Sotto ogni partita il risultato: V vinta, P persa.",
                                       S["small"])])]
    # dopo cosa: punti per azione
    az = ctx.azioni
    f = flusso(az, sid)
    if not f.empty:
        rows = [[x.voce.replace(" avversaria senza recupero", " senza recupero"), _it(x.azioni_pg), _it(x.ppp, 2),
                 _it(x.azioni_conc_pg), _it(x.ppp_conc, 2), _it(x.ppp_lega, 2),
                 f"{_it(x.clutch_ppp, 2)} ({x.clutch_n})", f"{_it(x.clutch_conc_ppp, 2)} ({x.clutch_conc_n})"]
                for x in f.itertuples()]
        t = _tabella_gruppi([("", 1), (f"{nome} in attacco", 2), ("Le avversarie", 2), ("Campionato", 1),
                             ("Finale punto a punto", 2)],
                            ["Come nasce l'azione", "a partita", "punti/azione", "a partita", "punti/azione",
                             "punti/azione", nome, "avversarie"], rows, [W - 7 * 19 * mm] + [19 * mm] * 7)
        n = len(rows) + 1
        t.setStyle(TableStyle([("FONTNAME", (2, 2), (2, -1), "Sans-Semi"), ("FONTNAME", (4, 2), (4, -1), "Sans-Semi"),
                               ("TEXTCOLOR", (5, 2), (5, -1), GRIGIO), ("FONTNAME", (0, n), (-1, n), "Sans-Semi")]))
        el += [KeepTogether([Paragraph("Dopo cosa · punti per azione in base a come nasce l'azione", S["h2"]), t,
                             Paragraph("Azioni ricostruite dalla cronaca (stima): un rimbalzo offensivo apre un'azione "
                                       "nuova. Le avversarie: le loro azioni contro questa squadra (la sua difesa). "
                                       "Finale: ultimi 5' con scarto entro 5, tra parentesi quante azioni. Azioni con un "
                                       "fallo subito: quelle in cui la difesa ha fatto fallo, liberi compresi.",
                                       S["small"])])]
    # parziali
    p = parziali(ctx.ev, az, sid)
    voci = parziali_tabella(p)
    if voci:
        rows = [["Parziali da almeno 8-0", "Fatti", "Subiti"]] + [list(v) for v in voci]
        t = _table(rows, [W - 2 * 30 * mm, 30 * mm, 30 * mm])
        t.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        el += [KeepTogether([Paragraph("I parziali · come nascono e cosa succede durante", S["h2"]), t,
                             Paragraph("Parziale: punti consecutivi di una sola squadra, dall'ultimo canestro "
                                       "dell'altra. Primo canestro: l'azione da cui nasce il primo canestro del "
                                       "parziale. Chi subisce: la squadra che non segna durante il parziale.",
                                       S["small"])])]
    # rotazione
    rot = ctx.rotazioni
    g, gi = rot.get("griglia", pd.DataFrame()), rot.get("giocatori", pd.DataFrame())
    if not g.empty and not gi.empty and sid in set(gi["squadra_id"]):
        gi = gi[gi["squadra_id"] == sid].sort_values("secondi", ascending=False)
        gi = gi[gi["minuti_pg"] * gi["partite_giocate"] >= 20].head(11)
        g = g[g["squadra_id"] == sid]
        z = (g.pivot_table(index="giocatore_id", columns="minuto", values="quota", fill_value=0)
             .reindex(index=list(gi["giocatore_id"]), columns=range(40), fill_value=0))
        righe = [(ctx.nomi_giocatori.get(i, i), list(z.loc[i])) for i in z.index]
        n_part = int(rot["squadre"].set_index("squadra_id").loc[sid, "partite"]) \
            if sid in set(rot["squadre"]["squadra_id"]) else None
        el += [KeepTogether([Paragraph("La rotazione · minuto per minuto", S["h2"]), GR.rotazione(righe, W),
                             Paragraph("Per ogni giocatore e minuto della partita: in quante partite era in campo"
                                       + (f" (su {n_part} con i quintetti verificati)" if n_part else "")
                                       + ". Le linee separano i quarti.", S["small"])])]
    return el


def pdf_quando_segna(ctx, sid: int, S, W) -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph

    q = quando_segna(ctx.bg, ctx.bs, sid)
    if q.empty:
        return []
    rows = [[x.giocatore, _it(x.punti_pg), str(x.soglia), f"{x.sopra_record} ({x.sopra_n})",
             _it(x.sopra_margine, 1, True), f"{x.sotto_record} ({x.sotto_n})", _it(x.sotto_margine, 1, True),
             f"{x.assente_record} ({x.assente_n})" if x.assente_n else "–", _it(x.assente_margine, 1, True)]
            for x in q.itertuples()]
    t = _tabella_gruppi([("", 3), ("Almeno la soglia", 2), ("Sotto la soglia", 2), ("Senza di lui", 2)],
                        ["Giocatore", "Punti a partita", "Soglia", "record", "margine", "record", "margine", "record",
                         "margine"], rows, [W - 8 * 17 * mm] + [17 * mm] * 8)
    return [KeepTogether([Paragraph("Quando segnano tanto o poco · record e margine della squadra", S["h2"]), t,
                          Paragraph("Soglia: i punti che il giocatore raggiunge in metà delle partite giocate. Record "
                                    "(vittorie-sconfitte) e margine medio della squadra nelle partite in cui arriva "
                                    "almeno alla soglia, in quelle in cui resta sotto e in quelle in cui non ha "
                                    "giocato; tra parentesi quante partite.", S["small"])])]


def pdf_coppie(ctx, sid: int, S, W) -> list:
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Table, TableStyle

    from .report_pdf import _table
    el = []
    cp = coppie_ruolo(ctx, sid)
    blocchi = []
    for titolo, d in cp.items():
        if d.empty:
            continue
        rows = [[titolo, "Min", "Fatti-subiti", "Net"]]
        rows += [[x.coppia, _it(x.minuti, 0), f"{int(x.pf)}-{int(x.ps)}", _it(x.net_rtg, 1, True)]
                 for x in d.itertuples()]
        blocchi.append(_table(rows, [W / 2 - 3 * mm - 46 * mm, 12 * mm, 20 * mm, 14 * mm]))
    if blocchi:
        t = Table([blocchi + [""] * (2 - len(blocchi))], colWidths=[W / 2, W / 2])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        el += [KeepTogether([Paragraph("Le coppie · esterni e ali, lunghi", S["h2"]), t,
                             Paragraph(f"Coppie in campo insieme per almeno {_it(MINUTI_COPPIA, 0)} minuti, dalle "
                                       "partite con i quintetti verificati. Net: punti fatti meno subiti ogni 100 "
                                       "possessi con i due in campo. Ruolo da ruolo dichiarato o altezza.",
                                       S["small"])])]
    m, cov = chi_serve_chi(ctx.assists, ctx.bs, sid)
    if not m.empty:
        def corto(n):
            p = str(n).split()
            return p[-1] if p else str(n)
        rows = [["Passa \\ segna"] + [corto(c) for c in m.columns]]
        mx = max(int(m.to_numpy().max()), 1)
        stile = []
        for i, (da, r) in enumerate(m.iterrows(), start=1):
            rows.append([str(da)] + [str(int(v)) if v else "·" for v in r])
            for j, v in enumerate(r, start=1):
                if v:
                    q = 0.15 + 0.6 * v / mx
                    stile.append(("BACKGROUND", (j, i), (j, i), colors.Color(0.17, 0.47, 0.84, alpha=q)))
        t = _table(rows, [44 * mm] + [(W - 44 * mm) / len(m.columns)] * len(m.columns), zebra=False)
        t.setStyle(TableStyle(stile + [("ALIGN", (1, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 2.5)]))
        el += [KeepTogether([Paragraph("Chi serve chi · canestri assistiti", S["h2"]), t,
                             Paragraph("Righe: chi fa l'assist; colonne: chi segna. I giocatori più coinvolti; più il "
                                       "blu è pieno, più canestri." + (f" La cronaca collega a un canestro il "
                                                                      f"{_it(100 * cov, 0)}% degli assist del "
                                                                      "tabellino." if cov else ""), S["small"])])]
    return el
