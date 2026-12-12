"""Statistiche a cui prestare attenzione: le voci in cui una squadra è tra le prime o tra le ultime del
campionato, scritte solo con il dato, la posizione e la media del campionato. Nessun giudizio (forte, debole,
occasione…) e nessuna indicazione su come giocare: la lettura la fa lo staff.
"""

import pandas as pd

ESTREMI = 3                 # le prime e le ultime tre posizioni
DIFESA = {"drtg", "opp_efg_pct", "opp_tov_pct", "drb_pct", "opp_ft_rate"}
RITMO = {"pace", "net_rtg"}
NEUTRE = {"quota_tiri_3"}   # posizione senza meglio o peggio
PERCENTUALI = {"efg_pct", "tov_pct", "orb_pct", "opp_efg_pct", "opp_tov_pct", "drb_pct", "t3_pct", "quota_tiri_3"}
NOMI = {"tov_pct": "TOV% (palle perse)", "opp_tov_pct": "Opp. TOV% (palle perse provocate)",
        "orb_pct": "OREB% (rimbalzi offensivi)", "drb_pct": "DREB% (rimbalzi difensivi)",
        "efg_pct": "eFG%", "opp_efg_pct": "Opp. eFG% (concessa)",
        "ft_rate": "FT rate (liberi segnati / tiri)", "opp_ft_rate": "Opp. FT rate (liberi concessi / tiri)",
        "quota_tiri_3": "3PA rate (% tiri da 3)"}
A_PARTITA = {"tov_pct": "palle perse", "opp_tov_pct": "palle perse", "orb_pct": "rimbalzi offensivi",
             "drb_pct": "rimbalzi difensivi"}


def _num(v, d=1) -> str:
    return f"{v:.{d}f}".replace(".", ",")


def _valore(col: str, v) -> str:
    if col in PERCENTUALI:
        return _num(v) + "%"
    if col in ("ft_rate", "opp_ft_rate"):
        return _num(v, 2)
    if col == "net_rtg":
        return ("+" if v > 0 else "") + _num(v)
    return _num(v)


def voce(x, naz: dict | None = None) -> str:
    """Una riga del profilo come testo: «Voce: valore (a partita) · 2° su 18 · media del campionato 31,1%».
    naz (nazionale.ranghi, leghe a conference): anche la posizione su tutta la lega («226° su 365 in NCAA MBB»)."""
    col = x["Colonna"]
    nome = NOMI.get(col, str(x["Metrica"]))
    t = f"{nome}: {_valore(col, x['Valore'])}"
    if col in A_PARTITA and pd.notna(x.get("A partita")):
        t += f" ({_num(x['A partita'])} {A_PARTITA[col]} a partita)"
    pos = str(x["Posizione"]).split("/")
    t += (f" · {pos[0]}° su {pos[1]}" + (" nella conference" if naz else "")) if len(pos) == 2 else ""
    if naz:
        from .nazionale import testo
        t += f" · {testo(naz, col)}" if testo(naz, col) else ""
    if pd.notna(x.get("Media campionato")):
        t += f" · media del campionato {_valore(col, x['Media campionato'])}"
    return t


def squadra(profilo: pd.DataFrame, naz: dict | None = None) -> dict:
    """{attacco, difesa, ritmo}: le voci tra le prime o le ultime ESTREMI posizioni (ritmo e saldo sempre).
    Se in attacco o in difesa nessuna voce è agli estremi, la voce con la posizione migliore e quella con la
    peggiore del gruppo (3PA rate esclusa: lì la posizione non dice meglio o peggio)."""
    out = {"attacco": [], "difesa": [], "ritmo": []}
    tutte = {"attacco": [], "difesa": []}
    for _, x in profilo.iterrows():
        try:
            pos, n = (int(v) for v in str(x["Posizione"]).split("/"))
        except ValueError:
            continue
        col = x.get("Colonna")
        gruppo = "ritmo" if col in RITMO else "difesa" if col in DIFESA else "attacco"
        if gruppo == "ritmo" or pos <= ESTREMI or pos > n - ESTREMI:
            out[gruppo].append(voce(x, naz))
        if gruppo != "ritmo" and col not in NEUTRE:
            tutte[gruppo].append((pos, x))
    for gruppo, cand in tutte.items():
        if out[gruppo] or len(cand) < 2:
            continue
        alta = min(cand, key=lambda c: c[0])
        bassa = max(cand, key=lambda c: c[0])
        if alta[0] == bassa[0]:
            continue
        out[gruppo] += [f"Posizione migliore · {voce(alta[1], naz)}", f"Posizione peggiore · {voce(bassa[1], naz)}"]
    return out


def squadra_ctx(ctx, sid: int) -> dict:
    """Come squadra(), dal profilo del report di scouting della squadra."""
    from . import nazionale as NZ
    from . import scouting
    return squadra(scouting.build_report(ctx.conn, sid, ctx.stagione).profilo, NZ.ranghi_ctx(ctx, sid))
