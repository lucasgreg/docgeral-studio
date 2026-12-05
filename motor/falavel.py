# -*- coding: utf-8 -*-
"""falavel.py - the narration text as the voice should READ it (only what goes to Fish; the captions keep the script).

Measured with a Portuguese Fish voice and a transcription of what it said (2026-09-26):
    "15 milhões de reais", "3,5 bilhões de dólares"   read right  (number + scale word)
    "R$ 15 milhões"      -> "15 milhões"               the currency was dropped
    "R$ 15 mi"           -> "R$ 15 mil"                million became thousand
    "15.000.000 de reais"-> "15 mil mil de reais"      big numbers with separators misread
    "2.350.000"          -> "2.350 mil"                the same
    "15000000"           -> garbled                    big plain digits too
So big numbers become "<number> <scale word>", currency symbols and codes (before or after the amount: "R$ 15",
"100 zł", "USD 3 bi", "CR$ 2.750") become the currency's name after the amount, abbreviations (mi, bi, M, B, k) are
spelled out and cents are said as cents. Years and small numbers are left alone (they are read right).

A second round (same day, 3 takes of each form, two Whisper models) decided the rest:
    "2.750" 0/3 ("dois ponto setecentos...")   "1.350" / "7.825" 2/3     ->  "2 mil 750" / "mil 350" / "7 mil 825"  3/3
    "um real" in words 0/3, "quinhentos mil" in words 1/3 ("cinquenta mil")  ->  digits: "1 real", "500 mil"       3/3
    "146 milhões 825 mil 475" 3/3 ("146.825.475" 2/3)                        "27.500" 3/3 (left as it is)
    "dois pessoas", "duzentos moedas" (the voice's own gender, often wrong)  ->  "duas pessoas", "duzentas moedas" 3/3
So digits stay digits (a whole script in words made the voice repeat and invent numbers), a 4-digit number with a dot
becomes "N mil M", and only a number whose words change with a feminine noun is written in words (extenso.py).

    falavel(texto, lang) -> texto
"""
import re

from extenso import extenso, feminino

ESCALAS = {
    "pt": [(10 ** 12, "trilhão", "trilhões"), (10 ** 9, "bilhão", "bilhões"), (10 ** 6, "milhão", "milhões"), (10 ** 3, "mil", "mil")],
    "es": [(10 ** 12, "billón", "billones"), (10 ** 9, "mil millones", "mil millones"), (10 ** 6, "millón", "millones"),
           (10 ** 3, "mil", "mil")],
    "en": [(10 ** 12, "trillion", "trillion"), (10 ** 9, "billion", "billion"), (10 ** 6, "million", "million"),
           (10 ** 3, "thousand", "thousand")],
}
# scale words and abbreviations after an amount (looked up in lower case)
ABREV = {
    "pt": {"mil": 10 ** 3, "mi": 10 ** 6, "bi": 10 ** 9, "tri": 10 ** 12, "milhão": 10 ** 6, "milhões": 10 ** 6, "milhao": 10 ** 6,
           "milhoes": 10 ** 6, "bilhão": 10 ** 9, "bilhões": 10 ** 9, "bilhao": 10 ** 9, "bilhoes": 10 ** 9, "trilhão": 10 ** 12,
           "trilhões": 10 ** 12, "trilhao": 10 ** 12, "trilhoes": 10 ** 12},
    "es": {"mil": 10 ** 3, "millón": 10 ** 6, "millones": 10 ** 6, "millon": 10 ** 6, "mil millones": 10 ** 9, "billón": 10 ** 12,
           "billones": 10 ** 12, "billon": 10 ** 12},
    "en": {"thousand": 10 ** 3, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12},
}
LETRAS = {"k": 10 ** 3, "m": 10 ** 6, "mm": 10 ** 6, "mn": 10 ** 6, "b": 10 ** 9, "bn": 10 ** 9, "t": 10 ** 12}   # "$5m", "US$ 3 MM"
# amount + abbreviation with NO currency: only the unambiguous ones ("15m" can be metres, "3t" tonnes)
SEM_MOEDA = {"pt": r"(?i:mi|bi|tri)|k|K|M", "es": r"k|K|M|MM", "en": r"k|K|M|B|bn|mn"}

