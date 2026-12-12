"""PDF completo della propria squadra: tutte le voci di "La mia squadra" in un documento.

    python -m basket.report_mia "Forlì"        # reports/pdf/mia_squadra_<squadra>.pdf
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, Spacer

from . import numeri as N
from . import avvisi as AV
from . import chiavi as C
from . import config
from . import genere
from . import lavagna as L
from . import miglioramento as M
from . import nazionale as NZ
from . import validazione as V
from .contesto import Contesto, open_readonly
from . import pdf_stile as ST
from .report_extra import _data_it, _documento, _piede, _testata
from .report_pdf import (Capitoli, _approfondimenti, _fmt, _fonts, _kpis, _styles, _table, larghezze, slug,
                         unisci_titoli)

# stesse voci e nomi del pannello obiettivi della dashboard
OBIETTIVI = {"efg_pct": "Tiro dal campo (triple pesate)", "tov_pct": "Palle perse (% delle azioni)",
             "orb_pct": "Rimbalzi offensivi (% presi)", "ft_rate": "Liberi segnati per tiro",
             "opp_efg_pct": "Tiro concesso agli avversari", "opp_tov_pct": "Palle perse forzate (% delle azioni)",
             "drb_pct": "Rimbalzi difensivi (% presi)", "opp_ft_rate": "Liberi concessi per tiro"}



def _con_mappe(ctx, sid: int, giocatori: list[dict], W: float) -> list[dict]:
    """Serie A e femminile: nelle schede giocatore la mappa di tiro prende il posto degli obiettivi,
    nella stessa colonna (un terzo della scheda)."""
    from . import mappa_tiro as MT
    try:
        if not MT.disponibile(ctx, sid):
            return giocatori
        larghezza = (W - 16) / 3 - 14
        for g in giocatori:
            g["mappa"] = MT.scheda(ctx, sid, g["giocatore_id"], larghezza)
    except Exception:                       # la mappa non deve mai fermare il report
        pass
    return giocatori

def _virgola(testo: str) -> str:
    """Decimali all'italiana nelle frasi (3.5 → 3,5)."""
    return re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])", r"\1,\2", testo)


def _rank(lega: pd.DataFrame, sid: int, col: str, asc: bool = False) -> str:
    v = lega.set_index("squadra_id")[col]
    if pd.isna(v.get(sid)):
        return "–"
    return f"{int(v.rank(ascending=asc, method='min')[sid])}° su {len(v)}"


def _prestazioni(ctx, sid: int) -> list[dict]:
    from . import impatto as I
    try:
        return I.obiettivi(ctx, sid, n=6, avversaria=False)
    except Exception:
        return []


def _titolo(testo: str, S) -> Paragraph:
    return Paragraph(testo, S["h2"])


def _quintetti(df: pd.DataFrame, S, W) -> list:
    rows = [["Quintetto", "Min", "PG", "+/-", "ORtg", "DRtg", "Net"]]
    for x in df.itertuples():
        rows.append([Paragraph(x.giocatori, S["cell"]), _fmt(x.minuti, 0), str(int(x.partite)),
                     _fmt(x.plus_minus, 0, True), _fmt(x.ortg), _fmt(x.drtg),
                     _fmt(x.net_rtg, signed=True)])
    return [_table(rows, [W - 84 * mm] + [14 * mm] * 6)]


