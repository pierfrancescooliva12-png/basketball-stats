"""«Chiedi ad ASSIST»: funzioni sui dati, controllo dei grafici e ciclo con il modello (finto)."""

import json
from types import SimpleNamespace as NS

import pytest

from basket import assistente as AS


# ------------------------------------------------------------------ grafici

def test_grafico_valido_controlla_le_serie():
    g = AS.grafico_valido({"tipo": "barre", "titolo": "Punti", "categorie": ["A", "B"],
                           "serie": [{"nome": "punti", "valori": [80.456, float("nan")]}],
                           "riferimento": {"valore": 75, "etichetta": "media"}})
    assert g["serie"][0]["valori"] == [80.46, None] and g["riferimento"]["valore"] == 75
    with pytest.raises(ValueError):
        AS.grafico_valido({"tipo": "barre", "titolo": "x", "categorie": ["A", "B"], "serie": [{"nome": "s", "valori": [1]}]})
    with pytest.raises(ValueError):
        AS.grafico_valido({"tipo": "torta", "titolo": "x", "categorie": ["A"], "serie": [{"nome": "s", "valori": [1]}]})
    with pytest.raises(ValueError):
        AS.grafico_valido({"tipo": "dispersione", "titolo": "x", "categorie": ["A"],
                           "serie": [{"nome": "s", "valori": [1, 2], "valori_x": [1]}]})


def test_strumenti_e_sistema():
    nomi = [t["name"] for t in AS.strumenti()]
    assert nomi == ["cerca", "statistiche_squadre", "statistiche_giocatori", "partite", "giocatori_partite", "rotazioni",
                    "tiri_per_zona",
                    "quintetti", "insieme", "situazioni_video", "grafico", "apri_pagina", "report_pdf", "cerca_esercizi",
                    "crea_seduta"]
    s = AS.sistema("Stagione: 2025-26.", "## Scouting: come si usa")
    assert "Stagione: 2025-26." in s and "niente giudizi qualitativi" in s and "## Scouting" in s
    assert "- video: Lavagna sul video" in s


def test_sistema_nella_lingua_dell_utente():
    from basket import lingua
    assert "Rispondi in italiano" in AS.sistema("x") and "Decimali con la virgola." in AS.sistema("x")
    with lingua.in_lingua("en"):
        s = AS.sistema("x")
    assert "rispondi sempre in inglese" in s and "Rispondi in italiano" not in s and "Decimali con il punto." in s


def test_previsioni_solo_per_admin():
    # anteprima e proiezione: l'assistente le propone e le apre solo all'amministratore
    def enum(admin):
        t = next(t for t in AS.strumenti(admin) if t["name"] == "apri_pagina")
        return set(t["input_schema"]["properties"]["pagina"]["enum"])
    assert not AS.SOLO_ADMIN & enum(False) and AS.SOLO_ADMIN <= enum(True)
    assert "- anteprima:" not in AS.sistema("x") and "- anteprima:" in AS.sistema("x", admin=True)
    with pytest.raises(ValueError):
        AS.Dati(ctx=None).esegui("apri_pagina", {"pagina": "proiezione"}, AS.Esito())
    esito = AS.Esito()
    AS.Dati(ctx=None, admin=True).esegui("apri_pagina", {"pagina": "proiezione"}, esito)
    assert esito.azioni[-1]["pagina"] == "proiezione"
    t = AS.link_finti("[Pronostici](apri_pagina:anteprima)", AS.Dati(ctx=None), esito := AS.Esito())
    assert t == "Pronostici" and esito.azioni == []


def test_pagine_esistono():
    pytest.importorskip("streamlit")
    import re
    from pathlib import Path
    from dashboard import pagine
    chiavi = set(re.findall(r'P\(\w+,\s*[^,]+?,\s*"[\w-]+",\s*"(\w+)"', Path(pagine.__file__).read_text(), flags=re.S))
    assert set(AS.PAGINE) - {"tagging_offline"} <= chiavi