# currency -> its name in each language (singular, plural)
NOMES = {
    "brl": {"pt": ("real", "reais"), "es": ("real", "reales"), "en": ("real", "reais")},
    "usd": {"pt": ("dólar", "dólares"), "es": ("dólar", "dólares"), "en": ("dollar", "dollars")},
    "eur": {"pt": ("euro", "euros"), "es": ("euro", "euros"), "en": ("euro", "euros")},
    "gbp": {"pt": ("libra", "libras"), "es": ("libra", "libras"), "en": ("pound", "pounds")},
    "jpy": {"pt": ("iene", "ienes"), "es": ("yen", "yenes"), "en": ("yen", "yen")},
    "cny": {"pt": ("yuan", "yuans"), "es": ("yuan", "yuanes"), "en": ("yuan", "yuan")},
    "pln": {"pt": ("zlóti", "zlótis"), "es": ("esloti", "eslotis"), "en": ("zloty", "zlotys")},
    "chf": {"pt": ("franco suíço", "francos suíços"), "es": ("franco suizo", "francos suizos"), "en": ("Swiss franc", "Swiss francs")},
    "rub": {"pt": ("rublo", "rublos"), "es": ("rublo", "rublos"), "en": ("ruble", "rubles")},
    "inr": {"pt": ("rupia", "rupias"), "es": ("rupia", "rupias"), "en": ("rupee", "rupees")},
    "krw": {"pt": ("won", "wons"), "es": ("won", "wones"), "en": ("won", "won")},
    "ils": {"pt": ("shekel", "shekels"), "es": ("séquel", "séqueles"), "en": ("shekel", "shekels")},
    "try": {"pt": ("lira turca", "liras turcas"), "es": ("lira turca", "liras turcas"), "en": ("Turkish lira", "Turkish lira")},
    "uah": {"pt": ("hryvnia", "hryvnias"), "es": ("grivna", "grivnas"), "en": ("hryvnia", "hryvnias")},
    "mxn": {"pt": ("peso mexicano", "pesos mexicanos"), "es": ("peso mexicano", "pesos mexicanos"), "en": ("Mexican peso", "Mexican pesos")},
    "ars": {"pt": ("peso argentino", "pesos argentinos"), "es": ("peso argentino", "pesos argentinos"),
            "en": ("Argentine peso", "Argentine pesos")},
    "clp": {"pt": ("peso chileno", "pesos chilenos"), "es": ("peso chileno", "pesos chilenos"), "en": ("Chilean peso", "Chilean pesos")},
    "cop": {"pt": ("peso colombiano", "pesos colombianos"), "es": ("peso colombiano", "pesos colombianos"),
            "en": ("Colombian peso", "Colombian pesos")},
    "pen": {"pt": ("sol", "soles"), "es": ("sol", "soles"), "en": ("sol", "soles")},
    "cad": {"pt": ("dólar canadense", "dólares canadenses"), "es": ("dólar canadiense", "dólares canadienses"),
            "en": ("Canadian dollar", "Canadian dollars")},
    "aud": {"pt": ("dólar australiano", "dólares australianos"), "es": ("dólar australiano", "dólares australianos"),
            "en": ("Australian dollar", "Australian dollars")},
    "zar": {"pt": ("rand", "rands"), "es": ("rand", "rands"), "en": ("rand", "rand")},
    "sek": {"pt": ("coroa sueca", "coroas suecas"), "es": ("corona sueca", "coronas suecas"), "en": ("Swedish krona", "Swedish kronor")},
    "nok": {"pt": ("coroa norueguesa", "coroas norueguesas"), "es": ("corona noruega", "coronas noruegas"),
            "en": ("Norwegian krone", "Norwegian kroner")},
    "dkk": {"pt": ("coroa dinamarquesa", "coroas dinamarquesas"), "es": ("corona danesa", "coronas danesas"),
            "en": ("Danish krone", "Danish kroner")},
    "kr": {"pt": ("coroa", "coroas"), "es": ("corona", "coronas"), "en": ("krona", "kronor")},
    "czk": {"pt": ("coroa tcheca", "coroas tchecas"), "es": ("corona checa", "coronas checas"), "en": ("Czech koruna", "Czech korunas")},
    "huf": {"pt": ("forint", "forints"), "es": ("forinto", "forintos"), "en": ("forint", "forints")},
    "btc": {"pt": ("bitcoin", "bitcoins"), "es": ("bitcoin", "bitcoins"), "en": ("bitcoin", "bitcoins")},
    # Brazil's old currencies (case matters: CR$ is the cruzeiro real, Cr$ the cruzeiro)
    "crr": {"pt": ("cruzeiro real", "cruzeiros reais"), "es": ("cruzeiro real", "cruzeiros reales"),
            "en": ("cruzeiro real", "cruzeiros reais")},
    "crz": {"pt": ("cruzeiro", "cruzeiros"), "es": ("cruzeiro", "cruzeiros"), "en": ("cruzeiro", "cruzeiros")},
    "czd": {"pt": ("cruzado", "cruzados"), "es": ("cruzado", "cruzados"), "en": ("cruzado", "cruzados")},
    "ncz": {"pt": ("cruzado novo", "cruzados novos"), "es": ("cruzado novo", "cruzados novos"), "en": ("cruzado novo", "cruzados novos")},
}
CODIGOS = {"BRL": "brl", "USD": "usd", "EUR": "eur", "GBP": "gbp", "JPY": "jpy", "CNY": "cny", "RMB": "cny", "PLN": "pln",
           "CHF": "chf", "RUB": "rub", "INR": "inr", "KRW": "krw", "ILS": "ils", "TRY": "try", "UAH": "uah", "MXN": "mxn",
           "ARS": "ars", "CLP": "clp", "COP": "cop", "PEN": "pen", "CAD": "cad", "AUD": "aud", "ZAR": "zar", "SEK": "sek",
           "NOK": "nok", "DKK": "dkk", "CZK": "czk", "HUF": "huf", "BTC": "btc"}
