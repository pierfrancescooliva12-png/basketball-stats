"""Briefing di una pagina sull'avversaria: le tendenze di squadra che cambiano il piano partita e i
giocatori di rotazione uno per uno.

È la pagina che arriva ai giocatori: poche cose, scritte come conclusioni. Ogni frase è un modello
fisso riempito con i numeri della piattaforma (nessun testo generato): la conclusione, i numeri che
la reggono e, solo dove il numero lo implica direttamente, il punto di attenzione che ne segue. Come
giocare lo decide lo staff.

Le tendenze nascono da regole esplicite: una voce lontana dalla media del campionato (almeno
SOGLIA deviazioni standard tra le squadre, o una differenza netta nei tiri per zona e per fase
dell'azione) diventa una tendenza; si tengono le più marcate, due in attacco e due in difesa.
"""
from __future__ import annotations

import io

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepInFrame, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import config, genere, scouting
from . import pdf_stile as ST
from .pbp import cognome
from .scheda_giocatori import _it

SOGLIA = 0.6            # distanza minima dalla media del campionato, in deviazioni standard
PER_LATO = 2            # tendenze per colonna (attacco, difesa)
PESO_TERZA = 1.5        # una terza tendenza nella colonna solo se è molto marcata
SENZA_RANGO = 0.85      # tiri per zona e per fase: differenza dalla media, senza la posizione tra le squadre
GIOCATORI = 8
MINUTI = 10.0
ZONE = {"ferro": ("ferro",), "area": ("area",),
        "media": ("media_fsx", "media_sx", "media_c", "media_dx", "media_fdx"),
        "tre": ("angolo_sx", "tre_sx", "tre_c", "tre_dx", "angolo_dx")}


def _p(v) -> str:
    return f"{_it(v, 0)}%"


def _testo(v) -> str | None:
    """Un valore dell'anagrafica come testo (la maglia «10», non «10.0»); None se manca."""
    if v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "None", "nan"):
        return None
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()


def _zone(fasce: pd.DataFrame | None) -> dict:
    """{zona: (tiri, segnati, % , quota, % lega, quota lega)} dalle fasce della mappa di tiro."""
    if fasce is None or fasce.empty:
        return {}
    f = fasce.set_index("fascia")
    tot = max(int(f["tiri"].sum()), 1)
    out = {}
    for z, chiavi in ZONE.items():
        x = f.loc[[k for k in chiavi if k in f.index]]
        tiri, segn = int(x["tiri"].sum()), int(x["segnati"].sum())
        ql = float(x["quota_lega"].sum()) if "quota_lega" in x else float("nan")
        # % media del campionato nella zona: media delle fasce pesata con la loro quota
        pl = float((x["pct_lega"] * x["quota_lega"]).sum() / ql) if ql and ql == ql else float("nan")
        out[z] = {"tiri": tiri, "segnati": segn, "pct": 100 * segn / tiri if tiri else float("nan"),
                  "quota": 100 * tiri / tot, "pct_lega": pl, "quota_lega": ql}
    return out


