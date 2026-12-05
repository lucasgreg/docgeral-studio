# -*- coding: utf-8 -*-
"""extenso.py - numbers in words for the voice, in Portuguese and Spanish, with the noun's gender.

Measured with a Portuguese Fish voice (2026-09-26): digits are read differently from one take to the next.
"2.750" came out "dois ponto setecentos e cinquenta", "2750" as "dois mil e sete e cinquenta", "347 mil 891" as
"três em quarenta e sete mil", and the gender was often wrong: "dois pessoas", "um pessoa", "duzentos moedas",
"dois mil cédulas". Words leave the voice nothing to guess.

    extenso(n, lang, fem=False)   -> "duas mil quatrocentas e setenta e sete"
    ordinal(n, lang, fem=False)   -> "primeiro" / "primera"
    feminino(palavra, lang)       -> True when the noun (or adjective) is feminine, by its ending and a list of exceptions
"""
import re

_PT = {
    "un": ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze",
           "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"],
    "dez": ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"],
    "cem": ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos",
            "novecentos"],
}
_ES = {
    "un": ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce", "trece",
           "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós",
           "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve"],
    "dez": ["", "", "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"],
    "cem": ["", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos", "setecientos",
            "ochocientos", "novecientos"],
}


def _ate_mil_pt(n, fem):
    """0 < n < 1000, Portuguese."""
    c, r = divmod(n, 100)
    partes = []
    if c:
        if n == 100:
            return "cem"
        cem = _PT["cem"][c]
        partes.append(cem[:-2] + "as" if fem and c > 1 else cem)
    if r:
        if r < 20:
            u = _PT["un"][r]
        else:
            d, un = divmod(r, 10)
            u = _PT["dez"][d] + (" e " + _PT["un"][un] if un else "")
        if fem:
            u = re.sub(r"\bum$", "uma", re.sub(r"\bdois$", "duas", u))
        partes.append(u)
    return " e ".join(partes)


def _ate_mil_es(n, fem, apocope):
    """0 < n < 1000, Spanish. `apocope`: "uno" -> "un" before a noun or a scale word ("veintiún", "un millón")."""
    c, r = divmod(n, 100)
    partes = []
    if c:
        if n == 100:
            return "cien"
        cem = _ES["cem"][c]
        partes.append(cem[:-2] + "as" if fem and c > 1 else cem)
    if r:
        if r < 30:
            u = _ES["un"][r]
        else:
            d, un = divmod(r, 10)
            u = _ES["dez"][d] + (" y " + _ES["un"][un] if un else "")
        if u.endswith("uno"):
            u = u[:-3] + ("una" if fem else ("ún" if u == "veintiuno" and apocope else "un") if apocope else "uno")
        partes.append(u)
    return " ".join(partes)


def extenso(n, lang="pt", fem=False, antes_de_nome=True):
    """A whole number in words. `fem`: the counted noun is feminine (only the thousands and units agree: "duzentas mil
    pessoas", but "dois milhões de pessoas")."""
    n = int(n)
    if lang not in ("pt", "es"):
        return str(n)
    if n == 0:
        return "zero" if lang == "pt" else "cero"
    grupos, k = [], n
    while k:
        k, g = divmod(k, 1000)
        grupos.append(g)
    if lang == "pt":
        nomes = [None, None, ("milhão", "milhões"), ("bilhão", "bilhões"), ("trilhão", "trilhões")]
        partes = []
        for i in range(len(grupos) - 1, -1, -1):
            g = grupos[i]
            if not g:
                continue
            if i == 0:
                partes.append(_ate_mil_pt(g, fem))
            elif i == 1:
                partes.append("mil" if g == 1 else _ate_mil_pt(g, fem) + " mil")
            else:
                partes.append(_ate_mil_pt(g, False) + " " + (nomes[i][0] if g == 1 else nomes[i][1]))
        # "e" before the last group when it is below 100 or a round hundred: "mil e quinhentos", "dois mil e vinte"
        ult = grupos[0] if grupos[0] else None
        if len(partes) > 1 and ult and (ult < 100 or ult % 100 == 0):
            return " ".join(partes[:-1]) + " e " + partes[-1]
        if len(partes) > 1 and not grupos[0] and grupos[1] and len(grupos) > 2 and (grupos[1] < 100 or grupos[1] % 100 == 0):
            return " ".join(partes[:-1]) + " e " + partes[-1]          # "um milhão e duzentos mil"
        return " ".join(partes)
    # Spanish: the millions count in groups of six ("mil millones", "billón" = 10**12)
    partes = []
    millones, resto = divmod(n, 10 ** 6)
    billones, millones = divmod(millones, 10 ** 6)
    if billones:
        partes.append("un billón" if billones == 1 else extenso(billones, "es", False) .replace("uno", "un") + " billones")
    if millones:
        if millones == 1:
            partes.append("un millón")
        else:
            miles, uni = divmod(millones, 1000)
            m = ("mil" if miles == 1 else _ate_mil_es(miles, False, True) + " mil") if miles else ""
            m = (m + " " + _ate_mil_es(uni, False, True)).strip() if uni else m
            partes.append(m + " millones")
    if resto:
        miles, uni = divmod(resto, 1000)
        if miles:
            partes.append("mil" if miles == 1 else _ate_mil_es(miles, fem, True) + " mil")
        if uni:
            partes.append(_ate_mil_es(uni, fem, antes_de_nome))
    return " ".join(partes)