ANTES = {"R$": "brl", "US$": "usd", "U$": "usd", "$": "usd", "€": "eur", "£": "gbp", "¥": "jpy", "CN¥": "cny", "₽": "rub",
         "₹": "inr", "₩": "krw", "₪": "ils", "₺": "try", "₴": "uah", "MX$": "mxn", "AR$": "ars", "CLP$": "clp", "COL$": "cop",
         "S/": "pen", "C$": "cad", "CA$": "cad", "A$": "aud", "AU$": "aud", "₿": "btc", "CR$": "crr", "Cr$": "crz", "Cz$": "czd",
         "NCz$": "ncz", **CODIGOS}
DEPOIS = {"zł": "pln", "€": "eur", "kr": "kr", "Kč": "czk", "Ft": "huf", "₽": "rub", "₴": "uah", "₺": "try", "₹": "inr", **CODIGOS}
CENTAVOS = {"brl", "usd", "eur", "mxn", "ars", "cad", "aud", "cop", "clp"}
CENT = {"pt": ("centavo", "centavos", " e "), "es": ("centavo", "centavos", " con "), "en": ("cent", "cents", " and ")}
LETRA = r"A-Za-zÀ-ÿĀ-ſ"

# units after a number (the voice said "mel cudo" for m³ and garbled °C): unit -> {lang: (singular, plural)}
UNIDADES = {
    "km²": {"pt": ("quilômetro quadrado", "quilômetros quadrados"), "es": ("kilómetro cuadrado", "kilómetros cuadrados"),
            "en": ("square kilometer", "square kilometers")},
    "m²": {"pt": ("metro quadrado", "metros quadrados"), "es": ("metro cuadrado", "metros cuadrados"), "en": ("square meter", "square meters")},
    "km³": {"pt": ("quilômetro cúbico", "quilômetros cúbicos"), "es": ("kilómetro cúbico", "kilómetros cúbicos"),
            "en": ("cubic kilometer", "cubic kilometers")},
    "m³": {"pt": ("metro cúbico", "metros cúbicos"), "es": ("metro cúbico", "metros cúbicos"), "en": ("cubic meter", "cubic meters")},
    "km/h": {"pt": ("quilômetro por hora", "quilômetros por hora"), "es": ("kilómetro por hora", "kilómetros por hora"),
             "en": ("kilometer per hour", "kilometers per hour")},
    "mph": {"pt": ("milha por hora", "milhas por hora"), "es": ("milla por hora", "millas por hora"), "en": ("mile per hour", "miles per hour")},
    "km": {"pt": ("quilômetro", "quilômetros"), "es": ("kilómetro", "kilómetros"), "en": ("kilometer", "kilometers")},
    "cm": {"pt": ("centímetro", "centímetros"), "es": ("centímetro", "centímetros"), "en": ("centimeter", "centimeters")},
    "mm": {"pt": ("milímetro", "milímetros"), "es": ("milímetro", "milímetros"), "en": ("millimeter", "millimeters")},
    "m": {"pt": ("metro", "metros"), "es": ("metro", "metros")},                      # English "15m" can be millions
    "kg": {"pt": ("quilo", "quilos"), "es": ("kilo", "kilos"), "en": ("kilogram", "kilograms")},
    "ha": {"pt": ("hectare", "hectares"), "es": ("hectárea", "hectáreas"), "en": ("hectare", "hectares")},
    "°C": {"pt": ("grau Celsius", "graus Celsius"), "es": ("grado Celsius", "grados Celsius"), "en": ("degree Celsius", "degrees Celsius")},
    "°F": {"pt": ("grau Fahrenheit", "graus Fahrenheit"), "es": ("grado Fahrenheit", "grados Fahrenheit"),
           "en": ("degree Fahrenheit", "degrees Fahrenheit")},
    "°": {"pt": ("grau", "graus"), "es": ("grado", "grados"), "en": ("degree", "degrees")},
    "kWh": {"pt": ("quilowatt-hora", "quilowatts-hora"), "es": ("kilovatio hora", "kilovatios hora"), "en": ("kilowatt-hour", "kilowatt-hours")},
    "MWh": {"pt": ("megawatt-hora", "megawatts-hora"), "es": ("megavatio hora", "megavatios hora"), "en": ("megawatt-hour", "megawatt-hours")},
    "GWh": {"pt": ("gigawatt-hora", "gigawatts-hora"), "es": ("gigavatio hora", "gigavatios hora"), "en": ("gigawatt-hour", "gigawatt-hours")},
    "TWh": {"pt": ("terawatt-hora", "terawatts-hora"), "es": ("teravatio hora", "teravatios hora"), "en": ("terawatt-hour", "terawatt-hours")},
    "kW": {"pt": ("quilowatt", "quilowatts"), "es": ("kilovatio", "kilovatios"), "en": ("kilowatt", "kilowatts")},
    "MW": {"pt": ("megawatt", "megawatts"), "es": ("megavatio", "megavatios"), "en": ("megawatt", "megawatts")},
    "GW": {"pt": ("gigawatt", "gigawatts"), "es": ("gigavatio", "gigavatios"), "en": ("gigawatt", "gigawatts")},
}
MESES = {"pt": ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro",
                "dezembro"],
         "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
                "diciembre"]}
