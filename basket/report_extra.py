"""Report post-partita della propria squadra e report individuale per il giocatore.

    python -m basket.report_extra partita "Forlì"            # ultima partita giocata
    python -m basket.report_extra giocatore "Forlì" "Rossi"   # report di crescita
"""

import argparse
import io
import json
import sys
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import KeepInFrame, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import analysis as A
from . import approfondimenti as X
from . import avvisi as AV
from . import config, lingua, mercato, scouting
from . import genere
from . import numeri as N
from .contesto import Contesto, open_readonly
from .report_pdf import (ARANCIO, BLU, GRIGIO, INK, ROSSO, _fmt, _fonts, _kpis, _styles, larghezze,
                         _table, slug, unisci_titoli)

FATTORI = [("efg_pct", "Tiro dal campo % (triple pesate)", True, 1),
           ("tov_pct", "Palle perse (% delle azioni)", False, 1),
           ("orb_pct", "Rimbalzi offensivi (% presi)", True, 1), ("ft_rate", "Liberi segnati per tiro", True, 2),
           ("opp_efg_pct", "Tiro concesso agli avversari %", False, 1),
           ("opp_tov_pct", "Palle perse forzate (% delle azioni)", True, 1),
           ("drb_pct", "Rimbalzi difensivi (% presi)", True, 1),
           ("opp_ft_rate", "Liberi concessi per tiro", False, 2)]


# ------------------------------------------------------------------ dati della partita

def ultima_partita(ctx: Contesto, squadra_id: int) -> str | None:
    mine = ctx.bs[ctx.bs["squadra_id"] == squadra_id].sort_values(["data", "partita_id"])
    return None if mine.empty else mine["partita_id"].iloc[-1]


def riepilogo_partita(ctx: Contesto, squadra_id: int, partita_id: str,
                      obiettivi: dict | None = None) -> dict:
    """Tutto quello che serve per raccontare una partita della propria squadra."""
    bs = ctx.bs
    riga = bs[(bs["partita_id"] == partita_id) & (bs["squadra_id"] == squadra_id)]
    if riga.empty:
        raise ValueError("Partita non trovata per questa squadra")
    riga = A.team_ratings(riga.copy()).iloc[0]
    stagione = A.team_ratings(bs[(bs["squadra_id"] == squadra_id) & bs["affidabile"]]
                              .sum(numeric_only=True).to_frame().T).iloc[0]
    obiettivi = {**AV.OBIETTIVI_DEFAULT, **(obiettivi or {})}
    affidabile = bool(riga.get("affidabile", True))

    n_partite = int(bs[(bs["squadra_id"] == squadra_id) & bs["affidabile"]]["partita_id"].nunique()) or 1
    fattori = []
    for col, lab, alto, d in FATTORI:
        v, m, o = riga.get(col), stagione.get(col), obiettivi.get(col)
        ok = None if pd.isna(v) or o is None else (v >= o if alto else v <= o)
        # palle perse e rimbalzi: la percentuale con il numero (della partita, medio) tra parentesi
        base = N.CONTE.get(col, (None,))[0]
        if base and base in riga:
            p_txt = N.con_numero(riga, col, v, d, numero=float(riga[base]))
            m_txt = N.con_numero(stagione, col, m, d, numero=float(stagione[base]) / n_partite)
        else:
            p_txt, m_txt = _fmt(v, d), _fmt(m, d)
        fattori.append({"voce": lab, "partita": v, "media": m, "obiettivo": o, "raggiunto": ok,
                        "decimali": d, "alto": alto, "partita_txt": p_txt, "media_txt": m_txt})

    # fattore decisivo: dove la partita si discosta di più dalla media, nel verso giusto o no
    def scarto(f):
        if pd.isna(f["partita"]) or pd.isna(f["media"]) or not f["media"]:
            return 0
        s = (f["partita"] - f["media"]) / abs(f["media"])
        return s if f["alto"] else -s
    ordinati = sorted(fattori, key=scarto)
    vinta = bool(riga["vinta"])
    chiave = ordinati[-1] if vinta else ordinati[0]

    bg = ctx.bg[(ctx.bg["partita_id"] == partita_id) & (ctx.bg["squadra_id"] == squadra_id)].copy()
    bg["game_score"] = A.game_score(bg)
    medie = ctx.players[ctx.players["squadra_id"] == squadra_id].set_index("giocatore_id")
    bg["gs_medio"] = bg["giocatore_id"].map(medie["game_score_pg"])
    bg["punti_medi"] = bg["giocatore_id"].map(medie["punti_pg"])
    bg["delta_gs"] = bg["game_score"] - bg["gs_medio"]
    giocatori = bg[bg["minuti"] > 0].sort_values("minuti", ascending=False)

    partita = ctx.partite[ctx.partite["partita_id"] == partita_id].iloc[0]
    parziali = []
    try:
        parz = json.loads(ctx.conn.execute("SELECT parziali FROM partite WHERE partita_id = ?",
                                           (partita_id,)).fetchone()[0] or "[]")
        casa = int(partita["squadra_casa_id"]) == int(squadra_id)
        for p in parz:
            noi, loro = (p["casa"], p["ospite"]) if casa else (p["ospite"], p["casa"])
            parziali.append(("Q" + str(p["periodo"]) if p["periodo"] <= 4 else "OT", noi, loro))
    except (TypeError, ValueError, KeyError):
        pass

    frasi = []
    if affidabile:
        verbo = "Vinta" if vinta else "Persa"
        frasi.append(f"{verbo}: la voce che ha pesato di più è {chiave['voce']} "
                     f"({chiave['partita_txt']}, media stagionale {chiave['media_txt']}).")
    sopra = giocatori[giocatori["delta_gs"] >= 5].sort_values("delta_gs", ascending=False)
    sotto = giocatori[(giocatori["delta_gs"] <= -5) & (giocatori["minuti"] >= 10)]
    if not sopra.empty:
        frasi.append("Sopra la propria media: " + ", ".join(
            f"{r.giocatore} ({r.punti} punti)" for r in sopra.head(3).itertuples()) + ".")
    if not sotto.empty:
        frasi.append("Sotto la propria media: " + ", ".join(
            f"{r.giocatore}" for r in sotto.sort_values("delta_gs").head(3).itertuples()) + ".")
    if parziali:
        peggiore = min(parziali, key=lambda q: q[1] - q[2])
        migliore = max(parziali, key=lambda q: q[1] - q[2])
        if migliore[1] - migliore[2] > 0:
            frasi.append(f"Quarto migliore: {migliore[0]} ({migliore[1]}-{migliore[2]}).")
        if peggiore[1] - peggiore[2] < 0:
            frasi.append(f"Quarto peggiore: {peggiore[0]} ({peggiore[1]}-{peggiore[2]}).")

    return {"riga": riga, "stagione": stagione, "fattori": fattori, "giocatori": giocatori,
            "parziali": parziali, "frasi": frasi, "vinta": vinta, "affidabile": affidabile,
            "partita": partita, "squadra": riga["squadra"], "avversario": riga["avversario"]}


