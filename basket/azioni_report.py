"""Le sezioni PDF delle azioni nel dettaglio (Serie A e campionati femminili): tipo di tiro, come segnano e
perdono palla i giocatori, palle perse e falli per tipo, stoppate; per la partita i tiri e le perse per
tipo delle due squadre. Solo statistiche, confrontate con la media del campionato."""

from __future__ import annotations

import math

import pandas as pd
from reportlab.platypus import KeepTogether, Paragraph, Spacer, TableStyle

from . import azioni as A
from . import pdf_stile as ST
from .analisi_gioco import _it, _tabella_gruppi

SOGLIA_PCT = 5.0            # punti di % oltre i quali il valore si colora rispetto alla media


def _pct(v) -> str:
    return _it(v, 0) + "%" if v is not None and not (isinstance(v, float) and math.isnan(v)) else "–"


def _colora(t, celle: list[tuple[int, int, float, float, bool]]):
    """celle: (colonna, riga, valore, media, meglio_alto): blu se meglio della media oltre la soglia,
    rosso se peggio."""
    stile = []
    for c, r, v, m, alto in celle:
        if v is None or m is None or pd.isna(v) or pd.isna(m) or abs(v - m) < SOGLIA_PCT:
            continue
        meglio = (v > m) == alto
        stile.append(("TEXTCOLOR", (c, r), (c, r), ST.BLU if meglio else ST.ROSSO))
    if stile:
        t.setStyle(TableStyle(stile))
    return t


def tipo_tiro_pdf(ctx, sid: int, S, W, nome: str) -> list:
    noi, lega = A.tiri_squadra(ctx, sid)
    if len(noi) < 50:
        return []
    loro, _ = A.tiri_squadra(ctx, sid, concessi=True)
    fn, fl = A.per_tipo_tiro(noi, lega), A.per_tipo_tiro(loro, lega).set_index("tipo")
    righe, celle = [], []
    for i, r in enumerate(fn.itertuples(), start=2):
        c = fl.loc[r.tipo] if r.tipo in fl.index else None
        righe.append([r.Tipo, str(r.tiri), _pct(r.quota), _pct(r.pct), _pct(r.assistiti),
                      _pct(c["quota"]) if c is not None else "–", _pct(c["pct"]) if c is not None else "–",
                      _pct(r.quota_lega), _pct(r.pct_lega)])
        if r.tiri >= A.MIN_TIRI_TIPO:
            celle.append((3, i, r.pct, r.pct_lega, True))
        if c is not None and c["tiri"] >= A.MIN_TIRI_TIPO:
            celle.append((6, i, c["pct"], r.pct_lega, False))
    larg = [W * 0.25] + [W * 0.75 / 8] * 8
    t = _tabella_gruppi([("", 1), (nome, 4), ("Concessi", 2), ("Campionato", 2)],
                        ["Tipo di tiro", "Tiri", "Quota", "%", "Assistiti", "Quota", "%", "Quota", "%"], righe, larg)
    return [KeepTogether([
        Paragraph("Il tiro per tipo · fatti e concessi", S["h2"]), _colora(t, celle),
        Paragraph("Tiri dal campo per tipo, come li registra la cronaca. Quota: quanti dei tiri sono di quel tipo; "
                  "Assistiti: quanti dei canestri di quel tipo arrivano da un assist. % in blu se migliore della media "
                  f"del campionato di almeno {_it(SOGLIA_PCT, 0)} punti (nei concessi: se più bassa), in rosso se "
                  f"peggiore; con almeno {A.MIN_TIRI_TIPO} tiri.", S["small"]), Spacer(1, 4)])]


