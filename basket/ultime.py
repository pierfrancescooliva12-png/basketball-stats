"""Le ultime partite rispetto alla media della stagione, per squadra e giocatore: valori delle ultime 3 o 5,
media della stagione, differenza e verso (meglio, peggio, simile). Numeri, non giudizi: con poche partite
le oscillazioni sono normali e la colonna «simile» assorbe le differenze piccole.
"""

import pandas as pd

from . import analysis as A
from . import lingua

# (colonna, etichetta, decimali, suffisso, True = più alto è meglio / False = più basso / None = nessun verso,
#  soglia sotto cui la differenza è «simile»)
VOCI_SQUADRA = [
    ("punti_pg", "Punti fatti", 1, "", True, 2.0),
    ("punti_subiti_pg", "Punti subiti", 1, "", False, 2.0),
    ("net_rtg", "Net rating", 1, "", True, 2.0),
    ("ortg", "Offensive rating", 1, "", True, 2.0),
    ("drtg", "Defensive rating", 1, "", False, 2.0),
    ("pace", "Pace (possessi per partita)", 1, "", None, 1.5),
    ("efg_pct", "eFG%", 1, "%", True, 1.5),
    ("opp_efg_pct", "Opp. eFG%", 1, "%", False, 1.5),
    ("t3_pct", "3P%", 1, "%", True, 2.0),
    ("t3a_pg", "3PA a partita", 1, "", None, 2.0),
    ("tl_pct", "FT%", 1, "%", True, 3.0),
    ("tov_pct", "TOV%", 1, "%", False, 1.0),
    ("orb_pct", "OREB%", 1, "%", True, 2.0),
    ("drb_pct", "DREB%", 1, "%", True, 2.0),
    ("assist_pg", "Assist", 1, "", True, 1.5),
    ("recuperate_pg", "Recuperi", 1, "", True, 1.0),
]
VOCI_GIOCATORE = [
    ("minuti_pg", "Minuti", 1, "", None, 2.0),
    ("punti_pg", "Punti", 1, "", True, 2.0),
    ("ts_pct", "TS%", 1, "%", True, 4.0),
    ("t3_pct", "3P%", 1, "%", True, 6.0),
    ("rimb_tot_pg", "Rimbalzi", 1, "", True, 1.0),
    ("assist_pg", "Assist", 1, "", True, 1.0),
    ("perse_pg", "Palle perse", 1, "", False, 0.7),
    ("recuperate_pg", "Recuperi", 1, "", True, 0.5),
    ("falli_commessi_pg", "Falli", 1, "", False, 0.7),
    ("game_score_pg", "Game Score", 1, "", True, 2.0),
    ("valutazione_pg", "Valutazione", 1, "", True, 2.5),
]
SCELTE = {"Ultime 5": 5, "Ultime 3": 3}


def _testo(v, d: int, suf: str, segno: bool = False) -> str:
    if v is None or pd.isna(v):
        return "–"
    v = round(float(v), d) + 0.0                 # niente «-0,0»
    t = f"{v:+.{d}f}" if segno and v else (f"{v:.{d}f}" if not segno else f"{0:.{d}f}")
    return t.replace(".", ",") + suf


def _confronto(recenti: pd.Series, stagione: pd.Series, voci) -> pd.DataFrame:
    righe = []
    for col, nome, d, suf, alto, soglia in voci:
        r, s = recenti.get(col), stagione.get(col)
        diff = r - s if pd.notna(r) and pd.notna(s) else float("nan")
        if pd.isna(diff) or alto is None:
            verso = "–"
        elif abs(diff) < soglia:
            verso = "simile"
        else:
            verso = "meglio" if (diff > 0) == alto else "peggio"
        righe.append({"chiave": col, "Voce": nome, "Ultime": r, "Stagione": s, "Differenza": diff,
                      "verso": verso, "testo_ultime": _testo(r, d, suf), "testo_stagione": _testo(s, d, suf),
                      "testo_diff": _testo(diff, d, suf.replace("%", " punti %") if suf else "", True)})
    return pd.DataFrame(righe)


def squadra(bs: pd.DataFrame, sid: int, n: int = 5) -> dict | None:
    """{tabella, partite: le ultime n partite (data, avversario, punti, subiti, vinta), n} o None."""
    mie = bs[bs["squadra_id"] == sid].sort_values(["data", "partita_id"])
    if len(mie) < n + 2:
        return None
    stag = A.team_summary(mie).iloc[0]
    ult = A.team_summary(mie.tail(n)).iloc[0]
    partite = mie.tail(10)[["data", "giornata", "avversario", "punti", "punti_subiti", "vinta"]].copy()
    partite["recente"] = [False] * (len(partite) - n) + [True] * n
    return {"tabella": _confronto(ult, stag, VOCI_SQUADRA), "partite": partite, "n": n,
            "vinte": int(mie.tail(n)["vinta"].astype(bool).sum()), "vinte_stagione": int(mie["vinta"].astype(bool).sum()),
            "giocate": len(mie)}


def giocatore(bg: pd.DataFrame, bs: pd.DataFrame, gid, sid: int, n: int = 5) -> dict | None:
    """{tabella, n, giocate} per il giocatore nelle ultime n partite giocate rispetto alla stagione, o None."""
    suo = bg[(bg["giocatore_id"] == gid) & (bg["squadra_id"] == sid) & bg["giocata"]]
    if len(suo) < n + 2:
        return None
    suo = suo.sort_values(["data", "partita_id"])
    stag = A.player_summary(suo, bs).iloc[0]
    ult = A.player_summary(suo.tail(n), bs).iloc[0]
    return {"tabella": _confronto(ult, stag, VOCI_GIOCATORE), "n": n, "giocate": len(suo)}


