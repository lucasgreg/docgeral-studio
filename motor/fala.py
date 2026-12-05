# -*- coding: utf-8 -*-
"""fala.py - the words that go to Fish, per language, and the "spoken form" used to check what the voice said.

    preparar(texto, lang)      -> the text Fish reads: loose symbols, money, units, decimals and abbreviations written the
                                  way they are said. Only Fish gets it: the roteiro, the captions and the word timings keep
                                  the original words (motor.align matches them).
    forma_falada(texto, lang)  -> [tokens] lower case, no accents, numbers in words. The roteiro and what Whisper heard are
                                  both turned into this, so "1.000" and "mil", "10" and "dez" count as the same thing.
    e_numero(token, lang)      -> is this token a number word in that language ("duzentos", "eintausendzweihundert" ...)
    MARCAS / e_marca(token)    -> Fish's (tag) marks: they steer the voice and are not words

Measured in the Fish lab (24/set, s2.1-pro-free, 80 cases heard back): the model misreads a decimal comma with a unit,
money, a.C./d.C. and loose symbols; dates, times, ordinals, roman numerals and acronyms come out right, so they stay.
Measured here (26/set, A/B heard back by Whisper): "800 d.C." read letter by letter 2 of 2 times without this; the lab's
old money rule turned "R$ 1,5 milhão" into "1 real,5 milhão" and the voice said it wrong 2 of 2 times (fixed below).
Languages: pt, es, en, fr, de, it have their own tables; any other language gets the safe part (emoji, loose symbols,
"&"), and numbers in words through num2words when it knows the language.
"""
import re
import unicodedata
from functools import lru_cache

VERSAO = "fala-2026-09-27b"          # goes into the voice cache hash: a new rule re-makes the chunks it would change

# Fish's marks (lab fish_emocoes.py): emotion, tone, effect, pause. In parentheses they steer the voice, unread.
MARCAS = {"excited", "joyful", "delighted", "satisfied", "proud", "confident", "grateful", "relaxed", "empathetic",
          "moved", "interested", "curious", "surprised", "sad", "depressed", "worried", "scared", "nervous",
          "frustrated", "angry", "upset", "confused", "embarrassed", "disgusted", "whispering", "soft tone", "shouting",
          "screaming", "in a hurry tone", "laughing", "chuckling", "sighing", "sobbing", "crying loudly", "panting",
          "groaning", "break", "long-break", "breath"}
_RX_MARCA_TXT = re.compile(r"\[[^\]]*\]|\((?:%s)\)" % "|".join(re.escape(m) for m in sorted(MARCAS, key=len, reverse=True)),
                           re.I)


def e_marca(token):
    """A whole token that is a Fish mark: [long-break], (excited), (break)."""
    t = (token or "").strip()
    return bool(t) and bool(_RX_MARCA_TXT.fullmatch(t))


def base(lang):
    """'pt-BR' / 'pt_BR' / 'PT' -> 'pt'; empty -> 'en'."""
    return (lang or "en").strip().lower().replace("_", "-").split("-")[0] or "en"


_RE_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍]")
_RE_SIMBOLO_SOLTO = re.compile(r"(?<!\S)[*_#|<>^~\\+=@/]+(?!\S)")


def _u(s, p):
    return (s, p)