class _Dati:
    """I dati di una squadra letti una volta: profilo, posizioni, tiri per zona e per fase, giocatori."""

    def __init__(self, ctx, sid: int):
        from . import azioni as AZ
        from . import fasi_tiro as FT
        from . import mappa_tiro as MT
        from . import nazionale as NZ
        from .piano_partita import _con_tiri_concessi, _Lega
        self.ctx, self.sid = ctx, sid
        prof = ctx.profile
        self.camp = prof.set_index("squadra_id").loc[sid, "campionato_id"]
        self.L = _Lega(_con_tiri_concessi(prof[prof["campionato_id"] == self.camp]), sid)
        self.r = scouting.build_report(ctx.conn, sid, ctx.stagione)
        self.naz = NZ.ranghi_ctx(ctx, sid)
        self.pos_prof = {}
        for _, x in self.r.profilo.iterrows():
            pos = str(x["Posizione"]).split("/")
            if len(pos) == 2:
                self.pos_prof[x.get("Colonna")] = pos
        pl = ctx.players
        pl = pl[(pl["squadra_id"] == sid) & (pl["campionato_id"] == self.camp)]
        self.tutti = pl.sort_values("minuti_pg", ascending=False)
        partite = int(self.L.v("partite") or 0)
        rot = self.tutti[(self.tutti["minuti_pg"] >= MINUTI) & (self.tutti["partite"] >= max(2, 0.3 * partite))]
        self.rotazione = rot.head(GIOCATORI)
        self.fasi = pd.DataFrame()
        try:
            self.fasi = FT.tabella(ctx, sid, self.camp)
        except Exception:  # noqa: BLE001  (campionato senza cronaca)
            pass
        self.mappa = MT.disponibile(ctx, sid)
        self.zone, self.zone_conc, self.zone_g, self.fasce_g = {}, {}, {}, {}
        if self.mappa:
            self.zone = _zone(MT.per_fascia(*MT.stagione(ctx, sid)))
            self.zone_conc = _zone(MT.per_fascia(*MT.stagione(ctx, sid, concessi=True)))
            for gid in self.rotazione["giocatore_id"]:
                t, rif = MT.giocatore(ctx, gid, sid)
                if len(t) >= 10:
                    self.fasce_g[gid] = MT.per_fascia(t, rif)
                    self.zone_g[gid] = _zone(self.fasce_g[gid])
        self.assistiti = pd.DataFrame()
        try:
            if AZ.disponibile(ctx, sid):
                self.assistiti = AZ.giocatori(ctx, sid, min_tiri=15).set_index("giocatore_id")
        except Exception:  # noqa: BLE001
            pass

    def pos(self, col: str, alto_primo: bool = True) -> str:
        """«1° su 16 nella conference · 5° su 365 in NCAA MBB» o «3° su 18 in campionato»."""
        from .nazionale import testo
        if col in self.pos_prof:
            p, n = self.pos_prof[col]
            base = f"{p}° su {n}"
        else:
            base = self.L.pos(col, alto_primo)
            if base == "–":
                return ""
        if not self.naz:
            return f"{base} in campionato"
        t = testo(self.naz, col)
        return f"{base} nella conference" + (f" · {t}" if t else "")

    def primi(self, col: str, n: int = 3, minimo: float = 0.0, d: int = 1) -> str:
        """«Haugh 2,8 · Chinyelu 2,7 · Condon 2,6»: i primi della rotazione in una voce a partita."""
        x = self.rotazione[self.rotazione[col] >= minimo].sort_values(col, ascending=False).head(n)
        return " · ".join(f"{cognome(g.giocatore)} {_it(getattr(g, col), d)}" for g in x.itertuples())


def _voce(peso, titolo, righe, nota="", debole=False) -> dict:
    """debole: un loro punto debole (in attacco) o una cosa che concedono (in difesa)."""
    return {"peso": float(peso), "titolo": titolo, "righe": [x for x in righe if x], "nota": nota, "debole": debole}


def _scegli(voci: list[dict]) -> list[dict]:
    """Le PER_LATO più marcate; poi il loro punto debole più marcato, se tra quelle non ce n'è già uno
    (sapere dove sono vulnerabili serve quanto sapere dove sono forti), o una terza voce molto marcata."""
    voci = sorted([t for t in voci if t["peso"] >= SOGLIA], key=lambda t: -t["peso"])
    scelte, resto = voci[:PER_LATO], voci[PER_LATO:]
    deboli = [t for t in resto if t["debole"]]
    if deboli and not any(t["debole"] for t in scelte):
        scelte.append(deboli[0])
    elif resto and resto[0]["peso"] >= PESO_TERZA:
        scelte.append(resto[0])
    return scelte


