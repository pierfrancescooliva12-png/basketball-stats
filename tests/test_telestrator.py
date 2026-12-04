"""Lavagna sul video: il banco di tagging di ASSIST offline nella piattaforma. Il video resta sul dispositivo;
alla piattaforma tornano solo le azioni taggate (mai il video), le etichette del club e i giochi creati dalle
posizioni sul fotogramma."""

import re
from pathlib import Path

HTML = Path(__file__).resolve().parent.parent / "dashboard" / "telestrator" / "index.html"


def test_il_video_non_lascia_il_dispositivo():
    s = HTML.read_text()
    assert "URL.createObjectURL" in s and "URL.revokeObjectURL" in s
    # nessun invio in rete né archiviazione nel browser
    for vietato in ("fetch(", "XMLHttpRequest", "sendBeacon", "localStorage", "indexedDB", "FormData",
                    "toDataURL", "toBlob"):
        assert vietato not in s, vietato
    # un solo punto da cui un valore torna a Streamlit: azioni taggate, etichette, giochi
    assert s.count("streamlit:setComponentValue") == 1
    assert re.search(r"function invia\(valore\) \{\s*if \(IN_APP\) window\.parent\.postMessage\("
                     r"\{ isStreamlitMessage: true, type: \"streamlit:setComponentValue\"", s)
    azioni = re.findall(r"invia\(\{ azione: \"(\w+)\"", s)
    assert sorted(azioni) == ["etichette", "gioco", "tasti", "video"], azioni
    # dei fotogrammi non si legge niente: nessuna immagine esce dal lettore
    assert "drawImage(video" not in s and "getImageData" not in s
    esterni = set(re.findall(r"https?://([\w.-]+)", s))
    assert not esterni, esterni                     # neanche i caratteri: sono in static/fonts
    caratteri = (HTML.parent.parent.parent / "static" / "fonts" / "fonts.css").read_text()
    for nome in ("Inter", "JetBrains Mono", "Barlow Condensed"):
        assert f"font-family: '{nome}'" in caratteri, nome


def test_strumenti_disponibili():
    s = HTML.read_text()
    for t in ("penna", "percorso", "freccia", "passaggio", "blocco", "linea", "cerchio", "riflettore", "area",
              "testo", "gomma", "mano"):
        assert f'data-t="{t}"' in s, t
    # lo stesso banco di ASSIST offline: video, lato e quarto, tasti, scheda dell'azione, schede a destra
    offline = (HTML.parent.parent.parent / "sito" / "tagging" / "index.html").read_text()
    for id_ in ("video", "play", "indietro", "avanti", "velocita", "latoA", "latoD", "quarti", "tasti", "attesa",
                "annulla", "cGioc", "cAssist", "cDif", "cCron", "cTempo", "cNota", "campetto", "esiti",
                "tAzioni", "tMatrice", "tMappa", "tGioc", "tEsporta", "fLato", "fCat", "fQ", "tabAzioni", "mLato",
                "mPer", "tabMatrice", "pLato", "pGioc", "campoMappa", "tabZone", "tabGioc", "fmtXml", "fmtCsv",
                "scarica", "copia", "testoEsporta", "catEdit", "rosEdit", "avvEdit", "salvaCat"):
        assert f'id="{id_}"' in s and f'id="{id_}"' in offline, id_
    for testo in ("Tipo di gioco", "Esito: chiude l'azione", "Tasti rapidi"):
        assert testo in s and testo in offline, testo
    # in più, solo nella piattaforma: disegno, zoom, clip, gioco dal video
    for id_ in ("disegna", "strumenti", "annulla-d", "ripeti", "pulisci", "tieni", "zoomPiu", "zoomMeno",
                "zoomRiporta", "schermo", "scorri", "indietro1", "avanti1", "inizio-azione", "fine-azione", "seq",
                "c-prima", "c-dopo", "schEdit", "cSchema", "tara", "righe", "posiziona", "crea-gioco", "di-chi"):
        assert f'id="{id_}"' in s, id_
    # niente più lettura del cronometro né elenco della cronaca
    for vecchio in ("sincronizza", "ferma-sync", "palla-a-due", "lista", "qui", "tasti-tag", "dettagli"):
        assert f'id="{vecchio}"' not in s, vecchio
    # esiti e tasti uguali all'offline
    for k, nome in (("Q", "Canestro da 2"), ("W", "Canestro da 3"), ("E", "Tiro sbagliato"), ("R", "Palla persa"),
                    ("T", "Fallo con liberi"), ("Y", "Altro")):
        assert f'k: "{k}", id:' in s and nome in s and nome in offline, k


