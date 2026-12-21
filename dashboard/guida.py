"""Guida della piattaforma: la pagina con le istruzioni delle parti meno intuitive e la demo guidata.

La demo guidata parte da sola la prima volta che un utente dello staff apre una pagina: illumina una
parte alla volta e spiega sotto come si usa. Si può rivedere quando si vuole con "? Guida della pagina"
(in basso a destra) o dalla pagina Guida. Delle pagine già viste si salva solo il nome, per utente.
"""

from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from basket import genere, lingua

from .stato import App
from .ui import esc, note_html, section, titolo_pagina

_guida = components.declare_component("guida_assist", path=str(Path(__file__).resolve().parent / "guida"))

# Passi della demo per pagina. Ogni passo: dove (bersagli in ordine di preferenza), titolo, testo.
# Bersagli: "nav", "filtri", "esperto", "pagina", "tip", "sez:<titolo sezione>", "btn:<testo pulsante>",
# "tab:<scheda>", "exp:<riquadro apribile>", "sel:<etichetta del campo>", "frame:<componente>[><testo dentro>]",
# "chiave:<chiave del contenitore Streamlit>".
# I passi di cui la pagina non mostra la parte (dati assenti, squadra non scelta) si saltano.
TOUR: dict[str, list[tuple[list[str], str, str]]] = {
    "home": [
        (["nav"], "Le aree della piattaforma",
         "In alto ci sono le aree: Avversaria, Mercato, La mia squadra, Video tagging, Campionato. Tocca un'area per "
         "vederne le pagine. In «Guida» trovi le istruzioni delle parti più complesse."),
        (["filtri"], "Stagione, campionato, squadra, giocatore",
         "Questi filtri valgono per tutte le pagine. L'indirizzo della pagina li conserva: se lo mandi a un collega, "
         "vede esattamente quello che vedi tu."),
        (["esperto"], "Essenziale o Esperto",
         "Spento: solo le voci essenziali, con i nomi per esteso. Acceso: tutte le colonne e le metriche avanzate."),
        (["btn:Scouting dell'avversaria"], "La settimana in un tocco",
         "La prossima avversaria è già pronta: scouting e report da portare in riunione."),
        (["btn:Prepara il PDF avversaria"], "Report da stampare",
         "Il report si prepara con un tocco e poi si scarica. Lo stesso PDF arriva anche per email prima di ogni partita."),
        (["sez:Aggiungi un riquadro"], "La Home la componi tu",
         "Da qui porti in Home i riquadri della tua squadra, della prossima avversaria e del campionato: restano "
         "in pagina anche ai prossimi accessi. La ✕ toglie un riquadro; «Personalizza la pagina» cambia l'ordine."),
        (["tip"], "Il pulsante «?»",
         "Accanto alle statistiche complesse c'è un «?»: spiega cosa misura il numero, come si calcola e come leggerlo."),
    ],
    "scouting": [
        (["sel:Avversaria", "sel:Squadra"], "Quale squadra",
         "La pagina si apre sulla vostra prossima avversaria. Da qui puoi sceglierne un'altra."),
        (["btn:Prepara il report PDF"], "Il report per la riunione tecnica",
         "PDF pronto da stampare. Subito sotto, in «Sintesi in 2 pagine e report su misura», trovi la sintesi e la "
         "scelta di sezioni e testi prima di scaricare."),
        (["chiave:rq_filtri"], "I filtri",
         "Ultime partite, casa o trasferta, vittorie o sconfitte: valgono per i numeri chiave e per tutti i "
         "riquadri della pagina. Restano sulla stagione solo quelli che lo dichiarano (calendario, note, obiettivi)."),
        (["sez:In 30 secondi"], "La squadra in 30 secondi",
         "Forma, punti di forza e deboli, chi segna: il quadro generale prima dei dettagli."),
        (["sez:La rotazione"], "La rotazione minuto per minuto",
         "Chi è in campo e quando: sulle partite dei filtri, sulle ultime 5 o su una partita sola."),
        (["sez:Aggiungi un riquadro"], "La pagina la componi tu",
         "Le altre analisi (chiavi della partita, quintetti, tiro, giochi dell'avversaria, note dello staff) si "
         "aggiungono da qui con un tocco e restano in pagina. La ✕ toglie un riquadro; «Personalizza la pagina» "
         "cambia l'ordine o riporta alla vista essenziale."),
    ],
    "lavagna_avv": [
        (["sel:Avversaria", "sel:Squadra"], "Quale squadra", "Scegli l'avversaria di cui disegnare i giochi."),
        (["frame:lavagna_assist>Nuovo", "frame:lavagna_assist"], "Un nuovo gioco",
         "«Nuovo», poi trascina il dito dal giocatore lungo il percorso. «+ Fase successiva» per la fase dopo, "
         "«Salva gioco» alla fine: il gioco entra nel PDF di scouting."),
    ],
    "anteprima": [
        (["sel:Casa"], "Quale partita", "Si apre sulla vostra prossima partita: puoi scegliere qualsiasi incrocio."),
        (["sez:Perché questa previsione"], "Probabilità, non certezze",
         "La probabilità di vittoria con la forbice e i fattori che la spiegano: campo, attacco, difesa, stagione "
         "precedente."),
        (["sez:Scenari"], "E se…",
         "Togli i giocatori assenti, indica la forma della squadra secondo lo staff o il campo neutro: la previsione "
         "si ricalcola subito."),
        (["sez:Four Factors incrociati"], "Il confronto che conta",
         "L'attacco di una squadra contro la difesa dell'altra, voce per voce."),
        (["sez:Chiave"], "La chiave della partita",
         "Per ogni squadra la leva che sposta di più la probabilità, con l'obiettivo da raggiungere."),
    ],
    "proiezione": [
        (["pagina"], "Dove può arrivare ogni squadra",
         "Il resto della stagione simulato 5.000 volte con la forza stimata di ogni squadra: vittorie attese, "
         "posizione media e probabilità di finire in ogni zona della classifica."),
        (["sez:Forza stimata delle squadre"], "La forza di ogni squadra",
         "Punti per 100 possessi rispetto a una squadra media, con la forbice: è il valore usato nelle simulazioni."),
    ],
    "mercato": [
        (["chiave:mk_filtri"], "I filtri della pagina",
         "Leghe, ruolo, età, altezza, minuti, partite e nazionalità valgono per tutta la pagina. Le leghe sono tutte "
         "quelle del vostro settore (maschile o femminile) presenti sulla piattaforma: lasciale vuote per cercare ovunque."),
        (["sez:Fabbisogni della squadra"], "Cosa manca alla squadra",
         "Le carenze della vostra squadra rispetto al campionato e, per ognuna, i giocatori più adatti con il perché: "
         "le voci del profilo con il valore e la posizione nel loro campionato."),
        (["sez:Ricerca giocatori"], "Cerca e confronta",
         "L'elenco dei giocatori con i filtri scelti. Scegline due o più e premi «Confronta i giocatori scelti», "
         "oppure aggiungili agli osservati."),
        (["sez:Giocatori simili"], "Giocatori simili",
         "Parti da un giocatore che conosci: ASSIST trova chi ha un profilo statistico vicino, in tutte le leghe."),
        (["sez:Aggiungi un riquadro"], "Altri riquadri",
         "Giovani da seguire, chi è cresciuto rispetto alla stagione scorsa e, per A2 e B Nazionale, come cambierebbero "
         "i numeri salendo di categoria."),
    ],
    "confronto": [
        (["chiave:mk_filtri"], "Scegli i giocatori",
         "Da due a cinque giocatori, anche di leghe o stagioni diverse: scrivi un nome per cercare."),
        (["sez:In sintesi"], "Il verdetto in parole",
         "Chi è migliore in cosa e per quale ruolo è più adatto ognuno."),
        (["sez:Profilo a sei dimensioni"], "Le ragnatele",
         "Il profilo in sei dimensioni e le statistiche avanzate, in percentili tra i giocatori dello stesso ruolo "
         "nella sua lega: più la forma è ampia, meglio rende."),
        (["sez:I numeri"], "I numeri affiancati",
         "A partita e per 40 minuti, con la colonna «Migliore». Con due giocatori c'è anche il PDF per il direttore "
         "sportivo."),
    ],
    "mia": [
        (["btn:Prepara il PDF completo"], "Tutta la squadra in un PDF",
         "Sintesi, aree da migliorare, obiettivi, giocatori e i giochi della lavagna in un documento pronto da stampare."),
        (["chiave:rq_filtri"], "I filtri",
         "Ultime partite, casa o trasferta, vittorie o sconfitte: valgono per i numeri chiave e per tutti i "
         "riquadri della pagina. Restano sulla stagione solo quelli che lo dichiarano (calendario, note, obiettivi)."),
        (["sez:Aree da migliorare"], "Dove migliorare",
         "Su cosa concentrarsi, in parole: le priorità di lavoro e quante vittorie in più vale raggiungere l'obiettivo."),
        (["exp:Modifica obiettivi", "sez:Obiettivi Four Factors"], "I vostri obiettivi",
         "Lo staff imposta gli obiettivi sui Four Factors: ogni partita si misura contro di essi."),
        (["sez:Aggiungi un riquadro"], "La pagina la componi tu",
         "Report post-partita, situazioni segnalate sul video, quintetti, tiro e le altre analisi si aggiungono da qui "
         "con un tocco e restano in pagina. La ✕ toglie un riquadro."),
    ],
    "sviluppo": [
        (["btn:Prepara il report sviluppo"], "Report da consegnare",
         "Un PDF per tutta la rosa, oppure uno per ogni giocatore dalla sua scheda o dalla sua figurina."),
        (["chiave:rq_filtri"], "I filtri",
         "Ultime partite, casa o trasferta, vittorie o sconfitte: i giocatori si ricalcolano sulle partite scelte, "
         "per vedere se stanno migliorando proprio dove ci lavorate. Il confronto resta con il ruolo nel campionato."),
        (["sez:Priorità di lavoro"], "Su cosa lavorare con ogni giocatore",
         "La prima area di miglioramento di ognuno, il valore di oggi, l'obiettivo e quanti punti a partita vale."),
        (["chiave:sv_giocatore"], "Il giocatore in primo piano",
         "Scegli il giocatore: la scheda e tutti i grafici qui sotto parlano di lui."),
        (["sez:Scheda del giocatore"], "Un giocatore alla volta",
         "Cosa fa bene, cosa fa male e le aree di miglioramento con l'obiettivo. Da qui scarichi il suo report PDF."),
        (["sez:Dove si distingue dal ruolo"], "Il giocatore in grafici",
         "Dove è sopra o sotto il suo ruolo, come segna, partita per partita e il confronto con i pari ruolo del "
         "campionato, con i giocatori più simili."),
        (["sez:Aggiungi un riquadro"], "La pagina la componi tu",
         "Costanza, vittorie e sconfitte, tutte le partite, tutte le schede, le prestazioni che spostano il risultato, "
         "tiro, falli e +/- si aggiungono da qui con un tocco e restano in pagina. La ✕ toglie un riquadro."),
    ],
    "allenamento": [
        (["tab:Prepara il programma"], "Dai numeri alla seduta",
         "La piattaforma propone aree di lavoro, esercizi e quintetti. Tu decidi e modifichi ogni campo."),
        (["sez:Cosa suggeriscono i numeri"], "Cosa suggeriscono i numeri",
         "Le aree su cui lavorare questa settimana, calcolate dalle partite della squadra."),
        (["sel:Come partire"], "Da dove partire", "Da una bozza proposta da ASSIST, da un modello o da zero."),
        (["sel:Giorni di allenamento"], "La settimana",
         "Giorni e durata delle sedute. L'intensità segue la distanza dalla partita: carico tre o più giorni prima, "
         "sviluppo due giorni prima, rifinitura il giorno prima."),
        (["tab:Programmi salvati"], "Programmi salvati", "I programmi del club, da riaprire, modificare e stampare."),
        (["tab:Libreria esercizi"], "Libreria esercizi", "Gli esercizi pronti e quelli creati dal vostro staff."),
    ],
    "live": [
        (["sel:Partita"], "In diretta o rivista",
         "Durante la partita i dati arrivano dalla cronaca della lega ogni 30 secondi. Senza partita in corso puoi "
         "rivedere una partita giocata, fermandola al minuto che vuoi."),
        (["sez:Suggerimenti per lo staff"], "Suggerimenti per la panchina",
         "Ordinati per urgenza: timeout sui parziali, giocatori carichi di falli, bonus, chi è caldo."),
        (["sez:Prossime partite"], "Quando si gioca",
         "La pagina conosce il calendario e si apre da sola 20 minuti prima della palla a due."),
    ],
    "lavagna": [
        (["frame:lavagna_assist>Nuovo", "frame:lavagna_assist"], "Disegnare un gioco",
         "«Nuovo», poi scegli lo strumento e trascina il dito dal giocatore lungo il percorso. «+ Fase successiva» "
         "per la fase dopo, «Salva gioco» alla fine."),
        (["frame:lavagna_assist>Sposta", "frame:lavagna_assist"], "Correggere senza cancellare",
         "Con «Sposta» trascini giocatori e linee: le linee restano attaccate al giocatore. Tieni premuto su una linea "
         "per curvarla, doppio tocco per aggiungere una piega, doppio tocco sul pallino per toglierla."),
        (["frame:lavagna_assist>Zona", "frame:lavagna_assist"], "Consegnato e zone",
         "«Consegnato» disegna l'handoff: la palla passa di mano al compagno. «Zona» evidenzia un'area con un "
         "triangolo, un rettangolo o un cerchio colorato, da spostare e modificare con «Sposta»."),
        (["frame:lavagna_assist>Difesa", "frame:lavagna_assist"], "La difesa",
         "Scegli una difesa (a uomo, zone, box-and-one o manuale): i difensori a mezzaluna si piazzano da soli a ogni "
         "fase. A uomo scegli come difendere il pick and roll. Con «Sposta» tocca un difensore e trascina il pallino per "
         "ruotarlo."),
        (["frame:lavagna_assist>Vista 3D", "frame:lavagna_assist"], "Vista 3D",
         "Rivedi il gioco animato da quattro telecamere: dall'alto, tribuna, dietro il canestro, occhi del portatore."),
        (["frame:lavagna_assist>Schemi pronti", "frame:lavagna_assist"], "Schemi pronti",
         "63 schemi in 12 categorie da caricare e adattare."),
        (["btn:Archivio degli schemi"], "Tutto in PDF", "L'archivio degli schemi pronti, da stampare."),
        (["sez:Playbook e condivisione"], "Playbook e altri allenatori",
         "Raccogli i giochi salvati in playbook e scaricali in PDF. Mandali a un altro utente ASSIST o col PDF: "
         "chi lo carica su ASSIST li riapre sulla lavagna e li modifica."),
    ],
    "video": [
        (["sel:Partita del video"], "La partita del video",
         "Scegli la partita: le azioni taggate si salvano con lei e i giocatori arrivano dal suo tabellino."),
        (["frame:telestrator_assist>Scegli il video", "frame:telestrator_assist"], "Carica il video",
         "Il video resta sul dispositivo: non viene caricato. Poi tipo di gioco (1–0), giocatore ed esito (Q W E R T Y), "
         "come in ASSIST offline; con «⌨ Tasti» scegli cosa fa ogni tasto, anche al 2° livello. Tutti i passi nella "
         "pagina Guida."),
    ],
    "partite": [
        (["sel:Partita"], "Quale partita", "Box score, statistiche avanzate e andamento di ogni partita giocata."),
        (["sez:Andamento della partita"], "Andamento", "Il punteggio minuto per minuto, con i break."),
        (["sez:Aggiungi un riquadro"], "Le altre analisi",
         "Momenti decisivi, mappa di tiro, quarto per quarto, punti attesi, quintetti e rotazioni si aggiungono da "
         "qui con un tocco e restano in pagina. La ✕ toglie un riquadro."),
    ],
}