def tendenze(ctx, sid: int, dati: "_Dati | None" = None) -> dict:
    """{"attacco": [...], "difesa": [...]}: le tendenze più marcate, ognuna {titolo, righe, nota}."""
    D = dati or _Dati(ctx, sid)
    L, v, z = D.L, D.L.v, D.L.z
    att, dif = [], []

    # ------------------------------------------------------------ attacco
    zo = z("orb_pct")
    so = v("punti_seconda_occasione_pg")
    if zo >= SOGLIA:
        chi = D.primi("rimb_off_pg", minimo=1.0)
        att.append(_voce(zo + 0.2, f"Rimbalzo d'attacco: riprendono il {_it(v('orb_pct'))}% dei propri errori",
                         [f"{_it(L.pg('rimb_off'))} rimbalzi offensivi a partita · {D.pos('orb_pct')}",
                          f"{_it(so)} punti a partita da seconda occasione" if so == so else "",
                          f"A rimbalzo d'attacco: {chi}" if chi else ""],
                         "Punto di attenzione: il rimbalzo difensivo su ogni tiro."))
    elif zo <= -1.0:
        att.append(_voce(-zo * 0.5, f"Poco rimbalzo d'attacco: riprendono il {_it(v('orb_pct'))}% dei propri errori",
                         [f"{_it(L.pg('rimb_off'))} rimbalzi offensivi a partita · {D.pos('orb_pct')}"], debole=True))

    zq, zp = z("quota_tiri_3"), z("t3_pct")
    tiratori = D.rotazione[(D.rotazione["t3a_pg"] >= 2.5)].sort_values("t3m_pg", ascending=False).head(3)
    chi3 = " · ".join(f"{cognome(g.giocatore)} {_it(g.t3m_pg)}/{_it(g.t3a_pg)} ({_p(g.t3_pct)})"
                      for g in tiratori.itertuples())
    ass3 = ""
    if not D.assistiti.empty and len(tiratori):
        gid = tiratori.iloc[0]["giocatore_id"]
        if gid in D.assistiti.index and pd.notna(D.assistiti.loc[gid, "assistiti_3"]):
            ass3 = (f"{_p(D.assistiti.loc[gid, 'assistiti_3'])} delle triple di "
                    f"{cognome(tiratori.iloc[0]['giocatore'])} arriva da un assist")
    if max(zq, zp) >= SOGLIA and zp > -SOGLIA:
        att.append(_voce(max(zq, 0) + max(zp, 0),
                         f"Tiro da 3: {_it(v('t3_pct'))}% su {_it(L.pg('t3a'))} tentativi a partita",
                         [f"{_p(v('quota_tiri_3'))} dei loro tiri è da 3 · {D.pos('t3_pct')}",
                          f"Tiratori: {chi3}" if chi3 else "", ass3],
                         "Punto di attenzione: i tiratori sul perimetro."))
    elif zq >= SOGLIA:
        att.append(_voce(zq * 0.7, f"Tirano tanto da 3 ma segnano poco: {_it(v('t3_pct'))}% su "
                                   f"{_it(L.pg('t3a'))} tentativi a partita",
                         [f"{_p(v('quota_tiri_3'))} dei loro tiri è da 3 · {D.pos('t3_pct')}",
                          f"Tiratori: {chi3}" if chi3 else ""], debole=True))
    elif zp <= -SOGLIA:
        att.append(_voce(-zp * 0.8, f"Tirano male da 3: {_it(v('t3_pct'))}% su {_it(L.pg('t3a'))} tentativi a partita",
                         [f"{_p(v('quota_tiri_3'))} dei loro tiri è da 3 · {D.pos('t3_pct')}"], debole=True))
    elif zq <= -1.0:
        att.append(_voce(-zq * 0.6, f"Tirano poco da 3: {_p(v('quota_tiri_3'))} dei loro tiri, "
                                    f"{_it(v('t3_pct'))}% di realizzazione",
                         [f"{_it(L.pg('t3a'))} tentativi a partita · {D.pos('t3_pct')}"],
                         "Punto di attenzione: l'area.", debole=True))

    partite = max(float(v("partite") or 1), 1.0)
    z2 = z("t2_pct")
    if not D.zone and abs(z2) >= SOGLIA:      # senza le posizioni dei tiri: la resa da 2 dal tabellino
        if z2 > 0:
            att.append(_voce(z2 * 0.9, f"Efficaci da 2: {_it(v('t2_pct'))}% su {_it(L.pg('t2a'))} tiri a partita",
                             [D.pos("t2_pct")], "Punto di attenzione: la difesa dell'area."))
        else:
            att.append(_voce(-z2 * 0.9, f"Segnano poco da 2: {_it(v('t2_pct'))}% su {_it(L.pg('t2a'))} tiri a partita",
                             [D.pos("t2_pct")], debole=True))
    if D.zone.get("ferro", {}).get("tiri", 0) >= 30:
        f = D.zone["ferro"]
        dp, dq = f["pct"] - f["pct_lega"], f["quota"] - f["quota_lega"]
        if dp >= 4 or dq >= 5:
            att.append(_voce(SENZA_RANGO * (max(dp, 0) / 5 + max(dq, 0) / 5),
                             f"Al ferro: {_it(f['pct'])}% su {_it(f['tiri'] / partite)} tiri a partita",
                             [f"media del campionato {_it(f['pct_lega'])}% · "
                              f"{_p(f['quota'])} dei loro tiri è al ferro (media {_p(f['quota_lega'])})",
                              _chi_zona(D, "ferro", "Al ferro")],
                             "Punto di attenzione: la difesa dell'area."))
        elif dp <= -5:
            att.append(_voce(-dp / 7, f"Faticano al ferro: {_it(f['pct'])}% (media {_it(f['pct_lega'])}%)",
                             [f"{_it(f['tiri'] / partite)} tiri al ferro a partita"], debole=True))

    if not D.fasi.empty and "punti_tiro" in D.fasi:
        from . import regolamento as R
        a = D.fasi.iloc[0]
        dpt, dq = a["punti_tiro"] - a["lega_punti_tiro"], a["quota"] - a["lega_quota"]
        fascia = R.attive().fasce()[0]
        cp = v("punti_contropiede_pg")
        if dpt >= 0.08 and dq > -3:
            att.append(_voce(SENZA_RANGO * (dpt / 0.1 + max(dq, 0) / 4),
                             f"Inizio azione (cronometro {fascia}): {_it(a['punti_tiro'], 2)} punti per tiro",
                             [f"media del campionato {_it(a['lega_punti_tiro'], 2)} · "
                              f"{_p(a['quota'])} dei loro tiri arriva in questa fase (media {_p(a['lega_quota'])})",
                              f"{_it(cp)} punti a partita in contropiede" if cp == cp else ""],
                             "Punto di attenzione: il rientro difensivo."))

    zt = z("tov_pct")
    if zt >= SOGLIA:
        att.append(_voce(zt, f"Perdono palloni: il {_it(v('tov_pct'))}% delle azioni",
                         [f"{_it(L.pg('perse'))} palle perse a partita · {D.pos('tov_pct', False)}",
                          f"Palle perse: {D.primi('perse_pg', minimo=1.5)}" if D.primi("perse_pg", minimo=1.5) else ""], debole=True))
    elif zt <= -1.0:
        att.append(_voce(-zt * 0.6, f"Perdono pochi palloni: il {_it(v('tov_pct'))}% delle azioni",
                         [f"{_it(L.pg('perse'))} palle perse a partita · {D.pos('tov_pct', False)}"]))

    zf = z("ft_rate")
    if zf >= SOGLIA:
        att.append(_voce(zf * 0.9, f"Vanno in lunetta: {_it(L.pg('tla'))} liberi a partita",
                         [f"li tirano con il {_it(v('tl_pct'))}% · {D.pos('ft_rate')}",
                          f"Liberi tentati: {D.primi('tla_pg', minimo=2.5)}" if D.primi("tla_pg", minimo=2.5) else ""]))

    # ------------------------------------------------------------ difesa
    if D.zone_conc.get("ferro", {}).get("tiri", 0) >= 30:
        f = D.zone_conc["ferro"]
        dp = f["pct"] - f["pct_lega"]
        st = D.primi("stoppate_pg", minimo=0.7)
        if dp <= -4:
            dif.append(_voce(SENZA_RANGO * -dp / 5, f"Proteggono il ferro: concedono il {_it(f['pct'])}% (media {_it(f['pct_lega'])}%)",
                             [f"{_p(f['quota'])} dei tiri avversari è al ferro (media {_p(f['quota_lega'])}) · "
                              f"{_it(L.pg('stoppate'))} stoppate a partita",
                              f"Stoppate: {st}" if st else ""]))
        elif dp >= 4:
            dif.append(_voce(SENZA_RANGO * dp / 5, f"Concedono al ferro: {_it(f['pct'])}% (media {_it(f['pct_lega'])}%)",
                             [f"{_p(f['quota'])} dei tiri avversari è al ferro (media {_p(f['quota_lega'])})"],
                             "Occasione: i tiri al ferro.", debole=True))

    z3, zq3 = z("opp_t3_pct"), z("opp_quota_3")
    if z3 <= -SOGLIA:
        dif.append(_voce(-z3 * 0.9, f"Difendono il tiro da 3: concedono il {_it(v('opp_t3_pct'))}%",
                         [f"{_it(L.pg('opp_t3a'))} triple tentate dagli avversari a partita · "
                          f"{D.pos('opp_t3_pct', False)}"]))
    elif z3 >= SOGLIA:
        dif.append(_voce(z3 * 0.9 + max(zq3, 0) * 0.5,
                         f"Concedono da 3: {_it(v('opp_t3_pct'))}% su {_it(L.pg('opp_t3a'))} tentativi a partita",
                         [f"{_p(v('opp_quota_3'))} dei tiri avversari è da 3 · {D.pos('opp_t3_pct', False)}"],
                         "Occasione: il tiro da 3.", debole=True))
    elif zq3 >= 1.0:
        dif.append(_voce(zq3 * 0.6, f"Lasciano tirare da 3: {_p(v('opp_quota_3'))} dei tiri avversari",
                         [f"{_it(L.pg('opp_t3a'))} tentativi a partita, {_it(v('opp_t3_pct'))}% concesso · "
                          f"{D.pos('opp_t3_pct', False)}"]))

    zt = z("opp_tov_pct")
    forzate = v("opp_tov_pct") / 100 * (v("pace") + L.pg("opp_rimb_off"))
    if zt >= SOGLIA:
        rec = D.primi("recuperate_pg", minimo=1.0)
        dif.append(_voce(zt, f"Forzano palle perse: il {_it(v('opp_tov_pct'))}% delle azioni avversarie",
                         [f"{_it(forzate)} a partita · {D.pos('opp_tov_pct')}",
                          f"Recuperi: {rec}" if rec else ""],
                         "Punto di attenzione: la cura della palla."))
    elif zt <= -SOGLIA:
        dif.append(_voce(-zt * 0.8, f"Non forzano palle perse: il {_it(v('opp_tov_pct'))}% delle azioni avversarie",
                         [f"{_it(forzate)} a partita · {D.pos('opp_tov_pct')}"], debole=True))

    zd = z("drb_pct")
    if zd >= SOGLIA:
        dif.append(_voce(zd * 0.9, f"Chiudono il rimbalzo difensivo: prendono il {_it(v('drb_pct'))}% degli errori avversari",
                         [f"{_it(L.pg('opp_rimb_off'))} rimbalzi offensivi concessi a partita · {D.pos('drb_pct')}"]))
    elif zd <= -SOGLIA:
        dif.append(_voce(-zd, f"Concedono rimbalzi offensivi: gli avversari riprendono il "
                              f"{_it(100 - v('drb_pct'))}% dei propri errori",
                         [f"{_it(L.pg('opp_rimb_off'))} rimbalzi offensivi concessi a partita · {D.pos('drb_pct')}"],
                         "Occasione: il rimbalzo d'attacco.", debole=True))

    zf = z("opp_ft_rate")
    if zf >= SOGLIA:
        dif.append(_voce(zf * 0.8, f"Fanno fallo: {_it(L.pg('opp_tla'))} liberi concessi a partita",
                         [f"{_it(L.pg('falli_commessi'))} falli a partita · {D.pos('opp_ft_rate', False)}"], debole=True))
    elif zf <= -1.0:
        dif.append(_voce(-zf * 0.6, f"Non mandano in lunetta: {_it(L.pg('opp_tla'))} liberi concessi a partita",
                         [f"{_it(L.pg('falli_commessi'))} falli a partita · {D.pos('opp_ft_rate', False)}"]))

    if len(D.fasi) >= 3 and "conc_quota" in D.fasi:
        from . import regolamento as R
        a = D.fasi.iloc[2]
        dq = a["conc_quota"] - a["lega_quota"]
        if dq >= 4:
            dif.append(_voce(SENZA_RANGO * dq / 4, f"Portano gli avversari a fine cronometro: {_p(a['conc_quota'])} dei tiri "
                                     f"concessi con il cronometro a {R.attive().fasce()[2]}",
                             [f"media del campionato {_p(a['lega_quota'])} · {_it(a['conc_punti_tiro'], 2)} "
                              f"punti per tiro concessi in questa fase (media {_it(a['lega_punti_tiro'], 2)})"]))

    return {"attacco": _scegli(att), "difesa": _scegli(dif), "candidate": {"attacco": att, "difesa": dif}}