# per language: decimal word and separators, "and", "to" (ranges), percent, degrees, units (singular, plural),
# currencies (singular, plural), how money joins a scale word, cents, scale words, abbreviations, num2words code
L = {
    "pt": dict(dec="vírgula", sd=",", sm=".", e="e", a="a", pct="por cento", graus="graus", de=" de ",
               cent=("centavo", "centavos"), escala=r"mil|milhão|milhões|bilhão|bilhões|trilhão|trilhões", n2w="pt_BR",
               unid={"km/h": _u("quilômetro por hora", "quilômetros por hora"), "km²": _u("quilômetro quadrado", "quilômetros quadrados"),
                     "m²": _u("metro quadrado", "metros quadrados"), "km": _u("quilômetro", "quilômetros"),
                     "cm": _u("centímetro", "centímetros"), "mm": _u("milímetro", "milímetros"), "kg": _u("quilo", "quilos"),
                     "ml": _u("mililitro", "mililitros"), "min": _u("minuto", "minutos"), "m": _u("metro", "metros"),
                     "g": _u("grama", "gramas"), "l": _u("litro", "litros"), "h": _u("hora", "horas"), "s": _u("segundo", "segundos")},
               moeda={"R$": _u("real", "reais"), "US$": _u("dólar", "dólares"), "U$": _u("dólar", "dólares"),
                      "€": _u("euro", "euros"), "£": _u("libra", "libras"), "$": _u("dólar", "dólares")},
               abrev=[(r"\ba\.\s?C\.", "antes de Cristo"), (r"\bd\.\s?C\.", "depois de Cristo"), (r"\bp\.\s?ex\.", "por exemplo"),
                      (r"\bEx\.:", "Exemplo:"), (r"\bséc\.\s?", "século "), (r"\baprox\.", "aproximadamente"),
                      (r"\bn\.?º\s?(?=\d)", "número ")]),
    "es": dict(dec="coma", sd=",", sm=".", e="y", a="a", pct="por ciento", graus="grados", de=" de ",
               cent=("centavo", "centavos"), escala=r"mil|millón|millones|billón|billones", n2w="es",
               unid={"km/h": _u("kilómetro por hora", "kilómetros por hora"), "km²": _u("kilómetro cuadrado", "kilómetros cuadrados"),
                     "m²": _u("metro cuadrado", "metros cuadrados"), "km": _u("kilómetro", "kilómetros"),
                     "cm": _u("centímetro", "centímetros"), "mm": _u("milímetro", "milímetros"), "kg": _u("kilo", "kilos"),
                     "ml": _u("mililitro", "mililitros"), "min": _u("minuto", "minutos"), "m": _u("metro", "metros"),
                     "g": _u("gramo", "gramos"), "l": _u("litro", "litros"), "h": _u("hora", "horas"), "s": _u("segundo", "segundos")},
               moeda={"US$": _u("dólar", "dólares"), "U$": _u("dólar", "dólares"), "R$": _u("real", "reales"),
                      "€": _u("euro", "euros"), "£": _u("libra", "libras"), "$": _u("dólar", "dólares")},
               abrev=[(r"\ba\.\s?C\.", "antes de Cristo"), (r"\bd\.\s?C\.", "después de Cristo"), (r"\bp\.\s?ej\.", "por ejemplo"),
                      (r"\baprox\.", "aproximadamente"), (r"\bn\.?º\s?(?=\d)", "número ")]),
    "en": dict(dec="point", sd=".", sm=",", e="and", a="to", pct="percent", graus="degrees", de=" ",
               cent=("cent", "cents"), escala=r"thousand|million|billion|trillion", n2w="en",
               unid={"km/h": _u("kilometer per hour", "kilometers per hour"), "mph": _u("mile per hour", "miles per hour"),
                     "km²": _u("square kilometer", "square kilometers"), "km": _u("kilometer", "kilometers"),
                     "cm": _u("centimeter", "centimeters"), "mm": _u("millimeter", "millimeters"), "kg": _u("kilogram", "kilograms"),
                     "lb": _u("pound", "pounds"), "lbs": _u("pound", "pounds"), "ft": _u("foot", "feet"), "mi": _u("mile", "miles"),
                     "ml": _u("milliliter", "milliliters"), "min": _u("minute", "minutes"), "m": _u("meter", "meters"),
                     "g": _u("gram", "grams"), "l": _u("liter", "liters"), "h": _u("hour", "hours"), "s": _u("second", "seconds")},
               moeda={"US$": _u("dollar", "dollars"), "R$": _u("real", "reais"), "€": _u("euro", "euros"),
                      "£": _u("pound", "pounds"), "$": _u("dollar", "dollars")},
               abrev=[(r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is"), (r"\bapprox\.", "approximately"),
                      (r"\bvs\.", "versus"), (r"\bNo\.\s?(?=\d)", "number ")]),
    "fr": dict(dec="virgule", sd=",", sm=" ", e="et", a="à", pct="pour cent", graus="degrés", de=" de ", de_vogal=" d'",
               cent=("centime", "centimes"), escala=r"mille|millions?|milliards?", n2w="fr",
               unid={"km/h": _u("kilomètre par heure", "kilomètres par heure"), "km": _u("kilomètre", "kilomètres"),
                     "cm": _u("centimètre", "centimètres"), "mm": _u("millimètre", "millimètres"), "kg": _u("kilo", "kilos"),
                     "min": _u("minute", "minutes"), "m": _u("mètre", "mètres"), "g": _u("gramme", "grammes"),
                     "l": _u("litre", "litres"), "h": _u("heure", "heures"), "s": _u("seconde", "secondes")},
               moeda={"US$": _u("dollar", "dollars"), "€": _u("euro", "euros"), "£": _u("livre", "livres"), "$": _u("dollar", "dollars")},
               abrev=[(r"\bav\.\s?J\.-?C\.", "avant Jésus-Christ"), (r"\bapr\.\s?J\.-?C\.", "après Jésus-Christ"),
                      (r"\bp\.\s?ex\.", "par exemple"), (r"\benv\.", "environ")]),
    "de": dict(dec="Komma", sd=",", sm=".", e="und", a="bis", pct="Prozent", graus="Grad", de=" ",
               cent=("Cent", "Cent"), escala=r"Tausend|Millionen|Million|Milliarden|Milliarde", n2w="de",
               unid={"km/h": _u("Kilometer pro Stunde", "Kilometer pro Stunde"), "km": _u("Kilometer", "Kilometer"),
                     "cm": _u("Zentimeter", "Zentimeter"), "mm": _u("Millimeter", "Millimeter"), "kg": _u("Kilogramm", "Kilogramm"),
                     "min": _u("Minute", "Minuten"), "m": _u("Meter", "Meter"), "g": _u("Gramm", "Gramm"),
                     "l": _u("Liter", "Liter"), "h": _u("Stunde", "Stunden"), "s": _u("Sekunde", "Sekunden")},
               moeda={"US$": _u("Dollar", "Dollar"), "€": _u("Euro", "Euro"), "£": _u("Pfund", "Pfund"), "$": _u("Dollar", "Dollar")},
               abrev=[(r"\bv\.\s?Chr\.", "vor Christus"), (r"\bn\.\s?Chr\.", "nach Christus"), (r"\bz\.\s?B\.", "zum Beispiel"),
                      (r"\bu\.\s?a\.", "unter anderem"), (r"\bca\.", "circa")]),
    "it": dict(dec="virgola", sd=",", sm=".", e="e", a="a", pct="per cento", graus="gradi", de=" di ",
               cent=("centesimo", "centesimi"), escala=r"mila|milione|milioni|miliardo|miliardi", n2w="it",
               unid={"km/h": _u("chilometro orario", "chilometri orari"), "km": _u("chilometro", "chilometri"),
                     "cm": _u("centimetro", "centimetri"), "mm": _u("millimetro", "millimetri"), "kg": _u("chilo", "chili"),
                     "min": _u("minuto", "minuti"), "m": _u("metro", "metri"), "g": _u("grammo", "grammi"),
                     "l": _u("litro", "litri"), "h": _u("ora", "ore"), "s": _u("secondo", "secondi")},
               moeda={"US$": _u("dollaro", "dollari"), "€": _u("euro", "euro"), "£": _u("sterlina", "sterline"), "$": _u("dollaro", "dollari")},
               abrev=[(r"\ba\.\s?C\.", "avanti Cristo"), (r"\bd\.\s?C\.", "dopo Cristo"), (r"\bad\s?es\.", "ad esempio"),
                      (r"\bca\.", "circa")]),
}
_E_GENERICO = {"pt": "e", "es": "y", "en": "and", "fr": "et", "de": "und", "it": "e", "nl": "en", "pl": "i", "ro": "și",
               "sv": "och", "da": "og", "no": "og", "tr": "ve", "id": "dan", "ru": "и", "uk": "і"}
# single letters are units only when they are clearly one (a space before, nothing glued after): "10 s" yes, "1980s" no,
# "10h30" no. In English "10m" is often "10 million", so there "m" needs the space too.
_UNID_1 = {"m", "g", "l", "h", "s"}


def _num(txt, cfg):
    """'1.250' / '1,250' / '1 250' -> 1250 (int) or a float for '1,5' / '1.5'; None when it is not one number."""
    t = txt.strip().replace(" ", " ").replace(" ", " ")
    sd, sm = cfg["sd"], cfg["sm"]
    if sm and sm != " ":
        if re.fullmatch(r"\d{1,3}(?:%s\d{3})+(?:%s\d+)?" % (re.escape(sm), re.escape(sd)), t):
            t = t.replace(sm, "")
    elif sm == " ":
        t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)
    if sd in t:
        a, _, b = t.partition(sd)
        return float(a + "." + b) if a.isdigit() and b.isdigit() else None
    return int(t) if t.isdigit() else None