# B Interregionale: scouting da template Excel e video senza la cronaca della Lega
TOUR["scouting_ir"] = [
    (["sel:Avversaria"], "L'avversaria", "Scegli la squadra da analizzare, o aggiungila con «＋ Aggiungi un'avversaria»."),
    (["btn:Template Excel"], "Il template",
     "Scaricalo e compila le medie a partita della squadra e dei giocatori (se le hai, anche quelle concesse e del "
     "campionato). Poi caricalo qui."),
    (["sez:Punti di forza"], "Punti di forza e punti deboli",
     "Dai numeri del template: tiro, palle perse, rimbalzi, liberi, confrontati con il riferimento indicato sopra."),
    (["sez:Giocatori chiave"], "I giocatori", "Chi è più coinvolto nei possessi e, per ognuno, cosa fa bene e cosa fa male."),
    (["btn:Report PDF"], "Il report", "Un PDF per la riunione tecnica, con le note dello staff."),
]
TOUR["video_ir"] = [
    (["sel:Avversaria del video"], "L'avversaria del video",
     "Scegli l'avversaria: le segnalazioni che fai sul video si salvano con lei."),
    (["frame:telestrator_assist>Scegli il video", "frame:telestrator_assist"], "Apri il video",
     "Il video resta sul dispositivo. Mentre guardi, tocca i tasti «Azione» e «Schema» nel momento della situazione; "
     "ferma il video per disegnare."),
]
NOMI = {"assistente": "Chiedi ad ASSIST", "scouting_ir": "Scouting avversarie", "video_ir": "Video tagging", "home": "Home", "scouting": "Scouting", "lavagna_avv": "Lavagna dell'avversaria", "anteprima": "Anteprima",
        "proiezione": "Proiezione della classifica", "mercato": "Mercato", "confronto": "Confronto giocatori",
        "mia": "La mia squadra",
        "sviluppo": "Sviluppo dei giocatori", "allenamento": "Programmi di allenamento", "live": "Live",
        "lavagna": "Lavagna dei giochi", "area": "Area squadra", "video": "Video tagging", "partite": "Partite"}


