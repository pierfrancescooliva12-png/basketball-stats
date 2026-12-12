"""Lavagna sul video: lo stesso banco di tagging di ASSIST offline (tipo di gioco, giocatore, esito; elenco,
matrice, mappa dei tiri, giocatori, esportazione), più il disegno sul fotogramma e il gioco creato dal video.

Il video non passa mai dal server: il componente lo apre nel browser (URL locale del file). Disegni e momenti
vivono solo nella pagina aperta. Alla piattaforma tornano soltanto: le azioni taggate (tipo di gioco, schema,
minuto del video, quarto e tempo di gioco, lato, giocatori, esito, zona), salvate con la partita; le etichette
del club (tipi di gioco, schemi, numeri di maglia, durata delle clip); i giochi creati dalle posizioni toccate
sul fotogramma.
"""

import hashlib
import json
import re
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from basket import lingua, regolamento

from .stato import App, partite_df
from .ui import it, note_html

_lavagna_video = components.declare_component(
    "telestrator_assist", path=str(Path(__file__).resolve().parent / "telestrator"))

# tipi di gioco proposti a un club che non ha ancora scelto i suoi (come in ASSIST offline); gli schemi sono
# quelli della sua lavagna dei giochi, finché lo staff non sceglie i suoi
AZIONI = ["Pick and roll · palleggiatore", "Pick and roll · bloccante", "Isolamento", "Post basso", "Transizione",
          "Tiro piazzato (spot-up)", "Consegnato (hand-off)", "Uscita dai blocchi", "Taglio", "Rimbalzo offensivo"]
MAX_DATI = 400_000            # byte per partita: le azioni taggate


def etichette_club(a: App) -> dict:
    """{"azioni": [...], "schemi": [...], "giocatori": {"nostri", "loro"}, "clip"} del club (un elenco salvato
    prima dei due livelli = tipi di azione)."""
    salvate = a.archivio.video_dati(a.club, "etichette")
    if isinstance(salvate, dict):
        out = {"azioni": salvate.get("azioni") or [], "schemi": salvate.get("schemi") or []}
        for k in ("clip", "giocatori"):
            if isinstance(salvate.get(k), dict):
                out[k] = salvate[k]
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
    gi = valori.get("giocatori")
    if isinstance(gi, dict):
        out["giocatori"] = {k: numeri(gi.get(k)) for k in ("nostri", "loro")}
    return out


# ------------------------------------------------------------------ mappa dei tasti di ogni utente
# Ogni tasto ha un 1° livello (situazione, schema o comando) e, per i tasti di situazione o liberi, un 2° livello:
# la sotto-situazione che il tasto segna dentro un'azione aperta. «dentro» cambia il 2° livello solo dentro una
# certa situazione (per chi vuole una mini-tastiera per ogni situazione).
TASTO = re.compile(r"^(F([1-9]|1[0-2])|[A-Z0-9]|[,.\-]|Spazio|←|→|↑|↓|Invio|Canc)$")
COMANDI = {"esito": {"2", "3", "x", "p", "f", "o"}, "lato": {"A", "D"}, "quarto": {"1", "2", "3", "4", "S"},
           "video": {"play", "-5", "+5", "-f", "+f", "lento"}, "clip": {"inizio", "fine"},
           "modifica": {"elimina", "disegna", "annullaDisegno"}}
CON_NOME = {"sit", "schema"}                 # 1° livello con un nome scelto dall'allenatore
MAX_SITUAZIONI_DENTRO = 40


def _nome(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:30]


