"""Anteprima modificabile dei report PDF: lo staff sceglie le sezioni e il loro ordine, aggiunge
una nota a ogni sezione, una nota in prima pagina e sezioni scritte da sé, guarda l'anteprima
pagina per pagina e scarica. Le scelte si possono salvare per quel report (valgono anche per il
pulsante di download e per i report via email) o come modello del club per quel tipo di report."""

import json

import pandas as pd
import streamlit as st

from basket import personalizza as PZ

from .stato import App
from .ui import note_html, riservata, sola_lettura

INIZIO, FINE = "↑ In prima pagina", "↓ In fondo al report"


def json_salvate(a: App, tipo: str, riferimento) -> str:
    """Le scelte salvate per questo report, come stringa (per le funzioni in cache)."""
    return json.dumps(PZ.salvate(a.archivio, a.club, tipo, riferimento), sort_keys=True)


@st.cache_data(show_spinner="Preparo l'anteprima…", max_entries=6)
def _pagine(pdf: bytes, scala: float = 1.1) -> list:
    """Le pagine del PDF come immagini PNG."""
    import io
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    out = []
    for i in range(len(doc)):
        buf = io.BytesIO()
        doc[i].render(scale=scala).to_pil().save(buf, format="PNG", optimize=True)
        out.append(buf.getvalue())
    doc.close()
    return out


def _etichette(sezioni: list[dict]) -> dict:
    """id → nome leggibile («Capitolo › Sezione»), unico anche con titoli ripetuti."""
    titoli = {s["id"]: s["titolo"] for s in sezioni}
    out, visti = {}, {}
    for s in sezioni:
        nome = s["titolo"][:70]
        if s.get("padre"):
            nome = f"{titoli.get(s['padre'], '')[:30]} › {nome}"
        visti[nome] = visti.get(nome, 0) + 1
        out[s["id"]] = nome if visti[nome] == 1 else f"{nome} ({visti[nome]})"
    return out


def _tabella(sezioni: list[dict], opz: dict) -> pd.DataFrame:
    escluse, note = set(opz.get("escluse") or []), opz.get("note") or {}
    ordine = {k: i for i, k in enumerate(opz.get("ordine") or [])}
    righe = []
    for i, s in enumerate(sezioni):
        breve = s["titolo"].split(" · ")[0][:60]
        righe.append({"id": s["id"], "Includi": s["id"] not in escluse,
                      "Sezione": (f"↳ {breve}" if s.get("padre") else breve.upper()),
                      "Ordine": (ordine[s["id"]] + 1) if s["id"] in ordine else i + 1,
                      "Nota dello staff": note.get(s["id"], "")})
    return pd.DataFrame(righe)


def _da_tabella(df: pd.DataFrame, agg: pd.DataFrame, nota_iniziale: str, eti_id: dict) -> dict:
    righe = df.to_dict("records")

    def testo(x) -> str:
        return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x).strip()
    opz = {"escluse": [r["id"] for r in righe if not r["Includi"]],
           "note": {r["id"]: testo(r["Nota dello staff"]) for r in righe if testo(r["Nota dello staff"])},
           "nota_iniziale": testo(nota_iniziale)}
    ordinata = df.assign(Ordine=pd.to_numeric(df["Ordine"], errors="coerce").fillna(10 ** 6)) \
        .sort_values("Ordine", kind="stable")
    if list(ordinata["id"]) != list(df["id"]):
        opz["ordine"] = list(ordinata["id"])
    aggiunte = []
    for r in agg.to_dict("records"):
        titolo, corpo = testo(r.get("Titolo")), testo(r.get("Testo"))
        if titolo or corpo:
            dove = testo(r.get("Dopo"))
            dopo = {INIZIO: PZ.INIZIO, FINE: PZ.FINE}.get(dove, eti_id.get(dove, PZ.FINE))
            aggiunte.append({"titolo": titolo, "testo": corpo, "dopo": dopo})
    opz["aggiunte"] = aggiunte
    return PZ.pulite(opz)