VEZES = {"pt": "vezes", "es": "veces", "en": "times"}
POR_CENTO = {"pt": "por cento", "es": "por ciento", "en": "percent"}


def _valor(txt, lang):
    """'15.000.000' / '2,35' / '1,200.5' -> float, by the language's separators."""
    t = txt.strip()
    if lang in ("pt", "es"):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _num(v, lang):
    """A number as the voice reads it best: no thousands separators, up to 2 decimals, the language's decimal mark."""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s.replace(".", ",") if lang in ("pt", "es") else s


def _por_extenso(v, lang):
    """2347891 -> ('2 milhões 347 mil 891', 1): a big number that is not round, every part with its scale word."""
    n, partes, ultimo = int(round(v)), [], 1
    for base, sing, plur in ESCALAS[lang]:
        if lang == "es" and base == 10 ** 9:                  # Spanish says "2347 millones", not "2 mil millones 347 millones"
            continue
        q, n = divmod(n, base)
        if q:
            partes.append(f"{q} {sing if q == 1 and lang != 'en' else plur}")
            ultimo = base
    if n:
        partes.append(str(n))
        ultimo = 1
    return " ".join(partes), ultimo


def _escalado(v, lang, minimo=10 ** 6):
    """1.5e7 -> ('15 milhões', 10**6); a big number with more than 2 decimals of its scale -> every part spelled;
    below `minimo` -> None (it stays as written)."""
    for base, sing, plur in ESCALAS[lang]:
        if v >= base and base >= minimo:
            q = v / base
            if abs(q * 100 - round(q * 100)) > 1e-6:
                return _por_extenso(v, lang) if v >= 10 ** 6 else None
            um = q < 2 if lang == "pt" else q == 1
            return f"{_num(q, lang)} {sing if um and lang != 'en' else plur}", base
    return None


