"""Pagina «Chiedi ad ASSIST»: domande in italiano sui dati, risposte con numeri, tabelle e grafici.

Il ciclo con il modello e le funzioni sui dati sono in basket/assistente.py; qui la chat, i
grafici (disegnati dalla piattaforma con i colori di ASSIST) e il limite di domande del club."""

import plotly.graph_objects as go
import streamlit as st

from basket import assistente as AS, lingua
from basket import config

from .stato import App, cache_ctx
from .ui import (ARANCIO, ACQUA, BLU, GRIGIO, TESTO, TESTO_2, documento, figura_rotazione, note_html, plot,
                 titolo_pagina)

COLORI = [BLU, ARANCIO, ACQUA, "#8a5cc2", "#c7a21c", "#d1497a", "#4f6b8a", GRIGIO]

ESEMPI = [
    "Voglio il report di scouting della prossima partita.",
    "Voglio taggare le azioni di una partita: come faccio?",
    "Prepara un allenamento di 90 minuti: 15 di riscaldamento, 30 di pick and roll 2c2, 25 di tiro, 20 di 5c5.",
    "Punti segnati partita per partita dalla mia squadra, con un grafico a linee.",
    "Quali sono le 5 squadre con il miglior rating difensivo? Fammi un grafico.",
    "Chi sono i migliori rimbalzisti offensivi del campionato (almeno 15 minuti)?",
]

K_MSG, K_VISTA = "assistente_messaggi", "assistente_vista"


def _contesto(a: App) -> str:
    righe = [f"Stagione: {a.stagione}.",
             f"Campionato dell'utente: {config.CAMPIONATI.get(a.camp, a.camp)} (campionato_id «{a.camp}»)."]
    altri = ", ".join(f"{v} («{k}»)" for k, v in config.CAMPIONATI.items() if k != a.camp)
    if altri:
        righe.append(f"Altri campionati disponibili: {altri}.")
    mia = a.mia_squadra
    if mia is not None:
        nome = a.profile.loc[a.profile["squadra_id"] == mia, "squadra"]
        if not nome.empty:
            righe.append(f"«La mia squadra» dell'utente è {nome.iloc[0]} (squadra_id {int(mia)}).")
    return "\n".join(righe)


def _decimali(valori) -> str:
    """Numeri interi senza «,0»."""
    return "0" if all(v is None or float(v).is_integer() for v in valori) else "1"


FISSE = {"giornata": "Giornata", "data": "Data", "avversario": "Avversario", "dove": "Dove", "risultato": "Risultato",
         "squadra": "Squadra", "giocatore": "Giocatore", "giocatori": "Giocatori", "squadre_nel_campionato": "Squadre",
         "partite_giocate": "Partite giocate", "media": "Media", "totale": "Totale",
         "quota_pct": "% sul totale della squadra", "media_stagione": "Media stagione", "differenza": "Differenza"}
NASCOSTE = {"squadra_id", "giocatore_id", "campionato_id"}


def leggibile(df):
    """La tabella dei dati usati con i nomi in italiano e un decimale."""
    import pandas as pd
    voci = {**AS.VOCI_GIOCATORE, **AS.VOCI_SQUADRA, **AS.VOCI_PARTITA, **AS.VOCI_INSIEME, **AS.VOCI_ROTAZIONI,
            **FISSE}

    def nome(c: str) -> str:
        if c.endswith("_posizione"):
            return f"{voci.get(c[:-10], c[:-10])} · posizione"
        return voci.get(c, c.replace("_", " "))
    out = df.drop(columns=[c for c in df.columns if c in NASCOSTE])
    for c in out.columns:
        if pd.api.types.is_float_dtype(out[c]):
            v = out[c].dropna()
            out[c] = out[c].round(0).astype("Int64") if len(v) and (v == v.round()).all() else out[c].round(1)
    return out.rename(columns={c: nome(c)[:1].upper() + nome(c)[1:] for c in out.columns})