def da_mostrare(utente: dict, viste: set, chiave: str) -> bool:
    """La demo parte da sola per gli utenti dello staff dei club, alla prima apertura di ogni pagina."""
    staff = bool(utente.get("club")) and not utente.get("demo") and utente.get("ruolo") != "admin"
    return staff and chiave in TOUR and chiave not in viste


def _viste(a: App) -> set:
    k = "guida_viste"
    if k not in st.session_state:
        try:
            st.session_state[k] = set(a.archivio.guida_viste(a.autore))
        except Exception:  # noqa: BLE001  (archivio non raggiungibile: la demo si vede, niente di grave)
            st.session_state[k] = set()
    return st.session_state[k]


UI_EN = {"stagione": "Season", "esperto": "Expert", "salta": "Skip the guide", "di": "of", "indietro": "Back",
         "capito": "Got it", "avanti": "Next", "guida": "Page guide", "rivedi": "Replay this page's guided demo"}


def _bersaglio_en(b):
    """«sez:Titolo» → «sez:Title»: il bersaglio con il testo che la pagina mostra in inglese
    (anche un elenco di bersagli in ordine di preferenza)."""
    if isinstance(b, (list, tuple)):
        return [_bersaglio_en(x) for x in b]
    if not isinstance(b, str):
        return b
    tipo, _, v = b.partition(":")
    if tipo in ("sez", "btn", "tab", "exp", "sel") and v:
        return f"{tipo}:{lingua.traduci(v)}"
    return b