# ------------------------------------------------------------------ ciclo con un modello finto

def _blocco(tipo, **k):
    return NS(type=tipo, **k)


class _Client:
    """Prima risposta: chiede cerca e un grafico sbagliato; seconda: risponde con il testo."""

    def __init__(self):
        self.chiamate = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **k):
        self.chiamate.append(k)
        if len(self.chiamate) == 1:
            return NS(stop_reason="tool_use", content=[
                _blocco("text", text="Cerco."),
                _blocco("tool_use", id="t1", name="cerca", input={"testo": "Alfa"}),
                _blocco("tool_use", id="t2", name="grafico", input={"tipo": "barre", "titolo": "x",
                                                                   "categorie": ["A"], "serie": []})])
        return NS(stop_reason="end_turn", content=[_blocco("text", text="Alfa segna 80,5 punti a partita.")])


class _Dati(AS.Dati):
    def __init__(self):
        super().__init__(ctx=None)

    def cerca(self, testo):
        return {"squadre": [{"squadra_id": 1, "squadra": "Alfa"}], "giocatori": []}


def test_ciclo_funzioni_e_risultati():
    c, passi = _Client(), []
    r = AS.chiedi(c, [], "Quanti punti fa Alfa?", _Dati(), "contesto", avanzamento=passi.append)
    assert r.testo == "Alfa segna 80,5 punti a partita." and not r.errore
    assert passi == [AS.ETICHETTE["cerca"], AS.ETICHETTE["grafico"]]
    # domanda, risposta con le funzioni, risultati, risposta finale
    assert [m["role"] for m in r.contenuto] == ["user", "assistant", "user", "assistant"]
    risultati = r.contenuto[2]["content"]
    assert [x["tool_use_id"] for x in risultati] == ["t1", "t2"]
    assert json.loads(risultati[0]["content"])["squadre"][0]["squadra"] == "Alfa"
    assert risultati[1]["is_error"] and "serie" in risultati[1]["content"]
    k = c.chiamate[1]
    assert k["model"] == AS.MODELLO and k["output_config"] == {"effort": AS.EFFORT}
    assert "thinking" not in k and "tool_choice" not in k
    assert k["messages"][-1]["role"] == "user"                  # i risultati tornano al modello


def test_rifiuto_e_limite_di_passi():
    class Rifiuto(_Client):
        def _create(self, **k):
            return NS(stop_reason="refusal", content=[])
    assert AS.chiedi(Rifiuto(), [], "?", _Dati(), "").errore

    class Infinito(_Client):
        def _create(self, **k):
            return NS(stop_reason="tool_use", content=[_blocco("tool_use", id="t", name="cerca", input={"testo": "Al"})])
    r = AS.chiedi(Infinito(), [], "?", _Dati(), "")
    assert "passaggi" in r.errore


def test_limite_giornaliero():
    class Ar(dict):
        def video_dati(self, club, k):
            return self.get((club, k))

        def set_video_dati(self, club, k, v):
            self[(club, k)] = v
    ar = Ar()
    assert AS.domande_oggi(ar, "c") == 0
    AS.conta_domanda(ar, "c")
    AS.conta_domanda(ar, "c")
    assert AS.domande_oggi(ar, "c") == 2 and AS.domande_oggi(ar, "altro") == 0
    assert AS.domande_oggi(None, "c") == 0


# ------------------------------------------------------------------ funzioni sui dati reali

@pytest.fixture(scope="module")
def dati():
    from basket.contesto import open_readonly
    ctx = open_readonly()
    if ctx.profile.empty or ctx.players.empty:
        pytest.skip("dati non disponibili")
    camp = ctx.profile["campionato_id"].value_counts().idxmax()
    return AS.Dati(ctx, camp)