def dati_grafico(spec: dict):
    """I numeri di un grafico in tabella: una colonna per serie (dispersione: una riga per punto)."""
    import pandas as pd
    if spec["tipo"] == "rotazione_minuti":             # una riga per giocatore, una colonna per minuto
        df = pd.DataFrame(spec["valori"], columns=[f"{m + 1}'" for m in range(40)])
        df.insert(0, "Giocatore", spec["giocatori"])
        return df
    if spec["tipo"] == "dispersione":
        righe = []
        for s in spec["serie"]:
            etich = spec["categorie"] if len(spec["categorie"]) == len(s["valori"]) else [""] * len(s["valori"])
            for e, x, y in zip(etich, s["valori_x"], s["valori"]):
                righe.append({"Serie": s["nome"], "Etichetta": e, spec["asse_x"] or "X": x, spec["asse_y"] or "Y": y})
        df = pd.DataFrame(righe)
        return df.drop(columns=[c for c in ("Serie", "Etichetta") if c in df and not df[c].astype(bool).any()])
    df = pd.DataFrame({spec["asse_x"] or "Categoria": spec["categorie"]})
    for i, s in enumerate(spec["serie"]):
        nome = s["nome"] or spec["asse_y"] or "Valore"
        df[nome if nome not in df else f"{nome} ({i + 1})"] = s["valori"]
    return df


def _nome_foglio(titolo: str, usati: set) -> str:
    """Nome valido per un foglio Excel (31 caratteri, niente []:*?/\\), senza doppioni."""
    import re
    base = re.sub(r"\s+", " ", re.sub(r"[\[\]:*?/\\]", " ", titolo)).strip(" '") or "Dati"
    nome, n = base[:31], 2
    while nome.lower() in usati:
        coda = f" ({n})"
        nome, n = base[:31 - len(coda)] + coda, n + 1
    usati.add(nome.lower())
    return nome


def excel(dati: list, grafici: list, domanda: str = "") -> bytes:
    """Le statistiche di una risposta in un file Excel: un foglio per tabella e per grafico,
    con il titolo in alto, intestazioni in grassetto e la prima riga bloccata."""
    import io
    import pandas as pd
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    fogli = [(t, leggibile(df)) for t, df in dati]
    fogli += [(f"Grafico · {g['titolo']}" if g.get("titolo") else "Grafico", dati_grafico(g)) for g in grafici]
    buf, usati = io.BytesIO(), set()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for titolo, df in fogli:
            nome = _nome_foglio(titolo, usati)
            df.to_excel(xw, sheet_name=nome, index=False, startrow=2 + bool(domanda))
            ws = xw.sheets[nome]
            ws["A1"] = titolo
            ws["A1"].font = Font(bold=True, size=13)
            if domanda:
                ws["A2"] = f"Domanda: {domanda}"
                ws["A2"].font = Font(italic=True, color="666666")
            riga = 3 + bool(domanda)
            for cella in ws[riga]:
                cella.font = Font(bold=True)
                cella.fill = PatternFill("solid", fgColor="EDEAE0")
            ws.freeze_panes = ws.cell(row=riga + 1, column=1)
            for i, c in enumerate(df.columns, 1):
                lungo = max([len(str(c))] + [len(str(v)) for v in df[c].head(200)])
                ws.column_dimensions[get_column_letter(i)].width = min(max(lungo + 2, 8), 40)
    return buf.getvalue()