def _chi_zona(D: "_Dati", zona: str, etichetta: str) -> str:
    """«Al ferro: Chinyelu 4,1 a partita (72%) · …»: chi tira di più da una zona."""
    righe = []
    for g in D.rotazione.itertuples():
        zg = D.zone_g.get(g.giocatore_id, {}).get(zona)
        if zg and zg["tiri"] >= 12:
            righe.append((zg["tiri"] / max(g.partite, 1), cognome(g.giocatore), zg["pct"]))
    righe = sorted(righe, reverse=True)[:3]
    return f"{etichetta}: " + " · ".join(f"{n} {_it(t)} ({_p(p)})" for t, n, p in righe) if righe else ""


AL_FEMMINILE = {"Tiratore sugli scarichi": "Tiratrice sugli scarichi", "Tiratore dal palleggio": "Tiratrice dal palleggio",
                "Tiratore": "Tiratrice", "Creatore di gioco": "Creatrice di gioco",
                "Finalizzatore al ferro": "Finalizzatrice al ferro"}


def _tipo(g, zg: dict, ass) -> str:
    """Il tipo di giocatore, dai suoi numeri: dove tira, quanto su assist, quanto crea."""
    fga = max(float(g.fga), 1.0)
    q3 = 100 * float(g.t3a) / fga
    ferro = zg.get("ferro", {}).get("quota") if zg else None
    a3 = ass.get("assistiti_3") if ass is not None else None
    a2 = ass.get("assistiti_2") if ass is not None else None
    if q3 >= 50 and g.t3a_pg >= 2.5:
        if g.t3_pct < 33:
            return "Tira molto da 3"
        if a3 is not None and pd.notna(a3):
            return "Tiratore sugli scarichi" if a3 >= 80 else "Tiratore dal palleggio"
        return "Tiratore"
    if g.assist_pg >= 3.5:
        return "Creatore di gioco"
    if ferro is not None and ferro >= 50:
        return "Finalizzatore al ferro"
    if a2 is not None and pd.notna(a2) and a2 < 40 and g.fga / max(g.partite, 1) >= 4:
        return "Si crea il tiro"
    if q3 < 15:
        return "Gioca vicino a canestro"
    return "Dentro e fuori"


