"""Lavagna sul video (telestrator): si apre un video dal dispositivo, lo si ferma e si disegna sul
fotogramma, come nelle trasmissioni NBA.

Il video non passa mai dal server: il componente lo apre nel browser (URL locale del file) e legge il
cronometro della grafica sul dispositivo. Disegni e momenti vivono solo nella pagina aperta. Alla
piattaforma tornano soltanto: le segnalazioni dello staff (etichetta, minuto del video e tempo di gioco)
con la sincronizzazione di quel video, salvate con la partita; le etichette del club; i giochi creati
dalle posizioni toccate sul fotogramma.
"""

import json
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from basket import tiri as T

from .stato import App, partite_df
from .ui import it, note_html

_lavagna_video = components.declare_component(
    "telestrator_assist", path=str(Path(__file__).resolve().parent / "telestrator"))

# azioni della cronaca mostrate nella lista (cambi e falli subiti restano fuori: sono rumore)
TESTI = {"tiro2_fatto": "Canestro da 2", "tiro2_sbagliato": "Tiro da 2 sbagliato",
         "tiro3_fatto": "Tripla segnata", "tiro3_sbagliato": "Tripla sbagliata",
         "tl_fatto": "Libero segnato", "tl_sbagliato": "Libero sbagliato",
         "persa": "Palla persa", "recupero": "Palla recuperata",
         "rimb_off": "Rimbalzo offensivo", "rimb_dif": "Rimbalzo difensivo",
         "assist": "Assist", "fallo": "Fallo", "fallo_tecnico": "Fallo tecnico",
         "stoppata": "Stoppata", "timeout": "Timeout"}


# tasti delle segnalazioni proposti a un club che non ha ancora scelto i suoi: tipi di azione; gli schemi
# sono quelli della sua lavagna dei giochi, finché lo staff non sceglie i suoi
AZIONI = ["Pick and roll centrale", "Pick and roll laterale", "Hand-off", "Post basso", "Isolamento",
          "Transizione", "Rimessa", "Attacco alla zona"]
MAX_DATI = 400_000            # byte per partita: segnalazioni e sincronizzazione di qualche video


def etichette_club(a: App) -> dict:
    """{"azioni": [...], "schemi": [...]} del club (un elenco salvato prima dei due livelli = tipi di azione)."""
    salvate = a.archivio.video_dati(a.club, "etichette")
    if isinstance(salvate, dict):
        out = {"azioni": salvate.get("azioni") or [], "schemi": salvate.get("schemi") or []}
        if isinstance(salvate.get("clip"), dict):
            out["clip"] = salvate["clip"]
        return out
    schemi = []
    if a.mia_squadra:
        from . import lavagna_ui
        schemi = pulisci([g.get("nome") for g in lavagna_ui.giochi(a, a.mia_squadra)])[:12]
    return {"azioni": salvate if isinstance(salvate, list) else list(AZIONI), "schemi": schemi}


def pulisci(valori) -> list[str]:
    """Nomi dei tasti: testo breve, senza doppioni, al massimo 30."""
    out = []
    for v in valori if isinstance(valori, list) else []:
        v = str(v or "").strip()[:30]
        if v and v not in out:
            out.append(v)
    return out[:30]


def pulisci_etichette(valori) -> dict:
    if isinstance(valori, list):
        valori = {"azioni": valori}
    if not isinstance(valori, dict):
        valori = {}
    out = {"azioni": pulisci(valori.get("azioni")), "schemi": pulisci(valori.get("schemi"))}
    clip = valori.get("clip")
    if isinstance(clip, dict):
        c = {}
        for k in ("prima", "dopo"):
            try:
                c[k] = max(1, min(60, int(float(clip.get(k)))))
            except (TypeError, ValueError):
                pass
        if len(c) == 2:
            out["clip"] = c
    return out


def salva_memoria(a: App, pid: str, memoria) -> bool:
    """Segnalazioni e sincronizzazione della partita, così come le manda il componente."""
    if not isinstance(memoria, dict) or not isinstance(memoria.get("segnalazioni", []), list):
        return False
    if len(json.dumps(memoria)) > MAX_DATI:
        return False
    a.archivio.set_video_dati(a.club, f"partita:{pid}", memoria)
    return True


def _partite(a: App, sid: int) -> pd.DataFrame:
    """Partite giocate dalla squadra di cui c'è la cronaca, dalla più recente."""
    pg = partite_df(a.mtime, a.stagione)
    pg = pg[(pg["squadra_casa_id"] == sid) | (pg["squadra_ospite_id"] == sid)]
    con_cronaca = set(a.ctx.ev["partita_id"]) if not a.ctx.ev.empty else set()
    return pg[pg["partita_id"].isin(con_cronaca)].sort_values(["data", "giornata"], ascending=False)


