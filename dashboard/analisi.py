"""Sezioni di approfondimento della dashboard: rotazioni, taglia dei quintetti, momenti
della partita, origine dei punti fatti e concessi, riposo e trasferte, ultima partita,
report PDF post-partita e individuale."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import approfondimenti as X, lingua
from basket import luoghi
from basket import report_extra as R
from basket.report_pdf import slug  # noqa: F401  (riesportato per le pagine)

from .stato import App
from .ui import (ARANCIO, BLU, GRIGIO, NEUTRO, SUPERFICIE, TESTO, badge_pos, esc, it, kpis,
                 note_html, num, plot, section, short, short_coppia, show)


# ------------------------------------------------------------------ PDF

@st.cache_data(show_spinner="Preparo il PDF post-partita…", max_entries=10)
def _pdf_post(_ctx, mtime: float, stagione: str, sid: int, pid: str, obiettivi: tuple,
              situazioni_json: str = "{}", personalizza_json: str = "{}", lg: str = "it") -> tuple[bytes, list]:
    """(PDF, sezioni trovate): il post-partita con le scelte dello staff (personalizza_json)."""
    lingua.imposta(lg)
    import json
    opz = json.loads(personalizza_json)
    pdf = R.build_post_partita(_ctx, sid, pid, dict(obiettivi), situazioni=json.loads(situazioni_json),
                               personalizza=opz)
    return pdf, opz.get("_sezioni", [])


@st.cache_data(show_spinner=False, max_entries=20)
def _pdf_post_sintesi(_ctx, mtime: float, stagione: str, sid: int, pid: str, situazioni_json: str = "{}", lg: str = "it") -> bytes:
    lingua.imposta(lg)
    import json
    return R.build_post_sintesi(_ctx, sid, pid, situazioni=json.loads(situazioni_json))


def _situazioni_partita(a: App, sid: int, pid: str) -> str:
    """Le situazioni segnalate sul video in questa partita (stringa JSON: la cache si rinnova quando cambiano)."""
    import json
    from basket import situazioni as SI
    try:
        return json.dumps(SI.per_partita(a.archivio, a.club, a.ctx, sid, pid), sort_keys=True)
    except Exception:
        return "{}"


def pdf_post_sintesi(a: App, sid: int, pid: str) -> bytes:
    return _pdf_post_sintesi(a.ctx, a.mtime, a.stagione, sid, pid, _situazioni_partita(a, sid, pid), lg=lingua.attiva())


def pdf_post_partita(a: App, sid: int, pid: str, personalizza_json: str | None = None) -> bytes:
    return pdf_post_partita_sez(a, sid, pid, personalizza_json)[0]


def pdf_post_partita_sez(a: App, sid: int, pid: str, personalizza_json: str | None = None) -> tuple[bytes, list]:
    """Senza personalizza_json si usano le scelte salvate dallo staff per questa partita."""
    from . import personalizza_ui as PU
    if personalizza_json is None:
        personalizza_json = PU.json_salvate(a, "post", f"{sid}:{pid}")
    return _pdf_post(a.ctx, a.mtime, a.stagione, sid, pid, tuple(sorted(a.archivio.goals(a.club).items())),
                     _situazioni_partita(a, sid, pid), personalizza_json, lg=lingua.attiva())


@st.cache_data(show_spinner="Preparo il report del giocatore…", max_entries=20)
def _pdf_giocatore(_ctx, _hist, mtime: float, stagione: str, gid: str, sid: int, lg: str = "it") -> bytes:
    lingua.imposta(lg)
    return R.build_giocatore(_ctx, gid, sid, _hist)


def pdf_giocatore(a: App, gid: str, sid: int, hist) -> bytes:
    return _pdf_giocatore(a.ctx, hist, a.mtime, a.stagione, gid, sid, lg=lingua.attiva())


# ------------------------------------------------------------------ riposo e trasferte

def fisico_prossima(a: App, ng: dict) -> dict:
    """Giorni di riposo e km di trasferta delle due squadre per la prossima partita."""
    cal = a.ctx.calendario_fisico
    out = {}
    if cal is None or cal.empty or not ng:
        return out
    casa_citta = cal[cal["casa"] == 1].groupby("squadra_id")["citta_squadra"].agg(
        lambda s: s.value_counts().index[0] if s.notna().any() else None)
    citta_partita = casa_citta.get(ng["casa_id"])
    for sid in (ng["casa_id"], ng["ospite_id"]):
        ultima = cal[cal["squadra_id"] == sid]["data"].max()
        in_casa = sid == ng["casa_id"]
        out[sid] = X.prossima_trasferta(ultima, ng["data"], citta_partita,
                                        casa_citta.get(sid), in_casa)
    return out


def _rendimento(a: App, sid: int, colonna: str, ordine: list[str], titolo: str, desc: str):
    cal = a.ctx.calendario_fisico
    t = X.rendimento_per(a.bs_c, cal, colonna)
    if t.empty:
        return
    t = t[t["squadra_id"] == sid].copy()
    if t.empty:
        return
    t[colonna] = pd.Categorical(t[colonna], ordine, ordered=True)
    t = t.sort_values(colonna)
    section(titolo, desc)
    show(t[[colonna, "partite", "vinte", "perse_partite", "punti_pg", "punti_subiti_pg",
            "net_rtg"]].rename(columns={colonna: "Situazione", "partite": "PG", "vinte": "V",
                                         "perse_partite": "P", "punti_pg": "Punti fatti",
                                         "punti_subiti_pg": "Punti subiti",
                                         "net_rtg": "Net rating"}), voci=[])


# ------------------------------------------------------------------ scouting: approfondimenti

def sezione_fisico(a: App, sid: int):
    c1, c2 = st.columns(2)
    with c1:
        _rendimento(a, sid, "riposo", ["Ravvicinata (≤ 3 giorni)", "Normale (4-6 giorni)",
                                       "Lunga (7+ giorni)"],
                    "Riposo", "rendimento per giorni dalla partita precedente")
    with c2:
        _rendimento(a, sid, "viaggio", ["Vicina (< 250 km)", "Media (250-500 km)",
                                        "Lunga (> 500 km)"],
                    "Trasferte", "rendimento fuori casa per distanza (stima su strada)")


def sezione_rotazioni(a: App, sid: int, nomi: dict):
    rot = a.ctx.rotazioni
    sq = rot["squadre"]
    if sq.empty or sid not in set(sq["squadra_id"]):
        return
    s = sq.set_index("squadra_id").loc[sid]
    section("Rotazioni e andamento", f"dalle {int(s['partite'])} partite con quintetti verificati",
            key="rotazioni")
    from . import rotazioni_ui as RU
    nome = short(a.ctx.nomi_squadre.get(sid, ""))
    st_p = a.ctx.stints
    con_q = set(st_p.loc[st_p["squadra_id"] == sid, "partita_id"]) if st_p is not None else set()
    gare = a.bs_c[(a.bs_c["squadra_id"] == sid) & a.bs_c["partita_id"].isin(con_q)].sort_values(
        ["data", "partita_id"], ascending=False)
    scelte = {"media": "Media della stagione"} | {
        r.partita_id: f"G{r.giornata} · {'V' if r.vinta else 'P'} {int(r.punti)}-{int(r.punti_subiti)} "
                      f"vs {short(r.avversario)}" for r in gare.itertuples()}
    vista = st.selectbox("Partita", list(scelte), format_func=scelte.get, key=f"rot_vista_{sid}")
    if vista != "media":
        r = gare.set_index("partita_id").loc[vista]
        RU.mostra_partita(a.ctx, sid, int(r["avversario_id"]), vista, nome, short(r["avversario"]))
        return
    fig, n_p = RU.figura_media(a.ctx, sid, nome)
    if fig is not None:
        note_html(f"Il vantaggio medio di {nome} alla fine di ogni minuto, su {n_p} partite: sopra lo zero "
                  "in media avanti, sotto in media indietro. Passando sul grafico, in quante partite era avanti.")
        plot(fig, 260)
    base = " · ".join(nomi.get(g, g).split()[-1] for g in str(s["quintetto"]).split(","))
    kpis([("Primo cambio", f"{num(s['minuto_primo_cambio'])}'", "minuto mediano"),
          ("Giocatori in rotazione", num(s["giocatori_rotazione"]), "con almeno 5' a partita"),
          ("Quintetto base", f"{num(s['quota_quintetto_base'], 0)}%", base)])
    g = rot["griglia"]
    g = g[g["squadra_id"] == sid]
    gi = rot["giocatori"]
    gi = gi[(gi["squadra_id"] == sid)].sort_values("secondi", ascending=False)
    gi = gi[gi["minuti_pg"] * gi["partite_giocate"] >= 20]
    if g.empty or gi.empty:
        return
    ordine = list(gi["giocatore_id"])
    z = (g.pivot_table(index="giocatore_id", columns="minuto", values="quota", fill_value=0)
         .reindex(index=ordine, columns=range(40), fill_value=0))
    etich = [nomi.get(x, x) for x in z.index]
    fig = go.Figure(go.Heatmap(
        z=z.values, x=[f"{m + 1}'" for m in z.columns], y=etich, zmin=0, zmax=100,
        colorscale=[[0, SUPERFICIE], [0.5, "#9cc0ec"], [1, BLU]], xgap=1, ygap=2,
        showscale=False,
        hovertemplate="%{y}<br>minuto %{x}: in campo nel %{z:.0f}% delle partite<extra></extra>"))
    for q in (10, 20, 30):
        fig.add_vline(x=q - 0.5, line=dict(color=GRIGIO, width=1))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False, tickvals=[f"{m}'" for m in (1, 5, 10, 15, 20, 25, 30, 35, 40)])
    st.markdown('<div class="note">Più il colore è acceso, più spesso il giocatore è in campo in '
                'quel minuto. Le linee separano i quarti.</div>', unsafe_allow_html=True)
    plot(fig, max(300, 30 * len(etich) + 60))
    from basket import rotazioni_partita as RP
    pm = RP.piu_meno_stagione(a.ctx, sid).set_index("giocatore_id")
    t = gi.assign(giocatore=gi["giocatore_id"].map(nomi),
                  piu_meno=gi["giocatore_id"].map(pm["piu_meno"]),
                  piu_meno_pg=gi["giocatore_id"].map(pm["piu_meno_pg"]))
    show(t[["giocatore", "minuti_pg", "quota_titolare", "minuto_ingresso", "quota_finale", "piu_meno",
            "piu_meno_pg"]]
         .rename(columns={"giocatore": "Giocatore", "minuti_pg": "Minuti", "piu_meno": "Più/meno",
                          "piu_meno_pg": "Più/meno a partita",
                          "quota_titolare": "% da titolare", "minuto_ingresso": "Entra al minuto",
                          "quota_finale": "% in campo negli ultimi 5'"}),
         progress={"% da titolare": (0, 100), "% in campo negli ultimi 5'": (0, 100)}, voci=[])


def sezione_taglie(a: App, sid: int):
    tg = a.ctx.taglie
    if tg is None or tg.empty or sid not in set(tg["squadra_id"]):
        return
    t = tg[tg["squadra_id"] == sid]
    lo, hi = t["soglia_bassa"].iloc[0], t["soglia_alta"].iloc[0]
    section("Quintetti alti e bassi",
            f"piccolo: media fino a {num(lo, 0)} cm · grande: da {num(hi, 0)} cm in su",
            key="taglia")
    c1, c2 = st.columns([3, 2])
    with c1:
        fig = go.Figure(go.Bar(
            x=t["taglia"].astype(str), y=t["net_rtg"],
            marker=dict(color=[BLU if (v or 0) >= 0 else ARANCIO for v in t["net_rtg"]],
                        cornerradius=4),
            text=[num(v, 1, signed=True) if pd.notna(v) else "pochi minuti"
                  for v in t["net_rtg"]], textposition="outside", textfont=dict(color=TESTO),
            customdata=t[["minuti", "quota_minuti"]].values,
            hovertemplate="%{x}: Net %{y:+.1f}<br>%{customdata[0]:.0f}' (%{customdata[1]:.0f}%)"
                          "<extra></extra>"))
        fig.add_hline(y=0, line=dict(color=GRIGIO, width=1))
        fig.update_yaxes(title="Net rating")
        plot(fig, 300, bargap=0.5)
    with c2:
        show(t[["taglia", "quota_minuti", "altezza", "ortg", "drtg", "net_rtg"]]
             .assign(taglia=lambda d: d["taglia"].astype(str))
             .rename(columns={"taglia": "Quintetto", "quota_minuti": "% minuti",
                              "altezza": "Altezza media", "ortg": "ORtg", "drtg": "DRtg",
                              "net_rtg": "Net rating"}), voci=[])


def sezione_momenti(a: App, sid: int):
    m = a.ctx.momenti
    if m is None or m.empty or sid not in set(m["squadra_id"]):
        return
    t = m[m["squadra_id"] == sid]
    section("Momenti della partita", "punti fatti − subiti a partita in momenti chiave",
            key="momenti")
    cards = []
    for r in t.itertuples():
        sub = (f'<span>{esc(it(f"{num(r.fatti_pg)} fatti, {num(r.subiti_pg)} subiti"))}</span>'
               + badge_pos((r.posizione, r.squadre)))
        cards.append((r.etichetta, num(r.diff_pg, 1, signed=True), sub))
    kpis(cards)
    pf = a.profile.set_index("squadra_id")
    if "diff_dopo" in pf.columns and pd.notna(pf.loc[sid].get("diff_dopo")):
        note_html(f"Dopo i propri timeout (2 minuti successivi): differenza "
                  f"{num(pf.loc[sid]['diff_dopo'], 1, signed=True)} punti di media.", "timeout_eff")


def sezione_origini(a: App, sid: int):
    oc = a.ctx.origini_concesse
    pf = a.profile.set_index("squadra_id")
    if oc is None or oc.empty or sid not in set(oc["squadra_id"]) or \
            "punti_da_perse_pg" not in pf.columns:
        return
    o = oc.set_index("squadra_id")
    lega_oc = oc[oc["campionato_id"] == a.camp].set_index("squadra_id")
    voci = [("Da palle perse", "punti_da_perse_pg", "concessi_da_perse_pg"),
            ("Seconde occasioni", "punti_seconda_occasione_pg", "concessi_seconda_occasione_pg"),
            ("Contropiede", "punti_contropiede_pg", "concessi_contropiede_pg")]
    rows = []
    for lab, f, c in voci:
        rows.append({
            "Origine": lab, "Fatti": pf.loc[sid, f], "Media fatti": a.profile[f].mean(),
            "Posizione fatti": badge_txt(X.posizione(a.profile.set_index("squadra_id")[f], sid)),
            "Concessi": o.loc[sid, c], "Media concessi": lega_oc[c].mean(),
            "Posizione concessi": badge_txt(X.posizione(lega_oc[c], sid, piu_alto_meglio=False)),
        })
    section("Origine dei punti fatti e concessi", "a partita, dalla cronaca", key="origini")
    show(pd.DataFrame(rows), voci=[])


def sezione_mappa_tiro(a: App, sid: int):
    """Da dove tira la squadra e da dove concede, zona per zona, rispetto al campionato (solo dove la
    cronaca registra la posizione dei tiri: campionati femminili)."""
    from basket import mappa_tiro as MT
    from basket.report_pdf import _fonts
    noi, lega = MT.stagione(a.ctx, sid)
    if len(noi) < 30:
        return
    loro, _ = MT.stagione(a.ctx, sid, concessi=True)
    _fonts()
    zn, zl = MT.per_zona(noi, lega), MT.per_zona(loro, lega)
    section("Mappa di tiro", "da dove tirano e da dove concedono, rispetto alla media del campionato",
            key="mappa_tiro")
    c1, c2 = st.columns(2)
    for col, z, tit, alto in ((c1, MT.per_fascia(noi, lega), "I tiri della squadra", True),
                              (c2, MT.per_fascia(loro, lega), "I tiri concessi", False)):
        col.markdown(MT.svg(MT.campo(300, z, titolo=tit, meglio_alto=alto)), unsafe_allow_html=True)
        col.markdown(MT.svg(MT.legenda(300, meglio_alto=alto)), unsafe_allow_html=True)
    for tit, z in (("Tiri della squadra", zn), ("Tiri concessi", zl)):
        st.markdown(f"**{tit}**")
        show(pd.DataFrame({"Zona": z["Zona"], "Tiri": z["tiri"], "Quota": z["quota"], "Media quota": z["quota_lega"],
                           "% dal campo": z["pct"], "Media % dal campo": z["pct_lega"],
                           "Punti per tiro": z["ppt"].round(2), "Media punti per tiro": z["ppt_lega"].round(2)}),
             voci=[])
    note_html(f"{len(noi)} tiri con la posizione registrata. {MT.NOTA_FASCE} Colore della fascia: % rispetto alla "
              "media del campionato nella stessa fascia, blu se la squadra tira meglio (nei tiri concessi: se "
              f"concede di meno), arancio se il contrario, grigio con meno di {MT.MIN_TIRI} tiri. Nelle tabelle "
              "le zone, con i punti per tiro.")


def _da_campionato(a: App, sid: int) -> str:
    """Nota per le squadre di coppa: le tendenze dei giocatori vengono dal campionato del club."""
    from basket import azioni as AZ
    from basket.competizioni import nome_competizione
    camp = AZ.con_dettaglio(a.ctx, sid)
    if AZ.disponibile(a.ctx, sid) or not camp:
        return ""
    return f" Dalle partite di {nome_competizione(camp)}: la cronaca della coppa non registra tipo di tiro e di palla persa."


def sezione_azioni_coppa(a: App, sid: int):
    """Squadre di coppa: le tendenze dei giocatori (dal campionato del club) e le mappe di tiro dei
    giocatori (campionato e coppa insieme)."""
    from basket import azioni as AZ
    from basket import mappa_tiro as MT
    if AZ.disponibile(a.ctx, sid) or not MT.giocatori_mappa(a.ctx, sid):
        return
    section("I giocatori nel dettaglio", "tendenze e mappe di tiro, campionato e coppa insieme", key="azioni")
    t1, t2 = st.tabs(["Mappe dei giocatori", "Come segnano e perdono palla"])
    with t1:
        _mappe_giocatori(a, sid)
    with t2:
        _tendenze_giocatori(a, sid)


def _tendenze_giocatori(a: App, sid: int):
    from basket import azioni as AZ
    g = AZ.giocatori(a.ctx, sid)
    if not g.empty:
        show(pd.DataFrame({"Giocatore": g["Giocatore"], "Tiri": g["tiri"], "Assistiti": g["assistiti"],
                           "Assistiti da 2": g["assistiti_2"], "Assistiti da 3": g["assistiti_3"],
                           "Tipo di tiro più usato": g["tipo_principale"], "Quota del tipo": g["quota_tipo"],
                           "Falli subiti a partita": g["falli_subiti_pg"], "And-one": g["and_one"],
                           "Falli offensivi provocati": g["falli_off_subiti"], "Perse a partita": g["perse_pg"],
                           "Persa più frequente": g["persa_principale"]}), voci=[])
        note_html("I giocatori con almeno 25 tiri dal campo. Assistiti: quota dei canestri arrivati da un assist. "
                  "And-one: canestri segnati subendo fallo. Falli offensivi provocati: sfondamenti e blocchi "
                  "irregolari subiti." + _da_campionato(a, sid))


def _mappe_giocatori(a: App, sid: int):
    from basket import mappa_tiro as MT
    from basket.report_pdf import _fonts
    noi, _ = MT.stagione(a.ctx, sid)
    if "giocatore_id" not in noi:        # campionato senza la posizione dei tiri
        return
    conta = noi["giocatore_id"].value_counts()
    scelti = MT.giocatori_mappa(a.ctx, sid)
    if scelti:
        gid = st.selectbox("Giocatore", scelti, key=f"az_mappa_{sid}",
                           format_func=lambda g: f"{a.ctx.nomi_giocatori.get(g, g)} · {conta.get(g, 0)} tiri")
        tg, lg = MT.giocatore(a.ctx, gid, sid)
        dove = MT.fonti(tg)
        _fonts()
        st.markdown(MT.svg(MT.campo(360, MT.per_fascia(tg, lg), titolo=a.ctx.nomi_giocatori.get(gid, gid)
                                    + (f" · {dove}" if dove else ""),
                                    min_tiri=MT.MIN_TIRI_GIOCATORE)), unsafe_allow_html=True)
        st.markdown(MT.svg(MT.legenda(360)), unsafe_allow_html=True)
        note_html(f"{MT.NOTA_FASCE} Colore: % del giocatore rispetto alla media del campionato nella stessa "
                  f"fascia, da {MT.MIN_TIRI_GIOCATORE} tiri in su."
                  + (" Tiri di campionato e coppa insieme, ognuno confrontato con la media della sua lega."
                     if dove else ""))


def sezione_azioni(a: App, sid: int):
    """Le azioni nel dettaglio (Serie A e femminile): tiro per tipo, giocatori, perse e falli per tipo,
    stoppate, mappe di tiro dei giocatori."""
    from basket import azioni as AZ
    if not AZ.disponibile(a.ctx, sid):
        return
    noi, lega = AZ.tiri_squadra(a.ctx, sid)
    if len(noi) < 50:
        return
    loro, _ = AZ.tiri_squadra(a.ctx, sid, concessi=True)
    section("Le azioni nel dettaglio", "tipo di tiro, assist, contatti, palle perse e stoppate, rispetto al "
            "campionato", key="azioni")
    t1, t2, t3, t4, t5 = st.tabs(["Tiro per tipo", "Giocatori", "Perse e falli", "Stoppate", "Mappe dei giocatori"])
    with t1:
        fn, fl = AZ.per_tipo_tiro(noi, lega), AZ.per_tipo_tiro(loro, lega).set_index("tipo")
        show(pd.DataFrame({"Tipo di tiro": fn["Tipo"], "Tiri": fn["tiri"], "Quota": fn["quota"], "%": fn["pct"],
                           "Assistiti": fn["assistiti"],
                           "Concessi quota": fn["tipo"].map(fl["quota"]), "Concessi %": fn["tipo"].map(fl["pct"]),
                           "Campionato quota": fn["quota_lega"], "Campionato %": fn["pct_lega"]}), voci=[])
        note_html("Tiri dal campo per tipo, come li registra la cronaca. Quota: quanti dei tiri sono di quel tipo; "
                  "Assistiti: quanti dei canestri di quel tipo arrivano da un assist; Concessi: i tiri degli "
                  "avversari.")
    with t2:
        _tendenze_giocatori(a, sid)
    with t3:
        p, pc = AZ.perse_per_tipo(a.ctx, sid), AZ.perse_per_tipo(a.ctx, sid, concessi=True).set_index("tipo")
        if not p.empty:
            show(pd.DataFrame({"Palla persa": p["Tipo"], "A partita": p["pg"], "Media campionato": p["pg_lega"],
                               "Quota": p["quota"], "Recuperate dagli avversari": p["recuperate"],
                               "Provocate agli avversari a partita": p["tipo"].map(pc["pg"])}), voci=[])
        f = AZ.falli_per_tipo(a.ctx, sid)
        if not f.empty:
            show(pd.DataFrame({"Fallo": f["Tipo"], "A partita": f["pg"], "Media campionato": f["pg_lega"]}), voci=[])
        note_html("A partita e media del campionato a partita. Recuperate: palle perse finite in un recupero degli "
                  "avversari (aprono il contropiede).")
    with t4:
        s = AZ.stoppate(a.ctx, sid)
        d = s.get("per_tipo")
        if d is not None and not d.empty:
            show(pd.DataFrame({"Tiro da 2": d["Tipo"], "Tiri": d["tiri"], "Stoppati": d["stoppati"],
                               "Tiri avversari": d["tiri_avv"], "Avversari stoppati": d["stoppati_avv"],
                               "Media campionato": d["lega"]}), voci=[])
            righe = []
            if s.get("stoppano"):
                righe.append("Stoppano di più: " + ", ".join(f"{n} {k}" for n, k in s["stoppano"]))
            if s.get("stoppati"):
                righe.append("Vengono stoppati di più: " + ", ".join(f"{n} {k}" for n, k in s["stoppati"]))
            note_html(". ".join(righe) + ". Quota dei tiri da 2 stoppati per tipo di tiro.")
    with t5:
        _mappe_giocatori(a, sid)


def sezione_tiro_giocatore(a: App, gid: str, sid: int):
    """Pagina giocatore (Serie A e femminile): mappa di tiro a fasce e tiro per tipo."""
    from basket import azioni as AZ
    from basket import mappa_tiro as MT
    from basket.report_pdf import _fonts
    tg, lg = MT.giocatore(a.ctx, gid, sid)
    if len(tg) < 10:
        return
    dove = MT.fonti(tg)
    section("Mappa di tiro e tiro per tipo", "rispetto alla media del campionato"
            + (f" · {dove} insieme" if dove else ""), key="tiro_giocatore")
    c1, c2 = st.columns(2)
    _fonts()
    c1.markdown(MT.svg(MT.campo(320, MT.per_fascia(tg, lg), titolo=f"{int(tg['segnato'].sum())}/{len(tg)} dal campo",
                                min_tiri=MT.MIN_TIRI_GIOCATORE)), unsafe_allow_html=True)
    c1.markdown(MT.svg(MT.legenda(320)), unsafe_allow_html=True)
    mio, lega = AZ.tiri_giocatore(a.ctx, gid, sid)
    f = AZ.per_tipo_tiro(mio, lega) if len(mio) else pd.DataFrame(columns=["tiri"])
    f = f[f["tiri"] > 0]
    if len(f):
        with c2:
            show(pd.DataFrame({"Tipo di tiro": f["Tipo"], "Tiri": f["tiri"], "Quota": f["quota"], "%": f["pct"],
                               "Assistiti": f["assistiti"], "Campionato %": f["pct_lega"]}), voci=[])
    from basket.competizioni import nome_competizione
    note_html(f"{MT.NOTA_FASCE} Colore: % rispetto alla media del campionato nella stessa fascia, da "
              f"{MT.MIN_TIRI_GIOCATORE} tiri in su. Assistiti: quota dei canestri di quel tipo arrivati da un assist."
              + (" Mappa: tiri di campionato e coppa insieme, ognuno confrontato con la media della sua lega."
                 if dove else "")
              + (f" Tiro per tipo: solo {nome_competizione(mio['campionato_id'].iloc[0])}, la cronaca della coppa "
                 "non lo registra." if len(f) and (dove or not AZ.disponibile(a.ctx, sid)) else ""))


def sezione_fasi_tiro(a: App, sid: int, propria: bool = False):
    """Distribuzione ed efficienza dei tiri nelle fasi dell'azione, rispetto al campionato."""
    from plotly.subplots import make_subplots

    from basket import fasi_tiro as FT
    t = FT.tabella(a.ctx, sid, a.camp)
    if t.empty:
        return
    section("Il tiro nelle fasi dell'azione", "tre blocchi di 8 secondi stimati sul cronometro dei 24 "
            "(24-16, 15-8, 7-0) "
            "e seconde occasioni, rispetto alla media del campionato", key="fasi_tiro")
    c1, c2 = st.columns(2)
    lato = c1.radio("Tiri", ["Tirati", "Concessi agli avversari"], horizontal=True, key=f"fasi_tiro_lato_{sid}",
                    label_visibility="collapsed")
    vista = c2.radio("Vista", ["Standard · 3 blocchi da 8 secondi", "Secondo per secondo"], horizontal=True,
                     key=f"fasi_tiro_vista_{sid}", label_visibility="collapsed")
    if vista == "Secondo per secondo":
        _fasi_tiro_secondi(a, sid, concessi=lato != "Tirati")
        return
    pre = "" if lato == "Tirati" else "conc_"
    r = t[t[pre + "quota"].notna()]
    nomi = [f"<b>{n}</b><br><span style='font-size:11px;color:#6f6d66'>{s}</span>" for n, s in zip(r["nome"], r["sotto"])]
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.08,
                        subplot_titles=("Quota dei tiri", "Punti per tiro"))
    for k, (col, fmt) in enumerate(((pre + "quota", lambda v: f"{v:.0f}%".replace(".", ",")),
                                    (pre + "punti_tiro", lambda v: f"{v:.2f}".replace(".", ","))), start=1):
        rif = "lega_" + col.removeprefix("conc_")
        meglio = None if k == 1 else ((r[col] >= r[rif]) if not pre else (r[col] <= r[rif]))
        colori = [BLU] * len(r) if meglio is None else [BLU if m else "#9fb6d8" for m in meglio]
        fig.add_bar(y=nomi, x=r[col], orientation="h", marker=dict(color=colori, cornerradius=4),
                    name="Squadra", showlegend=False, row=1, col=k,
                    customdata=list(zip([fmt(v) for v in r[rif]], r[pre + "fga"].fillna(0).astype(int))),
                    hovertemplate="%{x:.2f}<br>media campionato %{customdata[0]}<br>%{customdata[1]} tiri"
                                  "<extra></extra>")
        fig.add_scatter(y=nomi, x=r[rif], mode="markers", row=1, col=k, showlegend=(k == 1),
                        name="Media del campionato",
                        marker=dict(symbol="line-ns", size=22, line=dict(width=3, color=TESTO)),
                        hovertemplate="media campionato %{x:.2f}<extra></extra>")
        # il valore dopo la barra e dopo la tacca della media, per non sovrapporsi
        fig.add_scatter(y=nomi, x=[max(v, m) for v, m in zip(r[col], r[rif])], mode="text", row=1, col=k,
                        text=[f"   {fmt(v)}" for v in r[col]], textposition="middle right",
                        textfont=dict(color=TESTO), showlegend=False, hoverinfo="skip")
        fig.update_xaxes(showgrid=False, showticklabels=False, zeroline=False, row=1, col=k,
                         range=[0, max(r[col].max(), r[rif].max()) * 1.3])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    plot(fig, 300, bargap=0.45, legend=dict(orientation="h", y=-0.08, x=0))
    voci = FT.frasi(t, a.ctx.nomi_squadre.get(sid, ""), propria)
    if voci:
        st.markdown("<br>".join(f"• {esc(v)}." for v in voci), unsafe_allow_html=True)
    show(pd.DataFrame({"Fase": t["nome"] + " · " + t["sotto"],
                       "Tiri a partita": t["tiri_pg"], "Quota": t["quota"], "Media quota": t["lega_quota"],
                       "eFG%": t["efg"], "Punti per tiro": t["punti_tiro"], "Media punti per tiro": t["lega_punti_tiro"],
                       "Concessi: quota": t["conc_quota"], "Concessi: punti per tiro": t["conc_punti_tiro"]}),
         voci=[])
    note_html("Secondi dall'inizio del possesso (rimbalzo difensivo, recupero, rimessa dopo un canestro o dopo un "
              "fallo), ricostruiti dalla cronaca: il cronometro dei 24 secondi non è registrato, quindi i valori sono una "
              "stima. Dopo un canestro subito si tolgono i secondi della rimessa (il cronometro di gioco corre, i 24 "
              "no); i tiri oltre i 24 secondi stimati (24 ripartiti per una violazione della difesa che la "
              "cronaca non registra) sono esclusi. Il confronto con la media del campionato è la lettura più "
              "solida. Barre più chiare: sotto "
              "la media del campionato in punti per tiro (sopra, per i tiri concessi).")