_ORD_PT = {1: "primeiro", 2: "segundo", 3: "terceiro", 4: "quarto", 5: "quinto", 6: "sexto", 7: "sétimo", 8: "oitavo", 9: "nono",
           10: "décimo", 20: "vigésimo", 30: "trigésimo", 40: "quadragésimo", 50: "quinquagésimo", 60: "sexagésimo",
           70: "septuagésimo", 80: "octogésimo", 90: "nonagésimo"}
_ORD_ES = {1: "primero", 2: "segundo", 3: "tercero", 4: "cuarto", 5: "quinto", 6: "sexto", 7: "séptimo", 8: "octavo", 9: "noveno",
           10: "décimo", 20: "vigésimo", 30: "trigésimo", 40: "cuadragésimo", 50: "quincuagésimo", 60: "sexagésimo",
           70: "septuagésimo", 80: "octogésimo", 90: "nonagésimo"}


def ordinal(n, lang="pt", fem=False):
    """1..99 -> "primeiro", "vigésimo terceiro" (None past 99: the digits stay)."""
    tab = _ORD_PT if lang == "pt" else _ORD_ES if lang == "es" else None
    if not tab or not 1 <= n <= 99:
        return None
    d, u = divmod(n, 10)
    partes = [tab[d * 10]] if d else []
    if u:
        partes.append(tab[u])
    txt = " ".join(partes)
    if lang == "es" and not fem and n in (1, 3):
        txt = txt[:-1]                                       # "primer", "tercer" before a noun
    return re.sub(r"o\b", "a", txt) if fem else txt


# ---- gender of the counted word -------------------------------------------------------------------------------------
_MASC_A = set("""dia dias mapa mapas problema problemas sistema sistemas planeta planetas clima climas tema temas programa programas
idioma idiomas cometa cometas poema poemas teorema teoremas drama dramas diploma diplomas esquema esquemas telefonema telefonemas
pijama pijamas atleta atletas pirata piratas poeta poetas profeta profetas astronauta astronautas motorista motoristas dentista
dentistas jornalista jornalistas artista artistas turista turistas cientista cientistas especialista especialistas analista
analistas economista economistas ativista ativistas terrorista terroristas papa papas monarca monarcas patriarca patriarcas
jesuíta jesuítas cinema cinemas aroma aromas dilema dilemas emblema emblemas enigma enigmas estigma estigmas lema lemas panorama
panoramas paradigma paradigmas prisma prismas trauma traumas magma plasma plasmas puma pumas gorila gorilas coala coalas panda
pandas grama gramas quilograma quilogramas miligrama miligramas quilo quilos guia guias colega colegas lhama lhamas atlas
pâncreas iogurte policial""".split())
_FEM_PT = set("""vez vezes noite noites morte mortes mulher mulheres mãe mães mão mãos tribo tribos lei leis parte partes fase fases
classe classes ponte pontes rede redes torre torres fonte fontes frase frases árvore árvores chave chaves nave naves ave aves pele
peles flor flores cor cores dor dores colher colheres nuvem nuvens ordem ordens espécie espécies série séries superfície
superfícies sede sedes gente fome febre neve sorte sortes arte artes tarde tardes carne carnes foto fotos moto motos libido
lente lentes mente mentes frente frentes corrente correntes serpente serpentes luz luzes paz voz vozes cruz cruzes raiz raízes
matriz matrizes atriz atrizes noz nozes foz virgem virgens hélice hélices ilhéu cidade cidades catedral catedrais capital
capitais""".split())
_FEM_FIM_PT = ("ção", "ções", "são", "sões", "dade", "dades", "gem", "gens", "tude", "tudes", "ice", "ices", "ise", "ises",
               "ez", "eza", "ezas", "ose", "oses", "ite", "ites")