def test_funzioni_sui_dati(dati):
    ctx, esito = dati.ctx, AS.Esito()
    sq = ctx.profile[ctx.profile["campionato_id"] == dati.camp].iloc[0]
    trovate = json.loads(dati.esegui("cerca", {"testo": sq["squadra"][:6]}, esito))
    assert int(sq["squadra_id"]) in [s["squadra_id"] for s in trovate["squadre"]]

    r = json.loads(dati.esegui("statistiche_squadre", {"voci": ["drtg", "punti_pg"], "ordina_per": "drtg",
                                                       "crescente": True, "n": 5}, esito))
    assert len(r["righe"]) == 5 and r["righe"][0]["drtg_posizione"] == 1      # difesa: più basso = 1°
    with pytest.raises(ValueError):
        dati.esegui("statistiche_squadre", {"voci": ["inventata"]}, esito)

    r = json.loads(dati.esegui("statistiche_giocatori", {"voci": ["punti_pg"], "squadra_id": int(sq["squadra_id"])}, esito))
    assert r["righe"] and "punti_pg" in r["media_giocatori_di_rotazione"]

    r = json.loads(dati.esegui("partite", {"squadra_id": int(sq["squadra_id"]), "voci": ["punti", "margine", "t3_pct"],
                                           "ultime": 3}, esito))
    assert r["partite"] <= 3 and all("-" in x["risultato"] for x in r["righe"])
    gid = ctx.players[ctx.players["squadra_id"] == sq["squadra_id"]].sort_values("minuti").iloc[-1]["giocatore_id"]
    r = json.loads(dati.esegui("partite", {"giocatore_id": str(gid), "voci": ["punti", "minuti"]}, esito))
    assert r["partite"] >= 1
    assert len(esito.dati) == 4 and esito.dati[0][0] == "Statistiche delle squadre"


def test_giocatori_partite_di_qualunque_squadra(dati):
    """La rosa partita per partita (minuti nelle ultime N) si legge per ogni squadra, non solo la prossima avversaria."""
    ctx, esito = dati.ctx, AS.Esito()
    sq = ctx.profile[ctx.profile["campionato_id"] == dati.camp].iloc[3]
    sid = int(sq["squadra_id"])
    r = json.loads(dati.esegui("giocatori_partite", {"squadra_id": sid, "ultime": 5}, esito))
    bg = ctx.bg[(ctx.bg["squadra_id"] == sid) & (ctx.bg["minuti"].fillna(0) > 0)]
    gare = bg.drop_duplicates("partita_id").sort_values(["data", "partita_id"]).tail(5)["partita_id"]
    assert r["chi"] == sq["squadra"] and r["voce"] == "minuti" and r["partite_considerate"] == len(gare) <= 5
    assert [p["colonna"] for p in r["partite"]] == [k for k in r["righe"][0] if k[:2].isdigit()]
    attesi = float(bg[bg["partita_id"].isin(gare)]["minuti"].sum())
    assert sum(x["totale"] for x in r["righe"]) == pytest.approx(attesi, abs=0.5)
    assert sum(x["quota_pct"] for x in r["righe"]) == pytest.approx(100, abs=0.5)
    primo = r["righe"][0]
    assert primo["totale"] == max(x["totale"] for x in r["righe"])
    assert primo["differenza"] == pytest.approx(primo["media"] - primo["media_stagione"], abs=0.02)
    assert esito.dati[0][0] == f"Giocatori partita per partita · {sq['squadra']}"

    tutta = json.loads(dati.esegui("giocatori_partite", {"squadra_id": sid, "voce": "punti"}, esito))
    assert tutta["partite_considerate"] == tutta["partite_della_stagione"] and tutta["voce"] == "punti"
    with pytest.raises(ValueError):
        dati.esegui("giocatori_partite", {"squadra_id": sid, "voce": "inventata"}, esito)
    with pytest.raises(ValueError):
        dati.esegui("giocatori_partite", {"squadra_id": -5}, esito)