def _escala(esc, lang):
    e = " ".join(esc.lower().split())
    return ABREV[lang].get(e) or LETRAS.get(e) or 1


def _dinheiro(n, esc, cod, lang):
    """'15' + 'mi' + brl -> '15 milhões de reais'; '1.200,50' + brl -> '1.200 reais e 50 centavos'."""
    v = _valor(n, lang)
    if v is None:
        return None
    sing, plur = NOMES[cod][lang]
    if esc:
        v *= _escala(esc, lang)
    redondo = v >= 10 ** 4 and v % 1000 == 0
    falado = _escalado(v, lang, minimo=10 ** 3 if (esc or redondo) else 10 ** 6)
    if falado:
        txt, base = falado
        de = " de " if lang in ("pt", "es") and base >= 10 ** 6 else " "
        return f"{txt}{de}{plur}"
    dec = "," if lang in ("pt", "es") else "."
    inteiro, _, cent = n.partition(dec)
    if cent and len(cent) == 2 and cod in CENTAVOS:
        c, vi = int(cent), _valor(inteiro or "0", lang) or 0
        cs, cp, conj = CENT[lang]
        centavos = f"{c} {cs if c == 1 else cp}"
        if not vi:
            return centavos
        reais = f"{inteiro} {sing if vi == 1 else plur}"
        return reais if c == 0 else reais + conj + centavos
    return f"{n} {sing if v == 1 else plur}"