def giocatori_pdf(ctx, sid: int, S, W) -> list:
    g = A.giocatori(ctx, sid)
    if g.empty:
        return []
    from .competizioni import collegate, nome_competizione
    fonte = A.con_dettaglio(ctx, sid)
    if A.disponibile(ctx, sid):
        fonte = (" Per chi gioca anche la coppa contano solo le partite di campionato: la cronaca della coppa non "
                 "registra il tipo di tiro e di palla persa.") if collegate(ctx.profile, sid) else ""
    else:
        fonte = (f" Dalle partite di {nome_competizione(fonte)}: la cronaca della coppa non registra il tipo di "
                 "tiro e di palla persa.") if fonte else ""
    corto = {"Palleggio, doppio palleggio": "Palleggio", "Fadeaway, giro e tiro": "Fadeaway, giro",
             "Schiacciata, alley-oop": "Schiacciata", "Tiro in sospensione": "Sospensione",
             "Violazione di tempo (3\", 5\", 8\", 24\")": "Violazione di tempo"}
    righe = [[r.Giocatore, str(r.tiri), _pct(r.assistiti), _pct(r.assistiti_2), _pct(r.assistiti_3),
              f"{corto.get(r.tipo_principale, r.tipo_principale)} {_pct(r.quota_tipo)}" if r.tipo_principale
              else "–", _it(r.falli_subiti_pg), str(r.and_one), str(r.falli_off_subiti), _it(r.perse_pg),
              corto.get(r.persa_principale, r.persa_principale) or "–"] for r in g.head(10).itertuples()]
    larg = [W * f for f in (0.16, 0.05, 0.07, 0.06, 0.06, 0.17, 0.075, 0.065, 0.065, 0.07, 0.17)]
    t = _tabella_gruppi([("", 1), ("Tiro", 5), ("Contatti", 3), ("Palle perse", 2)],
                        ["Giocatore", "Tiri", "Assistiti", "Da 2", "Da 3", "Tipo più usato", "Subiti/p.",
                         "And-one", "Off. prov.", "A partita", "Più frequente"], righe, larg)
    t.setStyle(TableStyle([("FONTSIZE", (0, 2), (-1, -1), 7), ("ALIGN", (5, 1), (5, -1), "LEFT"),
                           ("ALIGN", (10, 1), (10, -1), "LEFT"), ("LEFTPADDING", (5, 1), (5, -1), 8),
                           ("LEFTPADDING", (10, 1), (10, -1), 8)]))
    return [KeepTogether([
        Paragraph("I giocatori · come segnano, i contatti, le palle perse", S["h2"]), t,
        Paragraph("I giocatori con almeno 25 tiri dal campo. Assistiti: quota dei canestri arrivati da un assist "
                  "(tutti, da 2, da 3). Tipo più usato: il tipo di tiro più frequente e la sua quota sui tiri. "
                  "Subiti/p.: falli subiti a partita; And-one: canestri segnati subendo fallo; Off. prov.: falli "
                  "offensivi provocati (sfondamenti e blocchi irregolari subiti). Palle perse a partita e il tipo "
                  "più frequente." + fonte, S["small"]), Spacer(1, 4)])]


def perse_falli_pdf(ctx, sid: int, S, W) -> list:
    p, pc = A.perse_per_tipo(ctx, sid), A.perse_per_tipo(ctx, sid, concessi=True)
    f = A.falli_per_tipo(ctx, sid)
    if p.empty:
        return []
    pc = pc.set_index("tipo")
    righe = []
    for r in p.itertuples():
        prov = pc.loc[r.tipo, "pg"] if r.tipo in pc.index else None
        righe.append([r.Tipo, _it(r.pg), _it(r.pg_lega), _pct(r.quota), _pct(r.recuperate), _it(prov)])
    t1 = _tabella_gruppi([("", 1), ("Palle perse", 4), ("Provocate", 1)],
                         ["Tipo", "A partita", "Media", "Quota", "Recuperate", "A partita"], righe,
                         [W * 0.36] + [W * 0.64 / 5] * 5)
    righe2 = [[r.Tipo, _it(r.pg), _it(r.pg_lega)] for r in f.itertuples()]
    t2 = _tabella_gruppi([("", 1), ("Falli", 2)], ["Tipo", "A partita", "Media"], righe2,
                         [W * 0.36] + [W * 0.64 / 5] * 2)
    t2.hAlign = "LEFT"
    return [KeepTogether([
        Paragraph("Palle perse e falli per tipo", S["h2"]), t1, Spacer(1, 4), t2,
        Paragraph("A partita e media del campionato a partita. Quota: quante delle palle perse sono di quel tipo; "
                  "Recuperate: quante sono finite in un recupero degli avversari (le più pericolose, aprono il "
                  "contropiede). Provocate: le palle perse dagli avversari, per tipo. Falli sul tiro anche quando "
                  "la cronaca li indica dai tiri liberi assegnati.", S["small"]), Spacer(1, 4)])]