def test_rotazioni_come_nel_report(dati):
    """La tabella «Rotazioni» dello scouting: su tutta la stagione coincide con quella del report, e si può
    restringere alle ultime N partite di qualunque squadra."""
    ctx, esito = dati.ctx, AS.Esito()
    if ctx.stints.empty:
        pytest.skip("cronaca non disponibile")
    gi = ctx.rotazioni["giocatori"]
    sid = int(gi[gi["campionato_id"] == dati.camp]["squadra_id"].iloc[0])
    tutta = json.loads(dati.esegui("rotazioni", {"squadra_id": sid}, esito))
    rep = gi[gi["squadra_id"] == sid].sort_values("secondi", ascending=False).iloc[0]
    primo = tutta["righe"][0]
    assert primo["giocatore"] == ctx.nomi_giocatori.get(rep["giocatore_id"])
    assert primo["minuti_pg"] == pytest.approx(rep["minuti_pg"], abs=0.01)
    assert primo["quota_titolare"] == pytest.approx(rep["quota_titolare"], abs=0.01)
    assert len(tutta["quintetto_base"]) == 5 and tutta["primo_cambio_al_minuto"] > 0

    r = json.loads(dati.esegui("rotazioni", {"squadra_id": sid, "ultime": 5}, esito))
    assert 1 <= r["partite_analizzate"] <= 5
    assert r["partite_analizzate"] + len(r.get("partite_senza_quintetti_verificati", [])) <= 5
    for x in r["righe"][:5]:              # i minuti nei quarti tornano con i minuti a partita
        quarti = x["min_q1"] + x["min_q2"] + x["min_q3"] + x["min_q4"] + x.get("min_suppl", 0)
        assert quarti == pytest.approx(x["minuti_pg"] * x["partite_giocate"] / r["partite_analizzate"], abs=0.1)
    assert esito.dati[-1][0].startswith("Rotazioni · ")
    # una partita finita ai supplementari: quei minuti hanno la loro colonna e il conto torna lo stesso
    lunghe = ctx.stints[(ctx.stints["campionato_id"] == dati.camp) & (ctx.stints["fine"] > 2400)]
    if not lunghe.empty:
        t = json.loads(dati.esegui("rotazioni", {"squadra_id": int(lunghe["squadra_id"].iloc[0])}, AS.Esito()))
        assert any(x.get("min_suppl", 0) > 0 for x in t["righe"])
        for x in t["righe"][:5]:
            somma = x["min_q1"] + x["min_q2"] + x["min_q3"] + x["min_q4"] + x.get("min_suppl", 0)
            assert somma == pytest.approx(x["minuti_pg"] * x["partite_giocate"] / t["partite_analizzate"], abs=0.1)
    # la mappa «minuto per minuto» dello scouting arriva da sola, una per richiesta, senza passare dal modello
    assert "_mappa" not in r and r["mappa_minuto_per_minuto"]
    mappe = [g for g in esito.grafici if g["tipo"] == "rotazione_minuti"]
    assert len(mappe) == 2 and mappe[-1]["partite"] == r["partite_analizzate"]
    stagione = mappe[0]
    assert all(len(v) == 40 and all(0 <= x <= 100 for x in v) for v in stagione["valori"])
    g = ctx.rotazioni["griglia"]
    g = g[(g["squadra_id"] == sid)]
    gio = gi[(gi["squadra_id"] == sid) & (gi["minuti_pg"] * gi["partite_giocate"] >= 20)]
    gio = gio.sort_values("secondi", ascending=False).iloc[0]
    quota = g[(g["giocatore_id"] == gio["giocatore_id"]) & (g["minuto"] == 0)]["quota"]
    assert stagione["giocatori"][0] == ctx.nomi_giocatori.get(gio["giocatore_id"])
    assert stagione["valori"][0][0] == pytest.approx(float(quota.iloc[0]) if len(quota) else 0, abs=0.06)