def _etichetta(r) -> str:
    return (f"{r['giornata']}ª · {it(str(r['data'])[:10])} · {r['casa']} – {r['ospite']} "
            f"{r['punti_casa']}-{r['punti_ospite']}")


def cronaca(a: App, pid: str) -> tuple[list[dict], dict]:
    """Cronaca della partita nel formato del componente: periodo, secondi dall'inizio del periodo,
    secondi reali stimati (con le pause di timeout, falli, liberi e cambi), tempo sul tabellone,
    testo, squadra, giocatore e punteggio; più la durata reale stimata di ogni periodo."""
    tutti = a.ctx.ev[a.ctx.ev["partita_id"] == pid].sort_values("n")
    reali, fine = T.tempi_reali(tutti)
    ev = tutti[tutti["tipo"].isin(TESTI)]
    nomi_g, nomi_s = a.ctx.nomi_giocatori, a.ctx.nomi_squadre
    out = []
    for r in ev.itertuples():
        p, s = int(r.periodo), float(r.secondi)
        g = r.giocatore_id if isinstance(r.giocatore_id, str) else None
        sq = nomi_s.get(r.squadra_id, "") if pd.notna(r.squadra_id) else ""
        out.append({"n": int(r.n), "p": p, "s": round(s - T.inizio_periodo(p), 1), "m": float(reali[r.Index]),
                    "cron": T.cronometro(p, s),
                    "tipo": r.tipo, "testo": TESTI[r.tipo], "sq": escape(sq),
                    "g": escape(nomi_g.get(g, "")) if g else "",
                    "pt": f"{int(r.punti_casa)}-{int(r.punti_ospite)}"
                    if pd.notna(r.punti_casa) and pd.notna(r.punti_ospite) else ""})
    return out, {int(k): round(v, 1) for k, v in fine.items()}


def eventi(a: App, pid: str) -> list[dict]:
    return cronaca(a, pid)[0]


def maglie(a: App, pid: str | None, rif: int | None) -> list[dict]:
    """Giocatori a referto con il numero di maglia (dal tabellino della partita), per i suggerimenti dei
    dettagli: prima la squadra di riferimento (quella di «Partite di»), poi l'avversaria, per numero."""
    bg = a.ctx.bg if pid else None
    if bg is None or bg.empty or "numero" not in bg:
        return []
    righe = bg[bg["partita_id"] == pid]
    nomi_g, nomi_s = a.ctx.nomi_giocatori, a.ctx.nomi_squadre
    out = []
    for r in righe.itertuples():
        nome = nomi_g.get(r.giocatore_id)
        if not nome:
            continue
        n = str(r.numero).strip() if pd.notna(r.numero) else ""
        sq = int(r.squadra_id)
        out.append({"n": n if n.isdigit() else "", "g": str(nome), "sq": str(nomi_s.get(sq, "")), "rif": sq == rif})

    def ordine(m):
        return (not m["rif"], m["sq"], int(m["n"]) if m["n"] else 1000, len(m["n"]), m["g"])
    return sorted(out, key=ordine)


def _squadre(a: App, sid: int | None, partita: pd.Series | None) -> list[dict]:
    """Squadre a cui si può intestare il gioco creato: la propria per prima, poi le avversarie
    (quella della partita scelta, oppure tutte quelle del campionato)."""
    nomi = a.ctx.nomi_squadre
    if partita is not None:
        altre = [int(partita["squadra_casa_id"]), int(partita["squadra_ospite_id"])]
    else:
        pr = a.profile
        if "campionato_id" in pr:
            pr = pr[pr["campionato_id"] == a.camp]
        altre = sorted(pr["squadra_id"].astype(int), key=lambda x: nomi.get(x, ""))
    ids = ([sid] if sid else []) + [x for x in altre if x != sid]
    return [{"id": x, "nome": escape(nomi.get(x, str(x))), "mia": x == sid} for x in ids]