def grafico(spec: dict, key: str | None = None):
    """Disegna un grafico descritto dal modello (già controllato da AS.grafico_valido)."""
    if spec["tipo"] == "rotazione_minuti":               # la mappa dello scouting, preparata da «rotazioni»
        st.markdown(f"**{lingua.t(spec['titolo'])}**")
        note_html("Per ogni giocatore e minuto della partita: in quante partite era in campo "
                  f"(su {spec['partite']} con i quintetti verificati). Le linee separano i quarti.")
        colori = [("0%", "#fffefb"), ("25%", "#cedff5"), ("50%", "#9cc0ec"), ("75%", "#639ce1"), ("100%", BLU)]
        st.markdown('<div class="note">' + " &nbsp; ".join(
            f'<span style="display:inline-block;width:12px;height:12px;background:{c};border:1px solid #e3e0d6;'
            f'vertical-align:-2px;margin-right:4px"></span>{t}' for t, c in colori)
            + f" &nbsp; {lingua.t('delle partite in campo in quel minuto')}</div>", unsafe_allow_html=True)
        plot(figura_rotazione(spec["valori"], spec["giocatori"]), max(300, 30 * len(spec["giocatori"]) + 60),
             key=key)
        return
    fig = go.Figure()
    tipo, cat = spec["tipo"], spec["categorie"]
    etichette = len(spec["serie"]) == 1 and len(cat) <= 15     # valori scritti sulle barre, se sono poche
    for i, s in enumerate(spec["serie"]):
        col = COLORI[i % len(COLORI)]
        nome = s["nome"] or None
        if tipo == "barre":
            fig.add_bar(x=cat, y=s["valori"], name=nome, marker_color=col,
                        text=s["valori"] if etichette else None, textposition="outside",
                        texttemplate="%{y:,." + _decimali(s["valori"]) + "f}", textfont=dict(color=TESTO_2, size=12), cliponaxis=False,
                        hovertemplate="%{x}: <b>%{y}</b><extra>" + (s["nome"] or "") + "</extra>")
        elif tipo == "barre_orizzontali":
            fig.add_bar(y=cat, x=s["valori"], name=nome, marker_color=col, orientation="h",
                        text=s["valori"] if etichette else None, textposition="outside",
                        texttemplate="%{x:,." + _decimali(s["valori"]) + "f}", textfont=dict(color=TESTO_2, size=12), cliponaxis=False,
                        hovertemplate="%{y}: <b>%{x}</b><extra>" + (s["nome"] or "") + "</extra>")
        elif tipo == "linee":
            fig.add_scatter(x=cat, y=s["valori"], name=nome, mode="lines+markers",
                            line=dict(color=col, width=2), marker=dict(size=8, color=col),
                            hovertemplate="%{x}: <b>%{y}</b><extra>" + (s["nome"] or "") + "</extra>")
        else:
            etich = cat if len(cat) == len(s["valori"]) else None
            fig.add_scatter(x=s["valori_x"], y=s["valori"], name=nome, mode="markers+text" if etich else "markers",
                            text=etich, textposition="top center", textfont=dict(size=11, color=TESTO_2),
                            marker=dict(size=10, color=col, line=dict(width=2, color="#ffffff")),
                            hovertemplate="%{text}<br>x %{x} · y %{y}<extra></extra>" if etich else None)
    rif = spec.get("riferimento")
    if rif and rif.get("valore") is not None:
        kw = dict(line_dash="dot", line_color=GRIGIO, line_width=1.5,
                  annotation_text=rif.get("etichetta") or "", annotation_font_color=TESTO_2)
        if tipo == "barre_orizzontali":
            fig.add_vline(x=rif["valore"], annotation_position="bottom right", **kw)
        else:
            fig.add_hline(y=rif["valore"], annotation_position="top left", **kw)
    orizz = tipo == "barre_orizzontali"
    n = max(len(cat), 1)
    plot(fig, key=key, height=max(320, 28 * n + 120) if orizz else 400,
         title=dict(text=spec["titolo"], font=dict(size=16, color=TESTO)),
         barmode="group", bargap=0.4, bargroupgap=0.1, barcornerradius=4,
         showlegend=len(spec["serie"]) > 1,
         legend=dict(orientation="h", y=-0.18 if not orizz else -0.08, x=0),
         margin=dict(l=10, r=40, t=50, b=60 if spec["asse_x"] or len(spec["serie"]) > 1 else 20),
         xaxis=dict(title=spec["asse_x"] or None, gridcolor="#ece9df", zeroline=False),
         yaxis=dict(title=spec["asse_y"] or None, gridcolor="#ece9df", zeroline=False,
                    autorange="reversed" if orizz else None),
         font=dict(color=TESTO))
    if spec.get("nota"):
        st.caption(spec["nota"])


def guida_testo(admin: bool = False) -> str:
    """La guida della piattaforma (dashboard/guida.py) in testo, per le istruzioni del modello."""
    from . import guida
    righe = []
    for titolo, descr, passi in guida.sezioni(admin):
        righe.append(f"## {titolo}: {descr}")
        righe += [f"- {p}" for p in passi]
    return "\n".join(righe)


@cache_ctx(show_spinner="Preparo il PDF della seduta…", max_entries=8)
def _pdf_seduta(_ctx, sid: int, prog_json: str, lg: str = "it") -> bytes:
    lingua.imposta(lg)
    import json
    from basket.report_allenamento import build_programma
    return build_programma(_ctx, sid, json.loads(prog_json))


