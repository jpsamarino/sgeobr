import re

# Multi-letter Roman numerals are always Roman numerals
MULTI_ROMAN_MAP = {
    "II": "2",
    "III": "3",
    "IV": "4",
    "VI": "6",
    "VII": "7",
    "VIII": "8",
    "IX": "9",
    "XI": "11",
    "XII": "12",
    "XIII": "13",
    "XIV": "14",
    "XV": "15",
    "XVI": "16",
    "XVII": "17",
    "XVIII": "18",
    "XIX": "19",
    "XX": "20",
    "XXI": "21",
    "XXII": "22",
    "XXIII": "23",
    "XXIV": "24",
    "XXV": "25",
}

SINGLE_ROMAN_MAP = {
    "I": "1",
    "V": "5",
    "X": "10",
}

STRUCTURAL_WORDS = {
    "BLOCO",
    "BL",
    "CONJUNTO",
    "CONJ",
    "CJ",
    "MODULO",
    "MOD",
    "AREA",
    "LOTE",
    "LT",
    "QUADRA",
    "QD",
    "SETOR",
    "ST",
    "EDIFICIO",
    "ED",
    "APTO",
    "APT",
    "SALA",
    "PORTAL",
    "LADO",
    "TRECHO",
    "RUA",
    "AVENIDA",
    "AV",
    "TRAVESSA",
    "TRAV",
    "ALAMEDA",
    "AL",
    "BECO",
    "BC",
    "PASSO",
    "PASSAGEM",
    "VILA",
    "VIELA",
    "CAMINHO",
    "ESTRADA",
    "RODOVIA",
    "VIADUTO",
}

SINGLE_ROMAN_VALID_PRECEDING = {
    "PEDRO",
    "DOM",
    "PAPA",
    "REI",
    "IMPERADOR",
    "FASE",
    "ETAPA",
    "SELECAO",
    "ANEXO",
    "LEI",
    "CLASSE",
    "PARTE",
}

WORD_VALS = {
    "ZERO": 0,
    "UM": 1,
    "UMA": 1,
    "DOIS": 2,
    "DUAS": 2,
    "TRES": 3,
    "QUATRO": 4,
    "CINCO": 5,
    "SEIS": 6,
    "SETE": 7,
    "OITO": 8,
    "NOVE": 9,
    "DEZ": 10,
    "ONZE": 11,
    "DOZE": 12,
    "TREZE": 13,
    "QUATORZE": 14,
    "CATORZE": 14,
    "QUINZE": 15,
    "DEZESSEIS": 16,
    "DEZESSETE": 17,
    "DEZOITO": 18,
    "DEZENOVE": 19,
    "VINTE": 20,
    "TRINTA": 30,
    "QUARENTA": 40,
    "CINQUENTA": 50,
    "SESSENTA": 60,
    "SETENTA": 70,
    "OITENTA": 80,
    "NOVENTA": 90,
    "CEM": 100,
    "CENTO": 100,
    "DUZENTOS": 200,
    "DUZENTAS": 200,
    "TREZENTOS": 300,
    "TREZENTAS": 300,
    "QUATROCENTOS": 400,
    "QUATROCENTAS": 400,
    "QUINHENTOS": 500,
    "QUINHENTAS": 500,
    "SEISCENTOS": 600,
    "SEISCENTAS": 600,
    "SETECENTOS": 700,
    "SETECENTAS": 700,
    "OITOCENTOS": 800,
    "OITOCENTAS": 800,
    "NOVECENTOS": 900,
    "NOVECENTAS": 900,
    "MIL": 1000,
}

WRITTEN_NUMBERS = {
    "ZERO": "0",
    "PRIMEIRO": "1",
    "PRIMEIRA": "1",
    "UM": "1",
    "UMA": "1",
    "SEGUNDO": "2",
    "SEGUNDA": "2",
    "DOIS": "2",
    "DUAS": "2",
    "TERCEIRO": "3",
    "TERCEIRA": "3",
    "TRES": "3",
    "QUARTO": "4",
    "QUARTA": "4",
    "QUATRO": "4",
    "QUINTO": "5",
    "QUINTA": "5",
    "CINCO": "5",
    "SEXTO": "6",
    "SEXTA": "6",
    "SEIS": "6",
    "SETIMO": "7",
    "SETIMA": "7",
    "SETE": "7",
    "OITAVO": "8",
    "OITAVA": "8",
    "OITO": "8",
    "NONO": "9",
    "NONA": "9",
    "NOVE": "9",
    "DECIMO": "10",
    "DECIMA": "10",
    "DEZ": "10",
    "ONZE": "11",
    "DOZE": "12",
    "TREZE": "13",
    "QUATORZE": "14",
    "CATORZE": "14",
    "QUINZE": "15",
    "DEZESSEIS": "16",
    "DEZESSETE": "17",
    "DEZOITO": "18",
    "DEZENOVE": "19",
    "VINTE": "20",
    "TRINTA": "30",
    "QUARENTA": "40",
    "CINQUENTA": "50",
    "SESSENTA": "60",
    "SETENTA": "70",
    "OITENTA": "80",
    "NOVENTA": "90",
    "CEM": "100",
    "CENTO": "100",
    "DUZENTOS": "200",
    "DUZENTAS": "200",
    "TREZENTOS": "300",
    "TREZENTAS": "300",
    "QUATROCENTOS": "400",
    "QUATROCENTAS": "400",
    "QUINHENTOS": "500",
    "QUINHENTAS": "500",
    "SEISCENTOS": "600",
    "SEISCENTAS": "600",
    "SETECENTOS": "700",
    "SETECENTAS": "700",
    "OITOCENTOS": "800",
    "OITOCENTAS": "800",
    "NOVECENTOS": "900",
    "NOVECENTAS": "900",
    "MIL": "1000",
}