def stoppate_pdf(ctx, sid: int, S, W, nome: str) -> list:
    s = A.stoppate(ctx, sid)
    d = s.get("per_tipo")
    if d is None or d.empty:
        return []
    righe = []
    for r in d.itertuples():
        righe.append([r.Tipo, str(r.tiri), _pct(r.stoppati), str(r.tiri_avv), _pct(r.stoppati_avv), _pct(r.lega)])
    t = _tabella_gruppi([("", 1), (nome, 2), ("Avversari", 2), ("Campionato", 1)],
                        ["Tiro da 2", "Tiri", "Stoppati", "Tiri", "Stoppati", "Stoppati"], righe,
                        [W * 0.36] + [W * 0.64 / 5] * 5)
    chi = []
    if s.get("stoppano"):
        chi.append("Stoppano di più: " + ", ".join(f"{n} {k}" for n, k in s["stoppano"]))
    if s.get("stoppati"):
        chi.append("Vengono stoppati di più: " + ", ".join(f"{n} {k}" for n, k in s["stoppati"]))
    return [KeepTogether([
        Paragraph("Stoppate · per tipo di tiro", S["h2"]), t,
        *[Paragraph(c + ".", S["body"]) for c in chi],
        Paragraph("Quota dei tiri da 2 stoppati per tipo di tiro: quelli della squadra, quelli degli avversari "
                  "(stoppati dalla squadra) e la media del campionato. Solo i tipi con almeno 30 tiri nel "
                  "campionato.", S["small"]), Spacer(1, 4)])]


def pdf_giocatore(ctx, sid: int, gid: str, S, W, nome: str, squadra: str, stagione: str) -> list:
    """Report individuale: mappa di tiro a fasce e tiro per tipo del giocatore."""
    from reportlab.lib.units import mm

    from . import config
    from . import mappa_tiro as MT
    tg, lg = MT.giocatore(ctx, gid, sid)
    if len(tg) < 20:
        return []
    mio, lega = A.tiri_giocatore(ctx, gid, sid)
    f = A.per_tipo_tiro(mio, lega) if len(mio) else pd.DataFrame(columns=["tiri"])
    f = f[f["tiri"] > 0]
    dove = MT.fonti(tg)
    righe, celle = [], []
    for i, r in enumerate(f.itertuples(), start=2):
        righe.append([r.Tipo, str(r.tiri), _pct(r.quota), _pct(r.pct), _pct(r.assistiti), _pct(r.quota_lega),
                      _pct(r.pct_lega)])
        if r.tiri >= A.MIN_TIRI_TIPO:
            celle.append((3, i, r.pct, r.pct_lega, True))
    t = _tabella_gruppi([("", 1), ("Giocatore", 4), ("Campionato", 2)],
                        ["Tipo di tiro", "Tiri", "Quota", "%", "Assistiti", "Quota", "%"], righe,
                        [W * 0.3] + [W * 0.7 / 6] * 6)
    w = W * 0.62
    unione = (" Tiri di campionato e coppa insieme, ognuno confrontato con la media della sua lega." if dove else "")
    el = [ST.Intestazione(W, 12 * mm, 12 * mm, f"Il tiro · stagione {stagione}", nome, meta=squadra,
                          marchio=config.BRAND, grande=False), Spacer(1, 6),
          Paragraph("Mappa di tiro" + (f" · {dove}" if dove else ""), S["h2"]),
          MT.campo(w, MT.per_fascia(tg, lg), titolo=f"{int(tg['segnato'].sum())}/{len(tg)} dal campo",
                   min_tiri=MT.MIN_TIRI_GIOCATORE),
          MT.legenda(w), Spacer(1, 4),
          Paragraph(f"{MT.NOTA_FASCE} Colore: % rispetto alla media del campionato nella stessa fascia (blu meglio, "
                    f"arancio peggio), da {MT.MIN_TIRI_GIOCATORE} tiri in su.{unione}", S["small"]), Spacer(1, 6)]
    if not righe:
        return el
    from .competizioni import nome_competizione
    camp = mio["campionato_id"].iloc[0]
    solo = (f" Solo le partite di {nome_competizione(camp)}: la cronaca della coppa non registra il tipo di tiro."
            if dove or not A.disponibile(ctx, sid) else "")
    return el + [Paragraph("Il tiro per tipo", S["h2"]), _colora(t, celle),
                 Paragraph("Quota: quanti dei suoi tiri sono di quel tipo; Assistiti: quanti dei canestri di quel tipo "
                           "arrivano da un assist. % in blu se migliore della media del campionato di almeno "
                           f"{_it(SOGLIA_PCT, 0)} punti, in rosso se peggiore; con almeno {A.MIN_TIRI_TIPO} tiri."
                           + solo, S["small"])]


