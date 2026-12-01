"""Le statistiche di base, come le pubblica la Lega (tabellino classico), per i report.

Squadra: medie a partita fatte, concesse e media del campionato. Giocatori: il tabellino medio
della stagione (PG, minuti, punti, tiri da 2, da 3, liberi, rimbalzi, assist, recuperi, perse,
stoppate, falli, valutazione). Partita: il tabellino delle due squadre affiancato.
Vengono prima delle statistiche avanzate, che le spiegano.
"""

import pandas as pd

# (etichetta, colonna fatti, colonna concessi, decimali)
VOCI_SQUADRA = [
    ("Punti", "punti", "opp_punti", 1),
    ("Tiri da 2", ("t2m", "t2a"), ("opp_t2m", "opp_t2a"), 1),
    ("Tiri da 3", ("t3m", "t3a"), ("opp_t3m", "opp_t3a"), 1),
    ("Tiri liberi", ("tlm", "tla"), ("opp_tlm", "opp_tla"), 1),
    ("Rimbalzi offensivi", "rimb_off", "opp_rimb_off", 1),
    ("Rimbalzi difensivi", "rimb_dif", "opp_rimb_dif", 1),
    ("Rimbalzi totali", "rimb_tot", "opp_rimb_tot", 1),
    ("Assist", "assist", "opp_assist", 1),
    ("Recuperi", "recuperate", "opp_recuperate", 1),
    ("Palle perse", "perse", "opp_perse", 1),
    ("Stoppate", "stoppate", "opp_stoppate", 1),
    ("Falli commessi", "falli_commessi", "opp_falli_commessi", 1),
    ("Valutazione", "valutazione", "opp_valutazione", 1),
]


def _it(v, d=1) -> str:
    if v is None or pd.isna(v):
        return "–"
    return f"{v:.{d}f}".replace(".", ",")


def _tiri(m, a, d=1) -> str:
    if a is None or pd.isna(a) or a == 0:
        return "–"
    return f"{_it(m, d)}/{_it(a, d)} · {_it(100 * m / a, 1)}%"


def _valore(medie: pd.Series, col, d: int) -> str:
    if isinstance(col, tuple):
        return _tiri(medie.get(col[0]), medie.get(col[1]), d)
    return _it(medie.get(col), d)


def squadra_stagione(ctx, sid: int, camp: str) -> list[list[str]]:
    """Righe [voce, fatti, concessi, media campionato] con le medie a partita della stagione."""
    bs = ctx.bs
    mie = bs[bs["squadra_id"] == sid]
    if mie.empty:
        return []
    lega = bs[bs["campionato_id"] == camp]
    m, l = mie.mean(numeric_only=True), lega.mean(numeric_only=True)
    righe = [["Media a partita", "Fatti", "Concessi", "Media campionato"]]
    for nome, f, c, d in VOCI_SQUADRA:
        righe.append([nome, _valore(m, f, d), _valore(m, c, d), _valore(l, f, d)])
    righe.append(["Partite", str(len(mie)), "", ""])
    return righe


def squadra_partita(ctx, sid: int, pid: str) -> list[list[str]]:
    """Righe [voce, squadra, avversaria] con il tabellino di squadra della partita."""
    bs = ctx.bs
    r = bs[(bs["squadra_id"] == sid) & (bs["partita_id"] == pid)]
    if r.empty:
        return []
    r = r.iloc[0]
    righe = [["Tabellino di squadra", str(r.get("squadra", ""))[:26], str(r.get("avversario", ""))[:26]]]
    for nome, f, c, _ in VOCI_SQUADRA:
        righe.append([nome, _valore(r, f, 0), _valore(r, c, 0)])
    return righe


COLONNE_GIOCATORI = ["Giocatore", "PG", "Min", "Pt", "Tiri da 2", "Tiri da 3", "Liberi", "RO", "RD", "RT",
                     "Ass", "Rec", "Perse", "Stop", "Falli", "Val"]


