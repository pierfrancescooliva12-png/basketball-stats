"""Nome breve di una squadra, uguale in piattaforma, report ed email.

Dal nome ufficiale si tolgono sponsor e parole generiche e resta la città o il nome del club:
"LTC Group Sangiorgese Basket" → "Sangiorgese", "Tecnoswitch Ruvo di Puglia" → "Ruvo di Puglia".
Prendere solo l'ultima parola darebbe "Basket".
"""

import re

GENERICI = {"basket", "pallacanestro", "basketball", "basquete", "knights", "bees", "sharks", "academy",
            "brianza"}
# nomi ufficiali in cui la regola non basta
FISSI = {"Virtus Roma GVM": "Virtus Roma",
         # coppe europee: il nome abbreviato ufficiale, dove la regola sbaglierebbe (o confonderebbe
         # due club della stessa città)
         "Hapoel TLV": "Hapoel Tel Aviv", "Real Madrid": "Real Madrid", "Bayern Munich": "Bayern",
         "Crvena Zvezda": "Crvena Zvezda", "Virtus Bologna": "Virtus Bologna", "Anadolu Efes": "Anadolu Efes",
         "LDLC ASVEL": "ASVEL", "Milan": "Olimpia Milano", "BOSNA": "Bosna", "Buducnost VOLI": "Buducnost",
         "Tofas Bursa": "Tofas", "U-BT Cluj": "Cluj", "Hapoel JLM": "Hapoel Jerusalem", "Le Mans Sarthe": "Le Mans",
         "Cedevita Olimp": "Cedevita Olimpija", "Maxima Roma": "Maxima Roma", "Riga Zelli": "Riga",
         "Turk Telekom": "Turk Telekom", "Cosea JL Bourg": "Bourg", "Reyer Venice": "Reyer Venezia",
         "Derthona": "Derthona Tortona",
         # ABA League: lo sponsor è in fondo al nome
         "Spartak Office Shoes": "Spartak", "Borac Mozzart": "Borac", "FMP MrBit": "FMP",
         "Igokea m:tel": "Igokea", "HKK Široki TT Kabeli": "Široki", "Partizan Mozzart Bet": "Partizan",
         "Budućnost VOLI": "Budućnost", "SC Derby": "SC Derby", "Mega Superbet": "Mega",
         "Cedevita Olimpija": "Cedevita Olimpija", "Crvena zvezda Meridianbet": "Crvena Zvezda",
         "Bosna BH Telecom": "Bosna", "Dubai Basketball": "Dubai",
         # NBB (Brasile)
         "CAIXA/Brasília Basquete": "Brasília", "Itatiaiuçu Cruzeiro Basquete": "Cruzeiro",
         "Minas Storm": "Minas", "Ceisc/União Corinthians": "União Corinthians",
         "Basquete Cearense": "Cearense", "Sesi Franca": "Franca"}
# la città è di due parole: "San Severo", "Reggio Calabria", "Piazza Armerina", "Napoli Est"
PRIMA = {"san", "santa", "sant'", "santo", "são", "reggio", "piazza", "porto", "castel", "borgo", "barrio"}
DOPO = {"est", "ovest", "nord", "sud"}


def nome_breve(nome) -> str:
    nome = str(nome)
    if nome in FISSI:
        return FISSI[nome]
    # la sigla della città tra parentesi (Argentina: «Quilmes (MDP)») non è il nome
    nome = re.sub(r"\s*\([^)]*\)", "", nome).strip() or nome
    parole = [p for p in nome.split() if not p.isdigit() and p.lower() not in GENERICI]
    if not parole:
        return nome
    if len(parole) >= 3 and parole[-2].islower():
        return " ".join(parole[-3:])
    if len(parole) >= 2 and (parole[-1][0].islower() or parole[-2].lower() in PRIMA
                             or parole[-1].lower() in DOPO):
        return " ".join(parole[-2:])
    return parole[-1]