def falavel(texto, lang="en"):
    lang = lang if lang in ESCALAS else "en"
    sep = r"(?:\.\d{3})+(?:,\d+)?" if lang in ("pt", "es") else r"(?:,\d{3})+(?:\.\d+)?"
    dec = r"(?:,\d+)?" if lang in ("pt", "es") else r"(?:\.\d+)?"
    numero = rf"\d{{1,3}}{sep}|\d+{dec}"
    escalas = "|".join(sorted({re.escape(k) for k in list(ABREV[lang]) + list(LETRAS)}, key=len, reverse=True))
    escalas = rf"(?i:{escalas})(?![{LETRA}])"

    # 1) currency before the amount (+ scale word): "R$ 15 mi" -> "15 milhões de reais", "CR$ 2.750" -> "2.750 cruzeiros reais"
    antes = "|".join(re.escape(s) for s in sorted(ANTES, key=len, reverse=True))

    def moeda_antes(m):
        return _dinheiro(m.group(2), m.group(3), ANTES[m.group(1)], lang) or m.group(0)
    texto = re.sub(rf"(?<![{LETRA}$])({antes})\s?({numero})(?:\s?({escalas}))?", moeda_antes, texto)

    # 2) currency after the amount: "100 zł", "50 €", "3 bi USD" -> "100 zlotys", "50 euros", "3 bilhões de dólares"
    depois = "|".join(re.escape(s) for s in sorted(DEPOIS, key=len, reverse=True))

    def moeda_depois(m):
        return _dinheiro(m.group(1), m.group(2), DEPOIS[m.group(3)], lang) or m.group(0)
    texto = re.sub(rf"(?<![\d.,])({numero})(?:\s?({escalas}))?\s?({depois})(?![{LETRA}])", moeda_depois, texto)

    # 3) amount + abbreviation without currency: "15 mi", "3,5 bi", "15M", "2.5k"
    def abreviado(m):
        v = _valor(m.group(1), lang)
        mult = _escala(m.group(2), lang) if m.group(2) not in ("M", "B") else {"M": 10 ** 6, "B": 10 ** 9}[m.group(2)]
        falado = _escalado(v * mult, lang, minimo=10 ** 3) if v is not None else None
        return falado[0] if falado else m.group(0)
    texto = re.sub(rf"(?<![\d.,])({numero})\s?({SEM_MOEDA[lang]})(?![{LETRA}\d])", abreviado, texto)

    # 3b) percent: "2.477%" was heard as "2,487%" -> "2 mil 477 por cento"; "47,43%" -> "47,43 por cento"
    milhar = r"\." if lang in ("pt", "es") else ","

    def pct(m):
        n = m.group(1)
        v = _valor(n, lang)
        if v is not None and re.search(milhar + r"\d{3}", n) and v == int(v):
            n = _por_extenso(v, lang)[0]
        return f"{n} {POR_CENTO[lang]}"
    texto = re.sub(rf"(?<![\d.,])({numero})\s?%", pct, texto)

    # 3c) units: "29 bilhões de m³" -> "... metros cúbicos", "45 °C" -> "45 graus Celsius", "300 km/h" -> "300 quilômetros por hora"
    un = {u: n[lang] for u, n in UNIDADES.items() if lang in n}
    alt = "|".join(re.escape(u) for u in sorted(un, key=len, reverse=True))

    palavras = {"pt": r"mil|milhão|milhões|bilhão|bilhões|trilhão|trilhões",
                "es": r"mil millones|mil|millón|millones|billón|billones",
                "en": r"thousand|million|billion|trillion"}[lang]

    def unidade(m):                       # group 1: the amount as written ("29 bilhões de"), 2: its number, 3: the unit
        sing, plur = un[m.group(3)]
        um = m.group(1) == m.group(2) and _valor(m.group(2), lang) == 1
        return f"{m.group(1)} {sing if um else plur}"
    texto = re.sub(rf"(?<![\d.,])(({numero})(?:\s+(?:{palavras})(?:\s+(?:de|of))?)?)\s?({alt})(?![{LETRA}\d²³/])", unidade, texto)

    # 3d) "3x" -> "3 vezes" (the voice said "3 CIS"); "4x4" stays
    texto = re.sub(rf"(?<![\d.,{LETRA}])({numero})\s?[x×](?![{LETRA}\d])", lambda m: f"{m.group(1)} {VEZES[lang]}", texto)

    # 3e) dates dd/mm/yyyy (Portuguese and Spanish): "01/07/1994" -> "1º de julho de 1994" (it was read "01-07-994")
    if lang in ("pt", "es"):
        def data(m):
            d, mes, a = int(m.group(1)), int(m.group(2)), m.group(3)
            if not (1 <= d <= 31 and 1 <= mes <= 12):
                return m.group(0)
            dia = "1º" if d == 1 and lang == "pt" else str(d)
            return f"{dia} de {MESES[lang][mes - 1]} de {a}"
        texto = re.sub(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])", data, texto)

    # 3f) year ranges: "1986-1994" -> "1986 a 1994" (it was heard as "1986-1984")
    de_, ate, entre, e_ = {"pt": ("de", "a", "entre", "e"), "es": ("de", "a", "entre", "y"), "en": ("from", "to", "between", "and")}[lang]

    def anos(m):
        antes = (m.group(1) or "").strip().lower()
        if antes == entre:
            return f"{m.group(1)}{m.group(2)} {e_} {m.group(3)}"             # "entre 1986-1994" -> "entre 1986 e 1994"
        if antes in ("período", "periodo", "época", "epoca", "era"):
            return f"{m.group(1)}{de_} {m.group(2)} {ate} {m.group(3)}"      # "no período 1986-1994" -> "... de 1986 a 1994"
        return f"{m.group(1) or ''}{m.group(2)} {ate} {m.group(3)}"
    texto = re.sub(rf"((?<![{LETRA}])[{LETRA}]+\s)?(?<![\d.,])(1\d{{3}}|20\d{{2}})\s?[-–—]\s?(1\d{{3}}|20\d{{2}})(?![\d])", anos, texto)

    # 3g) times "14h30" / "14h" (Portuguese and Spanish) -> "14 horas e 30"
    if lang in ("pt", "es"):
        e = " e " if lang == "pt" else " y "

        def hora(m):
            h, mi = int(m.group(1)), m.group(2)
            if h > 24 or (mi and int(mi) > 59):
                return m.group(0)
            txt = f"{h} {'hora' if h == 1 else 'horas'}"
            return txt + (f"{e}{int(mi)}" if mi and int(mi) else "")
        texto = re.sub(rf"(?<![\d.,])(\d{{1,2}})h(\d{{2}})?(?![\d{LETRA}])", hora, texto)

    # 4) big numbers written in digits: "15.000.000" / "15000000" / "2,350,000" -> "15 milhões" / "2,35 milhões"
    def grande(m):
        v = _valor(m.group(0), lang)
        if v is None:
            return m.group(0)
        if v < 10 ** 6:
            if v >= 10 ** 4 and v % 1000 == 0:
                falado = _escalado(v, lang, minimo=10 ** 3)            # "250.000" -> "250 mil"
                return falado[0] if falado else m.group(0)
            if m.group(0).isdigit():                                    # "12345" was garbled, "12.345" is read right
                com = f"{int(v):,}"
                return com.replace(",", ".") if lang in ("pt", "es") else com
            return m.group(0)
        falado = _escalado(v, lang)
        return falado[0] if falado else m.group(0)
    texto = re.sub(rf"(?<![\d.,])(?:\d{{1,3}}{sep}|\d{{5,}}{dec})(?![\d])", grande, texto)

    # 5) "2,35 milhões visitantes" -> "2,35 milhões de visitantes" (Portuguese and Spanish need the "de")
    if lang in ("pt", "es"):
        escala = r"milhão|milhões|bilhão|bilhões|trilhão|trilhões" if lang == "pt" else r"millón|millones|billón|billones"
        texto = re.sub(rf"\b({escala})\s+(?!(?:de|e|y|o|ou)\b)(?=[{LETRA}])", r"\1 de ", texto)

    # 6) Portuguese and Spanish: "2.750" -> "2 mil 750"; "2 pessoas" -> "duas pessoas" (only where the gender changes the word)
    if lang in ("pt", "es"):
        texto = _hibrido(texto, lang)
        texto = _siglas(texto, lang)
    return texto


