"""Scouting sul campione scelto (tutte le partite, ultime 5, ultime 3): dove la squadra spicca, con lo
spaccato per momento della partita, quintetto e giocatore; l'andamento dei giocatori."""

import pandas as pd
import streamlit as st

from basket import numeri as N
from basket import scouting
from basket import momenti_lega as ML
from basket import nazionale as NZ
from basket import spaccato as S

from .stato import App, cache_ctx
from .ui import badge_conf, esc, kpis, note_html, section, show

SPIEGA = ("I filtri valgono per tutta la pagina. Nei numeri chiave e nei riquadri della vista essenziale medie e "
          "posizioni sono calcolate su tutte le squadre del campionato, ciascuna sulle sue partite dello stesso "
          "tipo (le sue ultime, le sue in casa, le sue vittorie). Negli altri riquadri la squadra è ricalcolata "
          "sulle partite scelte e confrontata con la stagione intera delle altre. Restano su tutta la stagione "
          "solo i riquadri che lo dichiarano (calendario, note, obiettivi).")


@cache_ctx(show_spinner=False, max_entries=64)
def base(_ctx, mtime: float, stagione: str, sq: int, n) -> dict:
    """La parte dello spaccato che viene dai tabellini (veloce): riepilogo di tutte le squadre, profilo,
    punti di forza e deboli, quarti e giocatori sul campione ``n`` (basket.spaccato.Campione)."""
    ctx = _ctx
    bs, bg = ctx.bs_confronto, ctx.bg          # leghe a conference (NCAA): i tabellini di tutta la lega
    tot = S.riepilogo(bs, n)
    naz = NZ.sul_campione(tot, sq)
    camp = tot.loc[tot["squadra_id"] == sq, "campionato_id"]
    tot = tot[tot["campionato_id"] == camp.iloc[0]] if not camp.empty else tot.iloc[0:0]
    profilo, forza, deboli = S.profilo(bs, sq, n) if not camp.empty else (pd.DataFrame(), [], [])
    giocatori = (scouting.tabella_giocatori(S.bg_campione(bg, bs, n), S.bs_campione(bs, n), sq)
                 if not camp.empty else pd.DataFrame())
    forza, deboli = [NZ.con_posizione(x, naz) for x in forza], [NZ.con_posizione(x, naz) for x in deboli]
    return {"riepilogo": tot, "profilo": profilo, "forza": forza, "deboli": deboli, "naz": naz,
            "periodi": S.periodi(ctx.quarters, bs, sq, n), "giocatori": giocatori}


@cache_ctx(show_spinner="Calcolo lo spaccato della squadra…", max_entries=48)
def dati(_ctx, mtime: float, stagione: str, sq: int, n) -> dict:
    """Lo spaccato completo: la parte dai tabellini più quella dalla cronaca (dove spicca, momenti della
    partita, quintetti)."""
    ctx = _ctx
    bs, bg = ctx.bs_confronto, ctx.bg
    ev, stints = ctx.ev, ctx.stints
    nomi = ctx.nomi_giocatori
    d = dict(base(ctx, mtime, stagione, sq, n))
    if d["riepilogo"].empty or sq not in set(d["riepilogo"]["squadra_id"]):
        return {**d, "dove": [], "momenti": pd.DataFrame(), "quintetti": pd.DataFrame()}
    lega = ML.tabella(ctx, n)
    return {**d,
            "dove": S.dove_spiccano(bs, bg, ev, stints, sq, n, nomi=nomi, lega_momenti=lega, naz=d["naz"]),
            "momenti": S.momenti(ev, bs, sq, n, lega) if not lega.empty else pd.DataFrame(),
            "quintetti": S.quintetti(ev, stints, bs, sq, n, nomi)}


@cache_ctx(show_spinner=False, max_entries=24)
def andamento(_ctx, mtime: float, stagione: str, sq: int) -> pd.DataFrame:
    return S.andamento_giocatori(_ctx.bg, _ctx.bs, sq)


def etichetta(n) -> str:
    return S.etichetta(n)