def giocatori_stagione(ctx, sid: int, n: int | None = None) -> list[list[str]]:
    """Il tabellino medio della stagione di ogni giocatore (ordine per minuti)."""
    pl = ctx.players
    g = pl[pl["squadra_id"] == sid].sort_values("minuti", ascending=False)
    if n:
        g = g.head(n)
    righe = [COLONNE_GIOCATORI]
    for p in g.itertuples():
        righe.append([p.giocatore, str(int(p.partite)), _it(p.minuti_pg), _it(p.punti_pg),
                      _tiri(p.t2m_pg, p.t2a_pg), _tiri(p.t3m_pg, p.t3a_pg), _tiri(p.tlm_pg, p.tla_pg),
                      _it(p.rimb_off_pg), _it(p.rimb_dif_pg), _it(p.rimb_tot_pg), _it(p.assist_pg),
                      _it(p.recuperate_pg), _it(p.perse_pg), _it(p.stoppate_pg), _it(p.falli_commessi_pg),
                      _it(p.valutazione_pg)])
    return righe


# ------------------------------------------------------------------ PDF

def tabella_pdf(righe: list[list[str]], larghezze, colonne_testo=(0,)):
    """Tabella compatta per i report, con intestazione grigia e righe alterne."""
    from reportlab.platypus import Table, TableStyle

    from . import pdf_stile as ST
    t = Table(righe, colWidths=larghezze, repeatRows=1)
    stile = [("FONTNAME", (0, 0), (-1, -1), "Sans"), ("FONTSIZE", (0, 0), (-1, -1), 7.2),
             ("TEXTCOLOR", (0, 0), (-1, -1), ST.INK), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 2.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
             ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
             ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
             ("FONTNAME", (0, 0), (-1, 0), "Sans-Medium"), ("FONTSIZE", (0, 0), (-1, 0), 6.4),
             ("TEXTCOLOR", (0, 0), (-1, 0), ST.GRIGIO), ("LINEBELOW", (0, 0), (-1, 0), 0.7, ST.INK),
             ("LINEBELOW", (0, 1), (-1, -1), 0.3, ST.LINEA)]
    stile += [("ALIGN", (c, 0), (c, -1), "LEFT") for c in colonne_testo]
    stile += [("BACKGROUND", (0, i), (-1, i), ST.CARTA_CHIARA) for i in range(2, len(righe), 2)]
    t.setStyle(TableStyle(stile))
    return t


def pdf_squadra(ctx, sid: int, camp: str, S, W, titolo: str = "Le statistiche di base · medie a partita") -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    righe = squadra_stagione(ctx, sid, camp)
    if not righe:
        return []
    return [Paragraph(titolo, S["h2"]), tabella_pdf(righe, [46 * mm] + [(W - 46 * mm) / 3] * 3), Spacer(1, 4)]


def pdf_giocatori(ctx, sid: int, S, W, titolo: str = "Giocatori · tabellino medio della stagione",
                  n: int | None = 14) -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    righe = giocatori_stagione(ctx, sid, n)
    if len(righe) < 2:
        return []
    fissi = [34 * mm, 7 * mm, 9 * mm, 9 * mm, 21 * mm, 21 * mm, 21 * mm]
    resto = (W - sum(fissi)) / (len(COLONNE_GIOCATORI) - len(fissi))
    return [Paragraph(titolo, S["h2"]), tabella_pdf(righe, fissi + [resto] * (len(COLONNE_GIOCATORI) - len(fissi))),
            Paragraph("Medie a partita. Tiri: segnati/tentati e percentuale. RO, RD, RT: rimbalzi offensivi, "
                      "difensivi, totali. Val: valutazione della Lega.", S["small"]), Spacer(1, 4)]


def pdf_partita(ctx, sid: int, pid: str, S, W) -> list:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    righe = squadra_partita(ctx, sid, pid)
    if not righe:
        return []
    return [Paragraph("Il tabellino di squadra", S["h2"]), tabella_pdf(righe, [50 * mm] + [(W - 50 * mm) / 2] * 2),
            Spacer(1, 4)]
