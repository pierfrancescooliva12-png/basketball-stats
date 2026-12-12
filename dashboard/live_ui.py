"""Pagina Live: la partita della propria squadra in diretta, con suggerimenti per lo staff.

In diretta la cronaca si rilegge dal sito della lega ogni 30 secondi (una sola richiesta condivisa
tra tutti quelli che guardano). Senza partita in corso si può rivedere una partita giocata
fermandola a un minuto qualsiasi, come allenamento o per preparare i finali.
"""

import pandas as pd
import streamlit as st

from basket import lingua, live
from basket import previsioni as F
from basket.scraper import NonDisponibile

from . import leverage_ui
from .stato import App
from .ui import esc, kpis, note_html, num, section, show

AGGIORNA = 30
CAMPIONATI = {"lba": "Serie A", "ita2": "Serie A2", "ita3_a": "B Nazionale · girone A", "ita3_b": "B Nazionale · girone B",
              "lbf_a1": "Serie A1 Femminile", "lbf_a2_a": "A2 Femminile · girone A",
              "lbf_a2_b": "A2 Femminile · girone B"}
COLORI = {3: "#ff6b5a", 2: "#ff9d2e", 1: "#9aa6b8"}
ETICHETTA = {3: "ADESSO", 2: "PRESTO", 1: "DA TENERE D'OCCHIO"}


@st.cache_data(ttl=AGGIORNA - 5, show_spinner=False, max_entries=8)
def _cronaca(gameid: str, campionato: str, stagione: str) -> dict:
    return live.scarica(gameid, campionato, stagione)


def _attesa(a: App, camp, casa, osp) -> float:
    try:
        return F.predict(a.ctx.forze(camp), casa, osp, a.ctx.hca(camp))["margine"]
    except Exception:
        return 0.0


def _pct(v):
    """Rapporti salvati come frazione (0,2) mostrati come percentuale (20)."""
    return v * 100 if v is not None and v == v and v <= 1.5 else v


def _nomi(a: App) -> dict:
    bg = a.ctx.bg
    return bg.drop_duplicates("giocatore_id").set_index("giocatore_id")["giocatore"].to_dict() if not bg.empty else {}