def tour(a: App, chiave: str):
    """Demo guidata della pagina (in automatico solo la prima volta) e pulsante per rivederla."""
    if chiave not in TOUR:
        return
    viste = _viste(a)
    passi = [{"b": b, "t": t, "x": x} for b, t, x in TOUR[chiave]]
    nome, ui = NOMI.get(chiave, "Guida"), {}
    if lingua.inglese():                 # testi e bersagli come li mostra la pagina in inglese
        passi = [{"b": _bersaglio_en(p["b"]), "t": genere.t(p["t"]), "x": genere.t(p["x"])} for p in passi]
        nome, ui = genere.t(nome), UI_EN
    valore = _guida(chiave=chiave, nome=nome, passi=passi, ui=ui,
                    auto=da_mostrare(a.utente, viste, chiave), key=f"guida_{chiave}", default=None)
    if isinstance(valore, dict) and valore.get("visto") == chiave and chiave not in viste:
        viste.add(chiave)
        try:
            a.archivio.segna_guida(a.autore, chiave)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ pagina Guida
# Istruzioni delle parti meno intuitive, area per area: a cosa serve e come si usa, passo per passo.
TAGGING = ("Tagging, esportazione e ASSIST offline",
           "I dettagli di ogni azione, le clip per i programmi di videoanalisi e il tagging senza rete.",
           ["Scheda dell'azione: dopo il tipo di gioco (1–0) si apre la scheda. Sotto-situazioni (2° livello dei tasti), "
            "giocatore (anche con il numero da tastiera), assist, difensore, schema, cronometro dei 24 (24-16, 15-8, 7-0), tempo di gioco, zona del tiro "
            "toccando la metà campo e una nota sono facoltativi; l'esito la chiude.",
            "Esito con la tastiera: Q canestro da 2, W canestro da 3, E tiro sbagliato, R palla persa, T fallo con "
            "liberi, Y altro. Esc annulla l'azione aperta; «Modifica» nell'elenco la riapre.",
            "Statistiche: in La mia squadra (e nello Scouting per l'avversaria) «Situazioni segnalate sul video» somma "
            "tutte le partite taggate: punti ogni 100 situazioni rispetto alla vostra media, canestri e tiri, palle "
            "perse, per tipo di azione, schema, zona del tiro, cronometro dei 24 o giocatore. «Tutte le situazioni per "
            "Excel» scarica la tabella completa.",
            "Clip per Sportscode, Nacsport o LongoMatch: nella lavagna, scheda «Esporta», scaricate «Sportscode XML». "
            "Nel programma importate il file XML insieme allo stesso video su cui avete taggato: ogni azione diventa "
            "una clip con tutti i dettagli. «CSV per Excel» dà una riga per azione.",
            "ASSIST offline, per taggare senza rete (palestra, pullman, trasferta): sotto la lavagna apri «ASSIST "
            "offline» e tocca «Apri ASSIST offline». La pagina si apre già attivata con la vostra utenza; installatela "
            "dal browser («Installa» su computer, «Aggiungi a schermata Home» su tablet e telefono) e da allora si "
            "apre anche senza rete.",
            "In ASSIST offline: caricate il video, scegliete il quarto (F1–F5), toccate il tipo di gioco (1–0), il "
            "numero del giocatore e l'esito (Q W E R T Y). Zona, difensore, assist, cronometro dei 24 e tempo di "
            "gioco si aggiungono nella scheda dell'azione: è la stessa scheda del Video tagging della piattaforma.",
            "Partita finita: in ASSIST offline, scheda «Esporta», scaricate il «Pacchetto per ASSIST» (e, se vi serve, "
            "l'XML per Sportscode). «Nuova partita» salva quella fatta nella scheda «Partite»; con «Tutte le partite "
            "salvate» matrice, mappa e giocatori sommano le partite anche offline.",
            "Tornati in rete: nel Video tagging scegliete la stessa partita, aprite «Importa i tag fatti con "
            "ASSIST offline» e caricate il pacchetto. I tag diventano azioni della partita ed entrano nelle "
            "statistiche; per rivederli sul video aprite lo stesso file.",
            "Attivazione: ASSIST offline resta attivo 30 giorni e si rinnova da solo ogni volta che aprite la "
            "piattaforma da quel dispositivo. Se l'utenza non è più attiva, alla scadenza lo strumento si blocca; i "
            "tag già fatti restano salvati sul dispositivo."])