# ------------------------------------------------------------------ PDF comuni

def _verifica_chiavi(ctx, sid: int, pid: str, S, W) -> list:
    """Le chiavi della vigilia a confronto con la partita, e in stagione (nella stessa tabella)."""
    from . import verifica_chiavi as VK
    v = VK.verifica(ctx, sid, pid)
    if v is None:
        return []
    el = [Paragraph("Le chiavi della vigilia · com'è andata", S["h2"])]
    el += [Paragraph("• " + f, S["body"]) for f in VK.frasi(v)]
    righe = VK.tabella(v)
    _, riass = VK.stagione(ctx, sid)
    stag = {} if riass.empty else {(x["Chiave"], x["Lato"]): x for x in riass.to_dict("records")}
    rows = [["Chiave", "Lato", "Previsto", "Obiettivo", "In partita", "Esito", "Punti vs prev.",
             "In stagione", "Record sì / no"]]
    for x in righe:
        st_ = stag.get((x["Chiave"], x["Lato"]), {})
        rows.append([x["Chiave"], x["Lato"], x["Previsto"], x["Obiettivo"], x["In partita"], x["Esito"],
                     x["Punti rispetto al previsto"], st_.get("Raggiunta", "–"),
                     f"{st_['Record quando raggiunta']} / {st_['Record quando mancata']}" if st_ else "–"])
    t = _table(rows, [32 * mm, 16 * mm, 18 * mm, 18 * mm, 18 * mm, 18 * mm, 20 * mm, 20 * mm, W - 160 * mm],
               align_left=(1, 5))
    t.setStyle(TableStyle([("TEXTCOLOR", (5, i), (5, i), BLU if x["raggiunta"] else ROSSO)
                           for i, x in enumerate(righe, start=1)]
                          + [("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    el += [Spacer(1, 3), t,
           Paragraph("Previsto: come ASSIST la dava alla vigilia (con le sole partite giocate fino al giorno prima). "
                     "Tiro: % dal campo con le triple che valgono 1,5; palle perse, rimbalzi e liberi: numero nella "
                     "partita. Punti vs prev.: quanto quella chiave ha spostato il margine rispetto al previsto. In "
                     "stagione: partite in cui la chiave è stata raggiunta; record (vittorie-sconfitte) quando "
                     "raggiunta / mancata.", S["small"])]
    gio = v.get("giocatori") or []
    if gio:
        rows = [["Giocatore", "Squadra", "Chiave", "In partita", "Esito"]]
        for g in gio:
            rows.append([g["giocatore"], "avversaria" if g["avversario"] else "vostra", g["obiettivo"],
                         "non ha giocato" if g["fatto"] is None else _fmt(g["fatto"], 0),
                         "rispettata" if g["rispettato"] else "mancata"])
        tg = _table(rows, [46 * mm, 24 * mm, W - 46 * mm - 24 * mm - 48 * mm, 24 * mm, 24 * mm], align_left=(1, 2, 4))
        tg.setStyle(TableStyle([("TEXTCOLOR", (4, i), (4, i), BLU if g["rispettato"] else ROSSO)
                                for i, g in enumerate(gio, start=1)]))
        tg.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return [el[0], KeepTogether(el[1:]), KeepTogether([Paragraph("Giocatori chiave della vigilia", S["h3"]), tg])]
    return [el[0], KeepTogether(el[1:])]


def _testata(eyebrow: str, titolo: str, meta: str, S, W):
    """Intestazione in stile Match day (come il report prepartita)."""
    from . import pdf_stile as ST
    return ST.Intestazione(W, 12 * mm, 12 * mm, eyebrow, titolo, meta=meta, marchio=config.BRAND)


def _documento(titolo: str):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title=titolo,
                            author=config.BRAND)
    return buf, doc


def _piede(testo: str):
    from . import pdf_stile as ST
    return ST.piede(testo)


def _data_it(d) -> str:
    try:
        return pd.Timestamp(d).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        return str(d)


# ------------------------------------------------------------------ PDF post-partita

def _intero(v) -> str:
    return "–" if v is None or pd.isna(v) else str(int(v))


def _pct(fatti, tentati) -> float | None:
    return None if not tentati else 100 * fatti / tentati


def _pct_txt(fatti, tentati) -> str:
    v = _pct(fatti, tentati)
    return "–" if v is None else f"{_fmt(v, 0)}%"


def confronto_righe(riga) -> list[tuple[str, float, float, str, str]]:
    """Le voci del confronto di squadra (squadra e avversario) dalla riga del box score."""
    def num(c):
        v = riga.get(c)
        return 0.0 if v is None or pd.isna(v) else float(v)
    out = [("Punti", num("punti"), num("opp_punti"), _intero(riga.get("punti")), _intero(riga.get("opp_punti")))]
    for voce, c in (("Rimbalzi", "rimb_tot"), ("Rimb. offensivi", "rimb_off"), ("Assist", "assist"),
                    ("Recuperi", "recuperate"), ("Stoppate", "stoppate"), ("Palle perse", "perse"),
                    ("Falli", "falli_commessi")):
        out.append((voce, num(c), num("opp_" + c), _intero(riga.get(c)), _intero(riga.get("opp_" + c))))
    tiri = []
    for voce, m, a in (("Tiro dal campo", None, None), ("Tiro da 2", "t2m", "t2a"), ("Tiro da 3", "t3m", "t3a"),
                       ("Tiri liberi", "tlm", "tla")):
        if m is None:                                   # dal campo: 2 + 3
            fm, fa = num("t2m") + num("t3m"), num("t2a") + num("t3a")
            om, oa = num("opp_t2m") + num("opp_t3m"), num("opp_t2a") + num("opp_t3a")
        else:
            fm, fa, om, oa = num(m), num(a), num("opp_" + m), num("opp_" + a)
        pa, pb = _pct(fm, fa), _pct(om, oa)
        tiri.append((voce + " %", pa or 0.0, pb or 0.0,
                     "–" if pa is None else f"{int(fm)}/{int(fa)} · {_fmt(pa)}",
                     "–" if pb is None else f"{_fmt(pb)} · {int(om)}/{int(oa)}"))
    return out + tiri


def ciambelle_voci(ctx, sid: int, pid: str) -> list[tuple[str, float, float]]:
    """Punti da seconda occasione, in contropiede, da palle perse e in area (se la cronaca indica le zone)
    della squadra e dell'avversario nella partita. Vuota senza cronaca."""
    o = ctx.origini_partita
    if o is None or o.empty:
        return []
    o = o[o["partita_id"] == pid]
    if o.empty:
        return []
    noi = o["squadra_id"] == sid
    def somma(mask):
        return float(o[mask & noi]["punti"].sum()), float(o[mask & ~noi]["punti"].sum())
    voci = []
    ev = ctx.ev
    if pid in ctx.zone_ok and ev is not None and not ev.empty:
        e = ev[(ev["partita_id"] == pid) & (ev["tipo"] == "tiro2_fatto")]
        area = e["zona"].isin(["area", "schiacciata"])
        if not e.empty and e["zona"].notna().any():
            voci.append(("Punti in area", 2.0 * int((area & (e["squadra_id"] == sid)).sum()),
                         2.0 * int((area & (e["squadra_id"] != sid)).sum())))
    voci += [("Seconda occasione", *somma(o["origine"] == "seconda")),
             ("Contropiede", *somma(o["contropiede"].astype(bool))),
             ("Da palle perse", *somma(o["origine"] == "palla_persa"))]
    return voci


def fasi_righe(ctx, sid: int, pid: str) -> tuple[list, list] | None:
    """Il tiro nelle fasi dell'azione (blocchi di 8 secondi e seconde occasioni) nella partita e in media
    stagionale: (quota dei tiri, punti per tiro), righe [(fase, cronometro, partita, media)]."""
    from . import fasi_tiro as FT
    from . import pbp as P
    f = ctx.fasi_tiro
    if not f or f["tiri"].empty:
        return None
    t = f["tiri"]
    g = t[(t["partita_id"] == pid) & (t["squadra_id"] == sid)]
    if g["fase"].notna().sum() < 10:
        return None
    partita = P.tiro_fasi(g).set_index("fase")
    camp = g["campionato_id"].iloc[0]
    a = f["attacco"]
    media = a[(a["squadra_id"] == sid) & (a["campionato_id"] == camp)].set_index("fase")
    quota, punti = [], []
    for fase in FT.ORDINE:
        nome = FT.NOMI[fase].replace(" azione", "").replace("Dopo rimbalzo offensivo", "2ª occasione")
        sotto = FT.SOTTO[fase].replace(" (stima)", "\"").replace("seconda occasione", "rimb. off.")
        def val(df, c):
            return float(df.loc[fase, c]) if fase in df.index else None
        quota.append((nome, sotto, val(partita, "quota") or 0.0, val(media, "quota")))
        punti.append((nome, sotto, val(partita, "punti_tiro"), val(media, "punti_tiro")))
    return quota, punti


# i Four Factors in due tabelle affiancate (attacco e difesa): le voci in breve
BREVI_FF = {"Tiro dal campo % (triple pesate)": "Tiro dal campo %", "Palle perse (% delle azioni)": "Palle perse",
            "Rimbalzi offensivi (% presi)": "Rimbalzi offensivi", "Liberi segnati per tiro": "Liberi per tiro",
            "Tiro concesso agli avversari %": "Tiro concesso %", "Palle perse forzate (% delle azioni)":
            "Palle perse forzate", "Rimbalzi difensivi (% presi)": "Rimbalzi difensivi",
            "Liberi concessi per tiro": "Liberi concessi"}


def _affianca(sinistra, destra, W, quota=0.5, valign="TOP"):
    t = Table([[sinistra, destra]], colWidths=[W * quota, W * (1 - quota)])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), valign), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _stagione_squadra(ctx, sid: int):
    bs = ctx.bs[(ctx.bs["squadra_id"] == sid) & ctx.bs["affidabile"]]
    if bs.empty:
        return None, 0
    return A.team_ratings(bs.sum(numeric_only=True).to_frame().T).iloc[0], int(bs["partita_id"].nunique())


