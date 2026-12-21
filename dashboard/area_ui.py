"""L'area del giocatore e della squadra: la pagina che si apre dal link dato dallo staff (basket/condivisioni.py).

Si apre senza nome utente e mostra solo quello che lo staff ha deciso: per un giocatore il suo report
individuale, la scheda di sviluppo e i materiali pubblicati per lui e per tutta la squadra; per il link della
squadra i soli materiali di squadra. Niente menu, niente filtri, nessun'altra pagina della piattaforma.

``disegna`` serve anche allo staff per l'anteprima (dashboard/area_staff_ui.py): stessa pagina, senza link.
"""

from dataclasses import dataclass, field

import streamlit as st

from basket import condivisioni as CD
from basket import config, genere, lingua, regolamento
from basket import figurine as FG

from .stato import contesto, indice, stagioni_disponibili
from .ui import documento, esc, it, note_html, section, topbar

CSS = """<style>
.ar-testa {display:flex; gap:16px; align-items:center; margin:4px 0 14px;}
.ar-nome {font: italic 700 2rem/1.05 var(--cond); text-transform: uppercase; letter-spacing:.01em;}
.ar-sotto {color: var(--text-2); font-size:.95rem; margin-top:4px;}
.ar-tipo {display:inline-block; font-size:.68rem; font-weight:700; letter-spacing:.08em; text-transform:uppercase;
          color:#c2552d; margin-right:8px;}
.ar-t {font-weight:700; font-size:1.02rem;}
.ar-m {color: var(--muted); font-size:.78rem; margin:2px 0 6px;}
.ar-x {font-size:.93rem; line-height:1.45; white-space:pre-wrap; overflow-wrap:anywhere;}
.ar-mom {margin:6px 0 0; padding:0; list-style:none;}
.ar-mom li {padding:5px 0; border-top:1px solid rgba(128,128,128,.18); font-size:.9rem;}
.ar-mom a {font-weight:700; text-decoration:none; margin-right:8px; font-variant-numeric:tabular-nums;}
.ar-piede {color: var(--muted); font-size:.78rem; margin-top:26px; text-align:center;}
</style>"""


@dataclass
class Area:
    """Quello che serve a disegnare la pagina di un link."""
    arch: object
    cond: dict
    mtime: float
    stagione: str
    sid: int
    camp: str | None
    squadra: str
    anteprima: bool = False
    _ctx: list = field(default_factory=list)

    @property
    def club(self) -> str:
        return self.cond["club"]

    @property
    def ctx(self):
        """Le analisi del campionato della squadra: si aprono solo se la pagina ne ha bisogno."""
        if not self._ctx:
            self._ctx.append(contesto(self.mtime, self.stagione, config.famiglia(self.camp)))
        return self._ctx[0]


def _area(arch, cond: dict, anteprima: bool) -> Area | None:
    mtime = config.DB_PATH.stat().st_mtime
    stagioni = stagioni_disponibili()
    stagione = cond.get("stagione") if cond.get("stagione") in stagioni else stagioni[0]
    try:
        sid = int(cond["squadra_id"])
    except (TypeError, ValueError):
        return None
    ind = indice(mtime, stagione)
    righe = ind[ind["squadra_id"] == sid]
    camp = righe["campionato_id"].iloc[0] if not righe.empty else None
    nome = righe["squadra"].iloc[0] if not righe.empty else ""
    return Area(arch, cond, mtime, stagione, sid, camp, nome, anteprima)


def _lingua(ar: Area):
    """La pagina del link: italiano per i campionati italiani, inglese per gli altri (o «?lingua=»)."""
    lg = st.query_params.get("lingua")
    if lg not in ("it", "en"):
        lg = lingua.di_campionato(ar.camp)
    lingua.imposta(lg)
    genere.imposta(ar.camp in config.FEMMINILI)
    regolamento.imposta(ar.camp)


# ------------------------------------------------------------------ materiali

def _quando(iso) -> str:
    return it(str(iso)[:10])


def _pdf_scouting(ar: Area, d: dict) -> bytes:
    from . import nuove
    avv = int(d["squadra_id"])
    if d.get("formato") == "sintesi":
        return nuove._pdf_sintesi(ar.ctx, ar.mtime, ar.stagione, avv, ar.sid)
    return nuove._pdf(ar.ctx, ar.mtime, ar.stagione, avv, ar.sid)