def pdf_scouting(ctx, sid: int, S, W, nome: str) -> list:
    """Tutte le sezioni per lo scouting, dove la cronaca ha il dettaglio."""
    from . import mappa_tiro as MT
    if not A.disponibile(ctx, sid):        # coppe: le tendenze dei giocatori dal loro campionato
        return giocatori_pdf(ctx, sid, S, W) + MT.pdf_giocatori(ctx, sid, S, W)
    return (tipo_tiro_pdf(ctx, sid, S, W, nome) + giocatori_pdf(ctx, sid, S, W) + perse_falli_pdf(ctx, sid, S, W)
            + stoppate_pdf(ctx, sid, S, W, nome) + MT.pdf_giocatori(ctx, sid, S, W))


# ------------------------------------------------------------------ post-partita

def pdf_partita(ctx, pid: str, sid: int, avv: int, S, W, noi: str, loro: str) -> list:
    """Post-partita: tiri per tipo e palle perse per tipo delle due squadre."""
    e = A.partita(ctx, pid)
    if e.empty:
        return []
    t = e[e["tipo"].isin(A.TIRI_CAMPO)]
    righe = []
    for k, nome in A.TIPI_TIRO:
        a, b = t[(t["tipo_tiro"] == k) & (t["squadra_id"] == sid)], t[(t["tipo_tiro"] == k) & (t["squadra_id"] == avv)]
        if len(a) or len(b):
            righe.append([nome, f"{int(a['segnato'].sum())}/{len(a)}", _pct(100 * a["segnato"].mean()) if len(a) else "–",
                          str(int(a["assistito"].sum())), f"{int(b['segnato'].sum())}/{len(b)}",
                          _pct(100 * b["segnato"].mean()) if len(b) else "–", str(int(b["assistito"].sum()))])
    if not righe:
        return []
    t1 = _tabella_gruppi([("", 1), (noi, 3), (loro, 3)],
                         ["Tipo di tiro", "Segnati/tiri", "%", "Assistiti", "Segnati/tiri", "%", "Assistiti"],
                         righe, [W * 0.3] + [W * 0.7 / 6] * 6)
    p = e[e["tipo"] == "persa"]
    righe2 = []
    for k, nome in A.TIPI_PERSA:
        a, b = p[(p["tipo_persa"] == k) & (p["squadra_id"] == sid)], p[(p["tipo_persa"] == k) & (p["squadra_id"] == avv)]
        if len(a) or len(b):
            righe2.append([nome, str(len(a)), str(int(a["rubata_da"].notna().sum())), str(len(b)),
                           str(int(b["rubata_da"].notna().sum()))])
    el = [Paragraph("Tiri e palle perse per tipo · la partita", S["h2"]), t1, Spacer(1, 4)]
    if righe2:
        el += [_tabella_gruppi([("", 1), (noi, 2), (loro, 2)], ["Palla persa", "Perse", "Recuperate avv.", "Perse",
                                                                 "Recuperate avv."], righe2,
                               [W * 0.3] + [W * 0.7 / 4] * 4)]
    fatti = e[e["segnato"]]
    contatti = []
    for s_, n in ((sid, noi), (avv, loro)):
        ao = int(fatti[fatti["squadra_id"] == s_]["and_one"].sum())
        fs = int(((e["tipo"] == "fallo_subito") & (e["squadra_id"] == s_)).sum())
        st_ = int(((e["tipo"] == "stoppata") & (e["squadra_id"] == s_)).sum())
        contatti.append(f"{n}: {fs} falli subiti, {ao} and-one, {st_} stoppate")
    el += [Paragraph(" · ".join(contatti) + ".", S["body"]),
           Paragraph("Tipo di tiro e di palla persa come li registra la cronaca. Assistiti: canestri arrivati da un "
                     "assist. Recuperate avv.: palle perse finite in un recupero degli avversari.", S["small"]),
           Spacer(1, 4)]
    return [KeepTogether(el)]