def _vai(a: App, az: dict, chiave: str):
    """Pulsante che apre una pagina impostando squadra o giocatore."""
    from . import pagine as PG
    if az.get("url"):
        st.link_button(az["etichetta"], az["url"], icon=":material/open_in_new:")
        return
    stato = {}
    if az.get("squadra_id") is not None:
        stato["f_sq"] = az["squadra_id"]
    if az.get("giocatore_id"):
        stato["f_g"] = (az["giocatore_id"], az["squadra_id"])
    if st.button(az["etichetta"], key=chiave, icon=":material/arrow_forward:", type="primary",
                 on_click=PG.imposta, kwargs=stato):
        if PG.disponibile(az["pagina"]):
            st.switch_page(PG.PAGINE[az["pagina"]])
        st.session_state.pop("_vai", None)


def _report(a: App, az: dict, chiave: str):
    from basket.report_pdf import slug
    from . import lavagna_ui, nuove, personalizza_ui as PU
    sid, mia, nome = az["squadra_id"], az.get("mia"), az["squadra"]
    quando = f" · partita del {az['partita'][8:10]}/{az['partita'][5:7]}" if az.get("partita") else ""
    titolo = AS.REPORT[az["report"]]
    st.markdown(f"**{titolo[:1].upper() + titolo[1:]} · {nome}**{quando}")
    c1, c2 = st.columns(2)
    with c1:
        if az["report"] == "sintesi":
            documento(f"{chiave}_pdf", "Prepara il PDF", "⬇ Scarica la sintesi",
                      lambda: nuove._pdf_sintesi(a.ctx, a.mtime, a.stagione, sid, mia,
                                                 PU.json_salvate(a, "sintesi", sid)),
                      f"scouting_sintesi_{slug(nome)}.pdf", "application/pdf", primario=True, largo=True)
        else:
            documento(f"{chiave}_pdf", "Prepara il PDF", "⬇ Scarica il report",
                      lambda: nuove._pdf(a.ctx, a.mtime, a.stagione, sid, mia, lavagna_ui.giochi_json(a, sid),
                                         nuove.note_json(a, sid), nuove.situazioni_json(a, sid),
                                         PU.json_salvate(a, "prepartita", sid)),
                      f"scouting_{slug(nome)}.pdf", "application/pdf", primario=True, largo=True)
    with c2:
        _vai(a, {"pagina": "scouting", "squadra_id": sid, "etichetta": "Personalizza nella pagina Scouting"},
             f"{chiave}_vai")


def _seduta(a: App, az: dict, chiave: str):
    import copy
    import json
    import pandas as pd
    from basket import allenamento as A
    from basket.report_allenamento import nome_file
    from . import allenamento_ui, pagine as PG
    prog = az["programma"]
    s = prog["sedute"][0]
    st.markdown(f"**{prog['nome']}** · {A.giorno_it(s['giorno'])} · {s['durata']}' · intensità {s['intensita']}")
    orari = A.orari(s["blocchi"], s.get("inizio", ""))
    from basket import esercizi as E
    st.dataframe(pd.DataFrame([{"Orario": o, "Fase": E.FASI.get(b.get("fase"), b.get("fase") or ""),
                                "Esercizio": b["nome"], "Minuti": b["minuti"], "Note": b.get("note", "")}
                               for o, b in zip(orari, s["blocchi"])]),
                 hide_index=True, width="stretch")
    c1, c2, c3 = st.columns(3)
    with c1:
        documento(f"{chiave}_pdf", "Prepara il PDF", "⬇ Scarica il PDF",
                  lambda: _pdf_seduta(a.ctx, prog["squadra_id"], json.dumps(prog, sort_keys=True), lg=lingua.attiva()),
                  nome_file(prog), "application/pdf", primario=True, largo=True)
    if c2.button("Apri e modifica", key=f"{chiave}_apri", icon=":material/edit:", width="stretch",
                 help="Apre la seduta in «Programmi di allenamento», dove ogni campo si modifica"):
        st.session_state[allenamento_ui.CHIAVE] = copy.deepcopy(prog)
        allenamento_ui._nuova_versione()
        st.switch_page(PG.PAGINE["allenamento"])
    if c3.button("Salva nell'archivio", key=f"{chiave}_salva", icon=":material/save:", width="stretch"):
        a.archivio.save_program(a.club, prog, a.autore)
        st.toast("Seduta salvata: la trovi in «Programmi salvati».")


