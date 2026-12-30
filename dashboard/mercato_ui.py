"""La sezione Mercato a riquadri: la pagina «Mercato» (fabbisogni della squadra e ricerca di giocatori in
tutte le leghe della piattaforma, con il perché di ogni candidato) e la pagina «Confronto giocatori» (da due a
cinque giocatori, con le ragnatele del profilo e delle statistiche avanzate).

Maschile e femminile restano separati: si vedono solo le leghe del settore della propria squadra (chi
amministra la piattaforma sceglie il settore). I numeri di ogni giocatore sono letti nel suo campionato
(percentili tra i giocatori dello stesso ruolo), così una lega più forte non schiaccia le altre."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from basket import config, lingua, mercato
from basket import confronto as CF

from . import riquadri as RQ
from .riquadri import Riquadro
from .stato import App, storico
from .ui import (
    ACQUA,
    ARANCIO,
    BLU,
    COURT_SVG,
    TESTO,
    esc,
    it,
    kpis,
    note_html,
    num,
    pills,
    plot,
    section,
    show,
)

PAGINA, PAGINA_CF = "mercato", "confronto"
RUOLI = ["Play / guardia", "Esterno / ala", "Lungo"]
# un colore per giocatore nel confronto (il nome è sempre in legenda e nelle tabelle)
COLORI = [BLU, ARANCIO, ACQUA, "#7c5cc4", "#b8860b"]
MAX_CONFRONTO = 5
PRIORITA_CLASSE = {"Alta": "neg", "Media": "warn", "Bassa": ""}
SPIEGA = ("I filtri valgono per tutta la pagina: fabbisogni, ricerca e giovani. Le leghe sono quelle del vostro "
          "settore (maschile o femminile); vuoto = tutte. Ogni giocatore è misurato nel suo campionato.")
COLONNE = {"giocatore": "Giocatore", "squadra": "Squadra", "categoria": "Lega", "eta": "Età",
           "nazionalita": "Naz.", "altezza_cm": "Alt.", "ruolo": "Ruolo", "partite": "PG",
           "minuti_pg": "Min", "punti_pg": "Punti", "rimb_tot_pg": "RT", "assist_pg": "Ass",
           "ts_pct": "TS%", "usg_pct": "USG%", "ast_pct": "AST%", "trb_pct": "REB%",
           "game_score_p40": "Game Score/40"}


# ------------------------------------------------------------------ settore, stagione, filtri

def _femminile(a: App) -> bool:
    """Il settore della pagina: quello della squadra del club; chi amministra lo sceglie."""
    base = a.camp in config.FEMMINILI
    if a.utente.get("club") and not a.utente.get("demo"):
        return base
    k = "mk_settore"
    if st.session_state.get(k) not in ("Maschile", "Femminile"):
        st.session_state[k] = "Femminile" if base else "Maschile"
    return st.session_state[k] == "Femminile"


def _settore_widget(a: App):
    if a.utente.get("club") and not a.utente.get("demo"):
        return
    st.segmented_control("Settore", ["Maschile", "Femminile"], key="mk_settore")


def _categorie(femm: bool) -> list[str]:
    return mercato.CATEGORIE_F if femm else mercato.CATEGORIE_M


def _hist_settore(a: App, femm: bool) -> pd.DataFrame:
    hist = storico(a.mtime)
    if hist.empty:
        return hist
    return hist[hist["categoria"].isin(_categorie(femm))]


def _stagione_proposta(a: App, stagioni: list[str]) -> int:
    from .nuove import _indice_stagione
    return _indice_stagione(a, stagioni)


class Mx:
    """Il contesto della pagina Mercato: settore, stagione, giocatori del settore e quelli che passano i
    filtri (``d``), la squadra di cui si cercano i fabbisogni."""

    def __init__(self, a: App, hist: pd.DataFrame, stagione: str, d: pd.DataFrame, leghe: list[str],
                 femm: bool, filtro):
        self.a, self.hist, self.stagione, self.d, self.leghe, self.femm = a, hist, stagione, d, leghe, femm
        self.filtro = filtro            # filtro(df) -> df: gli stessi filtri sui candidati dei fabbisogni
        sid = a.mia_squadra
        self.sid = sid if sid in set(a.profile["squadra_id"]) else None


def _filtri(a: App, hist: pd.DataFrame, femm: bool):
    """La barra dei filtri del mercato: restituisce stagione, leghe scelte e la funzione che li applica."""
    stagioni = [s for s in config.STAGIONI if s in set(hist["stagione"])]
    cats = [c for c in _categorie(femm) if c in set(hist["categoria"])]
    with st.container(border=True, key="mk_filtri"):
        st.markdown(f'<div class="rq-fl"><span>Filtri</span>{RQ.tip_testo(SPIEGA)}</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns([1, 2.4, 2])
        with c1:
            _settore_widget(a)
            stagione = st.selectbox("Stagione", stagioni, format_func=config.STAGIONI.get, key="mk_stagione",
                                    index=_stagione_proposta(a, stagioni),
                                    help="A inizio campionato la stagione precedente ha più partite.")
        leghe = c2.multiselect("Leghe", cats, key=f"mk_leghe_{int(femm)}", placeholder="Tutte le leghe",
                               help="Vuoto = tutte le leghe del settore presenti sulla piattaforma.")
        ruoli = c3.pills("Ruolo stimato", RUOLI, selection_mode="multi", key="mk_ruoli",
                         help="Vuoto = tutti i ruoli. Il ruolo è stimato dai numeri (rimbalzi, assist, tiri da 3, "
                              "altezza quando c'è).")
        c1, c2, c3, c4, c5 = st.columns(5)
        ora = hist[hist["stagione"] == stagione]
        con_eta = "eta" in ora and ora["eta"].notna().any()
        con_alt = "altezza_cm" in ora and ora["altezza_cm"].notna().any()
        eta = c1.slider("Età", 16, 45, (16, 45), key="mk_eta", disabled=not con_eta,
                        help=("L'età manca per alcune leghe: con un limite quei giocatori escono dall'elenco."
                              if con_eta else "La data di nascita non è disponibile per queste leghe."))
        alt = c2.number_input("Altezza minima (cm)", 0, 230, 0, step=5, key="mk_alt", disabled=not con_alt,
                              help=("0 = nessun limite. L'altezza manca per alcune leghe: con un limite quei giocatori "
                                    "escono dall'elenco." if con_alt else "L'altezza non è disponibile per queste leghe."))
        if not con_eta:
            eta = (16, 45)
        if not con_alt:
            alt = 0
        minuti = c3.slider("Minuti a partita ≥", 0, 35, 12, key="mk_min")
        pg = c4.number_input("Partite giocate ≥", 0, 60, 3, key="mk_pg",
                             help="Con poche partite i numeri sono poco affidabili.")
        naz_opz = sorted(x for x in hist.loc[hist["stagione"] == stagione, "nazionalita"].dropna().unique() if x)
        naz = c5.multiselect("Nazionalità", naz_opz, key="mk_naz", placeholder="Tutte")

    def filtro(df: pd.DataFrame) -> pd.DataFrame:
        out = df
        if leghe:
            out = out[out["categoria"].isin(leghe)]
        if ruoli:
            out = out[out["ruolo"].isin(ruoli)]
        if eta != (16, 45):
            out = out[out["eta"].notna() & out["eta"].between(*eta)]
        if alt:
            out = out[out["altezza_cm"].notna() & (out["altezza_cm"] >= alt)]
        if naz:
            out = out[out["nazionalita"].isin(naz)]
        return out[(out["minuti_pg"] >= minuti) & (out["partite"] >= pg)]
    return stagione, leghe, filtro


# ------------------------------------------------------------------ riquadri del Mercato

def _fabbisogni(m: Mx):
    a = m.a
    if m.sid is None:
        section("Fabbisogni della squadra", key="fabbisogni")
        note_html("Scegli una squadra in alto per vedere i suoi fabbisogni e i giocatori che potrebbero servirle.")
        return
    pr = a.profile[a.profile["squadra_id"] == m.sid]
    lega = a.profile[a.profile["campionato_id"] == pr["campionato_id"].iloc[0]]
    nome = pr["squadra"].iloc[0]
    section("Fabbisogni della squadra", f"{nome} · cosa manca e chi può portarlo", key="fabbisogni")
    lines = m.hist
    if m.stagione != a.stagione:            # candidati valutati su un'altra stagione: squadra di oggi
        ora = m.hist[m.hist["stagione"] == a.stagione].sort_values("minuti").groupby(
            "giocatore_id").tail(1).set_index("giocatore_id")["squadra"]
        lines = lines.assign(squadra_ora=lines["giocatore_id"].map(ora))
        mine = set(m.hist[(m.hist["stagione"] == a.stagione) & (m.hist["squadra_id"] == m.sid)]["giocatore_id"])
        lines.loc[lines["giocatore_id"].isin(mine), "squadra_id"] = m.sid
    sugg = mercato.suggestions(lines, lega, m.sid, m.stagione, categorie=None, n=8, filtro=m.filtro)
    if not sugg:
        note_html("Dati insufficienti per stimare i fabbisogni.")
        return
    if all(s["gravita"] < mercato.SOGLIA_BISOGNO for s in sugg):
        note_html("Nessuna carenza marcata: la squadra è nella metà alta del campionato in tutte le aree. Sotto, le "
                  "due aree meno forti.")
    for s in sugg:
        st.markdown(f'<div class="pill {PRIORITA_CLASSE[s["priorita"]]}" style="margin-top:14px">'
                    f'<span class="fb-t">{esc(lingua.t(s["nome"]))}</span> · '
                    f'{esc(lingua.t("priorità " + s["priorita"].lower()))}<br>'
                    f'<span class="note">{esc(lingua.t(s["descrizione"]))}</span></div>', unsafe_allow_html=True)
        pills([lingua.t("Perché:") + " " + x for x in s["motivi"]], "", "")
        b = s["migliore_in_rosa"]
        if b is None:
            note_html("In rosa nessun giocatore corrisponde a questo profilo (con almeno 10' di media e il volume "
                      "minimo).", "adattamento")
        else:
            note_html(f"In rosa il più vicino al profilo è {b['giocatore']} (adattamento {b['adattamento']:.0f}): "
                      "i candidati sotto fanno meglio.", "adattamento")
        c = s["candidati"]
        if c.empty:
            note_html("Nessun candidato con i filtri scelti.")
            continue
        sq = c["squadra_ora"].fillna("senza squadra oggi") if "squadra_ora" in c.columns else c["squadra"]
        tab = pd.DataFrame({"Giocatore": c["giocatore"], "Squadra": sq, "Lega": c["categoria"],
                            "Età": c["eta"], "Ruolo": c["ruolo"], "Adattamento": c["adattamento"],
                            "Perché è compatibile": c["perche"], "Min": c["minuti_pg"], "PG": c["partite"]})
        show(tab, progress={"Adattamento": (0, 100)})
    note_html("Adattamento (0-100): quanto il giocatore corrisponde al tipo che manca, in percentili tra i giocatori "
              "del suo campionato e della stessa stagione. «Perché è compatibile»: le voci del profilo, dalla più "
              "importante, con il valore e la posizione nel suo campionato. Un 90° percentile in una lega più forte "
              "vale di più: guardate anche la colonna Lega.")


def _ricerca(m: Mx):
    d = m.d
    section("Ricerca giocatori", f"{len(d)} giocatori con i filtri scelti", key="ricerca_mercato")
    if d.empty:
        note_html("Nessun giocatore con questi filtri: allargali.")
        return
    d = d.sort_values("game_score_p40", ascending=False)
    cols = {k: v for k, v in COLONNE.items() if k in d.columns}
    show(d.head(400)[list(cols)].rename(columns=cols), height=460, progress={"USG%": (0, 40), "TS%": (0, 80)},
         colori={"Game Score/40": True, "Punti": True})
    if len(d) > 400:
        note_html(f"Mostrati i primi 400 per Game Score per 40' su {len(d)}: restringi i filtri per vedere gli altri.")
    _azioni(m, d)


def _etichetta(r) -> str:
    return f"{r.giocatore} · {r.squadra} ({r.categoria}, {lingua.t(r.ruolo).lower()})"


def _azioni(m: Mx, d: pd.DataFrame, stagione: str | None = None, pre: str = "mk", lista: str = "Mercato"):
    """Da un elenco: aprire il confronto con i giocatori scelti, o aggiungerli agli osservati.
    stagione: quella delle righe di ``d`` (per chi non gioca nella stagione scelta); pre: prefisso delle chiavi."""
    opz = d.head(400).drop_duplicates("giocatore_id")
    etich = {f"{r.giocatore_id}|{stagione or m.stagione}": _etichetta(r) for r in opz.itertuples()}
    scelti = st.multiselect("Giocatori da confrontare o da osservare", list(etich), format_func=etich.get,
                            key=f"{pre}_scelti", max_selections=MAX_CONFRONTO, placeholder="Scrivi per cercare")
    c1, c2, c3 = st.columns([1.2, 1.4, 1])
    if c1.button("Confronta i giocatori scelti", type="primary", width="stretch", disabled=len(scelti) < 2,
                 key=f"{pre}_confronta"):
        st.session_state["cf_lista"] = list(scelti)
        from . import pagine as PG
        st.switch_page(PG.PAGINE["confronto"])
    lista = c2.text_input("Lista", lingua.t(lista), key=f"{pre}_lista", label_visibility="collapsed")
    if c3.button("☆ Aggiungi agli osservati", width="stretch", disabled=not scelti, key=f"{pre}_osserva"):
        for k in scelti:
            gid = k.split("|")[0]
            nome = opz.loc[opz["giocatore_id"] == gid, "giocatore"].iloc[0]
            m.a.archivio.watch(m.a.club, lista or "Mercato", gid, nome, m.a.autore)
        st.toast(lingua.t("Aggiunti a") + f" «{lista or 'Mercato'}»")


def _simili(m: Mx):
    section("Giocatori simili", "parti da un giocatore che conosci", key="simili")
    base = m.hist[m.hist["stagione"] == m.stagione].sort_values("minuti", ascending=False).drop_duplicates(
        "giocatore_id")
    base = base[base["minuti_pg"] >= 8]
    if base.empty:
        note_html("Nessun giocatore con almeno 8' di media in questa stagione.")
        return
    etich = {r.giocatore_id: _etichetta(r) for r in base.sort_values("giocatore").itertuples()}
    gid = st.selectbox("Giocatore di partenza", list(etich), format_func=etich.get, key="mk_sim",
                       help="Scrivi per cercare: qualsiasi giocatore del settore, anche fuori dai filtri.")
    pool = m.hist[m.hist["stagione"] == m.stagione]
    pool = pd.concat([m.filtro(pool), pool[pool["giocatore_id"] == gid]]).drop_duplicates()
    sim = mercato.similar(pool, gid, m.stagione, n=12)
    if sim.empty:
        note_html("Nessun giocatore simile con i filtri scelti.")
        return
    show(pd.DataFrame({"Giocatore": sim["giocatore"], "Squadra": sim["squadra"], "Lega": sim["categoria"],
                       "Età": sim["eta"], "Ruolo": sim["ruolo"], "Somiglianza": sim["somiglianza"],
                       "Min": sim["minuti_pg"], "Punti": sim["punti_pg"], "TS%": sim["ts_pct"],
                       "USG%": sim["usg_pct"]}), progress={"Somiglianza": (0, 100)})
    note_html("Somiglianza (0-100) sul profilo statistico per 40 minuti: punti, rimbalzi, assist, palle perse, "
              "recuperi, stoppate, tiri da 3 e liberi, efficienza, uso dei possessi. I candidati rispettano i filtri "
              "della pagina.")


def _giovani(m: Mx):
    section("Giovani da seguire", "23 anni o meno, minuti importanti, rendimento alto nel loro campionato",
            key="giovani_mercato")
    g = mercato.giovani(m.filtro(m.hist), m.stagione)
    if g.empty:
        note_html("Nessun giovane con i filtri scelti (servono età nota e almeno 15' di media).")
        return
    show(pd.DataFrame({"Giocatore": g["giocatore"], "Squadra": g["squadra"], "Lega": g["categoria"],
                       "Età": g["eta"], "Ruolo": g["ruolo"], "Indice": g["indice"], "Min": g["minuti_pg"],
                       "Punti": g["punti_pg"], "TS%": g["ts_pct"], "Game Score/40": g["game_score_p40"]}).head(20),
         progress={"Indice": (0, 100)})
    note_html("Indice (0-100) nel proprio campionato: metà Game Score per 40', un quarto efficienza al tiro (TS%), un "
              "quarto uso dei possessi.")


def _cresciuti(m: Mx):
    stag = [s for s in config.STAGIONI if s in set(m.hist["stagione"]) and s < m.stagione]
    section("Chi è cresciuto", f"da {config.STAGIONI[stag[0]]} a {config.STAGIONI[m.stagione]}" if stag else "",
            key="cresciuti")
    if not stag:
        note_html("Serve la stagione precedente in archivio.")
        return
    pr = mercato.progression(m.hist, stag[0], m.stagione)
    ammessi = set(m.d["giocatore_id"])
    pr = pr[pr["giocatore_id"].isin(ammessi)].sort_values("delta_game_score_p40", ascending=False)
    if pr.empty:
        note_html("Nessun giocatore con i filtri scelti presente in entrambe le stagioni.")
        return
    show(pd.DataFrame({"Giocatore": pr["giocatore"], "Squadra ora": pr["squadra"], "Lega ora": pr["categoria"],
                       "Squadra prima": pr["squadra_prima"], "Lega prima": pr["categoria_prima"],
                       "Min prima": pr["minuti_pg_prima"], "Min ora": pr["minuti_pg"],
                       "Game Score/40 prima": pr["game_score_p40_prima"], "Game Score/40 ora": pr["game_score_p40"],
                       "Δ Game Score/40": pr["delta_game_score_p40"]}).head(15))


def _prima(m: Mx) -> str | None:
    """La stagione precedente a quella scelta, se è in archivio."""
    stag = sorted(s for s in set(m.hist["stagione"]) if s < m.stagione)
    return stag[-1] if stag else None


def _senza_squadra(m: Mx):
    prima = _prima(m)
    section("Senza squadra quest'anno", f"giocavano nel {config.STAGIONI.get(prima, prima)}, oggi in nessuna lega "
            "della piattaforma", key="senza_squadra")
    f = m.filtro(mercato.senza_squadra(m.hist, m.stagione, min_minuti=0, min_partite=0))
    if f.empty:
        note_html("Nessun giocatore con i filtri scelti: allargali.")
        return
    show(pd.DataFrame({"Giocatore": f["giocatore"], "Ultima squadra": f["squadra"], "Ultima lega": f["categoria"],
                       "Età": f["eta"], "Ruolo": f["ruolo"], "Partite": f["partite"], "Min": f["minuti_pg"],
                       "Punti": f["punti_pg"], "TS%": f["ts_pct"], "USG%": f["usg_pct"],
                       "Game Score/40": f["game_score_p40"]}).head(200),
         height=380, progress={"USG%": (0, 40), "TS%": (0, 80)}, colori={"Game Score/40": True, "Punti": True})
    note_html(f"{len(f)} giocatori. I numeri sono quelli della stagione {config.STAGIONI.get(prima, prima)}. "
              "Da verificare: non è un elenco di svincolati certo. Chi manca può giocare in una lega che la "
              "piattaforma non copre, essere fermo per infortunio o aver smesso; a inizio stagione manca anche chi "
              "non ha ancora giocato.")
    _azioni(m, f, stagione=prima, pre="mk_ss", lista="Senza squadra")


def _osservati(m: Mx):
    a = m.a
    section("Osservati del club", "liste condivise dallo staff", key="osservati")
    wl = a.archivio.watchlist(a.club)
    if wl.empty:
        note_html("Nessun giocatore osservato. Aggiungili dalla ricerca o dalla scheda del giocatore.")
        return
    cur = storico(a.mtime)
    cur = cur[cur["stagione"] == cur["stagione"].max()].sort_values("minuti").drop_duplicates("giocatore_id",
                                                                                           keep="last")
    wl = wl.merge(cur[["giocatore_id", "squadra", "categoria", "minuti_pg", "punti_pg", "ts_pct",
                       "game_score_p40"]], on="giocatore_id", how="left")
    for lista, g in wl.groupby("lista"):
        st.markdown(f"**{esc(lista)}**")
        show(pd.DataFrame({"Giocatore": g["giocatore"], "Squadra": g["squadra"], "Lega": g["categoria"],
                           "Min": g["minuti_pg"], "Punti": g["punti_pg"], "TS%": g["ts_pct"],
                           "Game Score/40": g["game_score_p40"], "Aggiunto da": g["aggiunto_da"]}))
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        rimuovi = c1.selectbox("Rimuovi", [None] + g["giocatore_id"].tolist(),
                               format_func=lambda x, g=g: "—" if x is None else g.set_index("giocatore_id").loc[x, "giocatore"],
                               key=f"mk_rm_{lista}")
        if c2.button("Rimuovi", key=f"mk_rmb_{lista}", disabled=rimuovi is None, width="stretch"):
            a.archivio.unwatch(a.club, lista, rimuovi)
            st.rerun()


def _dalla_b(m: Mx):
    from . import analisi
    analisi.dalla_b_alla_a2(m.a, m.hist, m.stagione)


MK_S, MK_C, MK_L = "Squadra", "Cerca", "Liste"
CATALOGO = [
    Riquadro("fabbisogni", "Fabbisogni della squadra", _fabbisogni, 6, MK_S, base=True),
    Riquadro("ricerca", "Ricerca giocatori", _ricerca, 6, MK_C, base=True),
    Riquadro("simili", "Giocatori simili", _simili, 6, MK_C, base=True),
    Riquadro("osservati", "Osservati del club", _osservati, 6, MK_L, base=True),
    Riquadro("senza_squadra", "Senza squadra quest'anno", _senza_squadra, 6, MK_C, base=True,
             serve=lambda m: _prima(m) is not None),
    Riquadro("giovani", "Giovani da seguire", _giovani, 6, MK_C),
    Riquadro("cresciuti", "Chi è cresciuto", _cresciuti, 6, MK_C),
    Riquadro("dalla_b", "Dalla B all'A2", _dalla_b, 6, MK_C,
             serve=lambda m: not m.femm and {"A2", "B Nazionale"} <= set(m.hist["categoria"])),
]


def render_mercato(a: App):
    femm = _femminile(a)
    hist = _hist_settore(a, femm)
    if hist.empty:
        st.info("Archivio dei giocatori non disponibile.")
        return
    testata = st.container()
    stagione, leghe, filtro = _filtri(a, hist, femm)
    stag = hist[hist["stagione"] == stagione]
    from . import filtri_ui
    d, _ = filtri_ui.render(filtro(stag), "mercato")
    m = Mx(a, hist, stagione, d, leghe, femm, filtro)
    with testata:
        sx, dx = st.columns([3, 2], vertical_alignment="bottom")
        with sx:
            st.markdown(f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">Mercato · '
                        f'{esc(lingua.t("Femminile" if femm else "Maschile"))}</div><div class="title">'
                        f'{esc(lingua.t("Fabbisogni e ricerca in tutte le leghe"))}</div><div class="meta">'
                        f'{esc(lingua.t("Ogni giocatore misurato nel suo campionato"))}</div></div>',
                        unsafe_allow_html=True)
        with dx:
            with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
                RQ.personalizza(a, PAGINA, CATALOGO, m)
    n_leghe = d["categoria"].nunique() if not d.empty else 0
    kpis([("Giocatori trovati", str(len(d)), "con i filtri scelti"),
          ("Leghe", str(n_leghe), "su " + str(stag["categoria"].nunique()) + " del settore"),
          ("Età media", num(d["eta"].mean(), 1) if not d.empty else "–", "dove l'età è nota"),
          ("Stagione", config.STAGIONI.get(stagione, stagione), "")])
    RQ.griglia(a, PAGINA, CATALOGO, m)


# ------------------------------------------------------------------ Confronto giocatori

class Cf:
    """Il contesto del confronto: i giocatori scelti ((giocatore_id, stagione)), le loro schede e i nomi."""

    def __init__(self, a: App, hist: pd.DataFrame, chiavi: list[tuple[str, str]]):
        self.a, self.hist, self.chiavi = a, hist, chiavi
        oo = a.ctx.players[["giocatore_id", "on_off"]].dropna() if "on_off" in a.ctx.players else pd.DataFrame()
        oo.attrs["stagione"] = a.stagione
        scala = CF.scala_comune(hist, chiavi)
        fattori = CF._fattori(hist) if scala else None
        self.schede, self.colori = [], []
        for i, (g, s) in enumerate(chiavi):
            sc = CF.scheda(hist, g, s, scala=scala, on_off=oo, fattori=fattori)
            if sc is None:
                continue
            self.schede.append(sc)
            self.colori.append(COLORI[i % len(COLORI)])
        nomi = [CF._cognome(s["riga"]["giocatore"]) for s in self.schede]
        if len(set(nomi)) < len(nomi):                  # stesso cognome: si aggiunge la stagione
            nomi = [f"{n} {config.STAGIONI.get(s['riga']['stagione'], '')}" if nomi.count(n) > 1 else n
                    for s, n in zip(self.schede, nomi)]
        if len(set(nomi)) < len(nomi):                  # ancora uguali: anche la squadra
            nomi = [f"{n} ({s['riga']['squadra']})" if nomi.count(n) > 1 else n for s, n in zip(self.schede, nomi)]
        self.nomi = nomi
        self.chiavi = [(s["riga"]["giocatore_id"], s["riga"]["stagione"]) for s in self.schede]


def _cf_sintesi(c: Cf):
    section("In sintesi", f"{len(c.schede)} giocatori", key="confronto")
    if len(c.schede) == 2:
        voci = CF.verdetto(*c.schede)
    else:
        voci = CF.sintesi(c.schede, c.nomi)
    if voci:
        st.markdown('<div class="frase"><ul style="margin:0 0 0 18px;padding:0">'
                    + "".join(f"<li>{esc(it(v))}</li>" for v in voci) + "</ul></div>", unsafe_allow_html=True)
    en = lingua.inglese()
    avvisi = []
    for s, n in zip(c.schede, c.nomi):
        if s["convertito"]:
            avvisi.append(f"{n}'s numbers (B Nazionale) are brought to the A2 scale with the factors estimated on players "
                          "who moved between the two leagues" if en else
                          f"i numeri di {n} (B Nazionale) sono riportati alla scala dell'A2 con i fattori stimati sui "
                          "giocatori passati tra le due categorie")
        if s["pochi_dati"]:
            m = num(s["riga"]["minuti"], 0)
            avvisi.append(f"{n} has played only {m} minutes this season: indicative profile" if en else
                          f"{n} ha giocato solo {m} minuti in questa stagione: profilo indicativo")
    if len({s["ruolo"] for s in c.schede}) > 1:
        avvisi.append("the roles are different: each player is measured against players in the same role" if en else
                      "i ruoli sono diversi: ognuno è misurato rispetto ai giocatori del proprio ruolo")
    if len({s["scala"] for s in c.schede}) > 1:
        avvisi.append("the players are in different leagues: percentiles say how each one performs in their own league, "
                      "not who is stronger in absolute terms" if en else
                      "i giocatori sono di leghe diverse: i percentili dicono come rende ognuno nella sua lega, non "
                      "chi è più forte in assoluto")
    if avvisi:
        note_html("⚠ " + avvisi[0][0].upper() + "; ".join(avvisi)[1:] + ".")


def _rgba(colore: str, a: float) -> str:
    return f"rgba({int(colore[1:3], 16)},{int(colore[3:5], 16)},{int(colore[5:7], 16)},{a})"


def _ragnatela(etichette: list[str], serie: list[tuple[str, list, str]]):
    fig = go.Figure()
    for nome, valori, colore in serie:
        v = [x if pd.notna(x) else 0 for x in valori]
        fig.add_trace(go.Scatterpolar(
            r=v + v[:1], theta=etichette + etichette[:1], name=nome, fill="toself",
            fillcolor=_rgba(colore, 0.10 if len(serie) > 2 else 0.16), line={"color": colore, "width": 2},
            marker={"size": 7, "color": colore},
            hovertemplate="%{theta}: %{r:.0f}° percentile<extra>" + esc(nome) + "</extra>"))
    fig.update_layout(polar={"bgcolor": "rgba(0,0,0,0)",
                                 "radialaxis": {"range": [0, 100], "tickvals": [25, 50, 75], "gridcolor": "rgba(11,18,32,0.08)",
                                                 "linecolor": "rgba(0,0,0,0)", "tickfont": {"color": "#7d889c", "size": 11}},
                                 "angularaxis": {"gridcolor": "rgba(11,18,32,0.08)", "linecolor": "rgba(11,18,32,0.15)",
                                                  "tickfont": {"color": TESTO, "size": 12}}},
                      legend={"orientation": "h", "y": -0.12, "font": {"color": TESTO}}, margin={"l": 50, "r": 50, "t": 30, "b": 30})
    return fig


def _cf_profilo(c: Cf):
    section("Profilo a sei dimensioni", "percentili tra i giocatori dello stesso ruolo nella sua lega",
            key="profilo_giocatore")
    dims = list(CF.DIMENSIONI)
    plot(_ragnatela([lingua.t(d) for d in dims],
                    [(n, [s["dimensioni"].get(d) for d in dims], col) for s, n, col in zip(c.schede, c.nomi, c.colori)]),
         430)
    note_html("50 = nella media del ruolo; 90 = meglio di 9 giocatori su 10. Ogni dimensione unisce più statistiche "
              "(come nelle figurine).")


def _cf_avanzate_radar(c: Cf):
    section("Statistiche avanzate", "percentili nel ruolo e nella lega", key="avanzate_giocatore")
    voci = CF.AVANZATE
    perc = [CF.percentili_avanzati(c.hist, s) for s in c.schede]
    plot(_ragnatela([lingua.t(lab) for _, lab, _ in voci],
                    [(n, [p.get(col) for col, _, _ in voci], col_)
                     for p, n, col_ in zip(perc, c.nomi, c.colori)]), 430)
    note_html("Palle perse %: il percentile è rovesciato (più in alto = ne perde meno).")


def _migliore(valori: list, alto: bool | None, nomi: list[str]) -> str:
    v = [(x, n) for x, n in zip(valori, nomi) if x is not None and not isinstance(x, str) and pd.notna(x)]
    if alto is None or len(v) < 2:
        return ""
    best = max(v) if alto else min(v)
    pari = [n for x, n in v if x == best[0]]
    return best[1] if len(pari) == 1 else ""


def _cf_numeri(c: Cf):
    section("I numeri", "a partita, e tra parentesi per 40 minuti", key="numeri_giocatore")
    voci = [("Squadra", "squadra", None, None), ("Lega", "categoria", None, None), ("Stagione", "stagione_label", None, None),
            ("Ruolo stimato", "ruolo", None, None), ("Età", "eta", 0, None), ("Altezza", "altezza_cm", 0, None),
            ("Partite", "partite", 0, None), ("Minuti", "minuti_pg", 1, None),
            ("Punti", "punti_p40", 1, True), ("Rimbalzi", "rimb_tot_p40", 1, True), ("Assist", "assist_p40", 1, True),
            ("Palle perse", "perse_p40", 1, False), ("Recuperi", "recuperate_p40", 1, True),
            ("Stoppate", "stoppate_p40", 1, True), ("Tiri da 3", "t3a_p40", 1, True),
            ("Falli", "falli_commessi_p40", 1, False), ("Falli subiti", "falli_subiti_p40", 1, True),
            ("Game Score", "game_score_p40", 1, True), ("On-Off", "on_off", 1, True),
            ("Presenze %", "presenze_pct", 0, True)]
    righe = []
    for lab, col, d, alto in voci:
        vals = [s["riga"].get(col) for s in c.schede]
        if all(v is None or (not isinstance(v, str) and pd.isna(v)) for v in vals):
            continue
        r = {"Voce": lab}
        for s, n, v in zip(c.schede, c.nomi, vals):
            if d is None:
                r[n] = lingua.t(str(v)) if v is not None and not (not isinstance(v, str) and pd.isna(v)) else "–"
            elif col.endswith("_p40"):
                pg = s["riga"].get(col.removesuffix("_p40") + "_pg")
                r[n] = f"{num(pg, d)} ({num(v, d)})"
            else:
                r[n] = num(v, d, signed=col == "on_off")
        r["Migliore"] = _migliore(vals, alto, c.nomi)
        righe.append(r)
    show(pd.DataFrame(righe), voci=[])
    note_html("Il dato a partita è quello reale, con i minuti che gioca; tra parentesi la proiezione su 40 minuti, per "
              "confrontare giocatori con minutaggi diversi. «Migliore» guarda i 40 minuti. On-Off solo per la stagione "
              "in corso del campionato aperto.")


def _cf_avanzate(c: Cf):
    section("Avanzate e tiro", "valore e percentile nel ruolo", key="tiro_giocatore")
    voci = [("TS%", "ts_pct", True), ("eFG%", "efg_pct", True), ("% da 2", "t2_pct", True),
            ("% da 3 (prudente)", "t3_pct", True), ("% ai liberi (prudente)", "tl_pct", True),
            ("USG%", "usg_pct", None), ("AST%", "ast_pct", True), ("Palle perse %", "tov_pct", False),
            ("OREB%", "orb_pct", True), ("DREB%", "drb_pct", True), ("REB%", "trb_pct", True),
            ("STL%", "stl_pct", True), ("BLK%", "blk_pct", True), ("Liberi / tiri", "ft_rate", True),
            ("% tiri da 3", "t3a_rate", None)]
    perc = [CF.percentili_avanzati(c.hist, s) for s in c.schede]
    righe = []
    for lab, col, alto in voci:
        vals = [s["riga"].get(col) for s in c.schede]
        if all(v is None or pd.isna(v) for v in vals):
            continue
        r = {"Voce": lab}
        for n, v, p in zip(c.nomi, vals, perc):
            d = 2 if col == "ft_rate" else 1
            r[n] = num(v, d) + (f" ({p[col]:.0f}°)" if pd.notna(p.get(col)) else "")
        r["Migliore"] = _migliore(vals, alto, c.nomi)
        righe.append(r)
    show(pd.DataFrame(righe), voci=[])
    fig = go.Figure()
    for s, n, col in zip(c.schede, c.nomi, c.colori):
        voci_t = [("% da 2", "t2_pct"), ("% da 3", "t3_pct"), ("% ai liberi", "tl_pct"), ("TS%", "ts_pct"),
                  ("eFG%", "efg_pct")]
        fig.add_trace(go.Bar(x=[lingua.t(lab) for lab, _ in voci_t],
                             y=[s["riga"].get(k) for _, k in voci_t], name=n, marker_color=col,
                             hovertemplate="%{x}: %{y:.1f}%<extra>" + esc(n) + "</extra>"))
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.08, yaxis={"title": "%", "rangemode": "tozero"},
                      legend={"orientation": "h", "y": -0.18}, margin={"l": 40, "r": 10, "t": 10, "b": 40})
    plot(fig, 320)
    note_html("Tra parentesi il percentile nel ruolo e nella lega. Percentuali di tiro prudenti: ai tiri del giocatore "
              "si aggiungono alcuni tentativi alla media della lega, così chi ha tirato poco non sembra un 100%.")


def _cf_possesso(c: Cf):
    section("Cosa produce ogni possesso", "per 100 possessi che il giocatore usa", key="possesso_giocatore")
    righe = [("Possessi usati ogni 40'", "usati_p40", 1), ("Punti prodotti", "punti_100", 0),
             ("Palle perse", "perse_100", 0), ("Tiri sbagliati", "sbagliati_100", 0)]
    show(pd.DataFrame([{"Voce": lab, **{n: num(s["possesso"][k], d) for s, n in zip(c.schede, c.nomi)},
                        lingua.t("Mediana del ruolo") + f" ({lingua.t(c.schede[0]['ruolo']).lower()})":
                            num(c.schede[0]["possesso_ruolo"].get(k), d)} for lab, k, d in righe]), voci=[])
    note_html("Più possessi usati = più responsabilità in attacco. A parità di volume conta quanti punti ne escono: "
              "sopra 105 è un attacco efficiente, sotto 90 costa possessi alla squadra.")


def _cf_affidabilita(c: Cf):
    section("Affidabilità", "costanza, avversarie forti e deboli, forma", key="affidabilita_giocatore")
    conn = c.a.ctx.conn
    aff = [CF.in_scala(CF.affidabilita(conn, *k), s) for k, s in zip(c.chiavi, c.schede)]
    if not any(x.get("partite") for x in aff):
        note_html("Partite insufficienti per misurare la costanza.")
        return
    if len(aff) == 2:
        frasi = CF.frasi_affidabilita(aff[0], aff[1], *c.nomi)
        if frasi:
            note_html(" ".join(frasi))
    voci = [("Partite (almeno 5')", "partite", 0, ""), ("Game Score per 40'", "gs_p40", 1, ""),
            ("Partite storte (sotto metà della sua media)", "partite_storte", 0, "%"),
            ("Contro la metà alta del campionato (GS/40)", "forti_p40", 1, ""),
            ("Contro la metà bassa (GS/40)", "deboli_p40", 1, ""), ("Ultime 5 partite (GS/40)", "ultime5_p40", 1, "")]
    show(pd.DataFrame([{"Voce": lab, **{n: (num(x.get(k), d) + suf) if pd.notna(x.get(k)) else "–"
                                         for n, x in zip(c.nomi, aff)}} for lab, k, d, suf in voci]), voci=[])


def _cf_squadra(c: Cf):
    a = c.a
    mia = a.mia_squadra
    pr = a.profile[a.profile["squadra_id"] == mia] if mia is not None else a.profile.iloc[0:0]
    if pr.empty:
        section("Per la vostra squadra", key="fabbisogni")
        note_html("Scegli una squadra in alto per vedere quanto ognuno copre le sue carenze.")
        return
    lega = a.profile[a.profile["campionato_id"] == pr["campionato_id"].iloc[0]]
    fit = CF.adattamento(c.hist, lega, mia, c.chiavi)
    section(f"Per {pr['squadra'].iloc[0]}", "quanto ognuno copre le carenze della squadra (0-100)", key="fabbisogni")
    if fit.empty:
        note_html("Dati insufficienti per stimare le carenze della squadra.")
        return
    tab = pd.DataFrame({"Bisogno": fit["bisogno"].map(lingua.t), "Priorità": fit["priorita"],
                        "Perché": fit["motivo"].map(it)})
    for k, n in zip(c.chiavi, c.nomi):
        tab[n] = [num(v, 0) if pd.notna(v) else lingua.t("fuori profilo") for v in fit[k]]
    tab["Più adatto"] = [_migliore([r[k] for k in c.chiavi], True, c.nomi) for _, r in fit.iterrows()]
    show(tab, voci=[])
    note_html("Adattamento: percentile del giocatore nel profilo richiesto, nella sua lega e stagione. «Fuori profilo»: "
              "non ha il volume minimo per quel tipo di giocatore (es. tiri da 3 per il tiratore).")


CF_S, CF_N, CF_A = "Sintesi", "Numeri", "Squadra"
CATALOGO_CF = [
    Riquadro("sintesi", "In sintesi", _cf_sintesi, 6, CF_S, base=True),
    Riquadro("profilo", "Profilo a sei dimensioni", _cf_profilo, 3, CF_S, base=True),
    Riquadro("avanzate_radar", "Statistiche avanzate", _cf_avanzate_radar, 3, CF_S, base=True),
    Riquadro("numeri", "I numeri", _cf_numeri, 6, CF_N, base=True),
    Riquadro("avanzate", "Avanzate e tiro", _cf_avanzate, 6, CF_N, base=True),
    Riquadro("possesso", "Cosa produce ogni possesso", _cf_possesso, 6, CF_N),
    Riquadro("affidabilita", "Affidabilità", _cf_affidabilita, 6, CF_N),
    Riquadro("squadra", "Per la vostra squadra", _cf_squadra, 6, CF_A, base=True),
]


def _cf_scelta(a: App, hist: pd.DataFrame) -> list[tuple[str, str]]:
    """La barra di scelta: stagione e giocatori (si possono aggiungere giocatori di stagioni diverse)."""
    stagioni = [s for s in config.STAGIONI if s in set(hist["stagione"])]
    with st.container(border=True, key="mk_filtri"):
        st.markdown(f'<div class="rq-fl"><span>Giocatori</span>{RQ.tip_testo(SPIEGA_CF)}</div>', unsafe_allow_html=True)
        c1, c2 = st.columns([1, 4])
        with c1:
            _settore_widget(a)
            stagione = st.selectbox("Stagione", stagioni, format_func=config.STAGIONI.get, key="cf_stagione",
                                    index=_stagione_proposta(a, stagioni))
        d = hist[(hist["stagione"] == stagione) & (hist["minuti_pg"] >= 5) & (hist["partite"] >= 2)]
        d = d.sort_values("minuti", ascending=False).drop_duplicates("giocatore_id")
        d = d.sort_values("game_score_p40", ascending=False)
        etich = {f"{r.giocatore_id}|{stagione}": _etichetta(r) for r in d.itertuples()}
        scelti = [k for k in st.session_state.get("cf_lista", []) if isinstance(k, str) and "|" in k]
        if not scelti:                       # prima apertura: i due migliori della squadra o del campionato
            base = d[d["squadra_id"] == a.mia_squadra] if a.mia_squadra is not None else d.iloc[0:0]
            base = base if len(base) >= 2 else d[d["campionato_id"] == a.camp]
            base = base if len(base) >= 2 else d
            scelti = [f"{g}|{stagione}" for g in base["giocatore_id"].head(2)]
            st.session_state["cf_lista"] = scelti
        for k in scelti:                     # giocatori di altre stagioni: restano nell'elenco
            if k not in etich:
                g, s = k.split("|")
                r = hist[(hist["giocatore_id"] == g) & (hist["stagione"] == s)].sort_values("minuti").tail(1)
                if not r.empty:
                    x = next(r.itertuples())
                    etich[k] = f"{_etichetta(x)} · {config.STAGIONI.get(s, s)}"
        st.session_state["cf_lista"] = [k for k in scelti if k in etich]
        c2.multiselect("Giocatori da confrontare (da 2 a 5)", list(etich), format_func=etich.get, key="cf_lista",
                       max_selections=MAX_CONFRONTO, placeholder="Scrivi un nome per cercare",
                       help="Scrivi per cercare in tutte le leghe del settore. Per confrontare un giocatore con sé stesso "
                            "in un'altra stagione, cambia la stagione e aggiungilo di nuovo.")
    return [tuple(k.split("|")) for k in st.session_state.get("cf_lista", [])]


SPIEGA_CF = ("Scegli da due a cinque giocatori, anche di leghe o stagioni diverse. Ognuno è misurato rispetto ai "
             "giocatori dello stesso ruolo nella sua lega: i percentili dicono come rende nel suo campionato.")


def render_confronto(a: App):
    femm = _femminile(a)
    hist = _hist_settore(a, femm)
    if hist.empty:
        st.info("Archivio dei giocatori non disponibile.")
        return
    testata = st.container()
    chiavi = _cf_scelta(a, hist)
    c = Cf(a, hist, chiavi) if len(chiavi) >= 2 else None
    with testata:
        sx, dx = st.columns([3, 2], vertical_alignment="bottom")
        with sx:
            nomi = " · ".join(c.nomi) if c else lingua.t("Scegli almeno due giocatori")
            st.markdown(f'<div class="hero rq-hero">{COURT_SVG}<div class="eyebrow">Confronto giocatori · '
                        f'{esc(lingua.t("Femminile" if femm else "Maschile"))}</div><div class="title">'
                        f'{esc(nomi)}</div><div class="meta">'
                        f'{esc(lingua.t("Profilo, statistiche avanzate e numeri, alla pari per ruolo"))}</div></div>',
                        unsafe_allow_html=True)
        with dx:
            with st.container(key="rq_azioni", horizontal=True, horizontal_alignment="right"):
                if c is not None and len(c.schede) == 2:
                    _pdf_due(c)
                RQ.personalizza(a, PAGINA_CF, CATALOGO_CF, c)
    if c is None or len(c.schede) < 2:
        note_html("Scegli almeno due giocatori nella barra qui sopra.")
        return
    RQ.griglia(a, PAGINA_CF, CATALOGO_CF, c)


def _pdf_due(c: Cf):
    """Con due giocatori, il confronto in PDF (una pagina per il direttore sportivo)."""
    from basket.report_confronto import build_confronto

    from .ui import documento
    a = c.a
    sa, sb = c.schede
    conn = a.ctx.conn

    def crea():
        aa = CF.in_scala(CF.affidabilita(conn, *c.chiavi[0]), sa)
        ab = CF.in_scala(CF.affidabilita(conn, *c.chiavi[1]), sb)
        fit, squadra = pd.DataFrame(), None
        mia = a.mia_squadra
        pr = a.profile[a.profile["squadra_id"] == mia] if mia is not None else a.profile.iloc[0:0]
        if not pr.empty:
            lega = a.profile[a.profile["campionato_id"] == pr["campionato_id"].iloc[0]]
            fit = CF.adattamento(c.hist, lega, mia, c.chiavi)
            squadra = pr["squadra"].iloc[0] if not fit.empty else None
        return build_confronto(sa, sb, aa, ab, fit, c.chiavi, c.nomi, squadra)
    documento(f"pdf_confronto_{'_'.join(g for g, _ in c.chiavi)}", "Prepara il confronto (PDF)",
              "⬇ Scarica il confronto (PDF)", crea,
              f"confronto_{c.nomi[0].lower()}_{c.nomi[1].lower()}.pdf".replace(" ", "_"), "application/pdf",
              primario=True, aiuto="Una pagina per il direttore sportivo, con i due giocatori a confronto.")
