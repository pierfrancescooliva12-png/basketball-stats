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
    assert nomi == ["cerca", "statistiche_squadre", "statistiche_giocatori", "partite", "tiri_per_zona",
                    "quintetti", "situazioni_video", "grafico"]
    s = AS.sistema("Stagione: 2025-26.")
    assert "Stagione: 2025-26." in s and "niente giudizi qualitativi" in s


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