def pulisci_tasti(v) -> dict | None:
    """La mappa dei tasti così come la manda il componente, ripulita: tasti ammessi, funzioni note, nomi brevi."""
    if not isinstance(v, dict) or not isinstance(v.get("tasti", {}), dict):
        return None
    tasti = {}
    for k, t in list(v.get("tasti", {}).items())[:80]:
        if not TASTO.match(str(k)) or not isinstance(t, dict):
            continue
        f, val, sotto = str(t.get("f") or ""), _nome(t.get("v")), _nome(t.get("s"))
        if f in CON_NOME and not val:
            f = ""
        if f and f not in CON_NOME and (f not in COMANDI or val not in COMANDI[f]):
            continue
        riga = {"f": f, "v": val if f else ""}
        if sotto and f in ("", "sit"):         # i comandi fanno sempre la stessa cosa: niente 2° livello
            riga["s"] = sotto
        if f or "s" in riga:
            tasti[str(k)] = riga
    dentro = {}
    for sit, m in list((v.get("dentro") or {}).items() if isinstance(v.get("dentro"), dict) else [])[:MAX_SITUAZIONI_DENTRO]:
        sit = _nome(sit)
        if not sit or not isinstance(m, dict):
            continue
        sotto = {str(k): _nome(x) for k, x in list(m.items())[:80] if TASTO.match(str(k)) and _nome(x)
                 and tasti.get(str(k), {}).get("f", "") in ("", "sit")}
        if sotto:
            dentro[sit] = sotto
    return {"versione": 1, "tasti": tasti, "dentro": dentro, "numeri": v.get("numeri", True) is not False}


def chiave_tasti(a: App) -> str:
    """Dove si salva la mappa dei tasti dell'utente (il nome utente non compare in chiaro)."""
    chi = str(a.utente.get("username") or a.autore or "demo").strip().lower()
    return "tasti:" + hashlib.sha256(chi.encode("utf-8")).hexdigest()[:24]


def tasti_utente(a: App) -> dict | None:
    t = a.archivio.video_dati(a.club, chiave_tasti(a))
    return pulisci_tasti(t) if t else None


def numeri(valori) -> list[str]:
    """Numeri di maglia scritti dallo staff (quando la partita non ha il tabellino): da 1 a 3 cifre, al massimo 20."""
    out = []
    for v in valori if isinstance(valori, list) else []:
        v = str(v or "").strip().lstrip("#")
        if v.isdigit() and len(v) <= 3 and v not in out:
            out.append(v)
    return out[:20]


def salva_memoria(a: App, pid: str, memoria) -> bool:
    """Azioni taggate della partita, così come le manda il componente."""
    if not isinstance(memoria, dict) or not isinstance(memoria.get("segnalazioni", []), list):
        return False
    if len(json.dumps(memoria)) > MAX_DATI:
        return False
    a.archivio.set_video_dati(a.club, f"partita:{pid}", memoria)
    return True


def _partite(a: App, sid: int) -> pd.DataFrame:
    """Partite giocate dalla squadra, dalla più recente."""
    pg = partite_df(a.mtime, a.stagione)
    pg = pg[(pg["squadra_casa_id"] == sid) | (pg["squadra_ospite_id"] == sid)]
    return pg.sort_values(["data", "giornata"], ascending=False)


def _etichetta(r) -> str:
    return (f"{r['giornata']}ª · {it(str(r['data'])[:10])} · {r['casa']} – {r['ospite']} "
            f"{r['punti_casa']}-{r['punti_ospite']}")