def _pdf_post(ar: Area, d: dict) -> bytes:
    from . import analisi
    if d.get("formato") == "sintesi":
        return analisi._pdf_post_sintesi(ar.ctx, ar.mtime, ar.stagione, ar.sid, str(d["partita_id"]), "{}",
                                         lg=lingua.attiva())
    try:
        obiettivi = tuple(sorted(ar.arch.goals(ar.club).items()))
    except Exception:  # noqa: BLE001
        obiettivi = ()
    return analisi._pdf_post(ar.ctx, ar.mtime, ar.stagione, ar.sid, str(d["partita_id"]), obiettivi, "{}", "{}",
                             lg=lingua.attiva())[0]


def _pdf_giochi(d: dict, squadra: str) -> bytes:
    from basket.report_pdf import build_giochi
    return build_giochi(d.get("giochi") or [], squadra, eyebrow="Playbook")


def _scarica(ar: Area, m: dict, crea, nome_file: str):
    """Il PDF si prepara al tocco (non all'apertura della pagina) e poi si scarica."""
    try:
        documento(f"area_{m['id']}", "Prepara il PDF", "⬇ Scarica il PDF", crea, nome_file, "application/pdf")
    except Exception:  # noqa: BLE001  (la partita o l'avversaria non sono più in archivio)
        note_html("Questo report non è disponibile in questo momento.")


def materiale(ar: Area, m: dict):
    """Un materiale pubblicato dallo staff, come lo vede il giocatore."""
    from basket.report_pdf import slug
    d, tipo = m["dati"], m["tipo"]
    with st.container(border=True):
        st.markdown(f'<div class="ar-t"><span class="ar-tipo">{esc(lingua.t(CD.NOMI_TIPO.get(tipo, tipo)))}</span>'
                    f'{esc(m.get("titolo") or "")}</div><div class="ar-m">{esc(_quando(m["creato_il"]))}</div>',
                    unsafe_allow_html=True)
        if d.get("testo"):
            st.markdown(f'<div class="ar-x">{esc(d["testo"])}</div>', unsafe_allow_html=True)
        url = CD.url_valido(d.get("url", "")) if tipo in ("video", "link") else None
        if tipo == "video" and url:
            momenti = d.get("momenti") or []
            if momenti:
                voci = "".join(f'<li><a href="{esc(CD.al_momento(url, x["t"]))}" target="_blank" rel="noopener '
                               f'noreferrer">▶ {esc(CD.orario(x["t"]))}</a>{esc(x.get("nota") or "")}</li>'
                               for x in momenti)
                st.markdown(f'<ul class="ar-mom">{voci}</ul>', unsafe_allow_html=True)
            st.link_button("▶ Apri il video", url)
        elif tipo == "link" and url:
            st.link_button("Apri", url)
        elif tipo == "scouting" and ar.camp:
            _scarica(ar, m, lambda: _pdf_scouting(ar, d), f"scouting_{slug(d.get('nome') or 'avversaria')}.pdf")
        elif tipo == "post" and ar.camp:
            _scarica(ar, m, lambda: _pdf_post(ar, d), f"partita_{slug(d.get('nome') or 'report')}.pdf")
        elif tipo == "giochi":
            _scarica(ar, m, lambda: _pdf_giochi(d, ar.squadra), f"giochi_{slug(m.get('titolo') or 'playbook')}.pdf")


def _elenco(ar: Area, voci: list[dict], vuoto: str):
    if not voci:
        note_html(vuoto)
    for m in voci:
        materiale(ar, m)


# ------------------------------------------------------------------ il giocatore