def _fasi_tiro_secondi(a: App, sid: int, concessi: bool):
    """Il tiro secondo per secondo della prima occasione (solo sulla piattaforma, non nei report)."""
    from plotly.subplots import make_subplots

    from basket import fasi_tiro as FT
    t = FT.tabella_secondi(a.ctx, sid, a.camp, concessi)
    if t.empty or not t["fga"].sum():
        note_html("Dati non sufficienti per la vista secondo per secondo.")
        return
    x = t["cronometro"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1, row_heights=[0.5, 0.5],
                        subplot_titles=("Quota dei tiri per secondo", "Punti per tiro (media su 3 secondi)"))
    dati = list(zip(t["fga"], t["fgm"], t["fg_pct"].fillna(0), t["punti_tiro"].fillna(0), t["tiri_pg"]))
    fig.add_bar(x=x, y=t["quota"], marker=dict(color=BLU, cornerradius=3), name="Squadra", row=1, col=1,
                customdata=dati, hovertemplate="%{x}\" sul cronometro<br>%{y:.1f}% dei tiri · %{customdata[4]:.2f} a "
                "partita<br>%{customdata[1]}/%{customdata[0]} (%{customdata[2]:.0f}%) · %{customdata[3]:.2f} punti "
                "per tiro<extra></extra>")
    fig.add_scatter(x=x, y=t["lega_quota"], mode="lines", line=dict(color=TESTO, width=2, shape="hvh"),
                    name="Media del campionato", row=1, col=1, hovertemplate="campionato %{y:.1f}%<extra></extra>")
    fig.add_scatter(x=x, y=t["punti_tiro_3s"], mode="lines+markers", line=dict(color=BLU, width=2),
                    marker=dict(size=[max(5, min(14, 4 + n / 3)) for n in t["fga"]], color=BLU), showlegend=False,
                    row=2, col=1, customdata=dati,
                    hovertemplate="%{x}\" sul cronometro<br>media su 3 secondi %{y:.2f}<br>solo questo secondo "
                                  "%{customdata[3]:.2f} su %{customdata[0]} tiri<extra></extra>")
    fig.add_scatter(x=x, y=t["lega_punti_tiro_3s"], mode="lines", line=dict(color=TESTO, width=2, dash="dot"),
                    showlegend=False, row=2, col=1, hovertemplate="campionato %{y:.2f}<extra></extra>")
    from basket import regolamento
    reg = regolamento.di_campionato(a.camp)       # dopo le tracce: i tre blocchi (24-16, 15-8, 7-0 con i 24")
    for confine in (reg.cronometro - reg.blocco - 0.5, reg.cronometro - 2 * reg.blocco - 0.5):
        fig.add_vline(x=confine, line=dict(color=GRIGIO, width=1, dash="dash"), row="all", col=1)
    fig.update_xaxes(autorange="reversed", dtick=2, title_text=regolamento.prima("secondi sul cronometro dei 24"),
                     row=2, col=1, showgrid=False)
    fig.update_xaxes(autorange="reversed", dtick=2, showgrid=False, row=1, col=1)
    fig.update_yaxes(ticksuffix="%", showgrid=True, gridcolor=SUPERFICIE, row=1, col=1)
    fig.update_yaxes(showgrid=True, gridcolor=SUPERFICIE, row=2, col=1)
    plot(fig, 540, bargap=0.25, legend=dict(orientation="h", y=1.12, x=0), hovermode="x unified",
         margin=dict(l=10, r=10, t=60, b=60))
    show(pd.DataFrame({"Cronometro": t["cronometro"].astype(str) + "\"", "Tiri": t["fga"], "Canestri": t["fgm"],
                       "Da 3 (segnati/tentati)": t["fg3m"].astype(str) + "/" + t["fg3a"].astype(str),
                       "Tiri a partita": t["tiri_pg"], "Quota": t["quota"], "Media quota": t["lega_quota"],
                       "% dal campo": t["fg_pct"], "Media % dal campo": t["lega_fg_pct"],
                       "Punti per tiro": t["punti_tiro"].map(lambda v: "–" if pd.isna(v) else f"{v:.2f}".replace(".", ",")),
                       "Media punti per tiro": t["lega_punti_tiro"].map(
                           lambda v: "–" if pd.isna(v) else f"{v:.2f}".replace(".", ","))}), voci=[])
    note_html(("Tiri concessi agli avversari" if concessi else "Tiri della squadra") + " nella prima occasione "
              "di ogni azione (le seconde occasioni sono nella vista standard), secondo per secondo dall'inizio del "
              "possesso ricostruito dalla cronaca: il cronometro dei 24 secondi non è registrato, quindi i secondi "
              "sono una stima (tolta la rimessa dopo un canestro subito; esclusi i tiri oltre i 24 secondi "
              "stimati). Con pochi tiri il singolo "
              "secondo oscilla molto: il grafico in basso usa la media su 3 secondi, la tabella i valori esatti. "
              "Le linee tratteggiate separano i tre blocchi: 24-16, 15-8 e 7-0.")