# il tiro della partita rispetto a tutte le partite del campionato: (voce, colonna, decimali, suffisso)
VOCI_PERCENTILE = [("Tiro effettivo %", "efg_pct", 1, "%"), ("True shooting %", "ts_pct", 1, "%"),
                   ("Tiro da 2 %", "t2_pct", 1, "%"), ("Tiro da 3 %", "t3_pct", 1, "%"),
                   ("Tiri liberi %", "tl_pct", 1, "%"), ("Quota tiri da 3", "quota_3", 1, "%")]


def _percentile(serie: pd.Series, v) -> float | None:
    s = serie.dropna()
    if s.empty or v is None or pd.isna(v):
        return None
    return float(100 * ((s < v).sum() + 0.5 * (s == v).sum()) / len(s))


def percentili_tiro(ctx, sid: int, pid: str) -> list[tuple[str, float | None, float | None, str, str]]:
    """Per ogni voce di tiro: il percentile della squadra e dell'avversario nella partita tra tutte le
    partite (di ogni squadra) del campionato in stagione, con il valore. Vuota se mancano i dati."""
    bs = ctx.bs
    riga = bs[(bs["partita_id"] == pid) & (bs["squadra_id"] == sid)]
    if riga.empty:
        return []
    camp = riga["campionato_id"].iloc[0]
    tutte = A.add_shooting(bs[(bs["campionato_id"] == camp) & bs["affidabile"]])
    tutte["quota_3"] = 100 * tutte["t3a"] / tutte["fga"].where(tutte["fga"] > 0)
    if len(tutte) < 20:
        return []
    noi = tutte[(tutte["partita_id"] == pid) & (tutte["squadra_id"] == sid)]
    loro = tutte[(tutte["partita_id"] == pid) & (tutte["squadra_id"] != sid)]
    if noi.empty or loro.empty:
        return []
    noi, loro = noi.iloc[0], loro.iloc[0]
    return [(voce, _percentile(tutte[c], noi[c]), _percentile(tutte[c], loro[c]),
             "–" if pd.isna(noi[c]) else _fmt(noi[c], d) + suf, "–" if pd.isna(loro[c]) else _fmt(loro[c], d) + suf)
            for voce, c, d, suf in VOCI_PERCENTILE]