def giocatori(ctx, sid: int, dati: "_Dati | None" = None) -> list[dict]:
    """I giocatori di rotazione: numeri, tipo e le righe della scheda."""
    from .scheda_giocatori import anagrafica
    D = dati or _Dati(ctx, sid)
    an = anagrafica(ctx.conn)
    partite = int(D.L.v("partite") or 0)
    out = []
    for g in D.rotazione.itertuples():
        zg = D.zone_g.get(g.giocatore_id, {})
        ass = D.assistiti.loc[g.giocatore_id] if g.giocatore_id in D.assistiti.index else None
        a = an.loc[g.giocatore_id] if g.giocatore_id in an.index else {}
        righe = []
        if zg:
            pezzi = [f"{_p(zg[k]['quota'])} {n}" for k, n in (("ferro", "ferro"), ("area", "area"),
                                                              ("media", "media"), ("tre", "da 3"))
                     if zg.get(k, {}).get("quota", 0) >= 8]
            righe.append("Tiri: " + " · ".join(pezzi))
        if g.t3a_pg >= 1.0:
            t = f"Da 3: {_p(g.t3_pct)} su {_it(g.t3a_pg)} a partita"
            if ass is not None and pd.notna(ass.get("assistiti_3")):
                t += f" · {_p(ass['assistiti_3'])} su assist"
            righe.append(t)
        elif g.t3a:
            righe.append(f"Da 3: {int(g.t3m)}/{int(g.t3a)} in stagione")
        else:
            righe.append("Da 3: non tira")
        if g.t2a:
            t = f"Da 2: {_p(100 * g.t2m / g.t2a)} su {_it(g.t2a / max(g.partite, 1))} a partita"
            if ass is not None and pd.notna(ass.get("assistiti_2")):
                t += f" · {_p(ass['assistiti_2'])} su assist"
            righe.append(t)
        tl = f"Liberi: {_p(g.tl_pct)} su {_it(g.tla_pg)} a partita" if g.tla else "Liberi: nessun tentativo"
        tipo = _tipo(g, zg, ass)
        if genere.di_squadra(ctx, sid):
            tipo = AL_FEMMINILE.get(tipo, tipo)
        righe.append(f"{tl} · Perse: {_it(g.perse_pg)}")
        out.append({"giocatore_id": g.giocatore_id, "nome": g.giocatore, "maglia": _testo(a.get("maglia")),
                    "ruolo": _testo(a.get("ruolo")),
                    "numeri": (f"{int(g.partite)} partite su {partite} · " if g.partite < 0.7 * partite else "") +
                              f"{_it(g.minuti_pg)} min · {_it(g.punti_pg)} pt · {_it(g.rimb_tot_pg)} rim · "
                              f"{_it(g.assist_pg)} as",
                    "tipo": tipo, "righe": righe, "volume": f"{_it(g.fga / max(g.partite, 1))} tiri a partita", "fasce": D.fasce_g.get(g.giocatore_id)})
    return out