def pannello(a: App, ev: pd.DataFrame, noi, nomi: dict, casa: str, ospite: str, attesa_casa: float, fonte: str):
    s = live.stato(ev, noi, attesa_casa, nomi)
    if s.get("vuota"):
        st.info("La partita non è ancora iniziata: la cronaca comparirà alla palla a due.")
        return
    loro = s["loro"]; sqn = {s["casa"]: casa, (loro if noi == s["casa"] else noi): ospite}
    nome_noi, nome_loro = sqn[noi], sqn[loro]
    per = s["periodo"]; m, sec = divmod(int(s["resta_periodo"]), 60)
    st.markdown(f'<div class="frase"><b>{esc(nome_noi)} {s["punti"][noi]} – {s["punti"][loro]} {esc(nome_loro)}</b>'
                f'<br>{per}° {"periodo" if per <= 4 else "supplementare"} · {m}:{sec:02d} da giocare · {esc(fonte)}</div>',
                unsafe_allow_html=True)
    f, fl = s["fattori"][noi], s["fattori"][loro]
    kpis([("Probabilità di vittoria", num(100 * s["wp"], 0, suffix="%"), "modello Leverage"),
          ("Parziale ultimi 3'", f"{s['parziale_3'][noi]}-{s['parziale_3'][loro]}",
           f"serie aperta: {max(s['serie'].values())} di {nome_noi if s['serie'][noi] else nome_loro}" if max(s['serie'].values()) else ""),
          ("Falli di squadra", f"{s['falli'][noi]} – {s['falli'][loro]}",
           ("voi in bonus · " if s["bonus"][noi] else "") + ("loro in bonus" if s["bonus"][loro] else "") or "nel periodo"),
          ("Timeout rimasti", f"{s['timeout'][noi]} – {s['timeout'][loro]}", "voi – loro")])
    # suggerimenti
    prof = a.ctx.profile.set_index("squadra_id")
    stag = {"noi": prof.loc[noi].to_dict() if noi in prof.index else {},
            "loro": prof.loc[loro].to_dict() if loro in prof.index else {}}
    sug = live.suggerimenti(s, stag, a.ctx.players[["giocatore_id", "punti_pg"]])
    section("Suggerimenti per lo staff", "dal punteggio, dai falli, dai parziali e dai numeri della stagione",
            key="live_suggerimenti")
    if not sug:
        note_html("Niente da segnalare in questo momento.")
    for x in sug[:8]:
        st.markdown(f'<div class="frase" style="border-left:4px solid {COLORI[x["urgenza"]]}">'
                    f'<b style="color:{COLORI[x["urgenza"]]};letter-spacing:.06em;font-size:.78rem">'
                    f'{ETICHETTA[x["urgenza"]]} · {esc(x["categoria"]).upper()}</b><br>{esc(x["testo"])}</div>',
                    unsafe_allow_html=True)
    # numeri della partita
    section("Four Factors in partita", "contro la media della vostra stagione")
    sn = stag["noi"]
    righe = pd.DataFrame([
        {"Fattore": "Tiro effettivo (eFG%)", nome_noi: f["efg"], nome_loro: fl["efg"],
         "Voi di solito": sn.get("efg_pct"), "Concedete di solito": sn.get("opp_efg_pct")},
        {"Fattore": "Palle perse (% dei possessi)", nome_noi: f["tov"], nome_loro: fl["tov"],
         "Voi di solito": sn.get("tov_pct"), "Concedete di solito": sn.get("opp_tov_pct")},
        {"Fattore": "Rimbalzi offensivi", nome_noi: float(f["rimb_off"]), nome_loro: float(fl["rimb_off"]),
         "Voi di solito": None, "Concedete di solito": None},
        {"Fattore": "Liberi segnati / tiri (FT rate)", nome_noi: f["ft_rate"], nome_loro: fl["ft_rate"],
         "Voi di solito": None, "Concedete di solito": _pct(sn.get("opp_ft_rate"))}])
    show(righe, voci=[])
    g = s["giocatori"].copy()
    g["Squadra"] = g["squadra_id"].map({noi: nome_noi, loro: nome_loro})
    g["Tiri"] = [f"{int(x)}/{int(y)}" for x, y in g[["fatti", "tentati"]].values]
    tab = g.sort_values(["squadra_id", "leverage"], ascending=[True, False])
    show(tab[["nome", "Squadra", "punti", "Tiri", "falli", "leverage"]].rename(columns={
        "nome": "Giocatore", "punti": "Punti", "falli": "Falli", "leverage": "Leverage"}),
        colori={"Leverage": True}, voci=[])
    e = s["eventi"]
    leverage_ui.grafico_probabilita(e, casa, ospite, None, 260)


def _quando(delta: pd.Timedelta) -> str:
    m = int(delta.total_seconds() // 60)
    if m < 60: return f"tra {m} minuti"
    h, m = divmod(m, 60)
    ore = "1 ora" if h == 1 else f"{h} ore"
    if h < 24: return f"tra {ore} e {m} minuti" if m else f"tra {ore}"
    g, h = divmod(h, 24)
    return (f"tra 1 giorno" if g == 1 else f"tra {g} giorni") + (f" e {h} ore" if h and g < 3 else "")


_GIORNI_EN = dict(zip(live.GIORNI, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], strict=True))


def _giorno_en(giorno: str) -> str:
    """«mercoledì 16/12» -> «Wednesday 16/12»."""
    nome, _, data = str(giorno).partition(" ")
    return f"{_GIORNI_EN.get(nome, nome)} {data}".strip()