def principali(t: pd.DataFrame, quante: int = 3) -> list[str]:
    """Le differenze più marcate (rispetto alla soglia di ogni voce), in parole neutre."""
    voci = {v[0]: v for v in VOCI_SQUADRA + VOCI_GIOCATORE}
    cand = []
    for r in t.itertuples():
        if r.verso in ("meglio", "peggio"):
            soglia = voci[r.chiave][5]
            if lingua.inglese():
                diff = str(r.testo_diff).replace(" punti %", " percentage points")
                testo = (f"{lingua.t(r.Voce)}: {r.testo_ultime} in the last games, "
                         f"{r.testo_stagione} on average ({diff})")
            else:
                testo = (f"{r.Voce}: {r.testo_ultime} nelle ultime partite, "
                         f"{r.testo_stagione} di media ({r.testo_diff})")
            cand.append((abs(r.Differenza) / soglia, testo))
    return [x for _, x in sorted(cand, reverse=True)[:quante]]


# ------------------------------------------------------------------ PDF

def grafico_pdf(partite: pd.DataFrame, larghezza, altezza, media_fatti: float, media_subiti: float):
    """Punti fatti e subiti delle ultime partite (le più recenti in colore pieno) con le medie della stagione."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors

    from . import pdf_stile as ST
    from .nomi import nome_breve
    dw = Drawing(larghezza, altezza)
    if partite.empty:
        return dw
    basso, alto_area = 22.0, altezza - 14.0
    mx = max(partite["punti"].max(), partite["punti_subiti"].max(), media_fatti, media_subiti) * 1.12
    y = lambda v: basso + (alto_area - basso) * v / mx
    n = len(partite)
    passo = (larghezza - 10) / n
    bw = passo * 0.3
    chiaro_b, chiaro_g = colors.HexColor("#a9c7ee"), colors.HexColor("#d6d2c4")
    for i, r in enumerate(partite.itertuples()):
        x0 = 10 + i * passo + passo * 0.18
        for j, (v, pieno, tenue) in enumerate(((r.punti, ST.BLU, chiaro_b), (r.punti_subiti, ST.GRIGIO, chiaro_g))):
            dw.add(Rect(x0 + j * bw, basso, bw * 0.92, y(v) - basso, fillColor=pieno if r.recente else tenue,
                        strokeColor=None))
            dw.add(String(x0 + j * bw + bw * 0.46, y(v) + 2, str(int(v)), fontName="Sans", fontSize=5.6,
                          textAnchor="middle", fillColor=ST.INK))
        esito = "V" if r.vinta else "P"
        dw.add(String(x0 + bw, basso - 8, f"{esito} · {int(r.giornata)}ª", fontName="Sans-Semi", fontSize=5.8,
                      textAnchor="middle", fillColor=ST.INK))
        dw.add(String(x0 + bw, basso - 15, nome_breve(str(r.avversario))[:14], fontName="Sans", fontSize=5.2,
                      textAnchor="middle", fillColor=ST.GRIGIO))
    for v, col in ((media_fatti, ST.BLU), (media_subiti, ST.GRIGIO)):
        dw.add(Line(8, y(v), larghezza - 2, y(v), strokeColor=col, strokeWidth=0.8, strokeDashArray=[3, 2]))
    dw.add(String(10, altezza - 7, f"Blu: punti fatti · grigio: subiti · colore pieno: le ultime partite del confronto · "
                  f"linee tratteggiate: medie della stagione ({media_fatti:.1f} fatti, {media_subiti:.1f} subiti)"
                  .replace(".", ",").replace("ultime partite del confronto, ", ""),
                  fontName="Sans", fontSize=6, fillColor=ST.GRIGIO))
    return dw


def pdf_squadra(bs: pd.DataFrame, sid: int, S, W, n: int = 5, titolo: str | None = None) -> list:
    """Titolo, grafico delle ultime partite e tabella ultime n / stagione / differenza (vuota se pochi dati)."""
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    from .report_pdf import _table
    r = squadra(bs, sid, n)
    if r is None:
        return []
    t = r["tabella"]
    st_ = A.team_summary(bs[bs["squadra_id"] == sid]).iloc[0]
    righe = [["Voce", f"Ultime {n}", "Stagione", "Differenza", "Rispetto alla media"]] + [
        [x.Voce, x.testo_ultime, x.testo_stagione, x.testo_diff, x.verso] for x in t.itertuples()]
    voci = principali(t)
    el = [Paragraph(titolo or f"Le ultime {n} partite rispetto alla stagione", S["h2"]),
          Paragraph((f"Last {n}: {r['vinte']} won and {n - r['vinte']} lost · season: {r['vinte_stagione']} won "
                     f"of {r['giocate']}." + (" Biggest differences: " + "; ".join(voci) + "." if voci else ""))
                    if lingua.inglese() else
                    (f"Ultime {n}: {r['vinte']} vinte e {n - r['vinte']} perse · stagione: {r['vinte_stagione']} vinte "
                     f"su {r['giocate']}." + (" Differenze più marcate: " + "; ".join(voci) + "." if voci else "")),
                    S["small"]),
          grafico_pdf(r["partite"], W, 44 * mm, float(st_["punti_pg"]), float(st_["punti_subiti_pg"])),
          Spacer(1, 3),
          _table(righe, [62 * mm, 24 * mm, 24 * mm, 30 * mm, W - 140 * mm], align_right_from=1)]
    return [KeepTogether(el)]