def finali(ctx, sid: int, dati: "_Dati | None" = None) -> list[tuple[str, list[str]]]:
    """I riquadri in fondo: finali punto a punto, tiri liberi, rotazione."""
    D = dati or _Dati(ctx, sid)
    v = D.L.v
    out = []
    righe = []
    if pd.notna(v("partite_clutch")) and v("partite_clutch"):
        righe.append(f"{v('record_clutch')} in {int(v('partite_clutch'))} finali punto a punto (ultimi 5', scarto entro 5)")
        cp = ctx.clutch_players
        if cp is not None and not cp.empty:
            cp = cp[(cp["squadra_id"] == sid) & (cp["fga"] + cp["fta"] > 0)].sort_values("quota_tiri", ascending=False)
            chi = " · ".join(f"{cognome(x.giocatore)} {_p(x.quota_tiri)}" for x in cp.head(3).itertuples())
            if chi:
                righe.append(f"Tiri presi nei finali: {chi}")
    else:
        righe.append("Nessun finale punto a punto (ultimi 5', scarto entro 5)")
    out.append(("Finali punto a punto", righe))

    tl = D.tutti[(D.tutti["tla"] >= 12) & (D.tutti["minuti_pg"] >= MINUTI)].sort_values("tl_pct", ascending=False)
    fmt = lambda x: f"{cognome(x.giocatore)} {_p(x.tl_pct)} ({int(x.tlm)}/{int(x.tla)})"  # noqa: E731
    righe = [f"Squadra: {_it(v('tl_pct'))}% su {_it(D.L.pg('tla'))} liberi a partita"]
    if len(tl) >= 2:
        k = min(2, len(tl) // 2)
        righe.append("Migliori: " + " · ".join(fmt(x) for x in tl.head(k).itertuples()))
        righe.append("Peggiori: " + " · ".join(fmt(x) for x in tl.tail(k).iloc[::-1].itertuples()))
    out.append(("Ai tiri liberi", righe))

    righe = [f"{len(D.tutti[D.tutti['minuti_pg'] >= MINUTI])} giocatori sopra i {int(MINUTI)} minuti · "
             f"panchina {_p(v('quota_punti_panchina'))} dei punti"]
    lu = ctx.lineups
    if lu is not None and not lu.empty:
        lu = lu[lu["squadra_id"] == sid].sort_values("minuti", ascending=False)
        if len(lu):
            x = lu.iloc[0]
            nomi = " · ".join(cognome(ctx.nomi_giocatori.get(g), g) for g in str(x["quintetto"]).split(","))
            righe.append(f"Quintetto più usato ({_it(x['minuti'], 0)} minuti, saldo {int(x['plus_minus']):+d})")
            righe.append(nomi)
    out.append(("Rotazione", righe))
    return out


# ------------------------------------------------------------------ PDF

def _stili():
    from .report_pdf import _styles
    S = _styles()
    S["bt"] = ParagraphStyle("bt", parent=S["body"], fontName="Sans-Semi", fontSize=9.2, leading=11.2, textColor=ST.INK)
    S["br"] = ParagraphStyle("br", parent=S["body"], fontSize=7.6, leading=9.6, textColor=ST.INK)
    S["bn"] = ParagraphStyle("bn", parent=S["body"], fontName="Sans-Semi", fontSize=7.6, leading=9.8, textColor=ST.ARANCIO)
    S["bo"] = ParagraphStyle("bo", parent=S["body"], fontName="Sans-Semi", fontSize=7, leading=9, textColor=ST.GRIGIO)
    S["gn"] = ParagraphStyle("gn", parent=S["body"], fontName="Sans-Semi", fontSize=9.6, leading=11.4, textColor=ST.INK)
    S["gm"] = ParagraphStyle("gm", parent=S["body"], fontSize=7.2, leading=9, textColor=ST.GRIGIO)
    S["gt"] = ParagraphStyle("gt", parent=S["body"], fontName="Sans-Semi", fontSize=7.8, leading=9.8, textColor=ST.BLU)
    S["gr"] = ParagraphStyle("gr", parent=S["body"], fontSize=7.3, leading=9.1, textColor=ST.INK)
    S["gv"] = ParagraphStyle("gv", parent=S["body"], fontSize=6.4, leading=8.4, textColor=ST.GRIGIO, alignment=1)
    S["gl"] = ParagraphStyle("gl", parent=S["body"], fontSize=6.4, leading=8, textColor=ST.GRIGIO)
    S["gld"] = ParagraphStyle("gld", parent=S["gl"], alignment=2)
    return S


def _nudo(t: Table, valign="TOP") -> Table:
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                           ("VALIGN", (0, 0), (-1, -1), valign)]))
    return t