def editor(a: App, tipo: str, riferimento, crea, file_name: str, nome: str = "il report"):
    """crea(personalizza_json) -> (pdf, sezioni): la funzione in cache che costruisce il report.

    Si apre con un interruttore: finché è spento non si costruisce niente (pagina veloce)."""
    k = f"pz_{tipo}_{riferimento}"
    if sola_lettura():                   # accesso dimostrativo: il report su misura non si costruisce
        riservata("Il report su misura: le sezioni scelte e ordinate dallo staff, con note e pagine proprie.")
        return
    if not st.toggle(f"✏️ Personalizza {nome} prima di scaricarlo", key=f"{k}_on",
                     help="Togli o sposta le sezioni, aggiungi note e sezioni tue, guarda l'anteprima e scarica."):
        return
    if k not in st.session_state:
        st.session_state[k] = PZ.salvate(a.archivio, a.club, tipo, riferimento)
        st.session_state[f"{k}_v"] = 0
    opz = st.session_state[k]
    pdf, sezioni = crea(json.dumps(opz, sort_keys=True))
    eti = _etichette(sezioni)
    eti_id = {v: kk for kk, v in eti.items()}
    v = st.session_state[f"{k}_v"]

    sx, dx = st.columns([5, 6], gap="large")
    with sx:
        st.markdown("**1 · Sezioni e note**")
        note_html("Togli la spunta per eliminare una sezione (un capitolo tolto porta via le sue sezioni), cambia il "
                  "numero in «Ordine» per spostarla, scrivi una nota: compare in un riquadro arancio in fondo "
                  "all'apertura della sezione.")
        with st.form(f"{k}_form_{v}", border=False):
            nota_iniziale = st.text_area("Nota in prima pagina", value=opz.get("nota_iniziale", ""), height=80,
                                         placeholder="Es. Riunione giovedì alle 18, video alle 19.")
            df = st.data_editor(
                _tabella(sezioni, opz), hide_index=True, width="stretch", key=f"{k}_tab_{v}",
                column_order=["Includi", "Ordine", "Sezione", "Nota dello staff"],
                disabled=["Sezione"],
                column_config={
                    "Includi": st.column_config.CheckboxColumn(width="small"),
                    "Ordine": st.column_config.NumberColumn(width="small", min_value=1, step=1,
                                                            help="Le sezioni si ordinano tra quelle dello stesso capitolo"),
                    "Sezione": st.column_config.TextColumn(width="medium",
                                                           help="In maiuscolo i capitoli, con ↳ le loro sezioni"),
                    "Nota dello staff": st.column_config.TextColumn(width="large", max_chars=1500)})
            st.markdown("**2 · Sezioni scritte dallo staff**")
            posti = [INIZIO] + list(eti.values()) + [FINE]
            agg = pd.DataFrame([{"Titolo": x.get("titolo", ""), "Testo": x.get("testo", ""),
                                 "Dopo": {PZ.INIZIO: INIZIO, PZ.FINE: FINE}.get(x.get("dopo"), eti.get(x.get("dopo"), FINE))}
                                for x in opz.get("aggiunte") or []],
                               columns=["Titolo", "Testo", "Dopo"])
            agg = st.data_editor(
                agg, num_rows="dynamic", hide_index=True, width="stretch", key=f"{k}_agg_{v}",
                column_config={"Titolo": st.column_config.TextColumn(width="medium", max_chars=120),
                               "Testo": st.column_config.TextColumn(width="large", max_chars=3000),
                               "Dopo": st.column_config.SelectboxColumn("Dove", options=posti, default=FINE,
                                                                        width="medium", required=True)})
            if st.form_submit_button("Aggiorna l'anteprima", type="primary", width="stretch"):
                st.session_state[k] = _da_tabella(df, agg, nota_iniziale, eti_id)
                st.session_state[f"{k}_v"] = v + 1
                st.rerun()
        c1, c2, c3 = st.columns(3)
        if c1.button("💾 Salva", key=f"{k}_salva", width="stretch",
                     help="Salva queste scelte per questo report: valgono anche per il pulsante di download e "
                          "per i report che arrivano via email."):
            PZ.salva_bozza(a.archivio, a.club, tipo, riferimento, opz)
            st.toast("Scelte salvate per questo report.")
        if c2.button("Usa come modello", key=f"{k}_modello", width="stretch",
                     help="Le sezioni tolte e l'ordine diventano il modello del club per tutti i report di "
                          "questo tipo (le note restano solo su questo report)."):
            PZ.salva_modello(a.archivio, a.club, tipo, opz)
            st.toast("Modello del club salvato.")
        if c3.button("↺ Standard", key=f"{k}_reset", width="stretch",
                     help="Torna al report standard: cancella note, sezioni aggiunte e scelte di questo report."):
            PZ.salva_bozza(a.archivio, a.club, tipo, riferimento, {})
            st.session_state[k] = {}
            st.session_state[f"{k}_v"] = v + 1
            st.rerun()
    with dx:
        pagine = _pagine(pdf)
        st.download_button(f"⬇ Scarica {nome} personalizzato ({len(pagine)} pagine)", pdf, file_name=file_name,
                           mime="application/pdf", type="primary", width="stretch", key=f"{k}_dl_{v}",
                           on_click="ignore")
        if not PZ.pulite(opz):
            st.caption("Anteprima del report standard: nessuna modifica.")
        with st.container(height=900, border=True):
            for i, png in enumerate(pagine, start=1):
                st.image(png, caption=f"Pagina {i}", width="stretch")
