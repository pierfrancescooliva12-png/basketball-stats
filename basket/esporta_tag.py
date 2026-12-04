"""Esportazione delle segnalazioni della lavagna sul video nei formati che usano i videoanalisti.

- Sportscode XML: il formato standard delle clip (Hudl Sportscode, Nacsport, LongoMatch e i principali programmi
  di videoanalisi lo importano). Una clip per segnalazione, dal suo inizio alla sua fine nel video, con il tipo
  di azione come codice e tutti gli altri campi come etichette.
- CSV per Excel: una riga per segnalazione, separatore «;», virgola decimale e BOM, così l'Excel italiano lo apre
  direttamente.
"""

from datetime import datetime, timezone
from html import escape

import pandas as pd

from .situazioni import ZONE  # noqa: F401  (le zone sono quelle della lavagna)

COLORI = ["#E8631C", "#2A78D6", "#1F8A5B", "#8E44AD", "#C0392B", "#16A085", "#D4A017", "#2C3E50", "#E67E22", "#7F8C8D"]
ESITO_LEGGIBILE = {"canestro": "Canestro", "tiro sbagliato": "Tiro sbagliato", "palla persa": "Palla persa",
                   "liberi": "Liberi", "altro": "Altro"}


def _quarto(p) -> str:
    if p is None or pd.isna(p):
        return ""
    p = int(p)
    return f"{p}° quarto" if p <= 4 else f"{p - 4}° supplementare"


def _cronometro(p, gs) -> str:
    """Tempo che resta nel periodo (mm:ss), come sul tabellone."""
    if p is None or gs is None or pd.isna(p) or pd.isna(gs):
        return ""
    durata = 600 if int(p) <= 4 else 300
    r = max(0, round(durata - float(gs)))
    return f"{r // 60}:{r % 60:02d}"


def _clip(r, base: dict) -> tuple[float, float]:
    t = float(r["t"] or 0)
    prima = r["prima"] if pd.notna(r["prima"]) else base.get("prima", 8)
    dopo = r["dopo"] if pd.notna(r["dopo"]) else base.get("dopo", 12)
    return max(0.0, t - float(prima)), t + float(dopo)


def _sotto(r) -> tuple:
    v = r.get("sotto") if hasattr(r, "get") else None
    return tuple(v) if isinstance(v, (list, tuple)) else ()


def _attacco(r, noi: str, loro: str) -> str:
    return {"noi": noi, "loro": loro}.get(r["attacco"], "")


def righe(sit: pd.DataFrame, nomi_partite: dict, base: dict, noi: str = "Noi", loro: str = "Avversari") -> pd.DataFrame:
    """La tabella esportata: una riga per segnalazione con tutti i campi in italiano."""
    out = []
    for _, r in sit.sort_values(["partita_id", "t"]).iterrows():
        a, b = _clip(r, base)
        out.append({"Partita": nomi_partite.get(r["partita_id"], r["partita_id"]), "Quarto": _quarto(r["periodo"]),
                    "Tempo di gioco": _cronometro(r["periodo"], r["gs"]), "Video (s)": round(float(r["t"] or 0), 1),
                    "Inizio clip (s)": round(a, 1), "Fine clip (s)": round(b, 1), "Tipo di azione": r["azione"] or "",
                    "Schema": r["schema"] or "", "Sotto-situazioni": " | ".join(_sotto(r)), "In attacco": _attacco(r, noi, loro),
                    "Esito": ESITO_LEGGIBILE.get(r["esito"], ""), "Punti": int(r["punti"] or 0),
                    "Esito da": {"cronaca": "Cronaca", "staff": "Staff"}.get(r["fonte"], ""),
                    "Giocatore": r["giocatore"] or "", "Difensore": r["difensore"] or "", "Assist": r["assist"] or "",
                    "Cronometro 24": r["cron24"] or "", "Zona": r["zona"] or "",
                    "X campo (m)": round(r["x"] / 20, 2) if pd.notna(r["x"]) else "",
                    "Y campo (m)": round(r["y"] / 20, 2) if pd.notna(r["y"]) else "", "Nota": r["nota"] or ""})
    return pd.DataFrame(out)


def csv(sit: pd.DataFrame, nomi_partite: dict, base: dict, **kw) -> bytes:
    t = righe(sit, nomi_partite, base, **kw)
    return t.to_csv(sep=";", decimal=",", index=False, lineterminator="\r\n").encode("utf-8-sig")