def _colonna(titolo: str, sotto: str, voci: list[dict], S, w):
    from .report_pdf import _carta, _esc
    el = [Paragraph(_esc(titolo), S["bo"]), Paragraph(_esc(sotto), S["gm"]), Spacer(1, 4)]
    if not voci:
        el.append(Paragraph("Nessuna voce lontana dalla media del campionato.", S["br"]))
    for k, t in enumerate(voci):
        if k:
            el.append(Spacer(1, 4))
        el.append(Paragraph(_esc(t["titolo"]), S["bt"]))
        el += [Paragraph(_esc(r), S["br"]) for r in t["righe"]]
        if t["nota"]:
            el.append(Paragraph(_esc(t["nota"]), S["bn"]))
    return _carta(el, w, pad=8)


def _legenda(S, W):
    """La riga sopra le schede: il titolo e, dove ci sono le mappe, come si leggono colori e numeri."""
    from reportlab.graphics.shapes import Drawing, Rect, String

    from . import mappa_tiro as MT
    from . import lingua
    passo, alto = 9 * mm, 3.4 * mm
    dw = Drawing(5 * passo, alto)
    v = "." if lingua.inglese() else ","
    etichette = [f"< −7{v}5", "−5", "0", "+5", f"> +7{v}5"]         # le soglie di mappa_tiro.CLASSI, in breve
    for k, ((c, _), etichetta) in enumerate(zip(MT.CLASSI, etichette, strict=True)):
        dw.add(Rect(k * passo, 0, passo - 1 * mm, alto, rx=1.3, ry=1.3, fillColor=c, strokeColor=None))
        dw.add(String(k * passo + (passo - 1 * mm) / 2, 1.05 * mm, etichetta, fontName="Sans", fontSize=5.4,
                      fillColor=colors.white if k in (0, 4) else ST.INK, textAnchor="middle"))
    w0, w2 = 22 * mm, 40 * mm
    t = Table([[Paragraph("I GIOCATORI", S["bo"]),
                Paragraph("Mappe · % nella zona rispetto alla media del campionato, in punti", S["gld"]), dw,
                Paragraph("Numero: tiri tentati nella zona", S["gl"])]],
              colWidths=[w0, W - w0 - 5 * passo - w2 - 6, 5 * passo + 6, w2])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (2, 0), (2, 0), 5),
                           ("LEFTPADDING", (0, 0), (0, 0), 6)]))
    return t