def badge_txt(pos) -> str:
    return f"{pos[0]}° su {pos[1]}" if pos else "–"


# ------------------------------------------------------------------ ultima partita (mia squadra)

def ultima_partita(a: App):
    sid = a.mia_squadra
    if sid is None:
        return
    mine = a.bs_c[a.bs_c["squadra_id"] == sid].sort_values(["data", "partita_id"],
                                                           ascending=False)
    if mine.empty:
        return
    section("Report post-partita", "cosa è andato bene e cosa no, rispetto alla stagione",
            key="post_partita")
    labels = {r.partita_id: f"G{r.giornata} · {pd.Timestamp(r.data).strftime('%d/%m')} · "
                            f"{'V' if r.vinta else 'P'} {int(r.punti)}-{int(r.punti_subiti)} "
                            f"vs {r.avversario}" for r in mine.itertuples()}
    pid = st.selectbox("Partita", list(labels), format_func=labels.get, key=f"post_{sid}")
    goals = a.archivio.goals(a.club)
    r = R.riepilogo_partita(a.ctx, sid, pid, goals)
    if r["frasi"]:
        st.markdown('<div class="frase"><b>In sintesi</b>' +
                    "<br>".join(esc(it(f)) for f in r["frasi"]) + "</div>",
                    unsafe_allow_html=True)
    if r["affidabile"]:
        rows = [{"Fattore": f["voce"], "Partita": f["partita_txt"], "Media stagione": f["media_txt"],
                 "Obiettivo": num(f["obiettivo"], f["decimali"]),
                 "Esito": "" if f["raggiunto"] is None else ("✅ raggiunto" if f["raggiunto"]
                                                             else "❌ mancato")}
                for f in r["fattori"]]
        show(pd.DataFrame(rows), voci=[])
    g = r["giocatori"]
    show(g[["giocatore", "minuti", "punti", "rimb_tot", "assist", "perse", "game_score",
            "gs_medio", "delta_gs"]].rename(columns={
                "giocatore": "Giocatore", "minuti": "Min", "punti": "Punti",
                "rimb_tot": "Rimbalzi", "assist": "Assist", "perse": "Perse",
                "game_score": "Game Score", "gs_medio": "Media stagione",
                "delta_gs": "Differenza"}), colori={"Differenza": True})
    from . import rotazioni_ui as RU
    riga = mine.set_index("partita_id").loc[pid]
    st.markdown("**Rotazioni e andamento della partita**")
    nome, avversario = short_coppia(r["squadra"], r["avversario"])
    RU.mostra_partita(a.ctx, sid, int(riga["avversario_id"]), pid, nome, avversario)
    from . import partita_avanzata_ui as PAU
    st.markdown("**Statistiche avanzate della partita**")
    PAU.render(a, sid, int(riga["avversario_id"]), pid, nome, avversario)
    verifica_chiavi(a, sid, pid)
    c1, c2 = st.columns(2)
    c1.download_button("⬇ Report post-partita (PDF)", lambda: pdf_post_partita(a, sid, pid),
                       file_name=f"post_partita_{slug(r['squadra'])}_{pid}.pdf",
                       mime="application/pdf", type="primary", width="stretch")
    c2.download_button("⬇ Post-partita in sintesi (1 pagina)", lambda: pdf_post_sintesi(a, sid, pid),
                       file_name=f"post_partita_sintesi_{slug(r['squadra'])}_{pid}.pdf",
                       mime="application/pdf", width="stretch")
    from . import personalizza_ui as PU
    PU.editor(a, "post", f"{sid}:{pid}", lambda pj: pdf_post_partita_sez(a, sid, pid, pj),
              f"post_partita_{slug(r['squadra'])}_{pid}.pdf", "il report post-partita")


