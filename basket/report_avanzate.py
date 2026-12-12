"""Le sezioni avanzate del post-partita: statistiche per quarto, punti reali e attesi, box score avanzato
dei giocatori e quintetti della partita (con gli stop consecutivi)."""

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, Spacer

from . import grafici_pdf as GR
from . import partita_avanzata as PA
from . import rotazioni_partita as RP
from .analisi_gioco import _it, _tabella_gruppi
from .report_pdf import INK, _table

AVV_LINEA = colors.HexColor("#8a8578")


def _q(p: int) -> str:
    return f"{p}° quarto" if p <= 4 else f"Supp. {p - 4}"


def _quarti(ctx, sid, avv, pid, S, W, noi, loro) -> list:
    q = PA.per_quarto(ctx, sid, pid)
    if q.empty:
        return []
    nomi = {sid: noi, avv: loro}
    righe = []
    for x in q.itertuples():
        righe.append([_q(x.periodo), nomi.get(x.squadra_id, ""), str(x.punti), _it(x.possessi, 0), _it(x.ritmo, 0),
                      _it(x.ortg, 0), _it(x.ts_pct, 0), _it(x.orb_pct, 0), _it(x.tov_pct, 0), _it(x.ltov_pct, 0),
                      _it(x.ft_rate, 2)])
    w = [20 * mm, 26 * mm] + [(W - 46 * mm) / 9] * 9
    t = _table([["Periodo", "Squadra", "Punti", "Possessi", "Ritmo", "Off rtg", "TS%", "OREB%", "TOV%",
                 "Perse rec.%", "FT rate"]] + righe, w, align_right_from=2)
    from reportlab.platypus import TableStyle
    t.setStyle(TableStyle([("LINEBELOW", (0, i), (-1, i), 0.7, GR.ST.LINEA_2) for i in range(2, len(righe) + 1, 2)]))
    return [KeepTogether([
        Paragraph("Quarto per quarto · statistiche avanzate", S["h2"]), t,
        Paragraph("Ritmo: possessi riportati a 40 minuti. Off rtg: punti ogni 100 possessi. TS%: punti per tiro "
                  "contando i liberi. OREB%: rimbalzi offensivi presi su quelli disponibili. TOV%: palle perse ogni "
                  "100 possessi; Perse rec.%: quelle recuperate dagli avversari (perse «vive», che portano spesso "
                  "al contropiede). FT rate: liberi tentati per tiro dal campo. Dalla cronaca.", S["small"]),
        Spacer(1, 4)])]


def _attesi(ctx, sid, avv, pid, S, W, noi, loro) -> list:
    t, s = PA.attesi(ctx, sid, pid)
    if t.empty or s.empty:
        return []
    _, periodi = GR.dati_andamento(ctx, sid, pid)
    fine = 2400 + 300 * max(0, periodi - 4)
    serie = []
    for squadra, nome, colore in ((sid, noi, GR.ST.BLU), (avv, loro, AVV_LINEA)):
        x = s[s["squadra_id"] == squadra]
        serie.append((nome, colore, x["secondi"].tolist(), x["reali"].tolist(), x["attesi"].tolist()))
    grafico = GR.punti_attesi(serie, fine, W)

    def d(v):
        return _it(v, 1, segno=True)
    righe = [[x.situazione, str(x.azioni), _it(x.attesi), str(x.reali), d(x.diff),
              str(x.opp_azioni), _it(x.opp_attesi), str(x.opp_reali), d(x.opp_diff)] for x in t.itertuples()]
    w = [56 * mm] + [(W - 56 * mm) / 8] * 8
    tab = _tabella_gruppi([("", 1), (noi, 4), (loro, 4)],
                          ["Situazione", "Azioni", "Attesi", "Reali", "Diff.", "Azioni", "Attesi", "Reali", "Diff."],
                          righe, w)
    from reportlab.platypus import TableStyle
    tab.setStyle(TableStyle([("FONTNAME", (0, len(righe) + 1), (-1, len(righe) + 1), "Sans-Semi"),
                             ("LINEABOVE", (0, len(righe) + 1), (-1, len(righe) + 1), 0.7, GR.ST.INK)]))
    return [KeepTogether([
        Paragraph("Punti reali e attesi · situazione per situazione", S["h2"]), grafico, Spacer(1, 3), tab,
        Paragraph("Il grafico mostra, minuto per minuto, quanti punti la squadra ha segnato in più (sopra lo zero) "
                  "o in meno (sotto) rispetto agli attesi: dove la linea sale la squadra sta rendendo più della "
                  "media, dove scende meno. "
                  "Attesi: le azioni giocate in ogni situazione per i punti che le squadre del campionato "
                  "segnano in media in quella situazione. Reali sopra gli attesi: la squadra ha reso più della media "
                  "del campionato con le stesse occasioni. Azioni ricostruite dalla cronaca: un rimbalzo offensivo "
                  "apre un'azione nuova.", S["small"]), Spacer(1, 4)])]