def render(a: App):
    note_html("Apri il video della partita e scegli la partita qui sotto. Con «Sincronizza con il cronometro» "
              "ASSIST legge il tempo nella grafica del video e collega ogni azione della cronaca al suo momento: "
              "un tocco e rivedi l'azione intera. Mentre guardi, segnala le situazioni che vuoi ritrovare (pick and "
              "roll centrale, laterale, uno schema con il nome che decidi tu): le rivedi poi una dopo l'altra. "
              "Puoi fermare il video e disegnare sul fotogramma. Il video non viene caricato su ASSIST: con la "
              "partita si salvano solo le segnalazioni e la sincronizzazione.")
    sid = a.mia_squadra
    pid, nome, partita, chi = None, "", None, sid
    if sid:
        # anche le partite delle altre squadre (per esempio la prossima avversaria): le loro situazioni entrano
        # nello Scouting e nei report di quella squadra
        pr = a.profile
        if "campionato_id" in pr:
            pr = pr[pr["campionato_id"] == a.camp]
        nomi = a.ctx.nomi_squadre
        altre = sorted((int(x) for x in pr["squadra_id"] if int(x) != sid), key=lambda x: nomi.get(x, ""))
        chi = st.selectbox("Partite di", [sid] + altre, key="telestrator_squadra",
                           format_func=lambda x: f"{nomi.get(x, x)} (la vostra squadra)" if x == sid else nomi.get(x, str(x)),
                           help="Scegliete un'altra squadra per taggare le sue partite: le situazioni entrano nello "
                                "Scouting e nel report di quella squadra.")
        pg = _partite(a, chi)
        if not pg.empty:
            scelte = [None] + list(pg["partita_id"])
            etichette = {r["partita_id"]: _etichetta(r) for _, r in pg.iterrows()}
            pid = st.selectbox("Partita del video (per la cronaca)", scelte, key="telestrator_partita",
                               format_func=lambda x: "Nessuna: solo disegno e azioni marcate" if x is None
                               else etichette[x])
            if pid:
                partita = pg[pg["partita_id"] == pid].iloc[0]
                nome = etichette[pid]
    ev, fine = cronaca(a, pid) if pid else ([], {})
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") if pid else None
    valore = _lavagna_video(squadre=_squadre(a, sid, partita), partita_id=pid, partita_nome=escape(nome),
                            eventi=ev, fine=fine, giocatori=maglie(a, pid, chi), memoria=memoria or {},
                            etichette=etichette_club(a),
                            esito=st.session_state.get("telestrator_esito"), key="telestrator", default=None)
    _ricevi(a, valore, pid, sid)
    _consiglio()
    if pid:
        _esporta_e_importa(a, pid, chi, nome)
    from . import offline_ui
    offline_ui.sezione(a)
    come_si_usa()


def come_si_usa():
    """La spiegazione di tagging, esportazione e ASSIST offline, anche nella pagina Guida."""
    from .guida import TAGGING
    titolo, sotto, passi = TAGGING
    with st.expander(f"📘 Come si usa: {titolo.lower()}", expanded=False):
        st.caption(sotto)
        st.markdown("\n".join(f"{i}. {p}" for i, p in enumerate(passi, 1)))


def _esporta_e_importa(a: App, pid: str, sid, nome: str):
    """Sotto la lavagna: le clip della partita per Sportscode/Nacsport e Excel, e i tag fatti con ASSIST offline."""
    from basket import esporta_tag as ET
    from basket import situazioni as SI
    from basket.report_pdf import slug
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") or {}
    with st.expander("Esporta le clip o importa i tag fatti offline", expanded=False):
        sit = SI.situazioni({pid: memoria}, a.ctx.ev, int(sid) if str(sid).isdigit() else -1, tutte=True)
        base = etichette_club(a).get("clip") or {"prima": 8, "dopo": 12}
        noi = a.ctx.nomi_squadre.get(sid, "Noi") if str(sid).isdigit() else "Noi"
        if sit.empty:
            note_html("Ancora nessuna segnalazione in questa partita.")
        else:
            c1, c2 = st.columns(2)
            c1.download_button("⬇ Clip per Sportscode / Nacsport (XML)", ET.sportscode_xml(sit, base, noi=noi),
                               file_name=f"clip_{slug(nome or pid)}.xml", mime="application/xml", width="stretch",
                               help="Il formato standard delle clip: si importa in Hudl Sportscode, Nacsport, LongoMatch "
                                    "insieme allo stesso file video. Una clip per segnalazione, con tutti i dettagli.")
            c2.download_button("⬇ Tabella per Excel (CSV)", ET.csv(sit, {pid: nome}, base, noi=noi),
                               file_name=f"segnalazioni_{slug(nome or pid)}.csv", mime="text/csv", width="stretch")
            note_html(f"{len(sit)} segnalazioni. I tempi delle clip sono quelli del video su cui le avete fatte.")
        st.markdown("**Tag fatti con ASSIST offline**")
        note_html("Se avete taggato la partita senza rete con ASSIST offline (assistscouting.com/tagging), caricate qui "
                  "il «Pacchetto per ASSIST»: i tag diventano segnalazioni di questa partita, con lo stesso video.")
        f = st.file_uploader("Pacchetto per ASSIST (.json)", type=["json"], key=f"tag_offline_{pid}",
                             label_visibility="collapsed")
        if f is not None and st.session_state.get(f"tag_offline_fatto_{pid}") != f.file_id:
            try:
                nuove, categorie = ET.da_offline(json.loads(f.getvalue().decode("utf-8")))
            except (ValueError, UnicodeDecodeError) as e:
                st.error(f"File non valido: {e}")
                return
            vecchie = [s for s in memoria.get("segnalazioni", []) if isinstance(s, dict)]
            ids = {s.get("id") for s in vecchie}
            aggiunte = [s for s in nuove if s["id"] not in ids]
            memoria = {**memoria, "segnalazioni": vecchie + aggiunte}
            if not salva_memoria(a, pid, memoria):
                st.error("Troppi dati per una partita: dividete il pacchetto.")
                return
            et = etichette_club(a)
            mancanti = [c for c in categorie if c not in et["azioni"]]
            if mancanti:
                a.archivio.set_video_dati(a.club, "etichette", pulisci_etichette({**et, "azioni": et["azioni"] + mancanti}))
            st.session_state[f"tag_offline_fatto_{pid}"] = f.file_id
            st.success(f"Importate {len(aggiunte)} azioni" + (f" ({len(nuove) - len(aggiunte)} c'erano già)"
                                                              if len(nuove) > len(aggiunte) else "") + ".")
            st.rerun()