def _scheda_giocatore(ar: Area):
    """Testata, report individuale e scheda di sviluppo del giocatore del link."""
    from basket import report_giocatore as RG

    from . import sviluppo_ui as SV
    gid, opz = ar.cond["giocatore_id"], ar.cond.get("opzioni") or {}
    g = None
    if ar.camp and (opz.get("report", True) or opz.get("scheda", True)):
        try:
            g = next((x for x in SV._schede(ar.ctx, ar.mtime, ar.stagione, ar.sid) if x["giocatore_id"] == gid), None)
        except Exception:  # noqa: BLE001
            g = None
    nome = FG.maiuscole((g or {}).get("nome") or ar.cond.get("nome") or "")
    c0, c1 = st.columns([1, 5], vertical_alignment="center")
    with c0:
        if g:
            SV._foto(g)
    with c1:
        meta = []
        if g:
            meta = [x for x in (f"#{g['maglia']}" if g.get("maglia") else None, lingua.t(g["ruolo"]) if g.get("ruolo") else None,
                                f"{g['partite']} {lingua.t('partite')}") if x]
        st.markdown(f'<div class="ar-nome">{esc(nome)}</div><div class="ar-sotto">{esc(ar.squadra)} · '
                    f'{esc(config.STAGIONI.get(ar.stagione, ar.stagione))}'
                    + (f' · {esc(" · ".join(map(str, meta)))}' if meta else "") + "</div>", unsafe_allow_html=True)
        if g and opz.get("report", True):
            def crea():
                return SV._pdf_giocatore(ar.ctx, ar.mtime, ar.stagione, ar.sid, gid, lg=lingua.attiva())
            documento(f"area_report_{gid}", "Prepara il report individuale", "⬇ Scarica il report individuale (PDF)",
                      crea, RG.nome_file(g["nome"]), "application/pdf", primario=True)
    if g and opz.get("scheda", True):
        numeri = " · ".join(f"<b>{esc(str(v))}</b> {esc(lingua.t(k).lower())}" for k, v in g["numeri"])
        st.markdown(f'<div style="margin:10px 0 2px">{numeri}</div>'
                    f'<div style="opacity:.7;font-size:.85rem;margin-bottom:8px">{esc(g["tiro"])}</div>',
                    unsafe_allow_html=True)
        with st.container(border=True):
            b1, b2, b3 = st.columns(3)
            b1.markdown('<div style="font-weight:700;color:#2a78d6;margin-bottom:4px">COSA FA BENE</div>'
                        + SV._lista(g["forza"], "+", "#2a78d6", "—"), unsafe_allow_html=True)
            b2.markdown('<div style="font-weight:700;color:#d95926;margin-bottom:4px">COSA FA MALE</div>'
                        + SV._lista(g["deboli"], "−", "#d95926", "Nessun difetto evidente rispetto al campionato."),
                        unsafe_allow_html=True)
            b3.markdown('<div style="font-weight:700;margin-bottom:4px">AREE DI MIGLIORAMENTO</div>'
                        + SV._aree(g["aree"]), unsafe_allow_html=True)


# ------------------------------------------------------------------ la pagina

def disegna(arch, cond: dict, anteprima: bool = False):
    """La pagina di un link (cond = la riga dell'archivio). anteprima: dentro la piattaforma, per lo staff."""
    ar = _area(arch, cond, anteprima)
    if ar is None:
        _non_valido()
        return
    if not anteprima:
        _lingua(ar)
    st.markdown(CSS, unsafe_allow_html=True)
    if not anteprima:
        topbar(esc(ar.squadra))
    giocatore = cond["tipo"] == "giocatore"
    try:
        tutti = arch.pubblicati(ar.club, ar.sid, [CD.TUTTI] + ([cond["giocatore_id"]] if giocatore else []))
    except Exception:  # noqa: BLE001  (archivio non raggiungibile: restano report e scheda)
        tutti = []
    if giocatore:
        _scheda_giocatore(ar)
        section("Dallo staff", "materiali per il lavoro individuale", key="area_individuale")
        _elenco(ar, [m for m in tutti if m["destinatario"] != CD.TUTTI],
                "Lo staff non ha ancora pubblicato materiali individuali.")
        section("Per tutta la squadra", "", key="area_squadra")
    else:
        st.markdown(f'<div class="ar-nome">{esc(ar.squadra)}</div><div class="ar-sotto">'
                    f'Materiali dello staff per la squadra · '
                    f'{esc(config.STAGIONI.get(ar.stagione, ar.stagione))}</div>', unsafe_allow_html=True)
        section("Per tutta la squadra", "", key="area_squadra")
    _elenco(ar, [m for m in tutti if m["destinatario"] == CD.TUTTI],
            "Lo staff non ha ancora pubblicato materiali per la squadra.")
    if not anteprima:
        chi = "Pagina personale" if giocatore else "Pagina della squadra"
        st.markdown(f'<div class="ar-piede">{chi} · link valido fino al {esc(_quando(cond["scade_il"]))} · '
                    f'{esc(config.BRAND)}</div>', unsafe_allow_html=True)


def _non_valido():
    topbar("")
    st.markdown('<div style="max-width:560px;margin:12vh auto;text-align:center;font-size:1.05rem">'
                '<b>Questo link non è più valido.</b><br>È scaduto oppure lo staff ne ha creato uno nuovo: '
                'chiedi allo staff il link aggiornato.</div>', unsafe_allow_html=True)


def esegui(arch, codice: str):
    """Chi arriva con «?area=codice»: la sua pagina e basta (streamlit_app.py si ferma subito dopo)."""
    try:
        cond = arch.condivisione(codice)
    except Exception:  # noqa: BLE001  (archivio non raggiungibile)
        cond = None
    if cond is None:
        _non_valido()
        return
    if not st.session_state.get("_area_aperta"):        # un'apertura per visita, non per ogni tocco
        st.session_state["_area_aperta"] = True
        try:
            arch.tocca_condivisione(cond["impronta"])
        except Exception:  # noqa: BLE001, S110  (il conteggio delle aperture non deve fermare la pagina)
            pass
    disegna(arch, cond)