LETRAS_NOME = {
    "pt": dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "á bê cê dê é éfe gê agá í jota cá éle ême ene ó pê quê érre ésse tê u vê dáblio xis "
                                                  "ípsilon zê".split())),
    "es": dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "a be ce de e efe ge hache i jota ka ele eme ene o pe cu erre ese te u uve "
                                                  "uvedoble equis igriega zeta".split())),
}
_JUNTAS = ("BR", "CR", "DR", "FR", "GR", "PR", "TR", "VR", "BL", "CL", "FL", "GL", "PL")


def _falavel_como_palavra(s):
    """ONU, NASA, FIFA, SUS, ENEM, UNESCO: said as a word. URV, IPCA, IBGE, STF, INSS, EUA: letter by letter."""
    v = "AEIOU"
    if not any(c in v for c in s) or all(c in v for c in s):
        return False
    if len(s) >= 2 and s[0] not in v and s[1] not in v and s[:2] not in _JUNTAS:
        return False                                              # "CPI", "BNDES"
    if len(s) >= 2 and s[-1] not in v and s[-2] not in v:
        return False                                              # "URV", "INSS", "OMS"
    for i in range(1, len(s) - 1):
        a, b = s[i], s[i + 1]
        if a not in v and b not in v and a not in "RLSNM" and a + b not in _JUNTAS:
            return False                                          # "IPCA", "IBGE"
        if i + 2 < len(s) and all(c not in v for c in s[i:i + 3]) and s[i + 1:i + 3] not in _JUNTAS:
            return False
    return True


def _siglas(texto, lang):
    """The voice read "URV" as "Uri-V": acronyms that are not a word are spelled with the letters' names (the captions
    keep the acronym). Roman numerals (II, XX, XIV) and words written in capitals stay as they are."""
    nomes = LETRAS_NOME[lang]

    def sigla(m):
        s = m.group(0)
        if re.fullmatch(r"[IVXLCDM]+", s) or s in ("OK",) or _falavel_como_palavra(s):
            return s
        return " ".join(nomes[c] for c in s)
    return re.sub(r"(?<![\w-])[A-Z]{2,5}(?![\w-])", sigla, texto)