def test_maglie_per_il_componente(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest
    pytest.importorskip("streamlit")           # l'aggiornamento dati gira senza la dashboard

    from basket import config, db, update
    from basket.contesto import Contesto
    from dashboard import telestrator_ui as TU
    from tests.test_pbp import Client
    monkeypatch.setattr(config, "CRONACA_DIR", tmp_path / "cronaca")
    conn = db.connect(tmp_path / "t.sqlite")
    update.update_league(conn, Client(), "ita2", "x2627", {2})
    ctx = Contesto(conn, "x2627")
    pid = ctx.bg["partita_id"].iloc[0]
    # numeri di maglia dal tabellino: prima la squadra di riferimento, poi l'altra, per numero
    sid = int(ctx.bg[ctx.bg["partita_id"] == pid]["squadra_id"].iloc[0])
    m = TU.maglie(SimpleNamespace(ctx=ctx), pid, sid)
    assert m and {"n", "g", "sq", "rif"} <= set(m[0]) and m[0]["rif"]
    rif = [x["rif"] for x in m]
    assert rif == sorted(rif, reverse=True) and not all(rif)
    nostri = [int(x["n"]) for x in m if x["rif"] and x["n"]]
    assert nostri == sorted(nostri)
    assert TU.maglie(SimpleNamespace(ctx=ctx), None, sid) == []


def test_scheda_dell_azione():
    s = HTML.read_text()
    js = "\n".join(_funzione(s, n) for n in ("gsDaTempo", "zonaDi", "aggrega", "giocatori", "nomeGioc"))
    r = _node("""const durataP = (p) => p <= 4 ? 600 : 300, BX = 150, BY = 32, R3 = 135;
      const ESITI = [{ id: "2", pt: 2 }, { id: "3", pt: 3 }, { id: "x", pt: 0 }, { id: "p", pt: 0 }, { id: "f", pt: 0 }, { id: "o", pt: 0 }];
      const ES = (id) => ESITI.find((x) => x.id === id), eTiro = (t) => ["2", "3", "x"].includes(t.esito);
      const pt = (t) => (ES(t.esito) || { pt: 0 }).pt + (t.esito === "f" ? 1 : 0), esc = String;
      let maglie = [{ n: "7", g: "Rossi", rif: true }, { n: "7", g: "Bianchi", rif: false }, { n: "12", g: "Verdi", rif: true }];
      const conTabellino = () => maglie.length > 0;
      let etichette = { giocatori: { nostri: ["5", "9"], loro: ["4"] } };
      """ + js + """
      const a = aggrega([{ esito: "2" }, { esito: "3" }, { esito: "x" }, { esito: "p" }, { esito: "f" }]);
      const out = { tempi: [gsDaTempo(1, "7:42"), gsDaTempo(5, "5:00"), gsDaTempo(5, "6:00"), gsDaTempo(2, "boh"), gsDaTempo(null, "7:42")],
        zone: [zonaDi(150, 40), zonaDi(150, 90), zonaDi(10, 20), zonaDi(150, 200)], agg: a,
        nostri: giocatori(true).map((x) => x.v), loro: giocatori(false).map((x) => x.v), nome: nomeGioc("Rossi") };
      maglie = [];
      out.senza = giocatori(true).map((x) => x.v);
      console.log(JSON.stringify(out));""")
    assert r["tempi"] == [138, 0, None, None, None]            # 7:42 sul tabellone = 138 secondi giocati
    assert r["zone"] == [0, 1, 5, 7]
    assert r["agg"]["n"] == 5 and r["agg"]["punti"] == 6 and abs(r["agg"]["tiro"] - 2 / 3) < 1e-9
    # con il tabellino i giocatori sono divisi tra le due squadre; il valore salvato è il nome
    assert r["nostri"] == ["Rossi", "Verdi"] and r["loro"] == ["Bianchi"] and r["nome"] == "#7 Rossi"
    # senza tabellino (B Interregionale): i numeri scritti dallo staff
    assert r["senza"] == ["#5", "#9"]


def test_azioni_del_componente_nelle_statistiche():
    """Un'azione come la salva il componente (lato, esito, quarto senza tempo) entra in Situazioni segnalate."""
    import pandas as pd

    from basket import situazioni as SI
    ev = pd.DataFrame(columns=["partita_id", "periodo", "secondi", "squadra_id", "tipo", "n", "squadra_casa_id",
                               "squadra_ospite_id"])
    memoria = {"segnalazioni": [
        {"id": "a", "azione": "Isolamento", "schema": None, "t": 100.5, "fp": "g.mp4|1", "p": 2, "gs": None,
         "lato": "A", "esito": "3", "gioc": "Rossi", "zona": 7, "x": 150, "y": 180},
        {"id": "b", "azione": "Transizione", "schema": "Horns", "t": 130, "fp": "g.mp4|1", "p": 2, "gs": 138,
         "lato": "D", "esito": "p"}]}
    sit = SI.situazioni({"p1": memoria}, ev, 11, tutte=True)
    assert list(sit["attacco"]) == ["noi", "loro"] and list(sit["punti"]) == [3, 0]
    assert list(sit["fonte"]) == ["staff", "staff"] and sit["giocatore"].iloc[0] == "Rossi"
    assert sit["zona"].iloc[0] == "Frontale da 3"


def test_tempi_morti_dalla_cronaca():
    import pandas as pd

    from basket import tiri as T
    righe = [  # n, periodo, secondi (dall'inizio partita), tipo
        (0, 1, 10, "tiro2_fatto"), (1, 1, 30, "fallo"), (2, 1, 30, "tl_fatto"), (3, 1, 30, "tl_sbagliato"),
        (4, 1, 30, "cambio"), (5, 1, 60, "timeout"), (6, 1, 60, "cambio"), (7, 1, 60, "cambio"),
        (8, 1, 90, "cambio"), (9, 1, 90, "cambio"), (10, 1, 120, "persa"), (11, 1, 130, "persa"),
        (12, 1, 130, "recupero"), (13, 1, 200, "tiro3_fatto"), (14, 4, 2390, "tiro2_fatto"),
        (15, 4, 2395, "tiro2_fatto")]
    ev = pd.DataFrame(righe, columns=["n", "periodo", "secondi", "tipo"])
    m, fine = T.tempi_reali(ev)
    r = 1.25
    assert m[0] == r * 10
    assert m[1] == m[2] - 12 == r * 30                    # il primo libero dopo la pausa del fallo
    assert m[3] == r * 30 + 12 + 18
    assert m[5] == r * 60 + 12 + 36                       # il cambio a gioco già fermo non aggiunge nulla
    assert m[8] == r * 90 + 12 + 36 + 75                  # cambi allo stesso secondo: una sola fermata
    assert m[11] == r * 130 + 12 + 36 + 75 + 10 + 4      # palla persa a gioco fermo; il recupero no
    assert m[13] == r * 200 + 12 + 36 + 75 + 10 + 4
    assert fine[1] == r * 600 + 12 + 36 + 75 + 10 + 4
    # ultimi 2' dell'ultimo quarto: il cronometro si ferma dopo ogni canestro
    assert abs(m[15] - m[14] - (r * 5 + 8)) < 0.11


def test_video_dal_solo_salto_a_due():
    import pandas as pd

    from basket import tiri as T
    ev = pd.DataFrame([(0, 1, 100, "tiro2_fatto"), (1, 1, 300, "timeout"), (2, 2, 700, "tiro3_fatto"),
                       (3, 3, 1300, "tiro2_fatto")], columns=["n", "periodo", "secondi", "tipo"])
    _, fine = T.tempi_reali(ev)
    v = T.stime_video(ev, {1: 60})
    assert v[0] == 60 + 1.25 * 100 and fine[1] == 1.25 * 600 + 75
    assert v[2] == 60 + fine[1] + T.PAUSA_QUARTI + 1.25 * 100
    assert v[3] == v[2] - 1.25 * 100 + fine[2] + T.INTERVALLO + 1.25 * 100
    # l'inizio del 2° quarto segnato riscala il 1° sulla sua durata reale
    v2 = T.stime_video(ev, {1: 60, 2: 60 + 2 * fine[1] + T.PAUSA_QUARTI})
    assert v2[0] == 60 + 1.6 * 1.25 * 100           # rapporto limitato a 1,6
    assert T.stime_video(ev, {}) == {}


def test_tasti_a_due_livelli():
    """Mappa standard, nomi dei tasti e 2° livello (globale o diverso dentro una situazione)."""
    s = HTML.read_text()
    costanti = s[s.index("const SOTTO_STANDARD"):s.index("let tastiMappa")]
    js = "\n".join(_funzione(s, n) for n in ("nomeTasto", "sottoDi", "sottoDisponibili"))
    r = _node("""const ESITI = [{ k: "Q", id: "2", nome: "Canestro da 2" }, { k: "W", id: "3", nome: "Canestro da 3" },
        { k: "E", id: "x", nome: "Tiro sbagliato" }, { k: "R", id: "p", nome: "Palla persa" },
        { k: "T", id: "f", nome: "Fallo con liberi" }, { k: "Y", id: "o", nome: "Altro" }];
      const QUARTI = ["1", "2", "3", "4", "S"];
      """ + costanti + js + """
      let tastiMappa = mappaStandard(["Pick and roll", "Horns", "Transizione"]);
      const std = JSON.parse(JSON.stringify(tastiMappa));
      tastiMappa.tasti["1"].s = "Short roll";
      tastiMappa.dentro = { "Horns": { C: "Switch sul blocco" } };
      const nomi = [{ key: " " }, { key: "ArrowLeft" }, { key: "q" }, { key: "!", code: "Digit1" }, { key: "F5" },
                    { key: "Backspace" }, { key: "Tab" }, { key: "Dead", code: "KeyA" }].map(nomeTasto);
      console.log(JSON.stringify({ std, nomi, pr: sottoDi("C", "Pick and roll"), horns: sottoDi("C", "Horns"),
        uno: sottoDi("1", "Transizione"), esito: sottoDi("Q", null),
        disp: sottoDisponibili("Horns").map((x) => x.join(":")),
        senzaNumeri: (tastiMappa.numeri = false, sottoDisponibili(null).map((x) => x[0])) }));""")
    t = r["std"]["tasti"]
    assert [t[k]["v"] for k in ("1", "2", "3")] == ["Pick and roll", "Horns", "Transizione"] and "4" not in t
    assert {k: t[k]["v"] for k in "QWERTY"} == {"Q": "2", "W": "3", "E": "x", "R": "p", "T": "f", "Y": "o"}
    assert t["Spazio"] == {"f": "video", "v": "play"} and t["F5"] == {"f": "quarto", "v": "S"}
    assert t["C"] == {"f": "", "v": "", "s": "Cambio difensivo"} and r["std"]["numeri"] is True
    assert r["nomi"] == ["Spazio", "←", "Q", "1", "F5", "Canc", None, "A"]
    # il 2° livello: globale, diverso dentro una situazione, mai sui comandi
    assert r["pr"] == "Cambio difensivo" and r["horns"] == "Switch sul blocco" and r["esito"] == ""
    assert r["uno"] == "Short roll"
    # con i numeri per la maglia, i tasti 1-0 non segnano sotto-situazioni
    assert "1:Short roll" not in r["disp"] and "C:Switch sul blocco" in r["disp"]
    assert r["senzaNumeri"][0] == "1"


def test_mappa_dei_tasti_dal_componente():
    import pytest
    pytest.importorskip("streamlit")
    from types import SimpleNamespace

    from dashboard import telestrator_ui as TU
    m = TU.pulisci_tasti({"tasti": {
        "1": {"f": "sit", "v": "  Pick   and roll ", "s": "Short roll"},
        "C": {"f": "", "v": "", "s": "Cambio difensivo"},
        "Q": {"f": "esito", "v": "2", "s": "ignorato"},         # i comandi non hanno il 2° livello
        "W": {"f": "esito", "v": "99"},                         # esito che non esiste
        "Spazio": {"f": "video", "v": "play"}, "Ctrl": {"f": "video", "v": "play"},
        "2": {"f": "sit", "v": ""}, "3": "no"},
        "dentro": {"Pick and roll": {"C": "Switch", "Q": "no", "??": "no"}, "": {"C": "x"}},
        "numeri": False})
    assert m["tasti"] == {"1": {"f": "sit", "v": "Pick and roll", "s": "Short roll"}, "C": {"f": "", "v": "", "s": "Cambio difensivo"},
                          "Q": {"f": "esito", "v": "2"}, "Spazio": {"f": "video", "v": "play"}}
    assert m["dentro"] == {"Pick and roll": {"C": "Switch"}} and m["numeri"] is False
    assert TU.pulisci_tasti("no") is None and TU.pulisci_tasti({"tasti": []}) is None
    # ogni utente ha la sua mappa; il nome utente non compare nella chiave
    a = SimpleNamespace(utente={"username": "Coach.Rossi"}, autore="")
    b = SimpleNamespace(utente={"username": "coach.rossi "}, autore="")
    c = SimpleNamespace(utente={"username": "vice"}, autore="")
    assert TU.chiave_tasti(a) == TU.chiave_tasti(b) != TU.chiave_tasti(c)
    assert TU.chiave_tasti(a).startswith("tasti:") and "rossi" not in TU.chiave_tasti(a)


def _funzione(s: str, nome: str) -> str:
    """Testo di una funzione JavaScript del componente (dalla firma alla graffa che la chiude)."""
    i = s.index(f"function {nome}(")
    j = s.index("{", i)
    livello = 0
    for k in range(j, len(s)):
        livello += {"{": 1, "}": -1}.get(s[k], 0)
        if livello == 0:
            return s[i:k + 1]
    raise AssertionError(nome)


def _node(codice: str):
    import json
    import shutil
    import subprocess

    import pytest
    if not shutil.which("node"):
        pytest.skip("node non disponibile")
    out = subprocess.run(["node", "-e", codice], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_archivio_della_lavagna_sul_video(tmp_path):
    from basket.note import Archivio
    a = Archivio(f"sqlite:///{tmp_path / 'n.sqlite'}")
    assert a.video_dati("club", "etichette") is None
    a.set_video_dati("club", "etichette", ["Pick and roll centrale", "Horns 45"])
    memoria = {"segnalazioni": [{"id": "a1", "et": "Horns 45", "t": 1500.2, "fp": "gara.mp4|123", "p": 2, "gs": 168}],
               "video": {"gara.mp4|123": {"letture": {"1": [[0, 50], [30, 90]]}, "inizi": {"1": 49.7}}}}
    a.set_video_dati("club", "partita:p1", memoria)
    a.set_video_dati("club", "partita:p1", memoria)          # salvare di nuovo sostituisce
    assert a.video_dati("club", "etichette") == ["Pick and roll centrale", "Horns 45"]
    assert a.video_dati("club", "partita:p1") == memoria
    assert a.video_dati("altro", "partita:p1") is None       # un club non vede i dati di un altro


def test_dati_dal_componente():
    import pytest
    pytest.importorskip("streamlit")
    from types import SimpleNamespace

    from dashboard import telestrator_ui as TU
    assert TU.pulisci_etichette({"azioni": [" Pick and roll ", "Pick and roll", "", "x" * 50, 3],
                                 "schemi": ["Horns 45"]}) == {"azioni": ["Pick and roll", "x" * 30, "3"],
                                                              "schemi": ["Horns 45"]}
    # elenco salvato prima dei due livelli: sono tipi di azione
    assert TU.pulisci_etichette(["Horns 45"]) == {"azioni": ["Horns 45"], "schemi": []}
    assert TU.pulisci_etichette("non una lista") == {"azioni": [], "schemi": []}
    # durata di base delle clip: limitata a 1-60 secondi, scartata se incompleta
    assert TU.pulisci_etichette({"azioni": [], "clip": {"prima": 200, "dopo": "12"}})["clip"] == {"prima": 60, "dopo": 12}
    assert "clip" not in TU.pulisci_etichette({"clip": {"prima": "x", "dopo": 5}})
    # numeri di maglia dello staff (senza tabellino): solo cifre, senza doppioni
    assert TU.pulisci_etichette({"giocatori": {"nostri": ["#7", "7", "12", "abc", "1234"], "loro": "no"}})["giocatori"] \
        == {"nostri": ["7", "12"], "loro": []}

    salvati = {}
    a = SimpleNamespace(club="club", archivio=SimpleNamespace(set_video_dati=lambda c, k, d: salvati.update({k: d})))
    assert TU.salva_memoria(a, "p1", {"segnalazioni": [], "video": {}})
    assert not TU.salva_memoria(a, "p2", {"segnalazioni": "no"})
    assert not TU.salva_memoria(a, "p3", {"segnalazioni": [], "video": {"x": "y" * TU.MAX_DATI}})
    assert list(salvati) == ["partita:p1"]