def test_report_e_pagine_dicono_la_squadra(dati):
    """Senza squadra_id il risultato avvisa che si usa la prossima avversaria, così il modello può correggersi."""
    ctx = dati.ctx
    sq = ctx.profile[ctx.profile["campionato_id"] == dati.camp]
    altra = int(sq["squadra_id"].iloc[2])
    r, az = dati.apri_pagina("scouting")
    assert "attenzione" in r and "squadra" not in az
    r, az = dati.apri_pagina("scouting", squadra_id=altra)
    assert "attenzione" not in r and az["squadra_id"] == altra and r["squadra"] == az["squadra"]
    assert "attenzione" not in dati.apri_pagina("video")[0]
    r, az = dati.report_pdf("scouting", squadra_id=altra)
    assert "attenzione" not in r and az["squadra_id"] == altra and "attenzione" not in az


def test_istruzioni_sulle_altre_squadre():
    s = AS.sistema("x")
    assert "giocatori_partite" in s and "non passare alla prossima avversaria" in s
    assert "«rotazioni»" in s and "passa sempre lo squadra_id" in s
    rep = next(t for t in AS.strumenti() if t["name"] == "report_pdf")
    assert "solo quando" in rep["description"]


def test_pagine_report_e_sedute(dati):
    ctx = dati.ctx
    mia = next(int(s) for s in ctx.profile[ctx.profile["campionato_id"] == dati.camp]["squadra_id"]
               if ctx.next_game(int(s)))
    d, esito = AS.Dati(ctx, dati.camp, mia=mia), AS.Esito()
    # pagina con la squadra già impostata; pagina inesistente → errore per il modello
    json.loads(d.esegui("apri_pagina", {"pagina": "scouting", "squadra_id": mia}, esito))
    assert esito.azioni[-1] == {"tipo": "pagina", "pagina": "scouting", "titolo": "Scouting",
                                "etichetta": "Apri «Scouting»", "squadra_id": mia,
                                "squadra": ctx.profile.set_index("squadra_id").loc[mia, "squadra"]}
    with pytest.raises(ValueError):
        d.esegui("apri_pagina", {"pagina": "inventata"}, esito)
    d.esegui("apri_pagina", {"pagina": "tagging_offline"}, esito)
    assert esito.azioni[-1]["url"].startswith("https://assistscouting.com/")
    # report: senza squadra la prossima avversaria
    r = json.loads(d.esegui("report_pdf", {"tipo": "scouting"}, esito))
    assert esito.azioni[-1]["squadra_id"] == d.prossima()["squadra_id"] != mia and r["partita"]
    # esercizi e seduta nel formato della piattaforma
    es = json.loads(d.esegui("cerca_esercizi", {"fase": "riscaldamento"}, esito))["esercizi"]
    assert es and all(e["fase"] == "riscaldamento" for e in es)
    r = json.loads(d.esegui("crea_seduta", {"giorno": "2026-12-04", "inizio": "17:30", "durata": 90, "blocchi": [
        {"esercizio_id": es[0]["id"], "minuti": 15}, {"nome": "Tiro dopo blocco", "fase": "tecnica", "minuti": 25},
        {"nome": "5 contro 5", "fase": "collettivo", "minuti": 30}]}, esito))
    assert r["somma_minuti_blocchi"] == 70 and "70 minuti su 90" in r["attenzione"]
    assert [b["orario"] for b in r["blocchi"]] == ["17:30–17:45", "17:45–18:10", "18:10–18:40"]
    prog = esito.azioni[-1]["programma"]
    assert prog["squadra_id"] == mia and len(prog["sedute"]) == 1
    assert prog["sedute"][0]["blocchi"][0]["esercizio"] == es[0]["id"]          # dalla libreria
    assert prog["sedute"][0]["blocchi"][1]["esercizio"] == ""                   # scritto dallo staff
    from basket.report_allenamento import build_programma
    assert build_programma(ctx, mia, prog)[:4] == b"%PDF"
    n = len(esito.azioni)
    r = json.loads(d.esegui("crea_seduta", {"durata": 90, "dai_numeri": True}, esito))
    assert len(esito.azioni) == n and esito.azioni[-1]["tipo"] == "programma"     # sostituisce la prima
    assert r["somma_minuti_blocchi"] == 90 and all(b["dalla_libreria"] for b in r["blocchi"])
    with pytest.raises(ValueError):
        AS.Dati(ctx, dati.camp).esegui("crea_seduta", {"dai_numeri": True}, esito)     # senza squadra