@genere.report
def build_mia_squadra(ctx: Contesto, sid: int, obiettivi: dict | None = None,
                      giochi: list[dict] | None = None, foto: bool = True, situazioni: dict | None = None,
                      personalizza: dict | None = None) -> bytes:
    """Tutte le voci della propria squadra: sintesi, aree da migliorare, quintetti, obiettivi,
    andamento, giocatori con lo sviluppo di ognuno (foto se foto è True), rotazioni e momenti,
    avvisi; con giochi aggiunge il playbook."""
    _fonts()
    S = _styles()
    W = 186 * mm
    prof = ctx.profile
    camp = prof.set_index("squadra_id").loc[sid, "campionato_id"]
    lega = prof[prof["campionato_id"] == camp]
    me = lega.set_index("squadra_id").loc[sid]
    nome = me["squadra"]
    stag = config.STAGIONI.get(ctx.stagione, ctx.stagione)
    camp_nome = config.CAMPIONATI.get(camp, camp)
    pos = _rank(lega.assign(_v=lega["vinte"] - lega["perse_partite"]), sid, "_v")
    buf, doc = _documento(f"La mia squadra · {nome}")

    meta = (f"Record {int(me['vinte'])}-{int(me['perse_partite'])} · {pos.split(' ')[0]} "
            f"posto per saldo vittorie · report del {date.today().strftime('%d/%m/%Y')}")
    ng = ctx.next_game(sid)
    if ng:
        avv = ng["ospite"] if ng["casa_id"] == sid else ng["casa"]
        meta += (f"<br/>Prossima partita: {ng['giornata']}ª giornata, {_data_it(ng['data'])} "
                 f"contro {avv} ({'in casa' if ng['casa_id'] == sid else 'in trasferta'})")
    con_giocatori = (ctx.players["squadra_id"] == sid).any()
    capitoli = ["Dove intervenire", "Come sta andando"] + (["Lo sviluppo dei giocatori"] if con_giocatori else []) \
        + ["Come gioca"] + (["I giochi"] if giochi else [])
    cap = Capitoli(capitoli, W)
    el = [_testata(f"La mia squadra · {camp_nome} {stag}", nome, meta, S, W),
          ST.Sommario(W, capitoli), Spacer(1, 8)]
    naz_r = NZ.ranghi_ctx(ctx, sid)                  # leghe a conference: anche la posizione su tutta la lega

    def rk(col, asc=False):
        t = NZ.testo(naz_r, col)
        return _rank(lega, sid, col, asc) + (f"<br/>{t}" if t else "")
    el.append(_kpis([
        ("Net rating", _fmt(me["net_rtg"], signed=True), rk("net_rtg")),
        ("Offensive rating", _fmt(me["ortg"]), rk("ortg")),
        ("Defensive rating", _fmt(me["drtg"]), rk("drtg", True)),
        ("Pace", _fmt(me["pace"]), rk("pace")),
        ("Punto a punto", str(me["record_pp"]), "margine fino a 5"),
        ("Vittorie vs attese", _fmt(me["fortuna"], signed=True), "vittorie reali − attese"),
    ], S, W))
    naz = NZ.striscia(ctx.conn, camp, sid, ctx.stagione)
    if naz:                                          # lega a conference: le voci chiave su tutta la lega
        el += [Spacer(1, 3), Paragraph(naz, S["small"])]

    # ---- aree da migliorare
    pri = M.priorita(lega, sid)
    oc = ctx.origini_concesse
    oc = oc[oc["campionato_id"] == camp] if oc is not None and not oc.empty else oc
    rg = M.punti_regalati(lega, oc, sid)
    pl = ctx.players[ctx.players["campionato_id"] == camp]
    dett = M.dettagli_giocatori(pl, sid)
    el.append(_titolo("Su cosa concentrarsi", S))
    if int(me["partite"]) < 8:
        el.append(Paragraph(f"<b>Attenzione</b> · Pochi dati: {int(me['partite'])} partite giocate. Le differenze "
                            "dal campionato diventano affidabili dopo 8-10 giornate.", S["small"]))
    for i, v in enumerate(M.sintesi(pri, rg, dett), start=1):
        el.append(Paragraph(f"{i}. {_virgola(v)}", S["body"]))
    tutte = M.tutte_insieme(pri, float(me["net_rtg"]), float(me["pace"]))
    if tutte["voci"]:
        el.append(Paragraph(
            f"<b>Tutte insieme</b> portando alla media le {tutte['voci']} voci sotto la media: "
            f"circa {_fmt(tutte['vittorie'], 1, True)} vittorie su {M.PARTITE_STAGIONE} partite "
            f"({_fmt(tutte['guadagno_net'], 1, True)} punti ogni 100 possessi). Scenario "
            "migliore, da usare come obiettivo.", S["body"]))

    rows = [["Voce", "Lato", "Voi", "Media", "Migliori", "Posizione"] + ([naz_r["nome"]] if naz_r else [])
            + ["Obiettivo", "Vittorie +"]]
    for _, x in pri.iterrows():
        nz = [f"{naz_r['colonne'][x['colonna']]}° su {naz_r['squadre']}"
              if x["colonna"] in naz_r["colonne"] else "–"] if naz_r else []
        rows.append([x["voce"], x["lato"], M.leggibile(x, "valore"), M.leggibile(x, "media"),
                     M.leggibile(x, "migliori"), f"{x['posizione']}° su {x['squadre']}"] + nz
                    + [M.leggibile(x, "obiettivo"), f"+{_fmt(x['vittorie'], 1)}"])
    el += [_titolo("Priorità di lavoro · Four Factors", S),
           _table(rows, larghezze(rows, W, prima=44 * mm), align_left=(1,)),
           Paragraph("Palle perse e rimbalzi: percentuale e, tra parentesi, numero a partita; tiro dal campo: percentuale con le triple che valgono 1,5; "
                     "tiri liberi: liberi segnati a partita. "
                     "Vittorie in più su 30 partite raggiungendo l'obiettivo: la media del "
                     "campionato per le voci sotto la media, il livello del miglior quarto per "
                     "le altre. Stima contro un avversario medio.", S["small"])]
    from .report_pdf import fasi_tiro_pdf
    el += fasi_tiro_pdf(ctx, sid, camp, S, W, propria=True)

    if not rg.empty:
        rg_naz = {}
        if naz_r:                                    # le stesse voci su tutta la lega (NCAA)
            tot = NZ.riepilogo(ctx.conn, config.lega(camp), ctx.stagione)
            if not tot.empty and sid in set(tot["squadra_id"]):
                rg_naz = {x.voce: x.posizione for x in M.punti_regalati(tot, None, sid).itertuples()}
        rows = [["Voce", "Voi", "Media", "Posizione"] + ([naz_r["nome"]] if naz_r else [])] + [
            [x.voce, _fmt(x.valore), _fmt(x.media), f"{x.posizione}° su {x.squadre}"]
            + ([f"{rg_naz[x.voce]}° su {naz_r['squadre']}" if x.voce in rg_naz else "–"] if naz_r else [])
            for x in rg.itertuples()]
        el += [_titolo("Falli, palle perse, rimbalzi offensivi concessi · a partita", S),
               _table(rows, [80 * mm] + [(W - 80 * mm) / (len(rows[0]) - 1)] * (len(rows[0]) - 1)),
               Paragraph("Posizione: 1° = chi ne ha di meno.", S["small"])]
    if not dett.empty:
        rows = [["Giocatore", "Voce", "Dettaglio", "Punti/partita"]] + [
            [x.giocatore, x.area, Paragraph(x.dettaglio, S["cell"]),
             _fmt(x.punti_pg, 1) if pd.notna(x.punti_pg) else "–"] for x in dett.itertuples()]
        # la colonna della voce larga quanto la voce più lunga (in inglese «Usage and shooting efficiency»)
        voce_w = min(max(larghezze([[r[1]] for r in rows], 60 * mm)[0], 26 * mm), 60 * mm)
        el += [_titolo("Dettagli individuali · le voci lontane dalla media del campionato", S),
               _table(rows, [38 * mm, voce_w, W - 62 * mm - voce_w, 24 * mm], align_left=(1, 2))]

    # ---- quintetti
    migliori, peggiori, soglia = M.quintetti_estremi(ctx.lineups, sid)
    el.append(_titolo(f"Quintetti migliori e peggiori · almeno {_fmt(soglia, 0)} minuti insieme",
                      S))
    if migliori.empty and peggiori.empty:
        el.append(Paragraph("Servono più partite con quintetti verificati.", S["small"]))
    else:
        if int(me["partite"]) < 8:
            el.append(Paragraph("<b>Attenzione</b> · Inizio stagione: pochi minuti insieme per ogni quintetto, "
                                "indicazioni da confermare.", S["small"]))
        for df, testo in ((migliori, "Quelli che funzionano: da usare di più"),
                          (peggiori, "Quelli da rivedere")):
            el.append(Paragraph(f"<b>{testo}</b>", S["body"]))
            el += _quintetti(df, S, W) if not df.empty else [
                Paragraph("Nessuno.", S["small"])]
        el.append(Paragraph("Ordine per Net rating pesato sui minuti (Net × minuti / (minuti + "
                            "30)): così pochi minuti non contano quanto molti minuti.",
                            S["small"]))
    lu = ctx.lineups
    if lu is not None and not lu.empty:
        usati = lu[lu["squadra_id"] == sid].head(8)
        if not usati.empty:
            el += [_titolo("Quintetti più usati", S)] + _quintetti(usati, S, W)

    qp = C.quando_perdono(ctx.bs, sid, V.carica())
    if not qp.empty:
        t = C.testi_quando(qp, "", True)
        qp = qp.head(6)
        rows = [["Voce", t["buona"], t["cattiva"]]]
        for x in qp.itertuples():
            d = 2 if x.colonna in ("ft_rate", "opp_ft_rate") else 1
            rows.append([x.voce, _fmt(x.vittorie, d), _fmt(x.sconfitte, d)])
        el += [_titolo("Cosa cambia quando rendete meno del previsto" if t["previsto"]
                       else "Cosa cambia quando perdete", S),
               _table(rows, [90 * mm] + [(W - 90 * mm) / 2] * 2)]
        if t["previsto"]:
            el.append(Paragraph(t["nota"], S["small"]))

    # ---- obiettivi, andamento, avversarie
    el += [PageBreak()] + cap("Come sta andando", "Gli obiettivi dello staff, l'andamento partita per partita, "
                              "le partite contro le forti e le deboli, le medie dei giocatori.")
    goals = {**AV.OBIETTIVI_DEFAULT, **(obiettivi or {})}
    form = AV.rolling_form(ctx.bs, sid)
    rows = [["Voce", "Obiettivo", "A partita", "Stagione", "Ultime 5", "Raggiunto"]]
    for k, lab in OBIETTIVI.items():
        val = me.get(k)
        ult = form[k].tail(5).mean() if not form.empty and k in form else None
        alto = AV.OBIETTIVO_MEGLIO_ALTO[k]
        ok = pd.notna(val) and (val >= goals[k] if alto else val <= goals[k])
        d = 2 if "ft" in k else 1
        n = M.a_partita(k, goals[k], M._base(me, k))
        rows.append([lab, _fmt(goals[k], d), "–" if pd.isna(n) else f"{_fmt(n)} {M.UNITA[k]}",
                     N.con_numero(me, k, val, d) if k in N.CONTE else _fmt(val, d), _fmt(ult, d),
                     "sì" if ok else "no"])
    el += [_titolo("Obiettivi Four Factors · impostati dallo staff", S),
           _table(rows, [50 * mm, 22 * mm, 46 * mm] + [(W - 118 * mm) / 3] * 3)]

    if not form.empty:
        rows = [["Giornata", "Data", "Avversaria", "Risultato", "ORtg", "DRtg", "Net",
                 "Net (media 5)"]]
        for x in form.itertuples():
            ris = f"{'V' if x.vinta else 'P'} {int(x.punti)}-{int(x.punti_subiti)}"
            rows.append([str(x.giornata), _data_it(x.data), x.avversario, ris, _fmt(x.ortg),
                         _fmt(x.drtg), _fmt(x.net_rtg, signed=True),
                         _fmt(x.net_rtg_mm, signed=True)])
        el += [_titolo("Andamento partita per partita", S),
               _table(rows, [16 * mm, 20 * mm, 56 * mm, 22 * mm] + [(W - 114 * mm) / 4] * 4,
                      align_left=(2, 3))]

    sp = AV.split_by_opponent(ctx.bs, sid)
    if not sp.empty:
        rows = [["Avversarie", "PG", "V", "P", "Punti", "Subiti", "ORtg", "DRtg", "Net"]]
        for x in sp.itertuples():
            rows.append([x.avversari, str(int(x.partite)), str(int(x.vinte)),
                         str(int(x.perse_partite)), _fmt(x.punti_pg), _fmt(x.punti_subiti_pg),
                         _fmt(x.ortg), _fmt(x.drtg), _fmt(x.net_rtg, signed=True)])
        el += [_titolo("Contro le forti e contro le deboli · divise per Net rating", S),
               _table(rows, [36 * mm] + [(W - 36 * mm) / 8] * 8)]

    # ---- giocatori: tabellino classico e statistiche di base della squadra
    gi = pl[pl["squadra_id"] == sid].sort_values("minuti", ascending=False)
    if not gi.empty:
        from . import statistiche_base as SB
        from . import grafici_pdf as GR
        from . import scouting as SC
        from .nomi import nome_breve
        try:
            periodi = SC._periods(ctx.conn, sid, ctx.stagione)
        except Exception:  # noqa: BLE001
            periodi = None
        from . import ultime as UL
        el += UL.pdf_squadra(ctx.bs, sid, S, W)
        el += GR.pdf_squadra(ctx, sid, camp, S, W, nome_breve(nome), periodi)
        el += SB.pdf_squadra(ctx, sid, camp, S, W, titolo="Le statistiche di base · medie a partita") \
            + SB.pdf_giocatori(ctx, sid, S, W, titolo="Giocatori · tabellino medio della stagione", n=None)
        from .report_pdf import avanzate_giocatori_pdf
        el += avanzate_giocatori_pdf(ctx, sid, S, W, n=12)
        # sviluppo dei singoli giocatori: cosa fanno bene, cosa fanno male, dove migliorare
        from . import sviluppo as SV
        from .report_pdf import sviluppo_flowables
        el += [PageBreak()] + cap("Lo sviluppo dei giocatori", "Ogni giocatore confrontato con quelli di rotazione "
                                  "del campionato dello stesso ruolo: statistiche a cui prestare attenzione e obiettivi.") \
            + sviluppo_flowables(_con_mappe(ctx, sid, SV.squadra(ctx, sid, foto=foto), W), S, W,
                                 prestazioni=_prestazioni(ctx, sid))
    el += [PageBreak()] + cap("Come gioca", "Finali punto a punto, rotazioni, quintetti, momenti della partita "
                              "e avvisi" + (", situazioni segnalate sul video." if situazioni else "."))
    if situazioni:
        from . import situazioni_pdf as SP
        el += SP.flowables(situazioni, S, W, nome, nostri=True)

    ct = ctx.clutch_teams
    if ct is not None and not ct.empty and sid in set(ct["squadra_id"]):
        c = ct.set_index("squadra_id").loc[sid]
        el += [_titolo("Finali punto a punto · ultimi 5' con scarto entro 5", S),
               Paragraph(f"Partite con finale punto a punto: {int(c['partite_clutch'])} · record "
                         f"{c['record_clutch']} · punti nei finali {int(c['punti_fatti'])}-"
                         f"{int(c['punti_subiti'])}", S["body"])]

    el += _approfondimenti(ctx, sid, ng, S, W)

    al = ctx.alerts
    if al is not None and not al.empty:
        mine = al[al["squadra_id"] == sid]
        if not mine.empty:
            el.append(_titolo("Avvisi", S))
            for x in mine.itertuples():
                chi = f"<b>{x.giocatore}</b>: " if isinstance(x.giocatore, str) else ""
                el.append(Paragraph(f"• {chi}{x.testo}", S["body"]))

    if giochi:
        el += [PageBreak()] + cap("I giochi", "Disegnati dallo staff sulla lavagna, fase per fase.") \
            + L.flowables(giochi, S, W, f"Giochi di {nome} · disegnati dallo staff, fase per fase")[1:]

    piede = _piede(f"La mia squadra · {nome}")
    from . import personalizza as PZ
    doc.build(unisci_titoli(PZ.applica(el, personalizza, S, W)), onFirstPage=piede, onLaterPages=piede)
    return buf.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PDF completo della propria squadra")
    ap.add_argument("squadra", help="nome (anche parziale) della squadra")
    ap.add_argument("--out", default=str(config.ROOT / "reports" / "pdf"))
    args = ap.parse_args(argv)
    ctx = open_readonly()
    p = ctx.profile
    trovate = p[p["squadra"].str.contains(args.squadra, case=False)]
    if trovate.empty:
        print(f"Squadra non trovata: {args.squadra}", file=sys.stderr)
        return 1
    r = trovate.iloc[0]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"mia_squadra_{slug(r['squadra'])}.pdf"
    f.write_bytes(build_mia_squadra(ctx, int(r["squadra_id"])))
    print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
