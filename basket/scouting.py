"""Report di scouting su una squadra avversaria.

    python -m basket.scouting "Forlì"          # scrive reports/scouting_<squadra>.md
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field

import pandas as pd

from . import analysis as A
from . import config, db
from . import numeri as N

# metrica -> (etichetta, True se "più alto è meglio")
FACTORS = {
    "ortg": ("Offensive rating (ORtg)", True),
    "drtg": ("Defensive rating (DRtg)", False),
    "net_rtg": ("Net rating", True),
    "pace": ("Pace (possessi/40')", None),
    "efg_pct": ("eFG%", True),
    "tov_pct": ("TOV%", False),
    "orb_pct": ("OREB%", True),
    "ft_rate": ("FT rate", True),
    "opp_efg_pct": ("Opp. eFG%", False),
    "opp_tov_pct": ("Opp. TOV%", True),
    "drb_pct": ("DREB%", True),
    "opp_ft_rate": ("Opp. FT rate", False),
    "t3_pct": ("3P%", True),
    "quota_tiri_3": ("3PA rate (% tiri da 3)", None),
    "ast_ratio": ("AST ratio", True),
}


@dataclass
class ScoutingReport:
    squadra: str
    campionato: str
    record: str
    posizione: int | None
    profilo: pd.DataFrame
    giocatori: pd.DataFrame
    ultime: pd.DataFrame
    casa_trasferta: pd.DataFrame
    periodi: pd.DataFrame
    punti_forza: list[str] = field(default_factory=list)
    punti_deboli: list[str] = field(default_factory=list)
    prossima: str | None = None


def build_report(conn, squadra_id: int, stagione: str = config.STAGIONE) -> ScoutingReport:
    bs = A.load_box_squadra(conn, stagione)
    bg = A.load_box_giocatore(conn, stagione)
    team_rows = bs[bs["squadra_id"] == squadra_id]
    if team_rows.empty:
        raise ValueError("Nessuna partita giocata per questa squadra")
    camp = team_rows["campionato_id"].iloc[0]
    bs_c = bs[bs["campionato_id"] == camp]

    aggiunta = db.squadra_aggiunta(conn)
    confronto = bs_c
    if aggiunta and aggiunta[0] == squadra_id:        # di un'altra conference (NCAA): medie e posizioni nella sua
        from . import nazionale
        sua = conn.execute("SELECT campionato_id FROM main.iscritte WHERE squadra_id = ? AND stagione = ?",
                           (squadra_id, stagione)).fetchone()
        tutte = nazionale.tabellini(conn, bs, stagione, (squadra_id, sua[0])) if sua else None
        if tutte is not None:
            confronto = tutte[tutte["campionato_id"] == sua[0]]
    tot = A.team_summary(confronto)
    me = tot[tot["squadra_id"] == squadra_id].iloc[0]
    profilo, forza, deboli = profilo_squadra(tot, squadra_id)
    giocatori = tabella_giocatori(bg, bs, squadra_id)

    last = A.team_ratings(team_rows.tail(5).copy())
    ultime = pd.DataFrame({
        "Data": last["data"], "G.": last["giornata"],
        "Avversario": last["avversario"],
        "Dove": last["casa"].map({1: "Casa", 0: "Trasferta"}),
        "Risultato": [f"{'V' if v else 'P'} {p}-{s}" for v, p, s in
                      zip(last["vinta"], last["punti"], last["punti_subiti"])],
        "ORtg": last["ortg"].where(last["affidabile"]),
        "DRtg": last["drtg"].where(last["affidabile"]),
        "eFG%": last["efg_pct"].where(last["affidabile"]),
        "Note": last["affidabile"].map({True: "", False: "box score incompleto"}),
    }).iloc[::-1]

    split = A.team_summary(team_rows, by=["casa"])
    casa_trasferta = pd.DataFrame({
        "Dove": split["casa"].map({1: "Casa", 0: "Trasferta"}),
        "Partite": split["partite"],
        "V-P": [f"{v}-{p}" for v, p in zip(split["vinte"], split["perse_partite"])],
        "Punti fatti": split["punti_pg"], "Punti subiti": split["punti_subiti_pg"],
        "ORtg": split["ortg"], "DRtg": split["drtg"], "eFG%": split["efg_pct"],
    })

    periodi = _periods(conn, squadra_id, stagione)
    # un'avversaria fuori conference aggiunta al campionato (db.aggiungi_squadra) non ha un posto in
    # classifica e non sposta quello delle altre
    fuori = aggiunta[0] if aggiunta and aggiunta[1] == camp else None
    pos = A.standings(bs_c[bs_c["squadra_id"] != fuori] if fuori is not None else bs_c)
    posizione = None if squadra_id == fuori else int(pos.loc[pos["squadra_id"] == squadra_id, "pos"].iloc[0])

    return ScoutingReport(
        squadra=me["squadra"], campionato=config.CAMPIONATI.get(camp, camp),
        record=f"{int(me['vinte'])}-{int(me['perse_partite'])}", posizione=posizione,
        profilo=profilo, giocatori=giocatori, ultime=ultime, casa_trasferta=casa_trasferta,
        periodi=periodi, punti_forza=forza, punti_deboli=deboli,
        prossima=_next_game(conn, squadra_id, stagione),
    )


def profilo_squadra(tot: pd.DataFrame, squadra_id: int) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Profilo della squadra (ogni metrica con media e posizione nel campionato) e voci tra le prime o
    le ultime del campionato. tot: team_summary delle squadre del campionato, su qualsiasi campione."""
    tot = tot.copy()
    tot["quota_tiri_3"] = 100 * tot["t3a"] / (tot["t2a"] + tot["t3a"])
    tot = tot.reset_index(drop=True)
    me = tot[tot["squadra_id"] == squadra_id].iloc[0]
    n = len(tot)
    rows, forza, deboli = [], [], []
    for col, (label, higher_better) in FACTORS.items():
        val, media = me[col], tot[col].mean()
        asc = False if higher_better is None else not higher_better
        r = tot[col].rank(ascending=asc, method="min")[me.name]
        rank = int(r) if pd.notna(r) else None
        conta = N.a_partita(me, col)
        media_conta = (tot.apply(lambda x: N.a_partita(x, col), axis=1).astype(float).mean()
                       if conta is not None else None)
        rows.append({"Metrica": label, "Valore": val, "Media campionato": media,
                     "Posizione": f"{rank}/{n}" if rank else "-",
                     "A partita": conta, "Media a partita": media_conta, "Colonna": col})
        if higher_better is not None and n >= 4 and rank:
            fmt = ".2f" if col.endswith("ft_rate") else ".1f"
            if conta is not None:     # percentuale con il numero a partita tra parentesi
                testo = (f"{label}: {N.it(val)}% ({N.it(conta)} a partita) · {rank}° su {n}, "
                         f"media {N.it(media)}% ({N.it(media_conta)})")
            else:
                testo = f"{label}: {val:{fmt}} ({rank}° su {n}, media {media:{fmt}})"
            if rank <= max(1, round(n * 0.25)):
                forza.append(testo)
            elif rank > n - max(1, round(n * 0.25)):
                deboli.append(testo)
    return pd.DataFrame(rows), forza, deboli