def _box(ctx, sid, pid, S, W, nome) -> list:
    b = PA.box_avanzato(ctx, sid, pid)
    if b.empty:
        return []
    righe = [[x.giocatore, _it(x.minuti, 0), str(int(x.punti)), _it(x.poss_usati), _it(x.ppp, 2), _it(x.usg_pct, 0),
              _it(x.ts_pct, 0), _it(x.tov_pct, 0), _it(x.ast_pct, 0), _it(x.orb_pct, 0), _it(x.drb_pct, 0),
              _it(x.stl_pct, 1), _it(x.blk_pct, 1), _it(x.ortg_on, 0), _it(x.drtg_on, 0), _it(x.net_on, 0, segno=True)]
             for x in b.itertuples()]
    w = [30 * mm] + [(W - 30 * mm) / 15] * 15
    t = _tabella_gruppi([("", 3), ("Uso dei possessi", 5), ("Contributo", 5), ("Squadra con lui in campo", 3)],
                        ["Giocatore", "Min", "Punti", "Poss.", "PPP", "USG%", "TS%", "TOV%", "AST%", "OREB%",
                         "DREB%", "REC%", "STOPP%", "Off", "Def", "Net"], righe, w)
    from reportlab.platypus import TableStyle
    t.setStyle(TableStyle([("FONTSIZE", (0, 2), (-1, -1), 7.2)]))
    return [KeepTogether([Paragraph(f"Box score avanzato · {nome}", S["h2"]), t, Spacer(1, 4)])]


# larghezze (punti) delle colonne di statistiche della tabella dei quintetti; il resto va alla colonna dei nomi
_QUINTETTI = [("Min", 14), ("Punti", 25), ("+/-", 13.5), ("Da 2", 22.5), ("Da 3", 22.5), ("TL", 19.5), ("R.off", 18.5),
              ("R.dif", 18.5), ("Ass", 13), ("Perse", 19), ("Rec", 13.5), ("Stopp.", 21.5), ("Poss.", 17.5), ("Off", 15.5),
              ("Def", 15.5), ("Net", 18), ("eFG%", 19.5), ("TS%", 16), ("TOV%", 21), ("OR%", 16.5), ("DR%", 16.5),
              ("×3", 10)]
_QUINTETTI_CORPO, _QUINTETTI_MINIMO = 6.6, 5.5