@st.cache_data(show_spinner="Confronto le chiavi della vigilia con la partita…", max_entries=12)
def _verifica(_ctx, mtime: float, stagione: str, sid: int, pid: str):
    from basket import verifica_chiavi as VK
    v = VK.verifica(_ctx, sid, pid)
    return v, (VK.stagione(_ctx, sid)[1] if v is not None else pd.DataFrame())


def verifica_chiavi(a: App, sid: int, pid: str):
    """Le chiavi della vigilia contro la partita giocata, e come vanno in stagione."""
    from basket import verifica_chiavi as VK
    v, riass = _verifica(a.ctx, a.mtime, a.stagione, sid, pid)
    section("Le chiavi della vigilia: com'è andata", "suggerimenti prima della partita e riscontro in gara",
            key=None)
    if v is None:
        note_html("Per questa partita non ci sono abbastanza partite precedenti per ricostruire le chiavi.")
        return
    st.markdown('<div class="frase">' + "<br>".join(esc(f) for f in VK.frasi(v)) + "</div>",
                unsafe_allow_html=True)
    righe = VK.tabella(v)
    show(pd.DataFrame([{k: (("✅ " if x["raggiunta"] else "❌ ") + x[k]) if k == "Esito" else x[k]
                        for k in x if k != "raggiunta"} for x in righe]), voci=[])
    note_html("Le chiavi sono ricostruite con le sole partite giocate fino al giorno prima, come le avrebbe date "
              "ASSIST alla vigilia. Tiro: percentuale dal campo con le triple che valgono 1,5; palle perse, "
              "rimbalzi e liberi: numero nella partita. Punti rispetto al previsto: quanto quella chiave ha "
              "spostato il margine, con i possessi della partita.")
    if v.get("giocatori"):
        show(pd.DataFrame([{"Giocatore": g["giocatore"], "Squadra": "avversaria" if g["avversario"] else "vostra",
                            "Chiave": g["obiettivo"],
                            "In partita": "non ha giocato" if g["fatto"] is None else f"{g['fatto']:.0f}",
                            "Esito": "✅ rispettata" if g["rispettato"] else "❌ mancata"} for g in v["giocatori"]]),
             voci=[])
    if riass is not None and not riass.empty:
        st.markdown("**In stagione · quando le chiavi sono state raggiunte**")
        show(riass, voci=[])