_MASC_FIM_PT = ("coração", "corações", "personagem", "personagens", "selvagem", "selvagens", "chope", "cortiço", "limite",
                "limites", "convite", "convites", "apetite", "palpite", "palpites", "satélite", "satélites", "biscoite", "elite")
_MASC_A_ES = set("""día días mapa mapas problema problemas sistema sistemas planeta planetas clima climas tema temas programa programas
idioma idiomas cometa cometas poema poemas teorema teoremas drama dramas diploma diplomas esquema esquemas pijama pijamas atleta
atletas pirata piratas poeta poetas profeta profetas astronauta astronautas dentista dentistas periodista periodistas artista
artistas turista turistas científico papa papas monarca monarcas patriarca patriarcas jesuita jesuitas cinema cinemas aroma
aromas dilema dilemas emblema emblemas enigma enigmas estigma estigmas lema lemas panorama panoramas paradigma paradigmas prisma
prismas trauma traumas magma plasma puma pumas gorila gorilas koala koalas panda pandas gramo gramos kilo kilos guía guías
colega colegas atlas""".split())
_FEM_ES = set("""vez veces noche noches muerte muertes mujer mujeres madre madres ley leyes parte partes fase fases clase clases
fuente fuentes torre torres frase frases llave llaves nave naves ave aves piel pieles flor flores sal luz luces voz voces cruz
cruces raíz raíces paz nube nubes serpiente serpientes frente mente mentes imagen imágenes especie especies serie series
superficie superficies tarde tardes sede suerte suertes carne carnes calle calles gente mano manos foto fotos moto motos radio
tribu tribus catedral catedrales capital capitales""".split())
_FEM_FIM_ES = ("ción", "ciones", "sión", "siones", "dad", "dades", "tad", "tades", "tud", "tudes", "umbre", "umbres", "ez", "eza",
               "ezas", "sis")


# words that follow a number but are not what it counts: articles, prepositions, common verbs ("em 1994 a inflação",
# "2 era o limite", "o preço chegava")
_NAO_NOME = set("""a as à às da das na nas para pra pela pelas ela elas contra agora ainda nunca fora embora apenas cerca era eram
estava estavam ficava ficavam seria seriam será serão tinha tinham havia valia valiam custava custavam chegava chegavam passava
passavam virava viravam dava davam fica ficam vira viram custa custam chega chegam passa passam sobra sobram falta faltam faltava
restava resta soma somava la las entonces ahora nunca fuera apenas estaba estaban sería serían tenía tenían había valía costaba
llegaba pasaba daba queda quedan llega llegan pasa pasan cuesta cuestan""".split())


def feminino(palavra, lang="pt"):
    p = re.sub(r"[^\wÀ-ÿ-]", "", (palavra or "").lower())
    if not p or not p[0].isalpha() or p in _NAO_NOME or p.endswith(("ava", "avam", "aba", "aban")):
        return False
    if lang == "pt":
        if p.endswith(("ía", "íam")):                           # "caía", "saíam": verbs
            return False
        if p in _FEM_PT:
            return True
        if p in _MASC_A or p.endswith(_MASC_FIM_PT):
            return False
        return p.endswith(("a", "as")) or p.endswith(_FEM_FIM_PT)
    if lang == "es":
        if p in _FEM_ES:
            return True
        if p in _MASC_A_ES:
            return False
        return p.endswith(("a", "as")) or p.endswith(_FEM_FIM_ES)
    return False


if __name__ == "__main__":
    casos = [(0, False), (1, False), (1, True), (2, True), (21, True), (100, False), (101, False), (110, False), (200, True),
             (477, False), (1000, False), (1001, False), (1350, False), (1500, True), (1994, False), (2000, True), (2026, False),
             (2477, False), (2750, False), (3200, True), (27500, False), (50000, False), (200000, True), (347891, False),
             (1000000, False), (1200000, False), (2000000, True), (146825475, False), (15000000000, False), (41250000000, False)]
    for lg in ("pt", "es"):
        for n, f in casos:
            print(lg, n, "F" if f else "M", "->", extenso(n, lg, f))
    print([ordinal(n, "pt") for n in (1, 3, 23)], [ordinal(n, "pt", True) for n in (1, 2)], [ordinal(n, "es") for n in (1, 3, 21)])
    print({w: feminino(w) for w in "pessoas pessoa moedas cédulas dias problemas vezes horas reais dólares libras zlótis ienes "
                                   "cruzeiros toneladas gramas mulheres cidades anos meses nações coração URV brasileiros".split()})