def _quintetti(ctx, sid, pid, S, W, nome) -> list:
    """Ogni quintetto della partita su una sola riga: i giocatori e accanto le statistiche di base e avanzate."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import TableStyle
    q, esclusi = PA.quintetti_analizzati(ctx, sid, pid)
    if q.empty:
        return []
    from reportlab.lib.styles import ParagraphStyle
    nomi_lunghi = ParagraphStyle("quintetto", parent=S["small"], fontName="Sans-Semi", fontSize=6, leading=7,
                                 textColor=INK)
    testa = ["Quintetto"] + [t for t, _ in _QUINTETTI]
    w = [W - sum(x for _, x in _QUINTETTI)] + [x for _, x in _QUINTETTI]
    righe, stile = [testa], []
    for x in q.itertuples():
        righe.append([x.giocatori, _it(x.minuti, 1), f"{x.punti_fatti}-{x.punti_subiti}",
                      f"{x.piu_meno:+d}" if x.piu_meno else "0", f"{x.t2m}/{x.t2a}", f"{x.t3m}/{x.t3a}",
                      f"{x.tlm}/{x.tla}", str(x.rimb_off), str(x.rimb_dif), str(x.assist), str(x.perse), str(x.recuperi),
                      str(x.stoppate), _it(x.possessi, 0), _it(x.ortg, 0), _it(x.drtg, 0), _it(x.net, 0, segno=True),
                      _it(x.efg_pct, 0), _it(x.ts_pct, 0), _it(x.tov_pct, 0), _it(x.orb_pct, 0), _it(x.drb_pct, 0),
                      str(x.stop3)])
        # i nomi restano su una riga: se sono lunghi il corpo si riduce quanto serve
        largo = stringWidth(x.giocatori, "Sans-Semi", _QUINTETTI_CORPO)
        if largo > w[0] - 5:
            corpo = _QUINTETTI_CORPO * (w[0] - 5) / largo
            if corpo >= _QUINTETTI_MINIMO:
                stile.append(("FONTSIZE", (0, len(righe) - 1), (0, len(righe) - 1), round(corpo - 0.02, 2)))
            else:                                   # cognomi molto lunghi: a capo nella stessa riga
                righe[-1][0] = Paragraph(x.giocatori, nomi_lunghi)
    t = _table(righe, w, align_right_from=1)
    t.setStyle(TableStyle([("FONTSIZE", (0, 1), (-1, -1), _QUINTETTI_CORPO), ("FONTSIZE", (0, 0), (-1, 0), 5.8),
                           ("FONTNAME", (0, 1), (0, -1), "Sans-Semi"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 1.5), ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                           ("LEFTPADDING", (0, 0), (0, -1), 3), ("TOPPADDING", (0, 1), (-1, -1), 2.5),
                           ("BOTTOMPADDING", (0, 1), (-1, -1), 2.5)] + stile))
    tot = PA.stop_totali(ctx, sid, pid)
    return [KeepTogether([Paragraph(f"I quintetti della partita · {nome}", S["h2"]), t,
            Paragraph(f"I quintetti con almeno un minuto in campo, per minuti giocati. {esclusi} Punti: fatti-subiti con il quintetto in campo; "
                      "+/-: la differenza. "
                      "Da 2, Da 3, TL: segnati/tentati (TL: tiri liberi). R.off e R.dif: rimbalzi offensivi e difensivi; "
                      "Rec: recuperi; Stopp.: stoppate. Poss.: possessi giocati; Off e Def: punti segnati e subiti ogni "
                      "100 possessi; "
                      "Net: la differenza. OR% e DR%: rimbalzi offensivi e difensivi presi su quelli disponibili. ×3: tre "
                      "difese di fila "
                      f"senza subire punti (in tutta la partita {nome} {tot}). Con pochi possessi i valori oscillano "
                      "molto." + RP.nota_scarto(ctx, pid), S["small"])]), Spacer(1, 4)]


def pdf(ctx, sid: int, avv: int, pid: str, S, W, noi: str, loro: str) -> list:
    el = _quarti(ctx, sid, avv, pid, S, W, noi, loro)
    el += _attesi(ctx, sid, avv, pid, S, W, noi, loro)
    for s, nome in ((sid, noi), (avv, loro)):
        el += _box(ctx, s, pid, S, W, nome)
    for s, nome in ((sid, noi), (avv, loro)):
        el += _quintetti(ctx, s, pid, S, W, nome)
    return el