HISTORICAL_DATES = [
    ("QUINZE DE NOVEMBRO", "15 DE NOVEMBRO"),
    ("SETE DE SETEMBRO", "7 DE SETEMBRO"),
    ("DOIS DE JULHO", "2 DE JULHO"),
    ("VINTE E QUATRO DE MAIO", "24 DE MAIO"),
    ("VINTE QUATRO DE MAIO", "24 DE MAIO"),
    ("PRIMEIRO DE MAIO", "1 DE MAIO"),
    ("VINTE E CINCO DE MARCO", "25 DE MARCO"),
    ("VINTE CINCO DE MARCO", "25 DE MARCO"),
    ("TREZE DE MAIO", "13 DE MAIO"),
]

COMPOUND_ORDINALS = [
    ("DECIMO PRIMEIRO", "11"),
    ("DECIMA PRIMEIRA", "11"),
    ("DECIMO SEGUNDO", "12"),
    ("DECIMA SEGUNDA", "12"),
    ("DECIMO TERCEIRO", "13"),
    ("DECIMA TERCEIRA", "13"),
    ("DECIMO QUARTO", "14"),
    ("DECIMA QUARTA", "14"),
    ("DECIMO QUINTO", "15"),
    ("DECIMA QUINTA", "15"),
    ("DECIMO SEXTO", "16"),
    ("DECIMA SEXTA", "16"),
    ("DECIMO SETIMO", "17"),
    ("DECIMA SETIMA", "17"),
    ("DECIMO OITAVO", "18"),
    ("DECIMA OITAVA", "18"),
    ("DECIMO NONO", "19"),
    ("DECIMA NONA", "19"),
    ("VIGESIMO", "20"),
    ("VIGESIMA", "20"),
    ("TRIGESIMO", "30"),
    ("TRIGESIMA", "30"),
]

# Padrão regex para detecção rápida de números por extenso e romanos em nomes de vias
NUM_WORDS_PATTERN = re.compile(
    r"\b(UM|DOIS|TRES|QUATRO|CINCO|SEIS|SETE|OITO|NOVE|DEZ|ONZE|DOZE|TREZE|QUATORZE|CATORZE|"
    r"QUINZE|DEZESSEIS|DEZESSETE|DEZOITO|DEZENOVE|VINTE|TRINTA|QUARENTA|CINQUENTA|SESSENTA|"
    r"SETENTA|OITENTA|NOVENTA|CEM|CENTO|DUZENTOS|TREZENTOS|QUATROCENTOS|QUINHENTOS|SEISCENTOS|"
    r"SETECENTOS|OITOCENTOS|NOVECENTOS|MIL|PRIMEIR[OA]|SEGUND[OA]|TERCEIR[OA]|QUART[OA]|"
    r"QUINT[OA]|SEXT[OA]|SETIM[OA]|OITAV[OA]|NON[OA]|DECIM[OA]|"
    r"I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV|XVI|XVII|XVIII|XIX|XX)\b"
)


def contains_written_or_roman_numbers(text: str | None) -> bool:
    """Retorna True se o texto contém numerais por extenso ou algarismos romanos."""
    if not text:
        return False
    return bool(NUM_WORDS_PATTERN.search(text))


def build_numeric_radicals_lookup(unique_radicals: list[str]) -> list[tuple[str, str]]:
    """Gera pares (radical_original, radical_numerico) para numerais por extenso e romanos."""
    pairs: list[tuple[str, str]] = []
    for rad in unique_radicals:
        if contains_written_or_roman_numbers(rad):
            conv = convert_written_and_roman_numbers(rad)
            if conv != rad:
                pairs.append((rad, conv))
    return pairs


words_pattern = "|".join(sorted(WORD_VALS.keys(), key=len, reverse=True))
COMPOUND_REGEX = re.compile(
    rf"\b(?:{words_pattern})(?:\s+(?:E\s+)?(?:{words_pattern}))+\b"
)


def _eval_compound_number(phrase: str) -> str:
    """Evaluate Portuguese spelled out compound number to digits."""
    tokens = [t for t in phrase.split() if t != "E"]
    total = 0
    curr = 0
    for t in tokens:
        v = WORD_VALS[t]
        if v == 1000:
            total += (curr or 1) * 1000
            curr = 0
        else:
            curr += v
    return str(total + curr)