def sportscode_xml(sit: pd.DataFrame, base: dict, noi: str = "Noi", loro: str = "Avversari") -> bytes:
    """Clip delle segnalazioni di un video in Sportscode XML (start ed end in secondi del video)."""
    def lab(gruppo, testo):
        if testo in (None, "") or (isinstance(testo, float) and pd.isna(testo)):
            return ""
        return (f"      <label>\n        <group>{escape(str(gruppo))}</group>\n"
                f"        <text>{escape(str(testo))}</text>\n      </label>\n")
    codici, istanze = [], []
    for i, (_, r) in enumerate(sit.sort_values("t").iterrows(), start=1):
        codice = r["azione"] or r["schema"] or "Segnalazione"
        if codice not in codici:
            codici.append(codice)
        a, b = _clip(r, base)
        istanze.append(
            f"    <instance>\n      <ID>{i}</ID>\n      <start>{a:.2f}</start>\n      <end>{b:.2f}</end>\n"
            f"      <code>{escape(codice)}</code>\n"
            + lab("Schema", r["schema"] if r["azione"] else "") + "".join(lab("Sotto-situazione", x) for x in _sotto(r))
            + lab("In attacco", _attacco(r, noi, loro))
            + lab("Esito", ESITO_LEGGIBILE.get(r["esito"])) + lab("Punti", int(r["punti"] or 0) if r["esito"] else "")
            + lab("Quarto", _quarto(r["periodo"])) + lab("Tempo di gioco", _cronometro(r["periodo"], r["gs"]))
            + lab("Giocatore", r["giocatore"]) + lab("Difensore", r["difensore"]) + lab("Assist", r["assist"])
            + lab("Cronometro 24", r["cron24"]) + lab("Zona", r["zona"]) + lab("Nota", r["nota"])
            + (f"      <pos_x>{r['x'] / 20:.2f}</pos_x>\n      <pos_y>{r['y'] / 20:.2f}</pos_y>\n" if pd.notna(r["x"]) else "")
            + "    </instance>")
    righe_c = []
    for k, c in enumerate(codici):
        h = COLORI[k % len(COLORI)]
        rr, gg, bb = (int(h[j:j + 2], 16) * 257 for j in (1, 3, 5))
        righe_c.append(f"    <row>\n      <code>{escape(c)}</code>\n      <R>{rr}</R>\n      <G>{gg}</G>\n      <B>{bb}</B>\n    </row>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<file>\n  <SESSION_INFO>\n'
           f"    <start_time>{datetime.now(timezone.utc).isoformat(timespec='seconds')}</start_time>\n  </SESSION_INFO>\n"
           "  <ALL_INSTANCES>\n" + "\n".join(istanze) + "\n  </ALL_INSTANCES>\n  <ROWS>\n" + "\n".join(righe_c)
           + "\n  </ROWS>\n</file>\n")
    return xml.encode("utf-8")


# ------------------------------------------------------------------ dalla versione offline

def da_offline(pacchetto: dict) -> tuple[list[dict], list[str]]:
    """Segnalazioni della lavagna dal pacchetto esportato da ASSIST offline (.json): ([segnalazioni], [tipi di
    azione]). Il quarto e il tempo di gioco scritti offline diventano il tempo di gioco della lavagna, così la
    cronaca può dire come è finita ogni azione."""
    if not isinstance(pacchetto, dict) or pacchetto.get("formato") != "assist-tagging":
        raise ValueError("Il file non è un pacchetto di ASSIST offline.")
    categorie = [str(c)[:30] for c in pacchetto.get("categorie", []) if str(c).strip()]
    fp = f"{pacchetto.get('file') or ''}|{pacchetto.get('dimensione') or ''}" if pacchetto.get("file") else None
    out = []
    for t in pacchetto.get("tag", [])[:2000]:
        if not isinstance(t, dict) or not isinstance(t.get("cat"), int) or not 0 <= t["cat"] < len(categorie):
            continue
        q = str(t.get("q") or "")
        p = 5 if q == "S" else int(q) if q.isdigit() and 1 <= int(q) <= 4 else None
        gs = None
        tempo = str(t.get("tempo") or "")
        if p is not None and ":" in tempo:
            try:
                mm, ss = tempo.split(":", 1)
                rimasti = int(mm) * 60 + int(ss)
                durata = 600 if p <= 4 else 300
                if 0 <= rimasti <= durata:
                    gs = float(durata - rimasti)
            except ValueError:
                pass
        s = {"id": "off" + str(t.get("id") or f"{float(t.get('t') or 0):.1f}-{t['cat']}"),
             "azione": categorie[t["cat"]], "schema": None, "t": float(t.get("t") or 0), "fp": fp,
             "p": p if gs is not None else None, "gs": gs, "prima": 8, "dopo": 2}
        for k_in, k_out in (("lato", "lato"), ("gioc", "gioc"), ("dif", "dif"), ("ass", "ass"), ("esito", "esito"),
                            ("cron", "cron"), ("nota", "nota")):
            if t.get(k_in) not in (None, ""):
                s[k_out] = str(t[k_in])[:120] if k_out == "nota" else str(t[k_in])[:40]
        if isinstance(t.get("zona"), int) and t.get("x") is not None:
            s.update(zona=t["zona"], x=float(t["x"]), y=float(t["y"]))
        out.append(s)
    return out, categorie