GUIDA: list[tuple[str, str, list[str]]] = [
    ("Primi passi",
     "Come è fatta la piattaforma e gli strumenti che valgono ovunque.",
     ["In alto ci sono le aree (Avversaria, Mercato, La mia squadra, Video tagging, Campionato): tocca un'area per "
      "vederne le pagine.",
      "«Email», in alto a destra: lascia la tua email per ricevere da solo il report post-partita, appena arrivano "
      "i dati della vostra partita, e lo scouting della prossima avversaria, appena lei ha giocato. Si può "
      "cambiare o togliere quando vuoi.",
      "Stagione, campionato, squadra e giocatore valgono per tutte le pagine. L'indirizzo della pagina li conserva: "
      "mandalo a un collega e vedrà la stessa cosa.",
      "«Esperto» spento mostra solo le voci essenziali con i nomi per esteso; acceso, tutte le colonne e le metriche "
      "avanzate.",
      "Il «?» accanto a una statistica spiega cosa misura, come si calcola e come leggerla. «? Cosa significano le "
      "colonne» fa lo stesso per una tabella intera.",
      "I report PDF si preparano con un tocco e poi si scaricano; lo scouting della prossima avversaria arriva anche "
      "per email prima di ogni partita.",
      "«? Guida della pagina», in basso a destra, ripete la demo guidata della pagina che stai guardando."]),
    ("Scouting dell'avversaria",
     "Il report completo sulla squadra da affrontare, pronto per la riunione tecnica.",
     ["La pagina si apre sulla vostra prossima avversaria; il campo «Avversaria» in alto permette di sceglierne "
      "un'altra.",
      "«Campione di partite»: tutte le partite, le ultime 5 o le ultime 3. Vale per KPI, «Dove spiccano», «Momenti "
      "della partita», «Quintetti», Four Factors, quarti e giocatori; medie e posizioni sono calcolate su tutte le "
      "squadre del campionato, ciascuna sulle sue ultime partite.",
      "«Dove spiccano»: le voci in cui la squadra è tra le prime o le ultime tre del campionato, con lo spaccato per "
      "quarto, nel clutch, per quintetto e per giocatore (chi produce il numero).",
      "«I giocatori: andamento, vittorie e sconfitte»: per ogni giocatore la media della stagione, delle sue ultime 5 "
      "e 3 partite e nelle vittorie e nelle sconfitte. La stessa tabella è nelle schede giocatori del PDF.",
      "Terminologia: Pace, Offensive/Defensive rating, eFG%, TOV%, OREB%, DREB%, FT rate; «Vittorie vs attese» è la "
      "differenza tra vittorie reali e attese (Pythagorean).",
      "«Chiavi per vincere»: le leve dei Four Factors con l'obiettivo da tenere e quanto vale in probabilità di "
      "vittoria. Sono le stesse del PDF.",
      "«Quintetti più usati», «+/- e On-Off», «Finali punto a punto» e «Chi serve chi» sono ricostruiti dalla cronaca "
      "di ogni partita: le partite con dati incompleti sono escluse.",
      "«Giochi dell'avversaria»: apri la lavagna, disegna i loro giochi e salvali. Finiscono nel PDF di scouting.",
      "«Situazioni segnalate sul video»: se lo staff ha guardato e segnato le loro partite nel Video tagging, "
      "qui vedi quanto rendono i loro tipi di azione e schemi (e cosa concede la loro difesa). La tabella del loro "
      "attacco entra nel report PDF e nell'email prima della partita.",
      "«Prepara il report PDF» per la stampa; con «Personalizza il report» scegli sezioni e testi direttamente sulla "
      "piattaforma prima di scaricarlo. La seconda pagina confronta tutte le partite con le ultime 5.",
      "«Note dello staff»: appunti privati del vostro club, visibili solo al vostro staff."]),
    ("Anteprima e scenari",
     "La probabilità di vittoria della partita e come cambia con le assenze.",
     ["La probabilità è sempre con la forbice: è una stima, non una certezza.",
      "«Perché questa previsione» mostra quanto pesano campo, attacco, difesa e stagione precedente.",
      "«Scenari: e se…»: scegli gli assenti di ciascuna squadra, la forma secondo lo staff o il campo neutro. La "
      "probabilità si ricalcola subito, senza toccare i dati della piattaforma.",
      "«Four Factors incrociati» mette l'attacco di una squadra contro la difesa dell'altra.",
      "La proiezione della classifica (in Previsioni) simula 5.000 volte le partite ancora da giocare: vittorie "
      "attese, posizione media e probabilità di finire in ogni zona della classifica."]),
    ("Mercato",
     "Per il direttore sportivo: cercare, confrontare, tenere d'occhio.",
     ["«Ricerca»: categoria, ruolo stimato, età, partite, minuti, usage ed efficienza. L'elenco cambia mentre scegli.",
      "«Confronto giocatori»: scegli due giocatori. Verdetto in parole, profilo in percentili per ruolo e numeri alla "
      "pari tra A2 e B Nazionale; «Confronto in PDF» è una pagina sola per il direttore sportivo.",
      "«Dalla B all'A2»: le statistiche che un giocatore di B Nazionale avrebbe, secondo i numeri, in A2.",
      "«Giocatori simili»: parti da un giocatore che conosci e trovi chi ha un profilo vicino.",
      "«☆ Aggiungi agli osservati» mette il giocatore in una lista del club, condivisa con lo staff."]),
    ("La mia squadra e Sviluppo dei giocatori",
     "Le priorità di lavoro della vostra squadra e dei singoli.",
     ["«Aree da migliorare»: su cosa concentrarsi, con le vittorie in più che vale raggiungere l'obiettivo.",
      "«Modifica obiettivi»: lo staff imposta gli obiettivi sui Four Factors; ogni partita si misura contro di essi.",
      "«Situazioni segnalate sul video»: per ogni tipo di azione e ogni schema segnato nel Video tagging, la "
      "cronaca dice come è finito il possesso (canestro, liberi, tiro sbagliato, palla persa). Si vedono situazioni, "
      "punti, punti ogni 100 situazioni rispetto alla media e canestri su tiri, con voi o gli avversari in attacco, per "
      "tipo di azione, per schema o per tutte e due. L'esito è quello scelto nella scheda dell'azione.",
      "«Report post-partita»: scegli la partita e scarica il PDF.",
      "In «Sviluppo dei giocatori» ogni giocatore ha cosa fa bene, cosa fa male e dove migliorare vale di più, con un "
      "PDF da consegnargli."]),
    ("Programmi di allenamento",
     "Dai numeri alla seduta, pronta da stampare.",
     ["«Prepara il programma»: in «Cosa suggeriscono i numeri» ASSIST propone aree di lavoro, esercizi e quintetti.",
      "«Come partire»: da una bozza proposta, da un modello o da zero.",
      "Scegli giorni, minuti per seduta, ora di inizio e aree di lavoro in ordine di importanza. L'intensità segue la "
      "distanza dalla partita: carico tre o più giorni prima, sviluppo due giorni prima, rifinitura il giorno prima.",
      "Ogni campo si modifica; poi «Cosa stampare» sceglie le parti da stampare.",
      "«Programmi salvati» e «Libreria esercizi» (anche quelli creati dal vostro staff) sono nelle altre schede."]),
    ("Live",
     "La partita in diretta, per la panchina.",
     ["«In diretta»: i dati arrivano dalla cronaca della lega ogni 30 secondi. Punteggio, probabilità di vittoria, "
      "parziali, falli e bonus, timeout rimasti.",
      "«Suggerimenti per lo staff» sono ordinati per urgenza: timeout sui parziali, giocatori carichi di falli, bonus, "
      "chi è caldo, gestione dei finali.",
      "Se la lega non ha ancora pubblicato la cronaca lo dice la pagina: i dati compaiono appena arrivano.",
      "«Rivedi una partita giocata»: scegli la partita e sposta il minuto, come se fosse in diretta."]),
    ("Lavagna dei giochi",
     "I vostri giochi, fase per fase, anche in 3D e nel PDF.",
     ["«Nuovo», poi scegli lo strumento (taglio, passaggio, consegnato, palleggio, blocco) e trascina il dito dal giocatore lungo "
      "il percorso.",
      "«+ Fase successiva» per la fase dopo; le note di ogni fase finiscono nel PDF. «Salva gioco» alla fine.",
      "«Difesa»: a uomo, zone (2-3, 3-2, 1-3-1, 1-2-2), box-and-one o manuale. Le X si piazzano da sole e seguono la "
      "palla; nella difesa a uomo scegli anche come difendere il pick and roll.",
      "«Vista 3D»: il gioco animato da quattro telecamere, con la velocità regolabile.",
      "«Schemi pronti»: 63 schemi in 12 categorie, da caricare e modificare. «Video» collega una clip dal dispositivo "
      "alle fasi del gioco.",
      "La stessa lavagna è in Avversaria › Lavagna dell'avversaria, per i loro giochi."]),
    ("Area squadra",
     "Il collegamento tra lo staff e i giocatori: una pagina personale per ogni giocatore e una per tutta la squadra.",
     ["«Link»: scegli la squadra o i giocatori e tocca «Crea i link». Per ognuno compare il messaggio pronto da copiare "
      "e mandare. Chi ha il link entra dal telefono senza nome utente e vede solo la sua pagina.",
      "La pagina di un giocatore ha il suo report individuale, la scheda di sviluppo e i materiali pubblicati per lui e "
      "per la squadra. La pagina della squadra ha solo i materiali per tutti.",
      "Il link si vede solo quando lo crei: se si perde, creane uno nuovo, e il precedente smette di funzionare. "
      "«Revoca i link» lo spegne subito. Nella tabella vedi fino a quando vale e quante volte è stato aperto.",
      "«Pubblica un materiale»: una nota, un video, un documento, lo scouting di un'avversaria, il report di una "
      "partita o i giochi della lavagna, per tutta la squadra o solo per alcuni giocatori.",
      "Il video resta dove lo tenete (YouTube non in elenco, Google Drive, Vimeo): si incolla l'indirizzo e, riga per "
      "riga, i momenti da guardare («12:05 Uscita dai blocchi»). Ogni momento apre il video in quel punto. «Momenti dal "
      "Video tagging» li prende dalle segnalazioni di una partita.",
      "Dalla scheda di un giocatore in «Sviluppo dei giocatori», «🔗 Link» crea direttamente il suo.",
      "«Anteprima» mostra la pagina come la vede il giocatore."]),
    ("Video tagging",
     "Il tagging della partita sul video, che resta sul dispositivo: lo stesso banco di lavoro di ASSIST offline.",
     ["Scegli la partita in «Partita del video», poi carica il file del video (su computer puoi trascinarlo).",
      "Scegli il quarto (tasti 1°–4° e Supp., o F1–F5) e il lato: Attacco (A) quando attaccate voi, Difesa (D) quando "
      "attaccano gli avversari.",
      "Nel momento dell'azione tocca il tipo di gioco (tasti 1–0): si apre la scheda dell'azione. Il giocatore si "
      "sceglie con il numero di maglia (anche da tastiera); i giocatori arrivano dal tabellino della partita, divisi tra "
      "le due squadre. Poi l'esito (Q W E R T Y) chiude l'azione e la salva con la partita.",
      "Dentro l'azione aperta i tasti con il 2° livello segnano le sotto-situazioni, anche più d'una (di base C cambio "
      "difensivo, G raddoppio, H aiuto e recupero, B blocco rifiutato, X extra pass, S seconda opportunità); premuto di "
      "nuovo il tasto la toglie. Un'altra situazione con l'azione aperta la salva senza esito, da completare dopo.",
      "«⌨ Tasti»: tocca un tasto sulla tastiera disegnata (o premilo) e scegli cosa fa da solo, il 1° livello "
      "(situazione, schema, esito, lato, quarto, comandi del video, clip) e cosa segna dentro un'azione aperta, il 2° "
      "livello. In «Avanzato» lo stesso tasto può segnare sotto-situazioni diverse in situazioni diverse (C: «Cambio» "
      "nel pick and roll, «Switch sul blocco» nell'Horns). La mappa è di ogni utente: si salva da sola e vale su tutti i "
      "suoi dispositivi; «Ripristina i tasti standard» torna a quella di base.",
      "Nella scheda, prima dell'esito, si aggiungono assist, difensore, schema, cronometro dei 24, tempo di gioco, zona "
      "del tiro e una nota. Esc annulla l'azione aperta.",
      "Tipi di gioco, schemi e durata di base delle clip si cambiano in «Categorie, schemi e giocatori dello staff» "
      "(valgono per tutto il club): i tipi di gioco vanno sui tasti 1–0 di chi non ha ancora personalizzato i suoi.",
      "Clip: «⏮ Inizio» (I) toccato prima del tipo di gioco fissa l'inizio dell'azione, «⏹ Fine» (F) la sua fine; "
      "senza, valgono i secondi di base. Le clip ritagliate hanno il segno ✂.",
      "A destra: «Azioni» è l'elenco (clic su una riga per rivedere la clip, «▶ In sequenza» per vederle tutte, "
      "«Modifica» e ✕); «Matrice» dà punti per azione per tipo di gioco, sotto-situazione, schema, zona, cronometro dei 24 "
      "o quarto; "
      "«Mappa tiri» e «Giocatori»; «Esporta» scarica l'XML per Sportscode e il CSV per Excel.",
      "«✏️ Disegna» ferma il video e apre gli strumenti (tagli, passaggi, blocchi, riflettore, zoom); i momenti "
      "disegnati si ritrovano sotto gli strumenti. In «Crea un gioco della lavagna dal video» tocchi campo e giocatori "
      "e il gioco si apre nella lavagna.",
      "Con la partita si salvano solo le azioni taggate, mai il video né i disegni."]),
    TAGGING,
    ("Partite",
     "Ogni partita giocata, oltre il box score.",
     ["«Andamento della partita»: il punteggio minuto per minuto, con i break.",
      "«Probabilità di vittoria e momenti decisivi»: come è cambiata la probabilità e quali azioni l'hanno spostata.",
      "«Mappa di tiro della partita» e, attivandola, la cronologia dei tiri con quarto, cronometro e punteggio."]),
]


