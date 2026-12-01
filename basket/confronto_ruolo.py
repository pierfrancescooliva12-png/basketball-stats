"""I giocatori di una squadra confrontati con i pari ruolo del campionato (scouting).

Ruolo: esterni, ali, lunghi (da ruolo dichiarato o altezza, come nello sviluppo dei giocatori).
Per ogni voce la posizione è la percentuale di giocatori dello stesso ruolo, con minuti di
rotazione, che fanno peggio (per le voci che descrivono lo stile di gioco: che hanno un valore
più basso). Con meno di 8 pari ruolo il confronto è con tutti i giocatori di rotazione.
"""

from dataclasses import dataclass

import pandas as pd

from . import scheda_giocatori as SG
from .sviluppo import _gruppi_lega


@dataclass(frozen=True)
class Voce:
    sigla: str
    nome: str
    colonna: str
    dec: int
    suffisso: str
    verso: int       # 1 più alto è meglio, -1 più basso è meglio, 0 descrive lo stile


VOCI = [
    Voce("PT/40", "Punti per 40 minuti", "punti_p40", 1, "", 1),
    Voce("TS%", "Tiro reale, liberi compresi", "ts_pct", 1, "%", 1),
    Voce("3P%", "Percentuale da 3", "t3_pct", 1, "%", 1),
    Voce("3PA/40", "Tentativi da 3 per 40 minuti", "t3a_p40", 1, "", 0),
    Voce("TL/tiro", "Liberi tentati per tiro dal campo", "ft_rate", 2, "", 1),
    Voce("REB%", "Rimbalzi presi tra quelli disponibili", "trb_pct", 1, "%", 1),
    Voce("AST%", "Canestri dei compagni assistiti", "ast_pct", 1, "%", 1),
    Voce("TOV%", "Palle perse ogni 100 azioni", "tov_pct", 1, "%", -1),
    Voce("STL%", "Recuperi sui possessi avversari", "stl_pct", 1, "%", 1),
    Voce("USG%", "Azioni della squadra che chiude", "usg_pct", 1, "%", 0),
]
NOMI_RUOLO = {"esterni": "Esterno", "ali": "Ala", "lunghi": "Lungo"}
MIN_PARI = 8


def tabella(ctx, sid: int) -> list[dict]:
    """Un dizionario per giocatore di rotazione di sid: nome, ruolo, quanti pari ruolo e per ogni
    voce valore e posizione (0-100)."""
    pl = ctx.players
    mine = pl[(pl["squadra_id"] == sid) & (pl["minuti_pg"] >= SG.MINUTI_ROTAZIONE) & (pl["partite"] >= 3)]
    if mine.empty:
        return []
    camp = mine["campionato_id"].iloc[0]
    rif = pl[(pl["campionato_id"] == camp) & (pl["minuti_pg"] >= SG.MINUTI_ROTAZIONE) & (pl["partite"] >= 3)].copy()
    ana = SG.anagrafica(ctx.conn)
    rif["gruppo"] = _gruppi_lega(rif, ana)
    mine = mine.sort_values("minuti", ascending=False).copy()
    mine["gruppo"] = _gruppi_lega(mine, ana)
    out = []
    for p in mine.itertuples():
        pari = rif[rif["gruppo"] == p.gruppo] if p.gruppo and (rif["gruppo"] == p.gruppo).sum() >= MIN_PARI else rif
        voci = {}
        for v in VOCI:
            val = getattr(p, v.colonna, None)
            serie = pari[v.colonna].dropna() if v.colonna in pari else pd.Series(dtype=float)
            if val is None or pd.isna(val) or len(serie) < MIN_PARI:
                voci[v.colonna] = {"valore": None, "pct": None}
                continue
            pct = (serie < val).mean() if v.verso >= 0 else (serie > val).mean()
            voci[v.colonna] = {"valore": float(val), "pct": float(100 * pct)}
        out.append({"giocatore_id": p.giocatore_id, "giocatore": p.giocatore, "minuti_pg": float(p.minuti_pg),
                    "ruolo": NOMI_RUOLO.get(p.gruppo, "Tutti i ruoli"), "pari": int(len(pari)), "voci": voci})
    return out


def _it(v, d=1) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def testo_valore(v: Voce, x: dict) -> str:
    return "–" if x["valore"] is None else _it(x["valore"], v.dec) + v.suffisso


# ------------------------------------------------------------------ PDF

def _colore(pct, verso):
    """Sfondo della cella: blu se tra i migliori del ruolo, arancio se tra i più bassi, grigio
    chiaro per le voci che descrivono lo stile."""
    from reportlab.lib import colors
    if pct is None:
        return None
    if verso == 0:
        return colors.HexColor("#ece9e0") if pct >= 75 else None
    if pct >= 80:
        return colors.HexColor("#cfe0f5")
    if pct >= 65:
        return colors.HexColor("#e6eef9")
    if pct < 20:
        return colors.HexColor("#f6d5c8")
    if pct < 35:
        return colors.HexColor("#fbeae3")
    return None


def pdf(ctx, sid: int, S, W) -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

    from . import pdf_stile as ST
    righe = tabella(ctx, sid)
    if not righe:
        return []
    head = ["Giocatore", "Ruolo"] + [v.sigla for v in VOCI]
    rows = [head]
    stile = [("FONTNAME", (0, 0), (-1, -1), "Sans"), ("FONTSIZE", (0, 0), (-1, -1), 7),
             ("TEXTCOLOR", (0, 0), (-1, -1), ST.INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("ALIGN", (2, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 2.2),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2), ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
             ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
             ("FONTNAME", (0, 0), (-1, 0), "Sans-Medium"), ("FONTSIZE", (0, 0), (-1, 0), 6.4),
             ("TEXTCOLOR", (0, 0), (-1, 0), ST.GRIGIO), ("LINEBELOW", (0, 0), (-1, 0), 0.7, ST.INK),
             ("LINEBELOW", (0, 1), (-1, -1), 0.3, ST.LINEA)]
    for i, r in enumerate(righe, start=1):
        riga = [r["giocatore"], r["ruolo"]]
        for k, v in enumerate(VOCI):
            x = r["voci"][v.colonna]
            riga.append(testo_valore(v, x) + ("" if x["pct"] is None else f"\n{int(round(x['pct']))}"))
            c = _colore(x["pct"], v.verso)
            if c is not None:
                stile.append(("BACKGROUND", (2 + k, i), (2 + k, i), c))
        rows.append(riga)
    larg = [34 * mm, 14 * mm] + [(W - 48 * mm) / len(VOCI)] * len(VOCI)
    t = Table(rows, colWidths=larg, repeatRows=1)
    t.setStyle(TableStyle(stile))
    legenda = ("In ogni cella il valore e, sotto, la posizione nel ruolo: la percentuale di giocatori dello stesso "
               "ruolo (esterni, ali, lunghi) con almeno 10 minuti a partita che fanno peggio. Blu: tra i migliori "
               "del ruolo; arancio: tra i più bassi; grigio: valore alto in una voce che descrive lo stile (tentativi "
               "da 3, azioni concluse). " + "; ".join(f"{v.sigla}: {v.nome.lower()}" for v in VOCI) + ".")
    return [KeepTogether([Paragraph("I giocatori a confronto con il loro ruolo", S["h2"]),
                          Paragraph(legenda, S["small"]), Spacer(1, 3), t]), Spacer(1, 5)]