def ponte_avanzate(riga, st, st_avv, loro: str) -> list[list[str]]:
    """Dal tabellino alle statistiche avanzate: per ogni voce il calcolo con i numeri della partita, il
    valore nella partita, la media stagionale della squadra e quella dell'avversario."""
    def n(c):
        v = riga.get(c)
        return 0 if v is None or pd.isna(v) else int(v)
    fga, fgm = n("t2a") + n("t3a"), n("t2m") + n("t3m")
    o_fga = n("opp_t2a") + n("opp_t3a")
    poss_noi = fga - n("rimb_off") + n("perse") + 0.44 * n("tla")
    poss_loro = o_fga - n("opp_rimb_off") + n("opp_perse") + 0.44 * n("opp_tla")
    ast_pct = 100 * n("assist") / fgm if fgm else None

    def m(s, c, d=1, suf=""):
        return "–" if s is None or pd.isna(s.get(c)) else _fmt(s.get(c), d) + suf
    poss = riga["possessi"]
    righe = [
        ["Ritmo · possessi per 40'",
         (f"tiri {fga} − rimb. off. {n('rimb_off')} + perse {n('perse')} + 0,44 × liberi {n('tla')} = "
          f"{_fmt(poss_noi, 1)}; {loro} {_fmt(poss_loro, 1)}; media delle due"),
         _fmt(riga["pace"], 1), m(st, "pace"), m(st_avv, "pace")],
        ["Offensive rating", f"{n('punti')} punti ÷ {_fmt(poss, 1)} possessi × 100", _fmt(riga["ortg"]),
         m(st, "ortg"), m(st_avv, "ortg")],
        ["Defensive rating", f"{n('punti_subiti')} punti subiti ÷ {_fmt(poss, 1)} possessi × 100",
         _fmt(riga["drtg"]), m(st, "drtg"), m(st_avv, "drtg")],
        ["Tiro effettivo %", f"({fgm} canestri + 0,5 × {n('t3m')} triple) ÷ {fga} tiri",
         _fmt(riga["efg_pct"]) + "%", m(st, "efg_pct", 1, "%"), m(st_avv, "efg_pct", 1, "%")],
        ["True shooting %", f"{n('punti')} punti ÷ (2 × ({fga} tiri + 0,44 × {n('tla')} liberi))",
         _fmt(riga["ts_pct"]) + "%", m(st, "ts_pct", 1, "%"), m(st_avv, "ts_pct", 1, "%")],
        ["Palle perse %", f"{n('perse')} perse ÷ ({fga} tiri + 0,44 × {n('tla')} liberi + {n('perse')} perse)",
         _fmt(riga["tov_pct"]) + "%", m(st, "tov_pct", 1, "%"), m(st_avv, "tov_pct", 1, "%")],
        ["Rimbalzi offensivi %", f"{n('rimb_off')} ÷ ({n('rimb_off')} + {n('opp_rimb_dif')} rimb. dif. {loro})",
         _fmt(riga["orb_pct"]) + "%", m(st, "orb_pct", 1, "%"), m(st_avv, "orb_pct", 1, "%")],
        ["Liberi per tiro", f"{n('tlm')} liberi segnati ÷ {fga} tiri", _fmt(riga["ft_rate"], 2),
         m(st, "ft_rate", 2), m(st_avv, "ft_rate", 2)],
        ["Assist sui canestri %", f"{n('assist')} assist ÷ {fgm} canestri dal campo",
         "–" if ast_pct is None else _fmt(ast_pct) + "%",
         "–" if st is None or not st.get("t2m", 0) + st.get("t3m", 0) else
         _fmt(100 * st["assist"] / (st["t2m"] + st["t3m"])) + "%",
         "–" if st_avv is None or not st_avv.get("t2m", 0) + st_avv.get("t3m", 0) else
         _fmt(100 * st_avv["assist"] / (st_avv["t2m"] + st_avv["t3m"])) + "%"],
    ]
    return righe


def _tabellino(g: pd.DataFrame, riga, pre: str, W, con_media: bool):
    """Il box score classico di una squadra con le percentuali e la riga dei totali (pre="opp_" per
    l'avversario, dalla stessa riga della partita). con_media: Game Score contro la media stagionale."""
    testa = ["Giocatore", "Min", "Pt", "T2", "%", "T3", "%", "TL", "%", "Ro", "Rd", "Rt", "Ass", "Rec", "Pp",
             "Val"] + (["GmSc", "Media", "Diff"] if con_media else [])
    rows = [testa]
    for x in g.itertuples():
        rows.append([x.giocatore, str(int(x.minuti)), str(int(x.punti)),
                     f"{int(x.t2m)}/{int(x.t2a)}", _pct_txt(x.t2m, x.t2a),
                     f"{int(x.t3m)}/{int(x.t3a)}", _pct_txt(x.t3m, x.t3a),
                     f"{int(x.tlm)}/{int(x.tla)}", _pct_txt(x.tlm, x.tla), str(int(x.rimb_off)),
                     str(int(x.rimb_dif)), str(int(x.rimb_tot)), str(int(x.assist)),
                     _intero(getattr(x, "recuperate", None)), str(int(x.perse)),
                     _intero(getattr(x, "valutazione", None))]
                    + ([_fmt(x.game_score), _fmt(x.gs_medio), _fmt(x.delta_gs, signed=True)] if con_media else []))

    def t(c):
        v = riga.get(pre + c)
        return 0 if v is None or pd.isna(v) else int(v)
    fm, fa = t("t2m") + t("t3m"), t("t2a") + t("t3a")
    rows.append(["Totale squadra", "", str(t("punti") if pre == "" else int(riga["punti_subiti"])),
                 f"{t('t2m')}/{t('t2a')}", _pct_txt(t("t2m"), t("t2a")),
                 f"{t('t3m')}/{t('t3a')}", _pct_txt(t("t3m"), t("t3a")),
                 f"{t('tlm')}/{t('tla')}", _pct_txt(t("tlm"), t("tla")), str(t("rimb_off")), str(t("rimb_dif")),
                 str(t("rimb_tot")), str(t("assist")), str(t("recuperate")), str(t("perse")),
                 _intero(riga.get(pre + "valutazione"))] + (["", "", ""] if con_media else []))
    rows.append([f"Dal campo {fm}/{fa} · {_pct_txt(fm, fa)}", "", "", "", "", "", "", "", "", "", "", "", "", "",
                 "", ""] + (["", "", ""] if con_media else []))
    # larghezze sul testo: GmSc, Media (Average) e Diff non si sovrappongono; l'ultima riga (Dal campo…)
    # occupa tutta la tabella e non conta
    t_ = _table(rows, larghezze(rows[:-1], W, corpo=7.1))
    ultima = len(rows) - 2
    stile = [("FONTSIZE", (0, 1), (-1, -1), 7.1), ("TOPPADDING", (0, 0), (-1, -1), 2),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
             ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
             ("TEXTCOLOR", (4, 1), (4, -1), GRIGIO), ("TEXTCOLOR", (6, 1), (6, -1), GRIGIO),
             ("TEXTCOLOR", (8, 1), (8, -1), GRIGIO),
             ("FONTNAME", (0, ultima), (-1, ultima), "Sans-Semi"),
             ("LINEABOVE", (0, ultima), (-1, ultima), 0.7, INK),
             ("SPAN", (0, ultima + 1), (-1, ultima + 1)), ("ALIGN", (0, ultima + 1), (-1, ultima + 1), "LEFT"),
             ("TEXTCOLOR", (0, ultima + 1), (-1, ultima + 1), GRIGIO), ("BACKGROUND", (0, ultima + 1),
                                                                        (-1, ultima + 1), colors.white)]
    if con_media:
        for i, x in enumerate(g.itertuples(), start=1):
            if pd.notna(x.delta_gs) and abs(x.delta_gs) >= 5:
                stile.append(("TEXTCOLOR", (18, i), (18, i), BLU if x.delta_gs > 0 else ROSSO))
    t_.setStyle(TableStyle(stile))
    return t_