# sezioni della guida che riguardano pagine solo dell'amministratore (le previsioni)
SOLO_ADMIN = {"Anteprima e scenari"}


def sezioni(admin: bool = False) -> list:
    """Le sezioni della guida per chi sta usando la piattaforma."""
    return GUIDA if admin else [x for x in GUIDA if x[0] not in SOLO_ADMIN]


def _sezioni_per(a: App) -> list:
    from .pagine import admin_vero
    return sezioni(admin_vero(a.utente))


GUIDA_IR: list[tuple[str, str, list[str]]] = [
    ("Scouting delle avversarie con Excel",
     "Per la B Interregionale le statistiche arrivano dallo staff, con il template di ASSIST.",
     ["In «Scouting avversarie» scegli l'avversaria o aggiungila con «＋ Aggiungi un'avversaria».",
      "«⬇ Template Excel da compilare»: nel foglio «Squadra» il nome e le medie a partita della squadra (colonna B); se le "
      "hai, quelle concesse agli avversari (colonna C, per la difesa) e le medie del campionato (colonna D).",
      "Nel foglio «Giocatori» una riga per giocatore con le medie a partita, minuti compresi. Decimali con la virgola o "
      "con il punto; le celle vuote non contano.",
      "Carica il file: ASSIST calcola tiro effettivo, palle perse per possesso, rimbalzi, liberi, ritmo e punti per 100 "
      "possessi, li confronta con il riferimento e scrive punti di forza e punti deboli della squadra e di ogni giocatore.",
      "Il riferimento è, in ordine: le medie del campionato scritte nel template; la media delle squadre già caricate dal "
      "club (da 4 in su); la media della Serie B Nazionale, la categoria superiore, da leggere con cautela.",
      "Ricaricando il file aggiornato i numeri si sostituiscono. «Note dello staff» e «⬇ Report PDF per la riunione "
      "tecnica» sono in fondo alla pagina, con la lavagna per i giochi dell'avversaria.",
      "I dati restano privati del club: non finiscono sul sito né in altre parti della piattaforma."]),
    ("Lavagna dei giochi",
     "I vostri giochi, fase per fase, anche in 3D e nel PDF.",
     ["«Nuovo», poi scegli lo strumento (taglio, passaggio, consegnato, palleggio, blocco) e trascina il dito dal giocatore lungo il "
      "percorso; «+ Fase successiva» per la fase dopo, «Salva gioco» alla fine.",
      "Con «Sposta» trascini giocatori e linee senza cancellarle; tieni premuto su una linea per curvarla, doppio tocco "
      "per aggiungere una piega. «Zona» evidenzia un'area con un triangolo, un rettangolo o un cerchio colorato.",
      "«Difesa» piazza i difensori a mezzaluna da soli (a uomo, zone, box-and-one o manuale); «Vista 3D» rivede il gioco animato; «Schemi "
      "pronti» ne propone 63 da adattare."]),
    ("Video tagging",
     "Il video della partita resta sul dispositivo.",
     ["Scegli l'avversaria del video e apri il file (su computer puoi trascinarlo).",
      "Come in ASSIST offline: quarto e lato, tipo di gioco (1–0), numero del giocatore ed esito (Q W E R T Y); con "
      "«⌨ Tasti» scegli tu cosa fa ogni tasto e le sotto-situazioni del 2° livello. I numeri "
      "di maglia delle due squadre si scrivono in «Categorie, schemi e giocatori dello staff». Le azioni si salvano con "
      "l'avversaria; a destra elenco, matrice, mappa dei tiri, giocatori ed esportazione.",
      "«✏️ Disegna» per disegnare sul fotogramma; in «Crea un gioco della lavagna dal video» tocchi campo e giocatori e il "
      "gioco si apre nella lavagna."]),
]


def pagina(a: App, sezioni=None):
    titolo_pagina("Guida", "come si usano le parti più complesse della piattaforma")
    note_html("Qui trovi le istruzioni delle parti meno intuitive, area per area. In ogni pagina, «? Guida della "
              "pagina» in basso a destra illumina una parte alla volta e spiega come si usa.")
    if st.button("Rivedi la demo guidata in tutte le pagine", key="guida_azzera",
                 help="La demo ripartirà da sola la prossima volta che apri ciascuna pagina"):
        try:
            a.archivio.azzera_guida(a.autore)
        except Exception:  # noqa: BLE001
            pass
        st.session_state["guida_viste"] = set()
        if da_mostrare(a.utente, set(), "home"):
            st.success("Fatto: la demo ripartirà aprendo ogni pagina.")
        else:
            st.info("La demo parte da sola solo con gli accessi dello staff dei club: qui usa «? Guida della pagina» "
                    "in basso a destra.")
    for titolo, desc, passi in (sezioni or _sezioni_per(a)):
        section(titolo, desc)
        st.markdown('<ol class="guida">' + "".join(f"<li>{esc(p)}</li>" for p in passi) + "</ol>",
                    unsafe_allow_html=True)