def kpi_squadra(d: dict, sq: int, n: int | None, pf=None):
    """KPI principali sul campione, con la posizione tra le squadre del campionato."""
    t = d["riepilogo"].set_index("squadra_id")
    if sq not in t.index:
        return
    me = t.loc[sq]

    def pos(col, alto=True):
        p, tot_n = S._posizione(t[col], sq, alto)
        return badge_conf((p, tot_n), d.get("naz"), col) if p else ""
    voci = [("Net rating", f"{me['net_rtg']:+.1f}", pos("net_rtg")),
            ("Offensive rating", f"{me['ortg']:.1f}", pos("ortg")),
            ("Defensive rating", f"{me['drtg']:.1f}", pos("drtg", False)),
            ("Pace", f"{me['pace']:.1f}", "possessi per 40'")]
    if S.tutte(n) and pf is not None:
        from basket import analysis as A
        voci += [("Punto a punto", pf["record_pp"], f"partite con margine ≤ {A.CLOSE_MARGIN}"),
                 ("Vittorie vs attese", f"{pf['fortuna']:+.1f}",
                  f"attese (Pythagorean) {pf['vinte_attese']:.1f}"),
                 ("Punti panchina", f"{pf['quota_punti_panchina']:.0f}%", "sul totale di squadra"),
                 ("Top 2 realizzatori", f"{pf['quota_top2']:.0f}%", "dei punti di squadra")]
    else:
        voci += [("Record", f"{int(me['vinte'])}-{int(me['perse_partite'])}", etichetta(n)),
                 ("Punti fatti", N.it(me["punti_pg"]), "a partita"),
                 ("Punti subiti", N.it(me["punti_subiti_pg"]), "a partita"),
                 ("eFG%", f"{N.it(me['efg_pct'])}%", pos("efg_pct"))]
    kpis([(k, v.replace(".", ",") if k != "Punto a punto" else v, s) for k, v, s in voci])


def _carta(v: dict) -> str:
    r = S.riga_spaccato(v)
    verso = ("tra le prime" if v["posizione"] <= 3 else "tra le ultime")
    righe = []
    for chiave, titolo in (("momenti", "Per quarto"), ("estremi", ""), ("clutch", ""), ("quintetti", "Quintetti"),
                           ("giocatori", "Giocatori")):
        if chiave in r:
            righe.append(f"<div style='margin-top:4px'>{'<b>' + titolo + '</b> · ' if titolo else ''}"
                         f"{esc(r[chiave])}</div>")
    return (f"<div class='card' style='margin-bottom:10px'><div class='h'>{esc(v['etichetta'])} · {verso}</div>"
            f"<div class='t'>{esc(v['testo'])} <span style='font-size:.95rem;font-weight:500'>"
            f"{v['posizione']}ª su {v['squadre']}" + (f" · {esc(v['naz'])}" if v.get("naz") else "")
            + f" · media {esc(v['testo_media'])}</span></div>"
            f"<div class='m'>{''.join(righe)}</div></div>")


def dove_spiccano(d: dict, n: int | None):
    section("Dove spiccano", "le voci in cui la squadra è tra le prime o le ultime tre del campionato, con il "
            f"momento della partita, i quintetti e i giocatori che le producono · {etichetta(n)}",
            key="dove_spiccano")
    if not d["dove"]:
        note_html("Nessuna voce tra le prime o le ultime tre del campionato su questo campione.")
        return
    c = st.columns(2)
    for i, v in enumerate(d["dove"]):
        with c[i % 2]:
            st.markdown(_carta(v), unsafe_allow_html=True)
    note_html("Per quarto: la stessa statistica calcolata solo sui possessi di quel quarto, dalla cronaca. "
              "Clutch: ultimi 5 minuti con scarto entro 5. Quintetti: i più usati nel campione (almeno 8 minuti "
              "sulla stagione, 3 sulle ultime partite). Giocatori: la quota sul totale di squadra.")


def tabella_momenti(d: dict, n: int | None):
    m = d["momenti"]
    section("Momenti della partita", "le statistiche chiave per quarto e nel clutch, con la posizione nel "
            f"campionato · {etichetta(n)}", key="momenti_partita")
    if m.empty:
        note_html("Cronaca non disponibile per queste partite.")
        return
    righe, con_naz = [], "ortg_naz" in m
    for x in m.itertuples():
        riga = {"Momento": x.momento, "Partite": int(x.partite),
                "Punti fatti": N.it(x.punti_pg), "Punti subiti": N.it(x.subiti_pg)}
        for k in S.COLONNE:
            v = getattr(x, k)
            p, z = getattr(x, f"{k}_pos", None), getattr(x, f"{k}_naz", None)
            riga[S.V[k][1]] = S.testo(k, v) + (
                f" ({int(p)}ª" + (f" · {int(z)}ª" if con_naz else "") + ")" if p is not None and pd.notna(p) else "")
        righe.append(riga)
    show(pd.DataFrame(righe), voci=[])
    if con_naz:
        naz = d["naz"]
        note_html(f"Due posizioni tra parentesi: nella conference ({naz['conference']}, {naz['squadre_conf']} squadre) e in "
                  f"tutta la {naz['nome']} ({naz['squadre']} squadre).")
    note_html("Tra parentesi la posizione nel campionato in quel momento della partita (1ª = valore migliore; per "
              "3PA rate 1ª = la squadra che tira di più da 3). Clutch: ultimi 5 minuti con scarto entro 5.")