def maglie(a: App, pid: str | None, rif: int | None) -> list[dict]:
    """Giocatori a referto con il numero di maglia (dal tabellino della partita), per i suggerimenti dei
    dettagli: prima la squadra di riferimento (quella di «Partite di»), poi l'avversaria, per numero."""
    bg = a.ctx.bg_tutti if pid else None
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
    note_html("Scegli la partita qui sotto e carica il video: mentre guardi tagga ogni azione con la situazione "
              "(tasti 1–0), le sotto-situazioni (2° livello dei tasti), il giocatore e l'esito (Q W E R T Y). Con "
              "«⌨ Tasti» assegni a ogni tasto la funzione che preferisci: la mappa è solo tua. A destra l'elenco delle "
              "azioni, la matrice, la mappa dei tiri e l'esportazione per Sportscode ed Excel. Con «Disegna» fermi il "
              "video e disegni sul fotogramma. Il video non viene caricato su ASSIST: con la partita si salvano solo "
              "le azioni taggate.")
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
            pid = st.selectbox("Partita del video", scelte, key="telestrator_partita",
                               format_func=lambda x: "Nessuna: le azioni restano solo in questa pagina" if x is None
                               else etichette[x])
            if pid:
                partita = pg[pg["partita_id"] == pid].iloc[0]
                nome = etichette[pid]
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") if pid else None
    valore = _lavagna_video(squadre=_squadre(a, sid, partita), partita_id=pid, partita_nome=nome,
                            giocatori=maglie(a, pid, chi), memoria=memoria or {},
                            etichette=etichette_club(a), tasti=tasti_utente(a),
                            esito=st.session_state.get("telestrator_esito"), traduzioni=lingua.voci_componenti(),
                            cron=regolamento.di_campionato(a.camp).fasce("-"), key="telestrator", default=None)
    _ricevi(a, valore, pid, sid)
    _consiglio()
    if pid:
        _importa(a, pid)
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


def _importa(a: App, pid: str):
    """Sotto la lavagna: i tag fatti senza rete con ASSIST offline diventano azioni di questa partita."""
    from basket import esporta_tag as ET
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") or {}
    with st.expander("Importa i tag fatti con ASSIST offline", expanded=False):
        note_html("Se avete taggato la partita senza rete con ASSIST offline (assistscouting.com/tagging), caricate qui "
                  "il «Pacchetto per ASSIST»: i tag diventano azioni di questa partita, con lo stesso video.")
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
    note_html("Scegli qui sotto l'avversaria e carica il video: le azioni taggate (tipo di gioco, giocatore, esito) si "
              "salvano con lei. I numeri di maglia si scrivono in «Categorie, schemi e giocatori dello staff». Con "
              "«Disegna» fermi il video e disegni sul fotogramma. Il video non viene caricato su ASSIST.")
    nomi = {x["slug"]: x["nome"] for x in avversarie}
    scelta = st.selectbox("Avversaria del video (per salvare le segnalazioni)", [None] + list(nomi), key="tele_libero",
                          format_func=lambda s: "Nessuna: le segnalazioni restano solo in questa sessione" if s is None
                          else nomi[s])
    pid = f"m:{scelta}" if scelta else None
    memoria = a.archivio.video_dati(a.club, f"partita:{pid}") if pid else None
    club = a.utente.get("club") or ""
    squadre = [{"id": "club", "nome": escape(club), "mia": True}] + \
              [{"id": f"m:{s}", "nome": escape(n), "mia": False} for s, n in nomi.items()]
    valore = _lavagna_video(squadre=squadre, partita_id=pid, partita_nome=nomi.get(scelta, ""),
                            giocatori=[], memoria=memoria or {}, etichette=etichette_club(a),
                            tasti=tasti_utente(a), esito=st.session_state.get("telestrator_esito"), traduzioni=lingua.voci_componenti(),
                            cron=regolamento.di_campionato(a.camp).fasce("-"), key="telestrator", default=None)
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
        elif valore.get("azione") == "tasti":
            tasti = pulisci_tasti(valore.get("tasti"))
            if tasti is not None:
                a.archivio.set_video_dati(a.club, chiave_tasti(a), tasti)


def _consiglio():
    st.caption("Consiglio: su computer usa la tastiera (di base 1–0 situazione, lettere libere per le sotto-situazioni, "
               "numeri per il giocatore, Q W E R T Y per l'esito, A/D lato, F1–F5 quarto, spazio e frecce per il video; "
               "tutto si cambia in «⌨ Tasti»); sul tablet «Schermo intero». Senza rete si "
               "tagga con ASSIST offline: assistscouting.com/tagging.")