def _azioni(a: App, v: dict, n: int):
    for j, az in enumerate(v.get("azioni") or []):
        chiave = f"assistente_az_{n}_{j}"
        with st.container(border=True):
            if az["tipo"] == "pagina":
                _vai(a, az, chiave)
            elif az["tipo"] == "report":
                _report(a, az, chiave)
            elif az["tipo"] == "programma":
                _seduta(a, az, chiave)


def _mostra(v: dict, n: int = 0, a: App | None = None):
    with st.chat_message("user" if v["ruolo"] == "utente" else "assistant",
                         avatar=":material/person:" if v["ruolo"] == "utente" else ":material/sports_basketball:"):
        if v.get("testo"):
            st.markdown(v["testo"])
        for j, g in enumerate(v.get("grafici") or []):
            grafico(g, key=f"assistente_grafico_{n}_{j}")
        if a is not None:
            _azioni(a, v, n)
        if v.get("errore"):
            st.warning(v["errore"])
        dati, grafici = v.get("dati") or [], v.get("grafici") or []
        if dati or grafici:
            try:
                file = excel(dati, grafici, v.get("domanda", ""))
            except Exception:                           # noqa: BLE001 - la risposta resta leggibile
                file = None
            if file:
                st.download_button("⬇ Scarica i dati (Excel)", file, key=f"assistente_xlsx_{n}",
                                   file_name=f"ASSIST_dati_{n // 2 + 1}.xlsx", on_click="ignore",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   help="Un foglio per ogni tabella e per ogni grafico di questa risposta")
        if dati:
            with st.expander(f"Dati usati ({len(dati)})"):
                for titolo, df in dati:
                    st.markdown(f"**{titolo}**")
                    st.dataframe(leggibile(df), hide_index=True, width="stretch", height=min(36 * (len(df) + 1) + 4, 400))


def _segreti():
    try:
        return st.secrets
    except Exception:                                   # noqa: BLE001 - nessun secrets.toml
        return None


def _chiave_pronta() -> bool:
    return AS.prepara_chiave(_segreti())