def tabella_giocatori(bg: pd.DataFrame, bs: pd.DataFrame, squadra_id: int) -> pd.DataFrame:
    """I giocatori della squadra per minuti giocati, sul campione di partite di bg."""
    pl = A.player_summary(bg[bg["squadra_id"] == squadra_id], bs)
    if pl.empty:
        return pd.DataFrame(columns=["Giocatore"])
    pl = pl.sort_values("minuti", ascending=False)
    return pl[["giocatore", "partite", "quintetti", "minuti_pg", "punti_pg", "rimb_tot_pg",
               "assist_pg", "perse_pg", "t3m_pg", "t3_pct", "ts_pct", "usg_pct",
               "valutazione_pg"]].rename(columns={
        "giocatore": "Giocatore", "partite": "PG", "quintetti": "Quint.", "minuti_pg": "Min",
        "punti_pg": "Punti", "rimb_tot_pg": "Rimb", "assist_pg": "Ass", "perse_pg": "Perse",
        "t3m_pg": "3PM", "t3_pct": "3P%", "ts_pct": "TS%", "usg_pct": "USG%",
        "valutazione_pg": "Val"})


def _periods(conn, squadra_id: int, stagione: str) -> pd.DataFrame:
    rows = conn.execute(
        "SELECT squadra_casa_id, parziali FROM partite WHERE stagione = ? "
        "AND (squadra_casa_id = ? OR squadra_ospite_id = ?)",
        (stagione, squadra_id, squadra_id)).fetchall()
    data = []
    for casa_id, parz in rows:
        side, other = ("casa", "ospite") if casa_id == squadra_id else ("ospite", "casa")
        for p in json.loads(parz or "[]"):
            label = f"Q{p['periodo']}" if p["periodo"] <= 4 else f"OT{p['periodo'] - 4}"
            data.append({"Periodo": label, "Fatti": p[side], "Subiti": p[other]})
    if not data:
        return pd.DataFrame(columns=["Periodo", "Fatti", "Subiti", "Diff"])
    df = pd.DataFrame(data).groupby("Periodo", sort=False)[["Fatti", "Subiti"]].mean()
    df["Diff"] = df["Fatti"] - df["Subiti"]
    return df.reset_index()