def _moeda(cfg):
    sims = "|".join(re.escape(s) for s in sorted(cfg["moeda"], key=len, reverse=True))
    num = r"\d{1,3}(?:[.,   ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
    esc = cfg["escala"]
    ante = re.compile(r"(?<![\w$])(%s)\s?(%s)(?:\s(%s)\b)?" % (sims, num, esc), re.I)          # "R$ 1,5 milhão"
    depois = re.compile(r"(?<![\w.,])(%s)(?:\s(%s))?\s?(%s)(?!\w)" % (num, esc, sims), re.I)   # "20 €", "5 Millionen €"

    def fala(simbolo, numero, escala):
        sing, plur = cfg["moeda"].get(simbolo) or cfg["moeda"].get(simbolo.upper()) or ("", "")
        if escala:                                     # "R$ 1,5 milhão" -> "1,5 milhão de reais" (decimal said later)
            de = cfg.get("de_vogal", cfg["de"]) if _sem_acento(plur[:1].lower()) in "aeiouh" else cfg["de"]
            return f"{numero} {escala}{de}{plur}"
        n = _num(numero, cfg)
        if isinstance(n, float):
            inteiro, _, cents = numero.rpartition(cfg["sd"])
            if len(cents) == 2 and cents.isdigit():    # "R$ 100,50" -> "100 reais e 50 centavos"; ",00" -> nothing
                i = _num(inteiro, cfg)
                i = i if isinstance(i, int) else inteiro
                out = f"{i} {sing if i == 1 else plur}"
                if cents != "00":
                    out += f" {cfg['e']} {int(cents)} {cfg['cent'][0] if cents == '01' else cfg['cent'][1]}"
                return out
            return f"{numero} {plur}"                  # "R$ 1,5" -> "1,5 reais" (the decimal rule says the comma)
        return f"{n if n is not None else numero} {sing if n == 1 else plur}"

    return ante, depois, fala