def pagina(a: App):
    titolo_pagina("Chiedi ad ASSIST",
                  "Domande sui dati, aiuto per usare la piattaforma, report e sedute di allenamento.")
    if a.utente.get("demo"):
        note_html("«Chiedi ad ASSIST» è disponibile per gli staff dei club, non nella demo.")
        return
    if not _chiave_pronta():
        note_html("L'assistente non è ancora attivo: manca la chiave dell'API (ANTHROPIC_API_KEY) nelle "
                  "impostazioni del server.")
        if a.utente.get("ruolo") == "admin":
            nomi = AS.nomi_simili(_segreti())
            st.caption("Per l'amministratore · nomi simili trovati sul server (i valori non si mostrano):")
            if nomi:                                             # nomi tecnici: non si traducono
                st.code("\n".join(n.replace("variabile ", "env ") for n in nomi), language=None)
            else:
                st.caption("Nessuno. La variabile non arriva al programma: controlla il servizio su Render e che "
                           "sia ripartito dopo il salvataggio.")
        return

    st.session_state.setdefault(K_MSG, [])
    st.session_state.setdefault(K_VISTA, [])
    vista, messaggi = st.session_state[K_VISTA], st.session_state[K_MSG]
    limite, usate = AS.limite_giornaliero(), AS.domande_oggi(a.archivio, a.club)
    domande_conv = sum(1 for v in vista if v["ruolo"] == "utente")

    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    c1.caption(f"Ogni numero viene dai dati di ASSIST; grafici, report e sedute li prepara la piattaforma; tabelle e grafici si scaricano in Excel. "
               f"Domande del club oggi: {usate} su {limite}.")
    c1.caption("Le risposte sono generate da un sistema di intelligenza artificiale a partire dai dati di ASSIST: "
               "verifica i numeri importanti sulle pagine e nei report.")
    if vista and c2.button("Nuova conversazione", icon=":material/refresh:", width="stretch"):
        st.session_state[K_MSG], st.session_state[K_VISTA] = [], []
        st.rerun()

    if not vista:
        st.markdown("**Qualche esempio**")
        cols = st.columns(2)
        for i, e in enumerate(lingua.t(e) for e in ESEMPI):      # in inglese anche la domanda che parte
            if cols[i % 2].button(e, key=f"assistente_es_{i}", width="stretch"):
                st.session_state["assistente_domanda"] = e
                st.rerun()

    for i, v in enumerate(vista):
        _mostra(v, i, a)

    domanda = st.chat_input("Chiedi un dato, una pagina, un report o una seduta…", max_chars=800,
                            disabled=usate >= limite or domande_conv >= AS.MAX_DOMANDE_CONVERSAZIONE)
    domanda = domanda or st.session_state.pop("assistente_domanda", None)
    if usate >= limite:
        st.info(f"Il club ha usato le {limite} domande di oggi: si riparte domani.")
    elif domande_conv >= AS.MAX_DOMANDE_CONVERSAZIONE:
        st.info("Conversazione lunga: inizia una nuova conversazione per continuare.")
    if not domanda or usate >= limite or domande_conv >= AS.MAX_DOMANDE_CONVERSAZIONE:
        return

    utente = {"ruolo": "utente", "testo": domanda}
    vista.append(utente)
    _mostra(utente, len(vista) - 1)
    import anthropic

    from . import pagine as PG
    admin = PG.admin_vero(a.utente)
    with st.chat_message("assistant", avatar=":material/sports_basketball:"):
        with st.status("Leggo i dati…", expanded=False) as stato:
            def avanzamento(t):
                stato.update(label=t)
            try:
                r = AS.rispondi(anthropic.Anthropic(max_retries=3), messaggi, domanda,
                                AS.Dati(a.ctx, a.camp, a.archivio, a.club, a.mia_squadra, admin=admin), _contesto(a),
                                avanzamento, guida=guida_testo(admin))
            except anthropic.RateLimitError:
                r, err = None, "Troppe richieste in questo momento: riprova tra un minuto."
            except anthropic.AuthenticationError:
                r, err = None, "La chiave dell'API non è valida: va controllata nelle impostazioni del server."
            except anthropic.APIStatusError as e:
                r, err = None, f"Il servizio non ha risposto (errore {e.status_code}): riprova tra poco."
            except anthropic.APIConnectionError:
                r, err = None, "Connessione al servizio non riuscita: riprova tra poco."
            stato.update(label="Fatto", state="complete" if r is not None and not r.errore else "error")
    if r is None:
        vista.pop()                       # la domanda si può rifare: la conversazione resta com'era
        st.error(err)
        return
    AS.conta_domanda(a.archivio, a.club)
    if not r.errore:
        # una risposta interrotta (rifiuto, troppo lunga, troppi passaggi) non entra nel seguito
        # della conversazione: potrebbe chiudersi con una funzione senza risultato
        messaggi.extend(r.contenuto)
    vista.append({"ruolo": "assistente", "domanda": domanda, "testo": r.testo, "grafici": r.esito.grafici,
                  "dati": r.esito.dati, "azioni": r.esito.azioni, "errore": r.errore})
    st.rerun()


def riquadro_home(a: App):
    """Nella Home: una domanda ad ASSIST, che si apre nella pagina della chat."""
    from . import pagine as PG
    from .ui import sola_lettura
    if a.utente.get("demo") or sola_lettura() or not _chiave_pronta():
        return
    with st.container(border=True, key="assistente_home"):
        st.markdown("**Chiedi ad ASSIST** · un dato, una pagina, un report o una seduta di allenamento")
        with st.form("assistente_home_form", border=False, clear_on_submit=True):
            c1, c2 = st.columns([6, 1], vertical_alignment="bottom")
            testo = c1.text_input("Domanda", label_visibility="collapsed", max_chars=800,
                                  placeholder="Es. «Voglio il report sulla prossima avversaria» o «allenamento di "
                                              "90' con 30' di pick and roll»")
            invia = c2.form_submit_button("Chiedi", type="primary", width="stretch")
        cols = st.columns(3)
        scelta = next((e for i, e in enumerate(lingua.t(e) for e in ESEMPI[:3])
                       if cols[i].button(e, key=f"assistente_home_es_{i}", width="stretch", type="tertiary")), None)
        domanda = (testo.strip() if invia else "") or scelta
        if domanda:
            st.session_state["assistente_domanda"] = domanda
            st.switch_page(PG.PAGINE["assistente"])