def _scheda(g: dict, S, w):
    from . import mappa_tiro as MT
    from .report_pdf import _carta, _esc
    testa = (f"{g['maglia']} · " if g.get("maglia") else "") + g["nome"]
    meta = " · ".join(x for x in (g.get("ruolo"), g["numeri"]) if x)
    testo = [Paragraph(_esc(testa), S["gn"]), Paragraph(_esc(meta), S["gm"]), Paragraph(_esc(g["tipo"]), S["gt"])]
    testo += [Paragraph(_esc(r), S["gr"]) for r in g["righe"]]
    wm = 25 * mm
    if g.get("fasce") is not None:
        mappa = MT.campo(wm, g["fasce"], punti=None, min_tiri=MT.MIN_TIRI_GIOCATORE, compatto=True, etichette="tiri")
        destra = _nudo(Table([[mappa], [Paragraph(_esc(g["volume"]), S["gv"])]], colWidths=[wm]))
        interno = _nudo(Table([[testo, destra]], colWidths=[w - wm - 22, wm + 6]))
        interno.setStyle(TableStyle([("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    else:
        interno = _nudo(Table([[testo]], colWidths=[w - 16]))
    return _carta(interno, w, pad=7)


@genere.report
def build_briefing(ctx, squadra_id: int, mia: int | None = None) -> bytes:
    """Il briefing di una pagina su squadra_id: tendenze di squadra, giocatori di rotazione, finali."""
    from .report_pdf import _carta, _esc, _fonts, _header
    _fonts()
    S = _stili()
    D = _Dati(ctx, squadra_id)
    r, v = D.r, D.L.v
    W = A4[0] - 24 * mm
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Briefing {r.squadra}", author=config.BRAND)
    t0 = _header(r, ctx.next_game(squadra_id), S, W)
    el = [ST.Intestazione(W, 12 * mm, 12 * mm, t0.eyebrow.replace("Scouting report", "Briefing"), r.squadra,
                          chips=t0.chips, meta="<br/>".join(t0.meta), marchio=config.BRAND, grande=False),
          Spacer(1, 3)]

    t = tendenze(ctx, squadra_id, D)
    wc = (W - 8) / 2
    sa = f"Offensive rating {_it(v('ortg'))} · {D.pos('ortg')}"
    sd = f"Defensive rating {_it(v('drtg'))} · {D.pos('drtg', False)}"
    el.append(_nudo(Table([[_colonna("IL LORO ATTACCO", sa, t["attacco"], S, wc), "",
                            _colonna("LA LORO DIFESA", sd, t["difesa"], S, wc)]], colWidths=[wc, 8, wc])))
    el += [Spacer(1, 4), _legenda(S, W) if D.mappa else Paragraph("I GIOCATORI", S["bo"]), Spacer(1, 2)]

    gg = giocatori(ctx, squadra_id, D)
    righe = [[_scheda(gg[i], S, wc), "", _scheda(gg[i + 1], S, wc) if i + 1 < len(gg) else ""]
             for i in range(0, len(gg), 2)]
    if righe:
        tab = Table(righe, colWidths=[wc, 8, wc])
        tab.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                 ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                                 ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        el.append(tab)

    ff = finali(ctx, squadra_id, D)
    wf = (W - 16) / 3
    celle = []
    for titolo, rr in ff:
        celle += [_carta([Paragraph(_esc(titolo.upper()), S["bo"]), Spacer(1, 2)] +
                         [Paragraph(_esc(x), S["gr"]) for x in rr], wf, pad=8), ""]
    el += [Spacer(1, 2), _nudo(Table([celle[:-1]], colWidths=[wf, 8, wf, 8, wf]))]
    nota = "Tendenze: le voci più lontane dalla media del campionato. Tipo di giocatore: dai suoi tiri e dagli assist."
    if D.mappa:
        nota += " Mappe: zone senza colore con meno di 5 tiri."
    el += [Spacer(1, 3), Paragraph(nota, S["gm"])]
    # sempre una pagina: se una squadra ha più righe del solito, il contenuto si rimpicciolisce quanto basta
    el = [KeepInFrame(W, A4[1] - 26 * mm - 14, el, mode="shrink")]
    doc.build(el, onFirstPage=ST.piede(f"Briefing · {r.squadra}"), onLaterPages=ST.piede(f"Briefing · {r.squadra}"))
    return buf.getvalue()