def _next_game(conn, squadra_id: int, stagione: str) -> str | None:
    # solo la stagione del report: nelle stagioni passate restano partite mai chiuse
    row = conn.execute(
        """SELECT c.data, c.ora, c.giornata, sc.nome, so.nome FROM calendario c
           JOIN squadre sc ON sc.squadra_id = c.squadra_casa_id
           JOIN squadre so ON so.squadra_id = c.squadra_ospite_id
           WHERE c.stagione = ? AND (c.squadra_casa_id = ? OR c.squadra_ospite_id = ?)
             AND c.stato != 'finished'
           ORDER BY c.data IS NULL, c.data, c.ora LIMIT 1""", (stagione, squadra_id, squadra_id)).fetchone()
    if not row:
        return None
    data, ora, giornata, casa, ospite = row
    data = f"{data[8:10]}/{data[5:7]}/{data[:4]}" if data and len(data) >= 10 else data
    return f"{giornata}ª giornata, {data} {ora or ''}: {casa} - {ospite}".strip()


def profilo_leggibile(profilo: pd.DataFrame) -> pd.DataFrame:
    """Profilo con i valori in testo: per palle perse e rimbalzi la percentuale con il numero
    a partita tra parentesi ("18,3% (13,2)")."""
    def testo(v, n, d):
        if n is not None and pd.notna(n):
            return f"{N.it(v, d)}% ({N.it(n)})"
        return N.it(v, d)
    righe = []
    for _, x in profilo.iterrows():
        d = 2 if "FT rate" in x["Metrica"] else 1
        righe.append({"Metrica": x["Metrica"], "Squadra": testo(x["Valore"], x.get("A partita"), d),
                      "Media campionato": testo(x["Media campionato"], x.get("Media a partita"), d),
                      "Posizione": str(x["Posizione"])})
    return pd.DataFrame(righe)


def to_markdown(r: ScoutingReport) -> str:
    def table(df):
        return df.to_markdown(index=False, floatfmt=".1f")

    lines = [
        f"# Scouting: {r.squadra}",
        f"{r.campionato} {config.STAGIONE_LABEL} · Record {r.record}"
        + (f" · {r.posizione}° posto" if r.posizione else ""),
    ]
    if r.prossima:
        lines.append(f"Prossima partita: {r.prossima}")
    lines += ["", "## Punti di forza"] + [f"- {x}" for x in r.punti_forza or ["(nessuno marcato)"]]
    lines += ["", "## Punti deboli"] + [f"- {x}" for x in r.punti_deboli or ["(nessuno marcato)"]]
    lines += ["", "## Profilo di squadra", table(profilo_leggibile(r.profilo)),
              "", "## Giocatori (per minuti giocati)", table(r.giocatori),
              "", "## Ultime 5 partite", table(r.ultime),
              "", "## Casa / trasferta", table(r.casa_trasferta),
              "", "## Punti medi per periodo", table(r.periodi), ""]
    return "\n".join(lines)


def find_team(conn, query: str) -> list[tuple[int, str]]:
    """Le squadre il cui nome contiene `query`. Se sono più d'una si restringe, finché resta più
    di una: al nome esatto, alle squadre con partite nella stagione in corso, a quelle che
    giocano un campionato (non una coppa europea). Così un club che ha più identificativi
    (stagioni passate, coppa) resta riconoscibile dal suo nome."""
    trovate = conn.execute("SELECT squadra_id, nome FROM squadre WHERE nome LIKE ? ORDER BY nome",
                           (f"%{query}%",)).fetchall()
    if len(trovate) <= 1:
        return trovate
    esatte = [t for t in trovate if t[1].casefold() == query.strip().casefold()]
    if esatte:
        trovate = esatte
    if len(trovate) > 1:
        try:
            ids = ",".join(str(int(t[0])) for t in trovate)
            righe = conn.execute(
                f"SELECT DISTINCT b.squadra_id, p.campionato_id FROM box_squadra b "
                f"JOIN partite p ON p.partita_id = b.partita_id "
                f"WHERE p.stagione = ? AND b.squadra_id IN ({ids})", (config.STAGIONE,)).fetchall()
        except Exception:  # noqa: BLE001 - database senza le tabelle delle partite
            righe = []
        attive = {int(r[0]) for r in righe}
        if attive:
            trovate = [t for t in trovate if int(t[0]) in attive]
        coppe = set(getattr(config, "CAMPIONATI_EURO", {}))
        campionato = {int(r[0]) for r in righe if r[1] not in coppe}
        if len(trovate) > 1 and campionato:
            trovate = [t for t in trovate if int(t[0]) in campionato] or trovate
    return trovate


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Report di scouting su una squadra")
    ap.add_argument("squadra", help="nome (anche parziale) della squadra")
    args = ap.parse_args(argv)
    conn = db.connect(config.DB_PATH, readonly=True)
    teams = find_team(conn, args.squadra)
    if len(teams) != 1:
        print("Squadre trovate:", ", ".join(n for _, n in teams) or "nessuna")
        return 1
    report = build_report(conn, teams[0][0])
    config.REPORTS_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", teams[0][1].lower()).strip("_")
    out = config.REPORTS_DIR / f"scouting_{slug}.md"
    out.write_text(to_markdown(report), encoding="utf-8")
    print(f"Scritto {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