# ------------------------------------------------------------------ mercato e giocatore

def dalla_b_alla_a2(a: App, hist: pd.DataFrame, stagione: str):
    section("Dalla B all'A2", "come cambierebbero i numeri salendo di categoria",
            key="traduzione")
    fatt = X.fattori_categoria(hist)
    n = int(fatt["coppie"].max()) if not fatt.empty else 0
    if n < X.MIN_COPPIE:
        note_html(f"Servono più giocatori passati tra B Nazionale e A2 per una stima affidabile "
                  f"(ora {n}, ne servono almeno {X.MIN_COPPIE}). La stima migliora con lo storico "
                  "2024/25 e con l'avanzare della stagione.")
        return
    righe = []
    for f in fatt.itertuples():
        if pd.isna(f.valore):
            continue
        righe.append(f"{f.etichetta}: " + (f"× {num(f.valore, 2)}" if f.tipo == "ratio"
                                            else f"{num(f.valore, 1, signed=True)} punti"))
    note_html(f"Stima dai {n} giocatori che hanno giocato in entrambe le categorie (stessa "
              "stagione o stagioni consecutive): " + " · ".join(righe) + ".")
    b = hist[(hist["stagione"] == stagione) & (hist["categoria"] == "B Nazionale")
             & (hist["minuti_pg"] >= 15) & (hist["partite"] >= 3)]
    if b.empty:
        return
    pr = X.proiezione_a2(b, fatt).sort_values("game_score_p40_a2", ascending=False).head(20)
    show(pr[["giocatore", "squadra", "eta", "ruolo", "minuti_pg", "punti_p40", "punti_p40_a2",
             "ts_pct", "ts_pct_a2", "game_score_p40", "game_score_p40_a2"]].rename(columns={
                 "giocatore": "Giocatore", "squadra": "Squadra", "eta": "Età", "ruolo": "Ruolo",
                 "minuti_pg": "Min", "punti_p40": "Punti/40 in B",
                 "punti_p40_a2": "Punti/40 attesi in A2", "ts_pct": "TS% in B",
                 "ts_pct_a2": "TS% attesa in A2", "game_score_p40": "Game Score/40 in B",
                 "game_score_p40_a2": "Game Score/40 atteso in A2"}),
         colori={"Game Score/40 atteso in A2": True})