def test_insieme(dati):
    ctx = dati.ctx
    if getattr(ctx, "stints", None) is None or ctx.stints.empty:
        pytest.skip("cronaca non disponibile")
    sid = int(ctx.stints["squadra_id"].value_counts().index[0])
    ids = ctx.players[ctx.players["squadra_id"] == sid].sort_values("minuti_pg")["giocatore_id"].tail(3).tolist()
    esito = AS.Esito()
    r = json.loads(dati.esegui("insieme", {"squadra_id": sid, "giocatori_ids": ids}, esito))
    df = esito.dati[-1][1]
    assert len(r["righe"]) == 8 and esito.dati[-1][0].startswith("In campo insieme")
    assert " e " in r["righe"][0]["combinazione"] and "fuori" in r["righe"][-1]["combinazione"]
    # le combinazioni coprono tutti i minuti della squadra con la cronaca
    st = ctx.stints[ctx.stints["squadra_id"] == sid]
    assert abs(df["minuti"].sum() - st["secondi"].sum() / 60) < 0.01
    assert abs(df["plus_minus"].sum() - (st["punti_fatti"].sum() - st["punti_subiti"].sum())) < 0.01
    with pytest.raises(ValueError):
        dati.esegui("insieme", {"squadra_id": sid, "giocatori_ids": ["inventato"]}, esito)


def test_parametri_per_modello():
    p = AS.parametri("claude-haiku-5-5", "low")
    assert p == {"model": "claude-haiku-5-5", "output_config": {"effort": "low"}}     # niente fallback su Haiku
    p = AS.parametri("claude-sonnet-5-5", "medium")
    assert p["fallbacks"] == "default" and p["betas"] == ["server-side-fallback-2026-07-01"]
    # schemi rigidi: niente vincoli che la modalità strict non accetta
    testo = json.dumps(AS.strumenti())
    assert "minItems" not in testo and "maxItems" not in testo
    stretti = [t for t in AS.strumenti() if t.get("strict")]
    assert {t["name"] for t in stretti} == AS.FUNZIONI_STRETTE

    def facoltativi(sc):                    # l'API rifiuta troppi argomenti facoltativi tra le strict
        n = 0
        if sc.get("type") == "object":
            n += sum(k not in sc.get("required", []) for k in sc.get("properties", {}))
            n += sum(facoltativi(v) for v in sc.get("properties", {}).values())
        elif sc.get("type") == "array":
            n += facoltativi(sc.get("items", {}))
        return n
    assert sum(facoltativi(t["input_schema"]) for t in stretti) <= 20


def test_riserva(monkeypatch):
    class Doppio(_Client):
        def _create(self, **k):
            self.chiamate.append(k)
            if k["model"] == "economico":
                return NS(stop_reason="refusal", content=[])
            return NS(stop_reason="end_turn", content=[_blocco("text", text="Risposta.")])
    monkeypatch.setattr(AS, "MODELLO", "economico")
    monkeypatch.setattr(AS, "RISERVA", "accurato")
    c, passi = Doppio(), []
    r = AS.rispondi(c, [], "?", _Dati(), "", avanzamento=passi.append)
    assert r.testo == "Risposta." and not r.errore
    assert [k["model"] for k in c.chiamate] == ["economico", "accurato"] and "accurato" in passi[-1]
    monkeypatch.setattr(AS, "RISERVA", "")
    assert AS.rispondi(Doppio(), [], "?", _Dati(), "").errore                  # senza riserva resta l'errore