def _muda_no_feminino(n, lang):
    """0 < n < 1000 whose words change with a feminine noun: 1, 2, 21, 32, 200-999 (Spanish: 1, 21... and the hundreds)."""
    u, d = n % 10, (n // 10) % 10
    return n >= 200 or (d != 1 and (u == 1 or (u == 2 and lang == "pt")))


def _hibrido(texto, lang):
    num = r"\d{1,3}(?:\.\d{3})+|\d+"
    # an acronym's gender comes from the script itself: "a URV" -> "uma URV", not "um URV"
    art_f = r"a|as|da|das|na|nas|pela|pelas|uma|la|las|una"
    art_m = r"o|os|do|dos|no|nos|pelo|pelos|ao|aos|um|el|los|del|al|un"
    siglas_fem = (set(re.findall(rf"\b(?i:{art_f})\s+([A-Z]{{2,6}})\b", texto))
                  - set(re.findall(rf"\b(?i:{art_m})\s+([A-Z]{{2,6}})\b", texto)))
    e_ = " e " if lang == "pt" else " "

    def fem_de(depois):
        seg = re.match(rf"\s+([{LETRA}]+)", depois)
        if not seg:
            return False
        w = seg.group(1)
        if len(w) > 1 and w.isupper():
            return w in siglas_fem                                # an acronym: only its article in the script counts
        return feminino(w, lang)

    def troca_num(m):
        bruto, inteiro, mil = m.group(0), m.group(1), m.group(2)
        if len(inteiro) > 1 and inteiro.startswith("0"):
            return bruto                                          # "007", codes
        n = int(inteiro.replace(".", ""))
        fem = fem_de(texto[m.end():])
        palavra = lambda k: extenso(k, lang, True) if fem and 0 < k < 1000 and _muda_no_feminino(k, lang) else str(k)
        if mil:                                                   # "2 mil cédulas" -> "duas mil cédulas"; "500 mil" stays
            return (palavra(n) if n < 200 else inteiro) + mil     # ("quinhentos mil" in words was heard "cinquenta mil")
        if n < 1000:
            return palavra(n)
        if "." not in inteiro or n >= 10 ** 6:
            return bruto                                          # years, "146 milhões..." pieces: as written
        mi, r = divmod(n, 1000)
        if mi >= 10 and not (fem and _muda_no_feminino(r, lang)):
            return bruto                                          # "27.500" is read right
        cabeca = "mil" if mi == 1 else f"{palavra(mi) if mi < 200 else mi} mil"
        if not r:
            return cabeca
        return cabeca + (e_ if r < 100 or r % 100 == 0 else " ") + palavra(r)

    return re.sub(rf"(?<![\w/\-.,])({num})(?!,\d)(\s+mil\b)?(?![\w/\-]|[.,]\d)", troca_num, texto)


if __name__ == "__main__":
    for lg, frase in (("pt", "O projeto custou R$ 15 milhões e depois R$ 15 mi, US$ 3,5 bi, 15.000.000 de reais, 2.350.000 visitantes, "
                              "250.000 pessoas, 1.200 reais, R$ 50, em 1998, 12%."),
                      ("pt", "CR$ 2.750 viraram R$ 1. Cr$ 500, NCz$ 50.000, R$ 50 mil, R$ 2,5 mil, R$ 1.200,50, R$ 0,99, "
                             "100 zł, 2 mi PLN, 50 €, ¥ 300, USD 3 bi, 2.347.891 habitantes, 15M de views, 5k."),
                      ("pt", "Em 01/07/1994, às 14h30, a 45 °C, 29 bilhões de m³, 1.350 km², 1 km, 196 m de altura, 300 km/h, 14.000 MW, "
                             "subiu 3x, 4x4, 1986-1994, 2.477%, 47,43%, 12345 pessoas, 1/3, 90°, o km 12."),
                      ("en", "It cost $15 million, then $3.5B, 15M views, 2,350,000 visitors, 250,000 people, 1,200 dollars, $50, "
                             "$5.99, 100 zł, £2m, in 1998, a 15m wall, 45 °F, 300 km/h, 3x, 1986-1994, 2,477%, 12345 fans."),
                      ("es", "Costó US$ 3,5 millones, 15.000.000 de personas, 250.000 visitantes, 100 zł, en 1998.")):
        print(lg, "|", falavel(frase, lg))