def presenze_giocatore(a: App, gid: str, sid: int) -> tuple | None:
    pr = a.ctx.presenze
    if pr is None or pr.empty:
        return None
    r = pr[(pr["giocatore_id"] == gid) & (pr["squadra_id"] == sid)]
    if r.empty:
        return None
    r = r.iloc[0]
    sub = f"{int(r['saltate'])} saltate su {int(r['partite_periodo'])}"
    if r["senza_entrare"]:
        sub += f" · {int(r['senza_entrare'])} a referto senza entrare"
    return ("Presenze", f"{num(r['presenze_pct'], 0)}%", sub)


# ------------------------------------------------------------------ analisi del gioco (scouting)

def sezione_analisi_gioco(a: App, sid: int, nome: str):
    """Four Factors vinte/perse × casa/trasferta, ritmo imposto o subito, punti per azione dopo ogni
    evento, parziali, quando segnano i giocatori, coppie per ruolo e chi serve chi."""
    from basket import analisi_gioco as AG
    ctx = a.ctx
    m = AG.ff_matrice(ctx.bs, sid)
    if not m.empty:
        section("Four Factors · vinte e perse, in casa e in trasferta", "sulle somme delle partite di ogni gruppo",
                key="ff_matrice")
        cols = [g for g, _, _ in AG.GRUPPI_FF] + ["Stagione"]
        show(m[["voce"] + cols].rename(columns={"voce": "Voce"}), voci=[])
    d, r = AG.ritmo_partite(ctx.bs, sid)
    if not d.empty:
        section("Il ritmo partita per partita", "imposto o subito, rispetto al ritmo abituale delle due squadre",
                key="ritmo_partite")
        kpis([("Ritmo medio", num(r["media"]), f"da {num(r['min'])} a {num(r['max'])} possessi per 40'"),
              ("Variabilità", num(r["dev"]), f"deviazione standard · campionato {num(r['dev_lega'])}"),
              ("Vinte · perse", f"{num(r['vinte'])} · {num(r['perse'])}", "ritmo medio"),
              ("Imposto · subito", f"{r['imposto']} · {r['subito']}",
               f"{r['partite'] - r['imposto'] - r['subito']} con ritmi abituali troppo simili")])
        lab = [f"G{int(x.giornata)} {short(x.avversario)}<br><span style='color:{BLU if x.vinta else ARANCIO}'>"
               f"<b>{'V' if x.vinta else 'P'}</b> {x.punti}-{x.punti_subiti}</span>" for x in d.itertuples()]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=lab, y=d["media_avversaria"], mode="markers", name="ritmo abituale dell'avversaria",
                                 marker=dict(color=NEUTRO, size=8),
                                 hovertemplate="%{x}<br>ritmo abituale dell'avversaria %{y:.1f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=lab, y=d["ritmo"], mode="markers", name="ritmo della partita",
                                 marker=dict(color=BLU, size=11),
                                 hovertemplate="%{x}<br>ritmo della partita %{y:.1f}<extra></extra>"))
        fig.add_hline(y=r["media"], line=dict(color=BLU, width=1, dash="dot"))
        fig.update_layout(legend=dict(orientation="h", y=1.12))
        fig.update_yaxes(title="possessi per 40'")
        plot(fig, 320)
        note_html("Sotto ogni partita il risultato: V vinta, P persa. "
                  f"Imposto: la partita è più vicina al ritmo abituale di {esc(nome)} che a quello dell'avversaria "
                  f"(solo quando i due ritmi abituali differiscono di almeno {num(AG.SOGLIA_RITMO)} possessi).")
    f = AG.flusso(ctx.azioni, sid)
    if not f.empty:
        section("Dopo cosa · punti per azione", "in base a come nasce l'azione, dalla cronaca", key="flusso")
        t = f.assign(**{"Finale: loro": f["clutch_ppp"], "Azioni nel finale": f["clutch_n"],
                        "Finale: avversarie": f["clutch_conc_ppp"]})
        show(t[["voce", "azioni_pg", "ppp", "azioni_conc_pg", "ppp_conc", "ppp_lega", "Finale: loro",
                "Azioni nel finale", "Finale: avversarie"]]
             .rename(columns={"voce": "Come nasce l'azione", "azioni_pg": "In attacco: a partita",
                              "ppp": "In attacco: punti per azione", "azioni_conc_pg": "Avversarie: a partita",
                              "ppp_conc": "Avversarie: punti per azione", "ppp_lega": "Campionato: punti per azione"}),
             voci=[])
        note_html("Azioni ricostruite dalla cronaca (stima); un rimbalzo offensivo apre un'azione nuova. Finale: "
                  "ultimi 5' con scarto entro 5.")
    voci = AG.parziali_tabella(AG.parziali(ctx.ev, ctx.azioni, sid))
    if voci:
        section("I parziali da almeno 8-0", "come nascono e cosa succede durante", key="parziali")
        show(pd.DataFrame(voci, columns=["Voce", "Fatti", "Subiti"]), voci=[])
    q = AG.quando_segna(ctx.bg, ctx.bs, sid)
    if not q.empty:
        section("Quando segnano tanto o poco", "record e margine della squadra", key="quando_segna")
        show(q[["giocatore", "punti_pg", "soglia", "sopra_record", "sopra_margine", "sotto_record", "sotto_margine",
                "assente_record", "assente_margine"]]
             .rename(columns={"giocatore": "Giocatore", "punti_pg": "Punti a partita", "soglia": "Soglia",
                              "sopra_record": "Almeno la soglia: record", "sopra_margine": "Almeno la soglia: margine",
                              "sotto_record": "Sotto: record", "sotto_margine": "Sotto: margine",
                              "assente_record": "Senza di lui: record", "assente_margine": "Senza di lui: margine"}),
             voci=[])
        note_html("Soglia: i punti che il giocatore raggiunge in metà delle partite giocate.")
    cp = AG.coppie_ruolo(ctx, sid)
    if any(not x.empty for x in cp.values()):
        section("Le coppie · esterni e ali, lunghi", f"almeno {num(AG.MINUTI_COPPIA, 0)} minuti insieme",
                key="coppie_ruolo")
        for titolo, x in cp.items():
            if not x.empty:
                st.markdown(f"**{esc(titolo)}**")
                show(x[["coppia", "minuti", "pf", "ps", "net_rtg"]].rename(columns={
                    "coppia": "Coppia", "minuti": "Minuti", "pf": "Punti fatti", "ps": "Punti subiti",
                    "net_rtg": "Net rating"}), voci=[])


def sezione_chi_serve_chi(a: App, sid: int):
    from basket import analisi_gioco as AG
    m, cov = AG.chi_serve_chi(a.ctx.assists, a.ctx.bs, sid, n=8)
    section("Chi serve chi", "canestri assistiti: chi passa (righe) e chi segna (colonne)", key="chi_serve_chi")
    if m.empty:
        note_html("Nessun assist abbinato.")
        return
    fig = go.Figure(go.Heatmap(
        z=m.values, x=[str(c).split()[-1] for c in m.columns], y=list(m.index), text=m.values,
        texttemplate="%{text}", colorscale=[[0, SUPERFICIE], [1, BLU]], showscale=False, xgap=2, ygap=2,
        hovertemplate="%{y} → %{x}: %{z} canestri<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False, side="top")
    plot(fig, max(300, 34 * len(m) + 80))
    if cov:
        note_html(f"La cronaca collega a un canestro il {num(100 * cov, 0)}% degli assist del tabellino.")