def _quando_en(delta) -> str:
    def n(v, parola):
        return f"{v} {parola}" + ("" if v == 1 else "s")
    m = int(delta.total_seconds() // 60)
    if m < 60: return f"in {n(m, 'minute')}"
    h, m = divmod(m, 60)
    if h < 24: return f"in {n(h, 'hour')} and {n(m, 'minute')}" if m else f"in {n(h, 'hour')}"
    g, h = divmod(h, 24)
    return f"in {n(g, 'day')}" + (f" and {n(h, 'hour')}" if h and g < 3 else "")


def diretta(a: App, noi, nomi: dict):
    """Diretta della partita in corso: la pagina sa dal calendario quando si gioca (anche nei turni
    infrasettimanali e negli anticipi) e si apre da sola 20 minuti prima della palla a due."""
    ora = live.adesso()
    cal = live.calendario(a.ctx.conn, a.stagione, da=ora, giorni=14)
    if cal.empty:
        st.info("Calendario non disponibile.")
        return
    mie = cal[(cal["squadra_casa_id"] == noi) | (cal["squadra_ospite_id"] == noi)]
    in_corso = cal[cal["fase"] == "in corso"]
    scelte = {}
    for r in pd.concat([mie[mie["fase"] == "in corso"], in_corso]).drop_duplicates("partita_id").itertuples():
        scelte[r.partita_id] = f"{r.casa} – {r.ospite} · {r.ora} · {CAMPIONATI.get(r.campionato_id, r.campionato_id)}"
    if scelte:
        pid = st.selectbox("Partita in corso", list(scelte), format_func=scelte.get, key="live_pid",
                           help="Prima la vostra; si possono seguire anche le altre partite in corso, per esempio la prossima avversaria.")
        r = cal[cal["partita_id"] == pid].iloc[0]
        sguardo = noi if noi in (r.squadra_casa_id, r.squadra_ospite_id) else r.squadra_casa_id

        @st.fragment(run_every=AGGIORNA)
        def aggiorna():
            try:
                cr = _cronaca(r.gameid, r.campionato_id, r.stagione)
            except NonDisponibile:
                st.info("La lega non ha ancora pubblicato la cronaca di questa partita: sul suo sito compare "
                        "«I dati di questa partita non sono ancora disponibili». Succede prima della palla a due "
                        "e, per alcune partite (spesso in Serie B Nazionale), fino alla fine della gara. "
                        f"ASSIST riprova da solo ogni {AGGIORNA} secondi: appena la lega pubblica i dati, compaiono qui.")
                return
            except Exception as e:                                  # noqa: BLE001 (sito non raggiungibile)
                st.warning("Il sito della lega non risponde o ha cambiato la pagina della cronaca "
                           f"({type(e).__name__}): riprovo tra {AGGIORNA} secondi.")
                return
            ev = live.da_cronaca(cr, r.squadra_casa_id, r.squadra_ospite_id, r.partita_id)
            pannello(a, ev, sguardo, {**nomi, **cr.get("nomi", {})}, r.casa, r.ospite,
                     _attesa(a, r.campionato_id, r.squadra_casa_id, r.squadra_ospite_id),
                     f"aggiornato ogni {AGGIORNA} secondi")
        aggiorna()
    else:
        prossima = mie[mie["fase"].isin(["oggi", "in programma"])].head(1)
        if prossima.empty:
            st.info("Nessuna partita della vostra squadra nei prossimi 14 giorni.")
        else:
            r = prossima.iloc[0]
            if lingua.inglese():
                st.info(f"Next game: {r.casa} – {r.ospite}, {_giorno_en(r.giorno)} at {r.ora}. The live view opens by "
                        f"itself {live.PRIMA} minutes before tip-off ({_quando_en(r.apre - ora)}): just keep this page open.")
            else:
                st.info(f"Prossima partita: {r.casa} – {r.ospite}, {r.giorno} alle {r.ora}. La diretta si apre da sola "
                        f"{live.PRIMA} minuti prima della palla a due ({_quando(r.apre - ora)}): basta tenere aperta questa pagina.")

        # la pagina si ricarica quando si apre la prossima diretta (la vostra o un'altra di oggi)
        aperture = cal.loc[cal["fase"].isin(["oggi", "in programma"]), "apre"]
        prima_apertura = aperture.min() if not aperture.empty else None

        @st.fragment(run_every=60)
        def attesa():
            if prima_apertura is not None and live.adesso() >= prima_apertura:
                st.rerun(scope="app")
        attesa()
    # calendario dei prossimi giorni
    section("Prossime partite", "dal calendario della lega: anche anticipi e turni infrasettimanali")
    vis = mie[mie["fase"] != "finita"].head(6)
    if not vis.empty:
        show(pd.DataFrame({"Giorno": vis["giorno"], "Ora": vis["ora"],
                           "Partita": vis["casa"] + " – " + vis["ospite"],
                           "In casa": ["sì" if c == noi else "no" for c in vis["squadra_casa_id"]],
                           "Diretta": [({"in corso": "in progress", "oggi": "today, opens " + _quando_en(x.apre - ora),
                                         "in programma": "opens " + _quando_en(x.apre - ora)} if lingua.inglese() else
                                        {"in corso": "in corso", "oggi": "oggi, si apre " + _quando(x.apre - ora),
                                         "in programma": "si apre " + _quando(x.apre - ora)}).get(x.fase, "")
                                       for x in vis.itertuples()]}), voci=[])
    oggi = cal[cal["inizio"].dt.date == ora.date()]
    if not oggi.empty:
        section(f"Oggi si gioca · {len(oggi)} partite", "ogni diretta si apre da sola 20' prima della palla a due "
                "e si può seguire dal menu Partita in corso", key="live_oggi")
        show(pd.DataFrame({"Ora": oggi["ora"], "Campionato": oggi["campionato_id"].map(CAMPIONATI).fillna(oggi["campionato_id"]),
                           "Partita": oggi["casa"] + " – " + oggi["ospite"],
                           "Diretta": [{"in corso": "in corso", "finita": "finita"}.get(x.fase, "si apre " + _quando(x.apre - ora))
                                       for x in oggi.itertuples()]}), voci=[])


def render(a: App):
    noi = a.mia_squadra
    if noi is None:
        st.info("Scegli la tua squadra nella Home per seguire la sua partita in diretta.")
        return
    nomi = _nomi(a)
    modo = st.radio("Partita", ["In diretta", "Rivedi una partita giocata"], horizontal=True, key="live_modo")
    if modo == "In diretta":
        diretta(a, noi, nomi)
        return
    # rivedere una partita giocata
    ev_all = a.ctx.ev
    mie = ev_all[(ev_all["squadra_casa_id"] == noi) | (ev_all["squadra_ospite_id"] == noi)]
    if mie.empty:
        st.info("Nessuna partita con la cronaca per la vostra squadra in questa stagione.")
        return
    part = mie.drop_duplicates("partita_id").sort_values("data", ascending=False)
    sqn = a.ctx.nomi_squadre
    labels = {p.partita_id: f"G{p.giornata} · {sqn.get(p.squadra_casa_id)} – {sqn.get(p.squadra_ospite_id)}"
              for p in part.itertuples()}
    pid = st.selectbox("Partita", list(labels), format_func=labels.get, key="live_rivedi")
    e = mie[mie["partita_id"] == pid]
    casa, osp = e["squadra_casa_id"].iloc[0], e["squadra_ospite_id"].iloc[0]
    durata = int(e["secondi"].max())
    t = st.slider("Minuto della partita", 0.0, durata / 60, min(36.0, durata / 60), 0.25, key=f"live_t_{pid}",
                  format="%.2f'")
    cols = ["n", "periodo", "secondi", "squadra_id", "giocatore_id", "tipo", "zona", "di_squadra",
            "punti_casa", "punti_ospite"]
    ev = live.normalizza(e[cols], casa, osp, pid)
    pannello(a, live.fino_a(ev, t * 60), noi, nomi, sqn.get(casa), sqn.get(osp),
             _attesa(a, e["campionato_id"].iloc[0], casa, osp), "partita rivista come se fosse in diretta")
