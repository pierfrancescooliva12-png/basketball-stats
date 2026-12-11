"""Figurine dei giocatori: per ogni giocatore di rotazione foto, numero, ruolo, il valore di
impatto (percentile tra i giocatori dello stesso ruolo e campionato), sei barre di confronto
con il ruolo e i quattro numeri in cui il giocatore spicca nel suo campionato.

I dati vengono dalle schede giocatore (foto, maglia, ruolo, anagrafica) e dal profilo per
ruolo del confronto giocatori (percentili per dimensione)."""

import pandas as pd

from . import confronto as CF
from . import scheda_giocatori as SG

BARRE = [("Realizzazione", "Realizzazione"), ("Creazione", "Creazione"),
         ("Tiro da fuori", "Tiro da fuori"), ("Rimbalzo", "Rimbalzo"),
         ("Difesa e attività", "Difesa"), ("Impatto", "Impatto")]
SIGLA_RUOLO = {"Play / guardia": "PLAY", "Esterno / ala": "ALA", "Lungo": "LUNGO"}
PLURALE_RUOLO = {"Play / guardia": "play e guardie", "Esterno / ala": "esterni e ali", "Lungo": "lunghi"}


def _it(v, d=1) -> str:
    return "–" if v is None or pd.isna(v) else f"{float(v):.{d}f}".replace(".", ",")


PARTICELLE = {"de", "di", "da", "del", "della", "dalla", "dal", "dei", "degli", "lo", "la", "le", "li",
              "van", "von", "der", "den", "mc", "mac", "st.", "el", "al", "ben", "dos", "das", "du"}


def maiuscole(nome):
    """Nomi propri con le maiuscole giuste: "Andrea De nicolao" → "Andrea De Nicolao"."""
    if not isinstance(nome, str):
        return nome
    parti = nome.split()
    return " ".join(p[:1].upper() + p[1:] if p.islower() and (i == 0 or p not in PARTICELLE) else p
                    for i, p in enumerate(parti))


def dividi_nome(completo: str) -> tuple[str, str]:
    """Nome e cognome, con le particelle nel cognome: "Andrea De Nicolao" → ("Andrea", "De Nicolao")."""
    parti = str(completo).split()
    if len(parti) < 2:
        return "", str(completo)
    i = len(parti) - 1
    while i > 1 and parti[i - 1].lower() in PARTICELLE:
        i -= 1
    return " ".join(parti[:i]), " ".join(parti[i:])


# Numeri della figurina: (sigla, colonna, tentativi minimi (colonna dei tentati, totale, a partita)).
# Si mostrano i quattro in cui il giocatore spicca di più rispetto al campionato, con i valori reali
# (non le percentuali «prudenti» del confronto: con zero triple la stima sarebbe la media della lega).
NUMERI = [("PT", "punti_pg", None), ("RIM", "rimb_tot_pg", None), ("RO", "rimb_off_pg", None),
          ("AST", "assist_pg", None), ("REC", "recuperate_pg", None), ("STP", "stoppate_pg", None),
          ("2P%", "t2_pct", ("t2a", 20, 1.0)), ("3P%", "t3_pct", ("t3a", 20, 1.0)),
          ("TL%", "tl_pct", ("tla", 15, 0.0))]
N_NUMERI = 4


def _valido(r, minimo) -> bool:
    if minimo is None:
        return True
    col, totale, a_partita = minimo
    tentati = float(r.get(col) or 0)
    return tentati >= totale and tentati / max(1.0, float(r.get("partite") or 1)) >= a_partita


def _pool_campionato(linee: pd.DataFrame, categoria) -> pd.DataFrame:
    """Giocatori di rotazione della stessa categoria (come il confronto per ruolo, ma tutti i ruoli)."""
    c = linee[linee["categoria"] == categoria]
    if c.empty:
        return c
    return c[(c["minuti_pg"] >= 10) & (c["partite"] >= max(2, 0.4 * c["partite"].max()))]


def _numeri(r: pd.Series, pool: pd.DataFrame) -> list[tuple[str, str]]:
    """I numeri a partita (o percentuali reali) in cui il giocatore spicca nel suo campionato."""
    scelti = []
    for i, (sigla, col, minimo) in enumerate(NUMERI):
        v = r.get(col)
        if v is None or pd.isna(v) or not _valido(r, minimo):
            continue
        if minimo:
            tentati = pool[minimo[0]].fillna(0)
            serie = pool.loc[(tentati >= minimo[1]) & (tentati / pool["partite"].clip(lower=1) >= minimo[2]), col]
        else:
            serie = pool[col]
        serie = serie.dropna()
        pct = 100 * ((serie < v).mean() + 0.5 * (serie == v).mean()) if len(serie) >= 5 else 50.0
        scelti.append((pct, -i, sigla, v))
    migliori = sorted(scelti, reverse=True)[:N_NUMERI]
    return [(sigla, _it(v)) for _, _, sigla, v in sorted(migliori, key=lambda x: -x[1])]


def carte(ctx, hist: pd.DataFrame, sid: int, massimo: int = 8, minuti: float = 10.0,
          foto: bool = True) -> list[dict]:
    """Figurine dei giocatori di rotazione di una squadra, per minuti giocati."""
    out = []
    linee = hist[hist["stagione"] == ctx.stagione]
    pool = {}
    for s in SG.schede(ctx, sid, foto=foto, minuti=minuti, massimo=massimo):
        p = CF.scheda(hist, s["giocatore_id"], ctx.stagione)
        if p is None:
            continue
        r, ruolo = p["riga"], p["ruolo"]
        reale = linee[linee["giocatore_id"] == s["giocatore_id"]].sort_values("minuti", ascending=False)
        reale = reale.iloc[0] if len(reale) else r
        if r["categoria"] not in pool:
            pool[r["categoria"]] = _pool_campionato(linee, r["categoria"])
        dims = {etichetta: p["dimensioni"].get(chiave) for chiave, etichetta in BARRE}
        nome, cognome = dividi_nome(maiuscole(s["nome"]))
        out.append({
            "giocatore_id": s["giocatore_id"], "nome": nome, "cognome": cognome, "maglia": s.get("maglia"),
            "ruolo_sito": s.get("ruolo"), "ruolo": ruolo, "sigla": SIGLA_RUOLO.get(ruolo, ruolo.upper()),
            "meta": SG.meta(s), "foto": s.get("foto"), "foto_url": s.get("foto_url"), "impatto": dims.get("Impatto"),
            "barre": dims, "numeri": _numeri(reale, pool[r["categoria"]]),
            "piede": f"Confronto con {p['pool']} {PLURALE_RUOLO.get(ruolo, ruolo.lower())} di {p['scala']} · "
                     f"{int(r['partite'])} partite, {_it(r['minuti_pg'])} minuti",
            "pochi_dati": bool(p["pochi_dati"])})
    return out