def convert_written_and_roman_numbers(text: str | None) -> str:
    """Convert written numbers and Roman numerals to digits."""
    if not text:
        return ""
    result = text.upper()

    # 1. Datas históricas
    for phrase, replacement in HISTORICAL_DATES:
        result = re.sub(rf"\b{phrase}\b", replacement, result)

    # 2. Ordinais compostos (ex: DECIMA QUINTA -> 15)
    for phrase, replacement in COMPOUND_ORDINALS:
        result = re.sub(rf"\b{phrase}\b", replacement, result)

    # 3. Números compostos por extenso (ex: CENTO E VINTE E SEIS -> 126, OITO MIL DUZENTOS E CATORZE -> 8214)
    result = COMPOUND_REGEX.sub(lambda m: _eval_compound_number(m.group(0)), result)

    # 4. Tokenização e conversão precisa de numerais romanos e palavras isoladas
    tokens = result.split()
    converted_tokens = []
    for i, t in enumerate(tokens):
        # Romanos multi-letras (II, III, IV, VI, VII, VIII, IX, XI, etc.): sempre converte
        if t in MULTI_ROMAN_MAP:
            converted_tokens.append(MULTI_ROMAN_MAP[t])
        # Romanos de letra única (I, V, X): protege contra conversão indevida de blocos, iniciais e ruas
        elif t in SINGLE_ROMAN_MAP:
            prev_tok = tokens[i - 1] if i > 0 else None
            # Só converte se antecedido por palavra que tipicamente rege número romano
            if prev_tok in SINGLE_ROMAN_VALID_PRECEDING:
                converted_tokens.append(SINGLE_ROMAN_MAP[t])
            else:
                # Mantém a letra intacta (ex: Bloco I, Rua I, Rua V, Rua X, Paulo V. Moreira)
                converted_tokens.append(t)
        elif t in WRITTEN_NUMBERS:
            # Não converte 'PRIMEIRO' / 'SEGUNDO' se precedido por nome próprio familiar ou se 'DOIS' em nomes
            converted_tokens.append(WRITTEN_NUMBERS[t])
        else:
            converted_tokens.append(t)

    return " ".join(converted_tokens)


def normalize_numeric_radical(text: str | None) -> str:
    """Normalize written numbers, Roman numerals, and strip leading zeros from numeric tokens.
    Examples:
      - 'PRIMEIRO DE MAIO' -> '1 DE MAIO'
      - 'RUA 01' -> 'RUA 1'
      - '005' -> '5'
      - 'VINTE E TRES DE MAIO' -> '23 DE MAIO'
    """
    if not text:
        return ""
    converted = convert_written_and_roman_numbers(text)
    tokens = converted.split()
    clean_tokens = [t.lstrip("0") if t.isdigit() and int(t) > 0 else t for t in tokens]
    return " ".join(clean_tokens)


BRAZILIAN_MONTHS = {
    "JANEIRO",
    "FEVEREIRO",
    "MARCO",
    "ABRIL",
    "MAIO",
    "JUNHO",
    "JULHO",
    "AGOSTO",
    "SETEMBRO",
    "OUTUBRO",
    "NOVEMBRO",
    "DEZEMBRO",
}


def is_date_context(s: str | None) -> bool:
    """Retorna True se o texto contém menção a meses em contexto de datas (ex: DE NOVEMBRO, DE MAIO)."""
    if not s:
        return False
    return bool(re.search(r"\bDE\s+(" + "|".join(BRAZILIAN_MONTHS) + r")\b", s.upper()))


# Padrão regex para códigos de rodovias estaduais e federais de todas as 27 UFs e BR
ROAD_CODE_PATTERN = re.compile(
    r"\b(BR|AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)\s*-?\s*\d+\b",
    re.IGNORECASE,
)


def has_road_code(s: str | None) -> bool:
    """Verifica se o nome da via contém código oficial de rodovia federal ou estadual (ex: BR-101, SP 330, MG 010)."""
    if not s:
        return False
    return bool(ROAD_CODE_PATTERN.search(s))


def extract_street_numbers(s: str | None) -> list[int]:
    """Extrai os identificadores numéricos presentes no nome de um logradouro.

    Normaliza numerais por extenso (UM, DOIS, TRINTA, etc.), ordinais e algarismos romanos,
    ignorando datas históricas (15 de Novembro) e tratando sufixos/prefixos alfanuméricos (14A -> 14, Q12 -> 12).
    """
    if not s:
        return []
    s = s.upper()
    if is_date_context(s):
        return []

    converted = convert_written_and_roman_numbers(s)
    tokens = converted.split()
    nums: list[int] = []
    for t in tokens:
        if t.isdigit():
            nums.append(int(t))
            continue
        m1 = re.match(r"^(\d+)[A-Z]$", t)
        if m1:
            nums.append(int(m1.group(1)))
            continue
        m2 = re.match(r"^[A-Z](\d+)$", t)
        if m2:
            nums.append(int(m2.group(1)))
            continue

    return nums
