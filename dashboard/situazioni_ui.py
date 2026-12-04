"""Efficienza delle situazioni segnalate dallo staff nella Lavagna sul video, per tipo di azione, per schema o
per le due cose insieme (una non esclude l'altra). In La mia squadra per la propria squadra, nello Scouting per
l'avversaria (le sue partite che lo staff ha guardato e segnato)."""

import pandas as pd
import streamlit as st

from basket import situazioni as SI

from .stato import App
from .ui import note_html, section, show

VISTE = {"Tipo di azione": ["azione"], "Sotto-situazione": ["sotto"], "Azione e sotto-situazione": ["azione", "sotto"],
         "Schema": ["schema"], "Azione e schema insieme": ["azione", "schema"],
         "Zona del tiro": ["zona"], "Cronometro dei 24": ["cron24"], "Giocatore": ["giocatore"]}
NOMI = {"azione": "Tipo di azione", "sotto": "Sotto-situazione", "schema": "Schema", "zona": "Zona del tiro", "cron24": "Cronometro dei 24",
        "giocatore": "Giocatore"}


def _f(x, d=1):
    return "–" if pd.isna(x) else f"{x:.{d}f}".replace(".", ",")


def render(a: App, sid: int, nome: str | None = None):
    """nome: squadra avversaria (Scouting); senza, la propria squadra."""
    section("Situazioni segnalate sul video", "come finiscono le situazioni che lo staff segna nella Lavagna sul "
            "video: per tipo di azione, per schema o per tutte e due")
    sit = SI.situazioni(SI.memorie_club(a.archivio, a.club), a.ctx.ev, sid)
    if sit.empty and nome:
        note_html(f"Ancora nessuna situazione segnalata nelle partite di {nome}. Nella Lavagna sul video scegli una "
                  "loro partita, carica il video e tagga le loro azioni (tipo di gioco, giocatore, esito): qui vedrai "
                  "quanto rendono, e la tabella entra nel report PDF per la riunione tecnica.")
        return
    if sit.empty:
        note_html("Ancora nessuna situazione segnalata nelle vostre partite. Nella Lavagna sul video scegli la "
                  "partita, carica il video e, mentre guardi, tagga ogni azione con il tipo di gioco, il giocatore e "
                  "l'esito: qui vedrai quanti punti porta ogni situazione.")
        return
    c1, c2 = st.columns(2)
    scelte = [nome, "I loro avversari"] if nome else ["Noi", "Gli avversari"]
    chiave = f"sit_{'avv_' + str(sid) if nome else 'mia'}"
    chi = c1.radio("In attacco", scelte, horizontal=True, key=chiave + "_chi")
    vista = c2.radio("Raggruppa per", list(VISTE), horizontal=True, key=chiave + "_vista")
    attacco = "noi" if chi == scelte[0] else "loro"
    per = VISTE[vista]
    tab = SI.riepilogo(sit, per, attacco)
    contate = sit[sit["attacco"] == attacco]
    senza_tempo = int((~sit["con_tempo"] & sit["esito"].isna()).sum())
    senza_esito = int((sit["con_tempo"] & sit["esito"].isna()).sum())
    soggetto = (nome if attacco == "noi" else f"gli avversari di {nome}") if nome else \
        ("voi" if attacco == "noi" else "gli avversari")
    note_html(f"{len(contate)} situazioni con {soggetto} in attacco, in "
              f"{contate['partita_id'].nunique()} partite. Si contano i punti segnati in quel possesso (canestro, "
              "liberi, anche dopo un rimbalzo offensivo) ogni 100 situazioni. Con meno di 5 situazioni il dato è "
              "solo indicativo.")
    if "sotto" in per and not tab.empty:
        note_html("Sotto-situazioni: quelle segnate con il 2° livello dei tasti dentro l'azione; un'azione con più "
                  "sotto-situazioni conta in ognuna, quindi le quote possono superare il 100%.")
    if tab.empty:
        note_html("Nessuna situazione con questo raggruppamento: le sotto-situazioni si segnano con il 2° livello dei "
                  "tasti nella Lavagna sul video; per «Azione e schema insieme» servono situazioni con "
                  "tipo di gioco e schema; zona, cronometro dei 24 e giocatore si scrivono nella scheda dell'azione della Lavagna sul video.")
    else:
        out = pd.DataFrame({NOMI[k]: tab[k] for k in per})
        out["Situazioni"] = tab["situazioni"].astype(int)
        out["Punti"] = tab["punti"].astype(int)
        out.insert(1, "Quota", (100 * tab["situazioni"] / tab["situazioni"].sum()).round(0).astype(int).astype(str) + "%")
        out["Punti ogni 100"] = (100 * tab["punti_per_situazione"]).round(0).astype(int)
        out["% al tiro"] = [f"{_f(p, 0)}%" if pd.notna(p) else "–" for p in tab["perc_tiro"]]
        out["Canestri / tiri"] = [f"{int(c)}/{int(t)}" for c, t in zip(tab["canestri"], tab["tiri"])]
        out["Palle perse"] = tab["perse"].astype(int)
        out["Finite ai liberi"] = tab["liberi"].astype(int)
        out["Partite"] = tab["partite"].astype(int)
        if len(per) == 1:
            _grafici(tab, per[0], attacco == "noi")
        show(out.reset_index(drop=True), progress={"Situazioni": (0, None)}, voci=[])
    if senza_tempo or senza_esito:
        note_html("Non contate: " + ", ".join(
            x for x in [f"{senza_tempo} segnalazioni senza esito né tempo di gioco" if senza_tempo else "",
                        f"{senza_esito} senza una fine del possesso nella cronaca entro 24 secondi" if senza_esito else ""]
            if x) + ". L'esito si scrive nella scheda dell'azione della Lavagna sul video («Modifica» nell'elenco).")
    if (sit["fonte"] == "staff").any():
        note_html(f"{int((sit['fonte'] == 'staff').sum())} situazioni con l'esito scritto dallo staff (senza la cronaca).")
    _esporta(a, sit, sid, nome)