def render_libero(a, avversarie: list[dict]):
    """Senza la cronaca della Lega (B Interregionale): disegno, segnalazioni salvate con l'avversaria, giochi."""
    note_html("Apri il video della partita e scegli qui sotto l'avversaria: le segnalazioni (tipo di azione e schema) si "
              "salvano con lei e si rivedono una dopo l'altra. Puoi fermare il video e disegnare sul fotogramma, o creare "
              "un gioco della lavagna dalle posizioni dei giocatori. Il video non viene caricato su ASSIST.")
    nomi = {x["slug"]: x["nome"] for x in avversarie}
    scelta = st.selectbox("Avversaria del video (per salvare le segnalazioni)", [None] + list(nomi), key="tele_libero",
                          format_func=lambda s: "Nessuna: le segnalazioni restano solo in questa sessione" if s is None
                          else nomi[s])
    pid = f"m:{scelta}" if scelta else None
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") if pid else None
    club = a.utente.get("club") or ""
    squadre = [{"id": "club", "nome": escape(club), "mia": True}] + \
              [{"id": f"m:{s}", "nome": escape(n), "mia": False} for s, n in nomi.items()]
    valore = _lavagna_video(squadre=squadre, partita_id=pid, partita_nome=escape(nomi.get(scelta, "")),
                            eventi=[], fine={}, giocatori=[], memoria=memoria or {}, etichette=etichette_club(a),
                            esito=st.session_state.get("telestrator_esito"), key="telestrator", default=None)
    _ricevi(a, valore, pid, "club")
    _consiglio()


def _ricevi(a, valore, pid, sid):
    if isinstance(valore, dict) and valore.get("t") != st.session_state.get("telestrator_ultimo"):
        st.session_state["telestrator_ultimo"] = valore.get("t")
        if valore.get("azione") == "gioco" and isinstance(valore.get("gioco"), dict):
            rif = str(valore["riferimento"])
            a.archivio.save_play(a.club, int(rif) if rif.isdigit() else rif, valore["gioco"], a.autore)
            mia = rif == str(sid)
            st.session_state["telestrator_esito"] = {
                "t": valore["t"], "testo": "Gioco creato ✓ Lo trovi nella " +
                ("Lavagna dei vostri giochi." if mia else "lavagna dell'avversaria, nel suo scouting.")}
            st.rerun()
        # il componente tiene già tutto in memoria: si salva senza ricaricare la pagina
        elif valore.get("azione") == "video" and valore.get("partita_id") == pid and pid:
            salva_memoria(a, pid, valore.get("memoria"))
        elif valore.get("azione") == "etichette":
            a.archivio.set_video_dati(a.club, "etichette", pulisci_etichette(valore.get("etichette")))


def _consiglio():
    st.caption("Consiglio: sul telefono gira lo schermo in orizzontale; su computer usa lo schermo intero e la "
               "tastiera (spazio, frecce, Z, numeri 1–9 per le segnalazioni; Q W E R T Y per l'esito dell'ultima). Senza "
               "rete si tagga con ASSIST offline: assistscouting.com/tagging.")