@lru_cache(maxsize=None)
def _regras(lb):
    cfg = L.get(lb)
    if not cfg:
        return None
    ante, depois, fala_moeda = _moeda(cfg)
    unids = sorted(cfg["unid"], key=len, reverse=True)
    multi = "|".join(re.escape(u) for u in unids if u not in _UNID_1)
    solo = "|".join(re.escape(u) for u in unids if u in _UNID_1)
    rx_multi = re.compile(r"(\d)\s?(%s)(?![\wº°/²])" % multi, re.I) if multi else None
    # "m" glued is fine ("9,8m") except in English; the other single letters always need the space
    rx_solo = re.compile(r"(\d)(\s)(%s)(?![\wº°/²'’])" % solo) if solo else None
    rx_m_colado = re.compile(r"(\d)(m)(?![\wº°/²'’])") if lb != "en" else None
    return cfg, ante, depois, fala_moeda, rx_multi, rx_solo, rx_m_colado


def preparar(texto, lang):
    """The text Fish reads (line breaks kept: fish.com_pausas turns paragraphs into pauses)."""
    t = texto or ""
    t = _RE_EMOJI.sub(" ", t)
    t = _RE_SIMBOLO_SOLTO.sub(" ", t)
    lb = base(lang)
    if lb in ("pt", "es", "en"):
        # the v21 rules first (falavel.py, measured with Whisper on 26/set): "R$ 15 mi" -> "15 milhões de reais",
        # "15.000.000" -> "15 milhões", "2.750" -> "2 mil 750", "2 pessoas" -> "duas pessoas"; ours follow ("d.C.",
        # decimals with a unit, symbols). Only these 3 languages: elsewhere falavel reads "3,5" the English way
        from falavel import falavel
        t = falavel(t, lb)
    t = re.sub(r"(?<!\S)&(?!\S)", _E_GENERICO.get(lb, "&"), t)
    r = _regras(lb)
    if r:
        cfg, ante, depois, fala_moeda, rx_multi, rx_solo, rx_m_colado = r
        for rx, novo in cfg["abrev"]:
            if re.search(r"Crist|Christ", novo):       # "... em 800 d.C." ends a sentence: its dot was the full stop too
                t = re.sub(rx + r"(?=\s*$|\s*\n|\s+[A-ZÀ-ÖØ-Þ])", novo + ".", t)
            t = re.sub(rx, novo, t)
        t = ante.sub(lambda m: fala_moeda(m.group(1), m.group(2), m.group(3)), t)
        t = depois.sub(lambda m: fala_moeda(m.group(3), m.group(1), m.group(2)), t)
        # ranges: "2–12" / "1939-1945" -> "2 a 12" (a plain hyphen only between small numbers or between two years)
        # (after the second number a full stop or comma may end the sentence; only another digit or hyphen blocks it)
        t = re.sub(r"(?<![\d.,])(\d{1,4})\s?[–—]\s?(\d{1,4})(?![\d\-]|[.,]\d)", r"\1 %s \2" % cfg["a"], t)
        t = re.sub(r"(?<![\d.,\-])(\d{1,3})-(\d{1,3})(?![\d\-]|[.,]\d)", r"\1 %s \2" % cfg["a"], t)
        t = re.sub(r"(?<![\d.,\-])(1\d{3}|2[01]\d{2})-(1\d{3}|2[01]\d{2})(?![\d\-]|[.,]\d)", r"\1 %s \2" % cfg["a"], t)
        if cfg["sd"] == ",":                            # "9,8" -> "9 vírgula 8" (never a thousands group like 1.000)
            t = re.sub(r"(?<![\d.,])(\d{1,3}),(\d{1,2})(?![\d])", r"\1 %s \2" % cfg["dec"], t)
        t = re.sub(r"(\d)\s?%", r"\1 " + cfg["pct"], t)
        t = re.sub(r"(\d)\s?°\s?C\b", r"\1 %s Celsius" % cfg["graus"], t)
        t = re.sub(r"(\d)\s?°\s?F\b", r"\1 %s Fahrenheit" % cfg["graus"], t)

        def unidade(m, g_num=1, g_uni=None):
            u = m.group(g_uni).lower() if m.group(g_uni).lower() in cfg["unid"] else m.group(g_uni)
            sing, plur = cfg["unid"][u]
            antes = t_atual[max(0, m.start() - 14):m.start() + 1]
            um = m.group(g_num) == "1" and not re.search(r"\d\s*(?:%s|[.,])\s*1$" % re.escape(cfg["dec"]), antes)
            return f"{m.group(g_num)} {sing if um else plur}"

        t_atual = t
        if rx_multi:
            t = rx_multi.sub(lambda m: unidade(m, 1, 2), t)
            t_atual = t
        if rx_solo:
            t = rx_solo.sub(lambda m: unidade(m, 1, 3), t)
            t_atual = t
        if rx_m_colado:
            t = rx_m_colado.sub(lambda m: unidade(m, 1, 2), t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


# ---------------------------------------------------------------- the spoken form (to compare voice and roteiro)
def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _n2w(n, lb):
    cfg = L.get(lb)
    code = cfg["n2w"] if cfg else lb
    try:
        from num2words import num2words
        return num2words(n, lang=code)
    except Exception:                                   # noqa: BLE001 - library missing or language unknown: keep digits
        return None


_GENERO = {"pt": {"uma": "um", "duas": "dois"}, "es": {"una": "uno", "un": "uno"}, "it": {"una": "uno", "un": "uno"},
           "fr": {"une": "un"}, "de": {"eine": "ein", "eins": "ein"}}


def _genero(tok, lb):
    tok = _GENERO.get(lb, {}).get(tok, tok)
    if lb == "pt" and tok.endswith("entas"):
        tok = tok[:-5] + "entos"
    if lb == "es" and tok.endswith("ientas"):
        tok = tok[:-6] + "ientos"
    return tok


def forma_falada(texto, lang):
    lb = base(lang)
    cfg = L.get(lb) or {"sd": ".", "sm": ","}
    t = _RX_MARCA_TXT.sub(" ", preparar(texto, lang))
    num = r"\d{1,3}(?:[%s]\d{3})+(?:[%s]\d+)?|\d+(?:[%s]\d+)?" % (re.escape(cfg["sm"] or ","), re.escape(cfg["sd"]),
                                                              re.escape(cfg["sd"]))

    def por_extenso(m):
        n = _num(m.group(0), cfg) if lb in L else (int(m.group(0)) if m.group(0).isdigit() else None)
        w = _n2w(n, lb) if n is not None else None
        return f" {w} " if w else m.group(0)

    t = re.sub(num, por_extenso, t)
    t = _sem_acento(t.lower())
    t = re.sub(r"[^\w\s]", " ", t)
    return [_genero(x, lb) for x in t.split()]


@lru_cache(maxsize=None)
def _rx_numero(lb):
    vocab = set()
    for n in list(range(0, 101)) + list(range(100, 1001, 100)) + [1000, 2000, 10 ** 6, 2 * 10 ** 6, 10 ** 9, 2 * 10 ** 9]:
        w = _n2w(n, lb)
        if w:
            vocab.update(_genero(x, lb) for x in re.sub(r"[^\w\s]", " ", _sem_acento(w.lower())).split())
    cfg = L.get(lb)
    if cfg:
        vocab.update(_sem_acento(x.lower()) for x in (cfg["dec"], cfg["e"]))
    for extra in ("mil", "milhao", "milhoes", "bilhao", "bilhoes", "millon", "millones", "million", "billion",
                  "thousand", "hundred", "cento", "cem", "e", "y", "and"):
        vocab.add(extra)
    vocab = {v for v in vocab if v}
    return re.compile("(?:%s)+" % "|".join(re.escape(v) for v in sorted(vocab, key=len, reverse=True)))


def e_numero(tok, lang):
    """Digits, or a number word of that language (compound ones too: German/Italian glue them)."""
    lb = base(lang)
    t = _genero(_sem_acento((tok or "").lower()), lb)
    return t.isdigit() or bool(_rx_numero(lb).fullmatch(t))
