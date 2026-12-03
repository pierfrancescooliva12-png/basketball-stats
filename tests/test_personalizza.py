"""Report personalizzati dallo staff: sezioni tolte e spostate, note, sezioni aggiunte."""

from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import KeepInFrame, PageBreak, Paragraph

from basket import pdf_stile as ST
from basket import personalizza as PZ

S = {"h2": ParagraphStyle("h2"), "body": ParagraphStyle("body"), "small": ParagraphStyle("small")}
W = 500


def _testi(el) -> list[str]:
    out = []
    for x in el:
        if isinstance(x, ST.Capitolo):
            out.append(f"#{x.n} {x.titolo}")
        elif isinstance(x, Paragraph):
            out.append(x.text)
        elif isinstance(x, KeepInFrame):
            out += _testi(x._content)
        elif isinstance(x, PageBreak):
            out.append("---")
        elif hasattr(x, "_cellvalues"):                 # riquadro della nota
            out += [p.text for p in x._cellvalues[0][0] if isinstance(p, Paragraph)]
    return out


def _report():
    p = lambda t, s="body": Paragraph(t, S[s])          # noqa: E731
    return [p("Testata"), ST.Sommario(W, ["Giocatori", "Numeri"]),
            KeepInFrame(W, 600, [p("prima pagina")]),
            PageBreak(), ST.Capitolo(W, 1, "Giocatori"), p("schede"),
            PageBreak(), ST.Capitolo(W, 2, "Numeri"), p("intro numeri"),
            p("Tiro · per zona", "h2"), p("tabella tiro"),
            p("Falli", "h2"), p("tabella falli")]


def test_senza_scelte_il_report_resta_uguale_e_le_sezioni_sono_registrate():
    opz = {}
    el = PZ.applica(_report(), opz, S, W)
    assert _testi(el) == _testi(_report())
    assert [(s["id"], s["livello"], s["padre"]) for s in opz["_sezioni"]] == [
        ("giocatori", 1, ""), ("numeri", 1, ""), ("tiro", 2, "numeri"), ("falli", 2, "numeri")]
    assert PZ.applica(_report(), None, S, W) is not None


def test_togliere_spostare_annotare_e_aggiungere():
    opz = {"escluse": ["giocatori", "falli"], "ordine": ["numeri"],
           "note": {"tiro": "Guardare gli angoli"}, "nota_iniziale": "Riunione alle 18",
           "aggiunte": [{"titolo": "Il nostro piano", "testo": "Testo & altro", "dopo": "tiro"},
                        {"titolo": "Promemoria", "testo": "Pullman", "dopo": "fine"},
                        {"titolo": "Subito", "testo": "In prima pagina", "dopo": "inizio"}]}
    t = _testi(PZ.applica(_report(), opz, S, W))
    assert "schede" not in t and "tabella falli" not in t          # tolte, con il loro contenuto
    assert "#1 Numeri" in t                                         # capitoli rinumerati
    assert t.index("Riunione alle 18") < t.index("prima pagina")    # nota iniziale in prima pagina
    assert t.index("tabella tiro") < t.index("Guardare gli angoli") < t.index("Il nostro piano")
    assert "Testo &amp; altro" in t                                 # testo dello staff al sicuro
    assert t[-1] == "Pullman" and t.index("In prima pagina") < t.index("#1 Numeri")
    assert t.count("---") == 1                                      # nessuna pagina vuota


def test_ordine_dei_capitoli_e_sommario():
    el = PZ.applica(_report(), {"ordine": ["numeri", "giocatori"]}, S, W)
    t = _testi(el)
    assert t.index("#1 Numeri") < t.index("#2 Giocatori")
    assert next(x for x in el if isinstance(x, ST.Sommario)).capitoli == ["Numeri", "Giocatori"]


def test_id_stabili_tra_squadre():
    assert PZ.slug("Giocatori chiave di SAE Scientifica · quando restano sotto") == "giocatori-chiave-di-sae"
    assert PZ.slug("Quintetti migliori e peggiori · almeno 25 minuti") == PZ.slug("Quintetti migliori e peggiori · almeno 9 minuti")
    assert PZ.slug("Priorità di lavoro") == "priorita-di-lavoro"


class _Archivio:
    def __init__(self):
        self.d = {}

    def video_dati(self, club, k):
        return self.d.get((club, k))

    def set_video_dati(self, club, k, v):
        self.d[(club, k)] = v


def test_scelte_salvate_modello_e_bozza():
    ar = _Archivio()
    PZ.salva_modello(ar, "c", "prepartita", {"escluse": ["falli"], "note": {"x": "solo bozza"}, "_sezioni": [1]})
    assert ar.d[("c", "report:modello:prepartita")] == {"escluse": ["falli"]}
    assert PZ.salvate(ar, "c", "prepartita", 7) == {"escluse": ["falli"]}
    PZ.salva_bozza(ar, "c", "prepartita", 7, {"note": {"tiro": "ok"}, "escluse": ["giocatori"]})
    assert PZ.salvate(ar, "c", "prepartita", 7) == {"escluse": ["giocatori"], "note": {"tiro": "ok"}}
    assert PZ.salvate(ar, "c", "prepartita", 8) == {"escluse": ["falli"]}      # altra avversaria: il modello
    assert PZ.salvate(None, "c", "prepartita", 7) == {}