def tabella_quintetti(d: dict, n: int | None):
    q = d["quintetti"]
    section("Quintetti", f"i più usati e le statistiche chiave mentre sono in campo · {etichetta(n)}",
            key="quintetti_spaccato")
    if q.empty:
        note_html("Nessun quintetto con minuti sufficienti nel campione.")
        return
    righe = []
    for x in q.itertuples():
        riga = {"Quintetto": x.giocatori, "Min": N.it(x.minuti, 0), "Partite": int(x.partite),
                "+/-": f"{int(x.plus_minus):+d}"}
        for k in ("ortg", "drtg", "net", "efg", "t3_rate", "t3_pct", "tov", "orb", "opp_efg", "opp_tov"):
            riga[S.V[k][1]] = S.testo(k, getattr(x, k))
        righe.append(riga)
    show(pd.DataFrame(righe), voci=[])
    note_html("Rating dai possessi giocati dal quintetto; le altre voci dagli eventi della cronaca mentre il "
              "quintetto è in campo. Con pochi minuti i valori oscillano molto.")


def andamento_giocatori(a: App, sq: int, ids: list | None = None):
    """Trend delle ultime 3-5 partite e rendimento nelle vittorie e nelle sconfitte, per giocatore."""
    section("I giocatori: andamento, vittorie e sconfitte", "per ogni giocatore la media della stagione, delle "
            "sue ultime 5 e 3 partite giocate e nelle vittorie e nelle sconfitte della squadra",
            key="andamento_giocatori")
    t = andamento(a.ctx, a.mtime, a.stagione, sq)
    if t.empty:
        note_html("Nessun dato per i giocatori.")
        return
    stag = t[t["campione"] == "Stagione"].sort_values("minuti", ascending=False)
    if ids is not None:
        stag = stag[stag["giocatore_id"].isin(ids)]
    stag = stag[stag["minuti_pg"] >= 10] if (stag["minuti_pg"] >= 10).any() else stag
    nomi = dict(zip(stag["giocatore_id"], stag["giocatore"]))
    if not nomi:
        return
    gid = st.selectbox("Giocatore", list(nomi), format_func=nomi.get, key=f"andamento_{sq}")
    show(S.tabella_andamento(t, gid), voci=[])
    sintesi = t[t["campione"].isin(["Ultime 5", "Stagione"]) & t["giocatore_id"].isin(list(nomi))]
    tab = sintesi.pivot_table(index="giocatore", columns="campione", values=["punti_pg", "ts_pct", "minuti_pg"])
    if not tab.empty and ("punti_pg", "Ultime 5") in tab:
        righe = []
        for g in stag["giocatore"]:
            if g not in tab.index:
                continue
            r = tab.loc[g]
            vv = t[(t["giocatore"] == g) & (t["campione"] == "Nelle vittorie")]
            ss = t[(t["giocatore"] == g) & (t["campione"] == "Nelle sconfitte")]
            righe.append({
                "Giocatore": g,
                "Punti stagione": N.it(r[("punti_pg", "Stagione")]),
                "Punti ultime 5": N.it(r[("punti_pg", "Ultime 5")]),
                "TS% stagione": N.it(r[("ts_pct", "Stagione")]),
                "TS% ultime 5": N.it(r[("ts_pct", "Ultime 5")]),
                "Punti in V": N.it(vv["punti_pg"].iloc[0]) if not vv.empty else "–",
                "Punti in S": N.it(ss["punti_pg"].iloc[0]) if not ss.empty else "–",
                "TS% in V": N.it(vv["ts_pct"].iloc[0]) if not vv.empty else "–",
                "TS% in S": N.it(ss["ts_pct"].iloc[0]) if not ss.empty else "–"})
        if righe:
            st.caption("Tutta la rotazione a colpo d'occhio")
            show(pd.DataFrame(righe), voci=[])
    note_html("Ultime 5 e 3: le ultime partite in cui il giocatore è entrato. V e S: vittorie e sconfitte della "
              "squadra nelle partite che ha giocato.")


def dove_breve(a: App, sq: int, titolo: str):
    """Riepilogo breve (home): le voci in cui la squadra spicca, con il momento più alto e più basso."""
    d = dati(a.ctx, a.mtime, a.stagione, sq, None)
    if not d["dove"]:
        return
    section(titolo, "le voci tra le prime o le ultime tre del campionato; lo spaccato completo nello Scouting")
    righe = []
    for v in d["dove"]:
        r = S.riga_spaccato(v)
        extra = r.get("estremi", "")
        righe.append(f"• <b>{esc(S.titolo_voce(v))}</b>" + (f" · {esc(extra)}" if extra else ""))
    st.markdown("<br>".join(righe), unsafe_allow_html=True)