def _grafici(tab: pd.DataFrame, per: str, attacco: bool):
    """Le più usate (quota sul totale) e uso ed efficacia (situazioni e punti ogni 100), numerate allo stesso modo."""
    import plotly.graph_objects as go

    from .ui import BLU, SUPERFICIE, TESTO, plot
    t = tab.sort_values(["situazioni", per], ascending=[False, True]).head(12).reset_index(drop=True)
    t["n"] = range(1, len(t) + 1)
    t["quota"] = 100 * t["situazioni"] / tab["situazioni"].sum()
    t["p100"] = 100 * t["punti_per_situazione"]
    etich = [f"{i}. {x}" for i, x in zip(t["n"], t[per])]
    c1, c2 = st.columns(2)
    with c1:
        fig = go.Figure(go.Bar(y=etich[::-1], x=t["quota"][::-1], orientation="h", marker=dict(color=BLU, cornerradius=4),
                               text=[f"{q:.0f}% · {n}" for q, n in zip(t["quota"][::-1], t["situazioni"][::-1])],
                               textposition="outside", textfont=dict(color=TESTO),
                               hovertemplate="%{y}: %{x:.0f}% delle situazioni<extra></extra>"))
        fig.update_xaxes(showgrid=False, showticklabels=False, range=[0, t["quota"].max() * 1.35])
        fig.update_yaxes(showgrid=False)
        plot(fig, 60 + 28 * len(t), title=dict(text="Le più usate · quota sul totale", font=dict(size=13), x=0),
             margin=dict(l=10, r=10, t=40, b=10))
    with c2:
        fig = go.Figure(go.Scatter(x=t["situazioni"], y=t["p100"], mode="markers+text", text=t["n"].astype(str),
                                   textfont=dict(color="white", size=11), marker=dict(size=24, color=BLU),
                                   customdata=list(zip(t[per], t["punti"], t["situazioni"])),
                                   hovertemplate="%{customdata[0]}<br>%{customdata[2]} situazioni · %{customdata[1]} punti"
                                                 "<br>%{y:.0f} punti ogni 100<extra></extra>"))
        fig.update_xaxes(title_text="situazioni (più a destra = usata di più)", showgrid=False, rangemode="tozero")
        fig.update_yaxes(title_text="punti ogni 100" + ("" if attacco else " concessi"), gridcolor=SUPERFICIE,
                         rangemode="tozero")
        plot(fig, max(280, 80 + 28 * len(t)), title=dict(text="Uso ed efficacia · il numero è quello delle barre",
                                                           font=dict(size=13), x=0),
             margin=dict(l=10, r=10, t=40, b=50))


def _esporta(a: App, sit: pd.DataFrame, sid: int, nome: str | None):
    from basket import esporta_tag as ET
    from basket.report_pdf import slug
    from .telestrator_ui import etichette_club
    nomi = _nomi_partite(a, sit["partita_id"].unique())
    base = etichette_club(a).get("clip") or {"prima": 8, "dopo": 12}
    squadra = nome or a.ctx.nomi_squadre.get(sid, "noi")
    st.download_button("⬇ Tutte le situazioni per Excel (CSV)", ET.csv(sit, nomi, base, noi=squadra, loro="Avversari"),
                       file_name=f"situazioni_{slug(squadra)}.csv", mime="text/csv", key=f"sit_csv_{sid}_{bool(nome)}",
                       help="Una riga per segnalazione con tutti i campi. Le clip per Sportscode e Nacsport si esportano "
                            "partita per partita dalla Lavagna sul video.")


def _nomi_partite(a: App, pids) -> dict:
    bs = a.ctx.bs
    out = {}
    for pid in pids:
        r = bs[bs["partita_id"] == pid]
        if not r.empty:
            x = r.iloc[0]
            out[pid] = f"{x['squadra']} – {x['avversario']} ({int(x['giornata'])}ª, {str(x['data'])[:10]})"
    return out