def _fasce_tabella(fasce: list[dict], W):
    """I «di cui» delle tre fasce: tiri, dopo rimbalzo offensivo e negli ultimi secondi, partita e media."""
    from .pbp import ULTIMI_SECONDI

    def v(x, d=1):
        return _fmt(x, d)
    rows = [["", "Tiri", "", "di cui dopo rimb. off.", "", f"di cui ultimi {ULTIMI_SECONDI}\"", ""],
            ["Fascia (cronometro dei 24, stima)", "partita", "media", "partita", "media", "partita", "media"]]
    for f in fasce:
        p, m = f["partita"], f["media"]
        rows.append([f"{f['nome']} · {f['sotto']}", v(p["tiri"], 0), v(m["tiri"]), v(p["seconda"], 0),
                     v(m["seconda"]), v(p["ultimi"], 0), v(m["ultimi"])])
    t = _table(rows, [W - 6 * 18 * mm] + [18 * mm] * 6)
    t.setStyle(TableStyle([("TEXTCOLOR", (c, 2), (c, -1), GRIGIO) for c in (2, 4, 6)]
                          + [("SPAN", (c, 0), (c + 1, 0)) for c in (1, 3, 5)]
                          + [("ALIGN", (1, 0), (-1, 0), "CENTER"), ("LINEBELOW", (0, 0), (-1, 0), 0.35, GRIGIO),
                             ("FONTNAME", (0, 1), (-1, 1), "Sans-Medium"), ("FONTSIZE", (0, 1), (-1, 1), 6.8),
                             ("TEXTCOLOR", (0, 1), (-1, 1), GRIGIO), ("LINEBELOW", (0, 1), (-1, 1), 0.7, INK),
                             ("BACKGROUND", (0, 1), (-1, 1), colors.white),
                             ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


@genere.report
def build_post_partita(ctx: Contesto, squadra_id: int, partita_id: str | None = None,
                       obiettivi: dict | None = None, situazioni: dict | None = None,
                       personalizza: dict | None = None) -> bytes:
    """Il post-partita parte dal tabellino classico e da lì scende nelle statistiche avanzate: il calcolo
    dal tabellino, i Four Factors, il tiro rispetto al campionato e nelle fasi dell'azione; poi il racconto
    della partita (confronto, andamento, quarti) e le chiavi della vigilia."""
    from . import fasi_tiro as FT
    from . import grafici_pdf as GR
    from .nomi import nome_breve
    _fonts()
    S = _styles()
    W = A4[0] - 24 * mm
    partita_id = partita_id or ultima_partita(ctx, squadra_id)
    if partita_id is None:
        raise ValueError("Nessuna partita giocata")
    r = riepilogo_partita(ctx, squadra_id, partita_id, obiettivi)
    riga, p = r["riga"], r["partita"]
    dove = "in casa" if int(p["squadra_casa_id"]) == int(squadra_id) else "in trasferta"
    esito = "Vittoria" if r["vinta"] else "Sconfitta"
    noi, loro = nome_breve(r["squadra"]), nome_breve(r["avversario"])
    avv_id = int(riga["avversario_id"])
    st_avv, _ = _stagione_squadra(ctx, avv_id)
    buf, doc = _documento(f"Post-partita {r['squadra']}")
    el = [_testata(f"Report post-partita · {p['giornata']}ª giornata · {_data_it(p['data'])}",
                   f"{r['squadra']} {int(riga['punti'])}–{int(riga['punti_subiti'])} "
                   f"{r['avversario']}",
                   f"{esito} {dove}" + (f" · {p['palazzetto']}" if isinstance(p.get("palazzetto"), str) and p["palazzetto"] else ""),
                   S, W), Spacer(1, 6)]
    if r["affidabile"]:
        st = r["stagione"]
        ritmo_avv = "" if st_avv is None else f" · {loro} {_fmt(st_avv['pace'], 0)}"
        el.append(_kpis([
            ("Possessi per 40'", _fmt(riga["pace"], 0), f"media {_fmt(st['pace'], 0)}{ritmo_avv}"),
            ("Offensive rating", _fmt(riga["ortg"]), f"media {_fmt(st['ortg'])}"),
            ("Defensive rating", _fmt(riga["drtg"]), f"media {_fmt(st['drtg'])}"),
            ("Tiro effettivo", f"{_fmt(riga['efg_pct'])}%", f"media {_fmt(st['efg_pct'])}% (triple pesate)"),
            ("Palle perse", _fmt(riga["perse"], 0), f"{_fmt(riga['tov_pct'])}% delle azioni"),
        ], S, W))
    else:
        el.append(Paragraph("Box score ufficiale incompleto: le metriche avanzate di questa "
                            "partita non sono affidabili.", S["small"]))

    # 1. il tabellino classico, le due squadre
    g = r["giocatori"]
    bg_avv = ctx.bg_tutti[(ctx.bg_tutti["partita_id"] == partita_id) & (ctx.bg_tutti["squadra_id"] == avv_id)]
    bg_avv = bg_avv[bg_avv["minuti"] > 0].sort_values("minuti", ascending=False)
    el += [Paragraph(f"Il tabellino · {r['squadra']}", S["h2"]), _tabellino(g, riga, "", W, True)]
    if not bg_avv.empty:
        el += [Paragraph(f"Il tabellino · {r['avversario']}", S["h3"]), _tabellino(bg_avv, riga, "opp_", W, False)]
    el.append(Paragraph("% = percentuale realizzata. Ro, Rd, Rt: rimbalzi offensivi, difensivi, totali; Pp: palle "
                        "perse; Val: valutazione. Game Score: sintesi del contributo statistico (punti, tiri, "
                        "rimbalzi, assist, recuperi, stoppate, perse, falli); Media = media stagionale, Diff in "
                        "blu/rosso quando lo scarto è di almeno 5.", S["small"]))

    # 2. dal tabellino alle statistiche avanzate
    if r["affidabile"]:
        rows = [["Statistica", "Dal tabellino", "Partita", f"Media {noi}", f"Media {loro}"]]
        rows += ponte_avanzate(riga, r["stagione"], st_avv, loro)
        t = _table(rows, [36 * mm, W - 36 * mm - 3 * 19 * mm, 19 * mm, 19 * mm, 19 * mm], align_left=(1,))
        t.setStyle(TableStyle([("FONTSIZE", (1, 1), (1, -1), 6.9), ("TEXTCOLOR", (1, 1), (1, -1), GRIGIO),
                               ("FONTNAME", (2, 1), (2, -1), "Sans-Semi"),
                               ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2)]))
        el += [Paragraph("Dal tabellino alle statistiche avanzate", S["h2"]), t,
               Paragraph("Ogni statistica è calcolata solo con i numeri del tabellino qui sopra. Possessi: stima "
                         "standard, media dei possessi delle due squadre; ritmo: possessi riportati a 40 minuti. "
                         "Rating: punti ogni 100 possessi. Medie: partite della stagione con box score completo.",
                         S["small"])]

        def tabella_ff(fattori, titolo):
            rows = [[titolo, "Partita", "Media", "Obiett.", ""]]
            for f in fattori:
                esito_f = "" if f["raggiunto"] is None else ("raggiunto" if f["raggiunto"] else "mancato")
                rows.append([BREVI_FF.get(f["voce"], f["voce"]), f["partita_txt"], f["media_txt"],
                             _fmt(f["obiettivo"], f["decimali"]), esito_f])
            w = W / 2 - 3 * mm
            t = _table(rows, [28 * mm, 18.5 * mm, 18.5 * mm, 11 * mm, w - 76 * mm])
            t.setStyle(TableStyle([("TEXTCOLOR", (4, i), (4, i), BLU if f["raggiunto"] else ROSSO)
                                   for i, f in enumerate(fattori, start=1) if f["raggiunto"] is not None]
                                  + [("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                                     ("FONTSIZE", (0, 1), (-1, -1), 7.4)]))
            return t
        ff = r["fattori"]
        el += [Paragraph("Four Factors · partita, media e obiettivi dello staff", S["h2"]),
               _affianca(tabella_ff(ff[:4], "In attacco"), tabella_ff(ff[4:], "In difesa"), W, 0.5),
               Paragraph("Palle perse e rimbalzi: tra parentesi il numero (della partita, medio a partita).",
                         S["small"])]

    # 3. il tiro rispetto al campionato
    pc = percentili_tiro(ctx, squadra_id, partita_id)
    if pc:
        el += [Paragraph("Il tiro rispetto al campionato · percentile tra tutte le partite", S["h2"]),
               GR.percentili(pc, W, noi, loro),
               Paragraph("Percentile: la parte delle partite del campionato (di tutte le squadre, in stagione) "
                         "con un valore più basso. 50° = a metà; 90° = meglio del 90% delle partite in quella voce. "
                         "Quota tiri da 3: parte dei tiri dal campo presi da 3 (né meglio né peggio).", S["small"])]

    # 4. il tiro nelle fasi dell'azione, con i «di cui»
    fasce = FT.fasce_partita(ctx, squadra_id, partita_id)
    if fasce:
        # in inglese «Metà» da solo diventerebbe «Half»: i nomi corti delle fasi si scrivono qui
        corti = {"Inizio azione": "Early", "Metà azione": "Mid", "Fine azione": "Late"} if lingua.inglese() else {}
        nomi = [corti.get(f["nome"], f["nome"].replace(" azione", "")) for f in fasce]
        quota = [(n, f["sotto"], f["partita"]["quota"], f["media"]["quota"]) for n, f in zip(nomi, fasce, strict=True)]
        punti = [(n, f["sotto"], f["partita"]["punti_tiro"], f["media"]["punti_tiro"])
                 for n, f in zip(nomi, fasce, strict=True)]
        el += [Paragraph("Il tiro nelle fasi dell'azione · partita contro media stagionale", S["h2"]),
               _affianca(GR.fasi_partita(quota, W * 0.5 - 2 * mm, "Quota dei tiri", suffisso="%", altezza=32 * mm),
                         GR.fasi_partita(punti, W * 0.5 - 2 * mm, "Punti per tiro", decimali=2, altezza=32 * mm),
                         W, 0.5),
               Spacer(1, 3), KeepTogether([_fasce_tabella(fasce, W), Paragraph("Tre blocchi di 8 secondi del cronometro dei 24 (24-16, 15-8, 7-0). Il cronometro non è "
                         "registrato: i secondi sono stimati dalla cronaca, dall'inizio del possesso (tolta la "
                         "rimessa dopo un canestro); i tiri oltre i 24 secondi stimati sono esclusi. I tiri dopo un "
                         "rimbalzo offensivo sono contati nel blocco dei secondi passati dal rimbalzo e indicati come "
                         "«di cui»; ultimi secondi: tiri con il cronometro stimato sotto i 4 secondi (dopo un "
                         "rimbalzo offensivo il cronometro riparte da 14). Medie: a partita, in stagione.",
                         S["small"])])]
    from . import mappa_tiro as MT
    el += MT.pdf_partita(ctx, partita_id, squadra_id, avv_id, S, W, noi, loro)
    from . import azioni_report as AR
    el += AR.pdf_partita(ctx, partita_id, squadra_id, avv_id, S, W, noi, loro)

    # 5. la partita: sintesi, confronto, andamento, quarti
    el += [Paragraph("In sintesi", S["h2"])] + [Paragraph("• " + f, S["body"]) for f in r["frasi"]]
    voci = ciambelle_voci(ctx, squadra_id, partita_id)
    confronto = GR.confronto_squadre(confronto_righe(riga), W * 0.62 if voci else W, noi, loro)
    if voci:
        colonne = 1 if len(voci) <= 3 else 2
        righe_c = (len(voci) + colonne - 1) // colonne
        cic = GR.ciambelle(voci, W * 0.38, noi, loro, colonne=colonne,
                           cella_h=max(20 * mm, (confronto.height - 7 * mm) / righe_c))
        blocco = _affianca(confronto, cic, W, 0.62, "MIDDLE")
    else:
        blocco = confronto
    el += [Paragraph("Confronto di squadra · voce per voce", S["h2"]), blocco,
           Paragraph("Voci in %: stessa scala da 0 a 100. Altre voci: la barra più lunga è la squadra con il valore "
                     "più alto." + (" Seconda occasione, contropiede (entro 8 secondi da rimbalzo difensivo o "
                                    "recupero) e punti da palle perse: stime dalla cronaca"
                                    + ("; punti in area solo quando la cronaca indica la zona del tiro."
                                       if voci[0][0] == "Punti in area" else ".") if voci else ""), S["small"])]

    el += GR.pdf_rotazioni(ctx, squadra_id, avv_id, partita_id, S, W, noi, loro)

    if r["parziali"]:
        q = GR.quarti([(x[0], float(x[1]), float(x[2])) for x in r["parziali"]], W * 0.5, 30 * mm,
                      nome=noi, avversario=loro)
        comp = GR.composizione_punti([(noi, *GR._punti(riga)), (loro, *GR._punti(riga, "opp_"))], W * 0.48)
        el.append(_affianca([Paragraph("Quarto per quarto", S["h3"]), q],
                            [Paragraph("Da dove arrivano i punti", S["h3"]), comp], W, 0.52))

    from . import report_avanzate as RA
    el += RA.pdf(ctx, squadra_id, avv_id, partita_id, S, W, noi, loro)

    el += _verifica_chiavi(ctx, squadra_id, partita_id, S, W)
    if situazioni:
        from . import situazioni_pdf as SP
        el += [Spacer(1, 6)] + SP.flowables(situazioni, S, W, r["squadra"], nostri=True, partita=True)
    from . import personalizza as PZ
    el = PZ.applica(el, personalizza, S, W)
    doc.build(unisci_titoli(el), onFirstPage=_piede(f"Post-partita · {r['squadra']} – {r['avversario']}"),
              onLaterPages=_piede(f"{r['squadra']} – {r['avversario']}"))
    return buf.getvalue()


# ------------------------------------------------------------------ PDF giocatore

@genere.report
def build_giocatore(ctx: Contesto, giocatore_id: str, squadra_id: int,
                    storico: pd.DataFrame | None = None) -> bytes:
    _fonts()
    S = _styles()
    W = A4[0] - 24 * mm
    pl = ctx.players
    me = pl[(pl["giocatore_id"] == giocatore_id) & (pl["squadra_id"] == squadra_id)]
    if me.empty:
        raise ValueError("Giocatore non trovato")
    me = me.iloc[0]
    hist = storico if storico is not None else mercato.season_lines(ctx.conn)
    mine = hist[hist["giocatore_id"] == giocatore_id]
    bio = mine[mine["stagione"] == ctx.stagione].head(1)
    bio = bio.iloc[0] if not bio.empty else None
    meta = [me["squadra"], f"{int(me['partite'])} partite", f"{me['minuti_pg']:.1f} minuti di media"]
    if bio is not None:
        if pd.notna(bio.get("eta")):
            meta.append(f"{int(bio['eta'])} anni")
        if pd.notna(bio.get("altezza_cm")):
            meta.append(f"{int(bio['altezza_cm'])} cm")
        if pd.notna(bio.get("ruolo")) and str(bio.get("ruolo") or "").strip():
            meta.append(str(bio["ruolo"]).lower())
    buf, doc = _documento(f"Report {me['giocatore']}")
    el = [_testata(f"Report individuale · {config.STAGIONI.get(ctx.stagione, ctx.stagione)}",
                   me["giocatore"], " · ".join(meta), S, W), Spacer(1, 6)]
    el.append(_kpis([
        ("Punti", _fmt(me["punti_pg"]), f"{_fmt(me['punti_p40'])} per 40'"),
        ("Rimbalzi", _fmt(me["rimb_tot_pg"]), f"REB% {_fmt(me['trb_pct'])}"),
        ("Assist", _fmt(me["assist_pg"]), f"AST% {_fmt(me['ast_pct'])}"),
        ("True shooting", _fmt(me["ts_pct"]) + "%", f"eFG% {_fmt(me['efg_pct'])}"),
        ("Usage", _fmt(me["usg_pct"]) + "%", f"palle perse {_fmt(me['tov_pct'])}%"),
        ("Game Score", _fmt(me["game_score_pg"]), "a partita"),
    ], S, W))
    frasi = X.frase_giocatore(pl[pl["campionato_id"] == me["campionato_id"]], giocatore_id,
                              squadra_id)
    if False and frasi:          # «In una frase» tolto: nei report solo statistiche, senza giudizi
        pass

    pc = A.percentiles(pl, giocatore_id, squadra_id)
    if not pc.empty:
        rows = [["Metrica", "Valore", "Percentile", ""]]
        for x in pc.itertuples():
            rows.append([x.Metrica, _fmt(x.Valore), f"{int(x.Percentile)}°",
                         _barra(x.Percentile, 60 * mm)])
        el += [Paragraph("Profilo · percentile nel campionato (giocatori con almeno 10' di media)",
                         S["h2"]), _table(rows, [60 * mm, 22 * mm, 22 * mm, 66 * mm])]

    log = A.player_game_log(ctx.bg[ctx.bg["squadra_id"] == squadra_id], giocatore_id)
    if not log.empty:
        log["game_score"] = A.game_score(log)
        rows = [["G.", "Data", "Avversario", "Min", "Pt", "Tiri", "Rimb", "Ass", "Perse", "GmSc"]]
        for x in log.tail(10).iloc[::-1].itertuples():
            rows.append([str(x.giornata), _data_it(x.data), str(x.avversario)[:26],
                         str(int(x.minuti)), str(int(x.punti)),
                         f"{int(x.t2m + x.t3m)}/{int(x.t2a + x.t3a)}", str(int(x.rimb_tot)),
                         str(int(x.assist)), str(int(x.perse)), _fmt(x.game_score)])
        el += [Paragraph("Ultime partite", S["h2"]),
               _table(rows, [10 * mm, 20 * mm, 50 * mm] + [(W - 80 * mm) / 7] * 7,
                      align_left=(2,))]

    if len(mine) > 1:
        rows = [["Stagione", "Squadra", "Cat.", "PG", "Min", "Pt", "Rimb", "Ass", "TS%", "USG%"]]
        for x in mine.sort_values("stagione", ascending=False).itertuples():
            rows.append([x.stagione_label, str(x.squadra)[:28], x.categoria, str(int(x.partite)),
                         _fmt(x.minuti_pg), _fmt(x.punti_pg), _fmt(x.rimb_tot_pg),
                         _fmt(x.assist_pg), _fmt(x.ts_pct), _fmt(x.usg_pct)])
        el += [Paragraph("Carriera in archivio", S["h2"]),
               _table(rows, [18 * mm, 50 * mm, 22 * mm] + [(W - 90 * mm) / 7] * 7,
                      align_left=(1, 2))]

    el += [Paragraph("Obiettivi concordati con lo staff", S["h2"])]
    linee = Table([[""] for _ in range(6)], colWidths=[W], rowHeights=[9 * mm] * 6)
    linee.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#d6d2c4"))]))
    el.append(linee)
    doc.build(unisci_titoli(el), onFirstPage=_piede(f"Giocatore · {me['giocatore']}"),
              onLaterPages=_piede(f"Giocatore · {me['giocatore']}"))
    return buf.getvalue()


def _barra(pct, width):
    from reportlab.graphics.shapes import Drawing, Line, Rect
    d = Drawing(width, 8)
    d.add(Rect(0, 1.5, width, 5, fillColor=colors.HexColor("#ebe8de"), strokeColor=None))
    d.add(Rect(0, 1.5, width * max(0, min(100, pct)) / 100, 5,
               fillColor=BLU if pct >= 50 else ARANCIO, strokeColor=None))
    d.add(Line(width / 2, 0, width / 2, 8, strokeColor=INK, strokeWidth=0.6))
    return d


# ------------------------------------------------------------------ riga di comando

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Report post-partita e report individuale")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("partita")
    a.add_argument("squadra")
    b = sub.add_parser("giocatore")
    b.add_argument("squadra")
    b.add_argument("giocatore")
    ap.add_argument("--out", default=str(config.REPORTS_DIR / "pdf"))
    args = ap.parse_args(argv)
    ctx = open_readonly()
    teams = scouting.find_team(ctx.conn, args.squadra)
    if len(teams) != 1:
        print("Squadre trovate:", ", ".join(n for _, n in teams) or "nessuna")
        return 1
    sid, nome = teams[0]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.cmd == "partita":
        path = out / f"post_partita_{slug(nome)}.pdf"
        path.write_bytes(build_post_partita(ctx, int(sid)))
    else:
        p = ctx.players[(ctx.players["squadra_id"] == sid) &
                        ctx.players["giocatore"].str.contains(args.giocatore, case=False)]
        if len(p) != 1:
            print("Giocatori trovati:", ", ".join(p["giocatore"]) or "nessuno")
            return 1
        path = out / f"giocatore_{slug(p.iloc[0]['giocatore'])}.pdf"
        path.write_bytes(build_giocatore(ctx, p.iloc[0]["giocatore_id"], int(sid)))
    print("Scritto", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())


@genere.report
def build_post_sintesi(ctx: Contesto, squadra_id: int, partita_id: str | None = None,
                       situazioni: dict | None = None) -> bytes:
    """Il post-partita in una pagina: numeri chiave, in sintesi, andamento, quarti e tabellino
    dei giocatori."""
    from . import grafici_pdf as GR
    from .nomi import nome_breve
    _fonts()
    S = _styles()
    W = A4[0] - 24 * mm
    partita_id = partita_id or ultima_partita(ctx, squadra_id)
    if partita_id is None:
        raise ValueError("Nessuna partita giocata")
    r = riepilogo_partita(ctx, squadra_id, partita_id, None)
    riga, p = r["riga"], r["partita"]
    dove = "in casa" if int(p["squadra_casa_id"]) == int(squadra_id) else "in trasferta"
    buf, doc = _documento(f"Post-partita in sintesi {r['squadra']}")
    el = [_testata(f"Post-partita in sintesi · {p['giornata']}ª giornata · {_data_it(p['data'])}",
                   f"{r['squadra']} {int(riga['punti'])}–{int(riga['punti_subiti'])} {r['avversario']}",
                   f"{'Vittoria' if r['vinta'] else 'Sconfitta'} {dove}", S, W), Spacer(1, 4)]
    if r["affidabile"]:
        st = r["stagione"]
        el.append(_kpis([
            ("Possessi", _fmt(riga["possessi"], 0), f"media {_fmt(st['pace'], 0)} per 40'"),
            ("Offensive rating", _fmt(riga["ortg"]), f"media {_fmt(st['ortg'])}"),
            ("Defensive rating", _fmt(riga["drtg"]), f"media {_fmt(st['drtg'])}"),
            ("Tiro dal campo", f"{_fmt(riga['efg_pct'])}%", f"media {_fmt(st['efg_pct'])}%"),
        ], S, W))
    el += [Paragraph("In sintesi", S["h2"])] + [Paragraph("• " + f, S["body"]) for f in r["frasi"][:4]]
    if situazioni:                       # in una pagina: solo le frasi sulle situazioni segnate sul video
        from . import situazioni_pdf as SP
        voci = SP.frasi(situazioni, 2)
        if voci:
            el += [Paragraph(f"Situazioni segnalate sul video ({situazioni['n']})", S["h3"])] + \
                  [Paragraph(f"• {v}.", S["body"]) for v in voci]
    noi, loro = nome_breve(r["squadra"]), nome_breve(r["avversario"])
    voci = ciambelle_voci(ctx, squadra_id, partita_id)
    confronto = GR.confronto_squadre(confronto_righe(riga), W * 0.62 if voci else W, noi, loro, riga_h=5 * mm)
    if voci:
        colonne = 1 if len(voci) <= 3 else 2
        righe_c = (len(voci) + colonne - 1) // colonne
        confronto = _affianca(confronto, GR.ciambelle(voci, W * 0.38, noi, loro, colonne=colonne,
                                                      cella_h=max(18 * mm, (confronto.height - 7 * mm) / righe_c)),
                              W, 0.62, "MIDDLE")
    el += [Paragraph("Confronto di squadra · voce per voce", S["h2"]), confronto]
    el += GR.pdf_andamento(ctx, squadra_id, partita_id, S, W, noi, loro)
    if r["parziali"]:
        q = GR.quarti([(x[0], float(x[1]), float(x[2])) for x in r["parziali"]], W * 0.5, 34 * mm, nome=noi,
                      avversario=loro)
        comp = GR.composizione_punti([(noi, *GR._punti(riga)), (loro, *GR._punti(riga, "opp_"))], W * 0.48)
        el.append(_affianca([Paragraph("Quarto per quarto", S["h2"]), q],
                            [Paragraph("Da dove arrivano i punti", S["h2"]), comp], W, 0.52))
    g = r["giocatori"]
    rows = [["Giocatore", "Min", "Pt", "T2", "%", "T3", "%", "TL", "%", "Rimb", "Ass", "Perse", "Val"]]
    for x in g.itertuples():
        rows.append([x.giocatore, str(int(x.minuti)), str(int(x.punti)), f"{int(x.t2m)}/{int(x.t2a)}",
                     _pct_txt(x.t2m, x.t2a), f"{int(x.t3m)}/{int(x.t3a)}", _pct_txt(x.t3m, x.t3a),
                     f"{int(x.tlm)}/{int(x.tla)}", _pct_txt(x.tlm, x.tla), str(int(x.rimb_tot)), str(int(x.assist)),
                     str(int(x.perse)), _intero(getattr(x, "valutazione", None))])
    t = _table(rows, [44 * mm] + [(W - 44 * mm) / 12] * 12)
    t.setStyle(TableStyle([("TEXTCOLOR", (c, 1), (c, -1), GRIGIO) for c in (4, 6, 8)]
                          + [("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    el += [Paragraph("Giocatori", S["h2"]), t]
    piede = _piede(f"Post-partita in sintesi · {r['squadra']} – {r['avversario']}")
    doc.build([KeepInFrame(W, A4[1] - 30 * mm, el, mode="shrink")], onFirstPage=piede, onLaterPages=piede)
    return buf.getvalue()