def test_link_finti():
    class D(AS.Dati):
        def __init__(self):
            super().__init__(ctx=None)

        def apri_pagina(self, pagina, etichetta=None, **k):
            return {"ok": True}, {"tipo": "pagina", "pagina": pagina, "etichetta": etichetta}
    esito = AS.Esito()
    t = AS.link_finti("Vai qui: [Apri la Lavagna sul video](apri_pagina:video). Poi [x](cosa:strana) e "
                      "[sito](https://assistscouting.com).", D(), esito)
    assert t == "Vai qui: Apri la Lavagna sul video. Poi x e [sito](https://assistscouting.com)."
    assert [a["pagina"] for a in esito.azioni] == ["video"]


def test_prepara_chiave(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not AS.prepara_chiave(None) and not AS.attivo()
    # spazi, a capo e virgolette in più vengono tolti
    monkeypatch.setenv("ANTHROPIC_API_KEY", ' "sk-ant-prova"\n')
    assert AS.prepara_chiave(None) and AS.os.environ["ANTHROPIC_API_KEY"] == "sk-ant-prova"
    # dai secrets: in cima o in una sezione
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert AS.prepara_chiave({"anthropic": {"api_key": "sk-ant-sezione"}})
    assert AS.os.environ["ANTHROPIC_API_KEY"] == "sk-ant-sezione"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert AS.prepara_chiave({"utenti": {"x": "y"}, "ANTHROPIC_API_KEY": "sk-ant-cima"})
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    # solo nomi, mai valori
    monkeypatch.setenv("ANTROPIC_KEY", "segreto")
    nomi = AS.nomi_simili({"claude": {"key": "segreto2"}})
    assert any("ANTROPIC_KEY" in n for n in nomi) and any("[claude]" in n for n in nomi)
    assert not any("segreto" in n for n in nomi)


def test_scarica_i_dati_in_excel():
    pytest.importorskip("streamlit")
    import io
    import pandas as pd
    from openpyxl import load_workbook
    from dashboard import assistente_ui as UI
    tab = pd.DataFrame({"squadra_id": [1, 2], "squadra": ["Virtus", "Livorno"], "punti": [80.0, 77.456]})
    barre = AS.grafico_valido({"tipo": "barre", "titolo": "Punti: per squadra?", "categorie": ["Virtus", "Livorno"],
                               "asse_x": "Squadra", "serie": [{"nome": "punti", "valori": [80, 77.5]},
                                                               {"nome": "punti", "valori": [70, 71]}]})
    disp = AS.grafico_valido({"tipo": "dispersione", "titolo": "Punti: per squadra?", "categorie": ["Virtus"],
                              "asse_x": "Attacco", "asse_y": "Difesa",
                              "serie": [{"nome": "", "valori": [99], "valori_x": [110]}]})
    wb = load_workbook(io.BytesIO(UI.excel([("Statistiche [squadre]", tab)], [barre, disp], "Punti delle squadre")))
    assert wb.sheetnames == ["Statistiche squadre", "Grafico · Punti per squadra", "Grafico · Punti per squadra (2)"]
    s = wb["Statistiche squadre"]
    assert s["A1"].value == "Statistiche [squadre]" and s["A2"].value == "Domanda: Punti delle squadre"
    assert [c.value for c in s[4]] == ["Squadra", "Punti"] and s["B6"].value == 77.5
    g = wb["Grafico · Punti per squadra"]
    assert [c.value for c in g[4]] == ["Squadra", "punti", "punti (2)"] and g["B5"].value == 80
    d = wb["Grafico · Punti per squadra (2)"]
    assert [c.value for c in d[4]] == ["Etichetta", "Attacco", "Difesa"] and d["C5"].value == 99
