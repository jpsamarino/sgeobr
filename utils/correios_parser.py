"""Parser for Correios address complements, ranges, and observations.

Extracts structured house number ranges (num_inicio, num_fim, lado),
highway kilometer ranges (km_inicio, km_fim), and observations classified
into FRONTEIRA_MUNICIPAL, CONDOMINIO_VILA, KM_RODOVIA, LOCALIDADE_MARCO.
"""

import re
from typing import NamedTuple

from utils.text import normalize_text, text_to_ascii


class ParsedCorreiosComplement(NamedTuple):
    tem_faixa: bool
    range_desc: str
    num_inicio: int
    num_fim: int
    lado: str | None
    km_inicio: float | None
    km_fim: float | None
    observacao: str | None
    obs_tipo: str | None


# Pre-compiled regular expressions for performance and maintainability
RE_PARENTHESIS_O = re.compile(r"\(o\)", re.IGNORECASE)
RE_PARENTHESIS_A = re.compile(r"\(a\)", re.IGNORECASE)
RE_LEADING_DASH_SPACE = re.compile(r"^[-\s]+")
RE_TRAILING_DASH_SPACE = re.compile(r"[-\s]+$")
RE_MULTI_SPACES = re.compile(r"\s+")

RE_START_PAREN = re.compile(r"^\((.*?)\)(?:\s*-\s*(.*))?$")
RE_END_PAREN = re.compile(r"\(([^)]*(?:\([oa]\)[^)]*)*)\)\s*$")

KM_RANGE_REGEX = re.compile(
    r"(?:DO|DE)\s+KM\s*([\d.,/]+)\s+(?:AO|A)\s+(?:KM\s*)?([\d.,/]+|FIM|FINAL)",
    re.IGNORECASE,
)
KM_ATE_REGEX = re.compile(r"ATE\s+(?:O\s+)?KM\s*([\d.,/]+)", re.IGNORECASE)
KM_FIM_REGEX = re.compile(
    r"(?:DO|DE)\s+KM\s*([\d.,/]+)\s+(?:AO\s+FIM|AO\s+FINAL)", re.IGNORECASE
)
KM_SINGLE_REGEX = re.compile(r"KM\s*([\d.,/]+)", re.IGNORECASE)

RE_LADO_ONLY = re.compile(r"^(?:L\.?|LADO)?\s*(?:PAR|IMPAR)$", re.IGNORECASE)
RE_LADO_IMPAR = re.compile(r"\bLADO\s+IMPAR\b|\bIMPAR\b|\bL\.?\s*IMPAR\b")
RE_LADO_PAR = re.compile(r"\bLADO\s+PAR\b|\bPAR\b|\bL\.?\s*PAR\b")
RE_RANGE_DE_A = re.compile(
    r"\bDE\s+(?:QUADRA\s+|QD\s+)?([\d/]+)\s+A\s+(?:QUADRA\s+|QD\s+)?([\d/]+)"
)
RE_RANGE_DE_FIM = re.compile(r"\bDE\s+(?:QUADRA\s+|QD\s+)?([\d/]+)\s+AO\s+FIM")
RE_RANGE_ATE = re.compile(r"\bATE\s+(?:QUADRA\s+|QD\s+)?([\d/]+)")
RE_DIGITS = re.compile(r"\d+")

RE_COMMA_SN = re.compile(r",\s*(?:S/N|S\s*N|S\s*/\s*N)\.?$", re.IGNORECASE)
RE_TRAILING_SN = re.compile(r"\s+(?:S/N|S\s*N|S\s*/\s*N)\.?$", re.IGNORECASE)
RE_COMMA_NUM = re.compile(r"^(.*?),\s*(\d+)(?:\s*-\s*|\s+)?(.*)?$", re.IGNORECASE)
RE_SPACE_NUM_UNIT = re.compile(
    r"^(.*)\s+(\d+)\s+((?:[Ll]oja|[Bb]loco|[Ss]ala|[Aa]ndar|[Ff]unds?|[Gg]alp[aã]o|[Ss]obreloja|[Pp]avimento|[Aa]partamento|[Aa]pto|[Cc]asa|[Ll]ote|[Qq]uadra|[Pp]avilhao|[Tt]erreo|[Aa]nexo|[Pp]redio|[Ss]etor|[Ee]dificio|[Ee]dif|[Cc]onjunto|[Cc]onj|[Mm]odulo|[Mm]od)\b.*)$",
    re.IGNORECASE,
)
RE_SPACE_NUM_END = re.compile(r"^(.*)\s+(\d+)$", re.IGNORECASE)


def classify_cep_type(cep: str, has_street: bool = False) -> tuple[str, bool]:
    """Classifica o tipo do CEP segundo a norma postal dos Correios (DNE).

    Retorna: (tipo_cep, cep_especifico)
    - tipo_cep: 'LOGRADOURO', 'GRANDE_USUARIO', 'PROMOCIONAL', 'UNIDADE_CORREIOS', 'CAIXA_POSTAL', 'MUNICIPIO_UNICO'
    - cep_especifico: True para sufixos 900 a 999, False nos demais casos.
    """
    if not cep or len(cep) != 8 or not cep.isdigit():
        return "LOGRADOURO", False

    suffix = int(cep[-3:])
    if 900 <= suffix <= 959:
        return "GRANDE_USUARIO", True
    if 960 <= suffix <= 969:
        return "PROMOCIONAL", True
    if 970 <= suffix <= 989 or suffix == 999:
        return "UNIDADE_CORREIOS", True
    if 990 <= suffix <= 998:
        return "CAIXA_POSTAL", True
    if suffix == 0 and not has_street:
        return "MUNICIPIO_UNICO", False
    return "LOGRADOURO", False


def parse_special_address(raw_street: str | None) -> tuple[str, int, int, str]:
    """Extrai nome limpo da via, num_inicio, num_fim e range_desc para CEPs específicos (900-999).

    Retorna: (clean_street, num_inicio, num_fim, range_desc)
    """
    if not raw_street or not raw_street.strip():
        return "", 0, 0, "S/N"

    s = raw_street.strip()

    # 1. Sem número (s/n)
    if (
        RE_COMMA_SN.search(s)
        or RE_TRAILING_SN.search(s)
        or s.lower().endswith("s/n")
        or s.lower().endswith("sn")
    ):
        clean = RE_COMMA_SN.sub("", s)
        clean = RE_TRAILING_SN.sub("", clean)
        clean = clean.split(",")[0].strip()
        return clean, 0, 0, "S/N"

    # 2. Vírgula com número: "Rua São José, 202"
    m_comma = RE_COMMA_NUM.match(s)
    if m_comma:
        clean = m_comma.group(1).strip()
        num_val = int(m_comma.group(2))
        unit = m_comma.group(3).strip() if m_comma.group(3) else None
        desc = f"NUMERO {num_val}" + (f" {unit.upper()}" if unit else "")
        return clean, num_val, num_val, desc

    # 3. Espaço com número e complemento/loja: "Praça Raul Soares 16 Loja 01"
    m_unit = RE_SPACE_NUM_UNIT.match(s)
    if m_unit:
        clean = m_unit.group(1).strip()
        num_val = int(m_unit.group(2))
        unit = m_unit.group(3).strip()
        desc = f"NUMERO {num_val} {unit.upper()}"
        return clean, num_val, num_val, desc

    # 4. Espaço com número no final: "Avenida Raul Soares 17", "Rua Manoel Vitorino 368"
    m_end = RE_SPACE_NUM_END.match(s)
    if m_end:
        clean = m_end.group(1).strip()
        num_val = int(m_end.group(2))
        return clean, num_val, num_val, f"NUMERO {num_val}"

    # 5. Sem número explícito (ex.: "Praça dos Três Poderes")
    clean = s.split(",")[0].strip()
    return clean, 0, 0, "S/N"


def clean_obs_text(raw: str | None) -> str | None:
    """Clean observation text, stripping parenthetical variants like a(o) and non-alphanumerics."""
    if not raw:
        return None
    s = RE_PARENTHESIS_O.sub("", raw)
    s = RE_PARENTHESIS_A.sub("", s)
    s = s.strip("()[]- \t")
    res = normalize_text(s)
    return res if res else None


def clean_range_desc(raw: str | None) -> str:
    """Format range description cleanly in uppercase ASCII."""
    if not raw:
        return "RUA TODA"
    s = raw.strip()
    s = RE_LEADING_DASH_SPACE.sub("", s)
    s = RE_TRAILING_DASH_SPACE.sub("", s)
    s = text_to_ascii(s).upper()
    s = RE_MULTI_SPACES.sub(" ", s).strip()
    return s if s else "RUA TODA"


def _parse_km_float(val_str: str, pick: str = "min") -> float:
    """Strictly convert a KM string or slash-separated variants to float.

    Fails immediately with ValueError if non-convertible numbers are passed.
    """
    parts = [p.strip() for p in val_str.split("/") if p.strip()]
    if not parts:
        raise ValueError(f"Empty KM string provided: '{val_str}'")

    floats = []
    for p in parts:
        clean = p.replace(",", ".")
        if clean.count(".") > 1:
            last_dot = clean.rfind(".")
            clean = clean[:last_dot].replace(".", "") + clean[last_dot:]
        floats.append(float(clean))

    return min(floats) if pick == "min" else max(floats)


def parse_km_values(text: str | None) -> tuple[float | None, float | None]:
    """Extract initial and final kilometer markers from highway descriptions."""
    if not text:
        return None, None

    t = text_to_ascii(text).upper()

    m_range = KM_RANGE_REGEX.search(t)
    if m_range:
        km_inicio = _parse_km_float(m_range.group(1), pick="min")
        end_str = m_range.group(2)
        km_fim = (
            99999.0
            if end_str in ("FIM", "FINAL")
            else _parse_km_float(end_str, pick="max")
        )
        return km_inicio, km_fim

    m_fim = KM_FIM_REGEX.search(t)
    if m_fim:
        return _parse_km_float(m_fim.group(1), pick="min"), 99999.0

    m_ate = KM_ATE_REGEX.search(t)
    if m_ate:
        return 0.0, _parse_km_float(m_ate.group(1), pick="max")

    m_single = KM_SINGLE_REGEX.search(t)
    if m_single and RE_DIGITS.search(m_single.group(1)):
        val = _parse_km_float(m_single.group(1), pick="min")
        return val, val

    return None, None


FRONTIER_REGEX = re.compile(
    r"\b(?:"
    r"PERTENCE|PERTENCEM|PERTENCENTE|PERTENCENTES|"
    r"DIVISA|FRONTEIRA|LIMITE|LIMITES|"
    r"MUNICIPIO|MUNICIPIOS|INTERMUNICIPAL|"
    r"CONFRONTA|TERRITORIO|CONTINUA\s+EM"
    r")\b"
    r"|\bTRECHO\s+(?:INICIAL|FINAL|POSTERIOR|ANTERIOR)\s+[A-Z]+"
)
KM_OBS_REGEX = re.compile(
    r"\b(?:"
    r"ROD|RODOVIA|RODOVIAS|KM|QUILOMETRO|QUILOMETROS|"
    r"ESTR|ESTRADA|ESTRADAS|RODOANEL|ANEL\s+RODOVIARIO|"
    r"AUTOPISTA|AUTOVIA|VIA\s+EXPRESSA|"
    r"(?:BR|SP|MG|RJ|PR|RS|SC|GO|BA|PE|CE|PA|MA|MT|MS|ES|PB|RN|AL|SE|PI|TO|RO|AC|AP|RR|DF)\s*-?\s*\d+"
    r")\b"
)
CONDO_REGEX = re.compile(
    r"\b(?:"
    r"COND|CONDOMINIO|CONDOMINIOS|RES|RESD|RESID|RESIDENCIAL|RESIDENCIAIS|"
    r"VL|VILA|VILAS|VILLAS|VILLAGE|"
    r"CJ|CONJ|CONJUNTO|CONJUNTOS|"
    r"LOT|LOTE|LOTES|LOTEAMENTO|LOTEAMENTOS|"
    r"JD|JARDIM|JARDINS|"
    r"PRQ|PQ|PARQUE|PARQUES|PARK|"
    r"CH|CHAC|CHACARA|CHACARAS|CHS|"
    r"RECANTO|PORTAL|ED|EDIFICIO|MORADA|VIVENDAS|GLEBA|GLEBAS|BALNEARIO|"
    r"ALTO|ALTOS|COLINA|COLINAS|TERRAS|BOSQUE|BOSQUES|BSQ|VALE|VALES|SOLAR|"
    r"NH|COHAB|ESTANCIA|FAZENDA|FAZ|SITIO|SITIOS|SIT|GRANJA|GRANJAS|MANSAO|MANSOES|"
    r"ASSENTAMENTO|ASSENTAMENTOS|ASSENT|"
    r"COMUNIDADE|COMUNIDADES|COMUNID|COM|"
    r"NUCLEO|NUCLEOS|NUC|"
    r"POVOADO|POVOADOS|POV|"
    r"AGROVILA|ALDEIA|FAVELA|MORRO|MRO|COLONIA|COL|"
    r"HABITACIONAL|HAB|CDHU|URBIS|ALPHAVILLE|PROMORAR|MUTIRAO|UR|CD|"
    r"ACAMP|ACAMPAMENTO|FL|GREEN\s+VILLE|"
    r"SETOR|ST|QUADRA|QUADRAS|QD|SUPERQUADRA|SQS|SQN"
    r")\b"
)


def extract_observation_and_range(
    complemento: str | None,
) -> tuple[str | None, str | None]:
    """Split complement into (raw_observation, raw_range)."""
    if not complemento or not str(complemento).strip():
        return None, None

    raw = str(complemento).strip()

    # 1. Parenthesized at start: (Obs) - Range or (Obs)
    m_start = RE_START_PAREN.match(raw)
    if m_start:
        obs_raw = m_start.group(1).strip()
        range_raw = m_start.group(2).strip() if m_start.group(2) else None
        if RE_LADO_ONLY.match(obs_raw):
            range_raw = f"- {obs_raw}" + (f" - {range_raw}" if range_raw else "")
            obs_raw = None
        return obs_raw, range_raw

    # 2. Parenthesized at end: - Range (Obs) or Range (Obs)
    m_end = RE_END_PAREN.search(raw)
    if m_end:
        obs_raw = m_end.group(1).strip()
        range_raw = raw[: m_end.start()].strip()
        if range_raw.startswith("-"):
            range_raw = range_raw[1:].strip()
        if RE_LADO_ONLY.match(obs_raw):
            range_raw = (f"{range_raw} - " if range_raw else "") + f"{obs_raw}"
            obs_raw = None
        return obs_raw, range_raw

    # 3. Starts with '-' -> Range only
    if raw.startswith("-"):
        return None, raw[1:].strip()

    # 4. Standalone text -> Obs only
    return raw, None


def classify_observation(obs_norm: str | None, is_km: bool = False) -> str | None:
    """Classify observation text into one of 4 master categories or None."""
    if not obs_norm:
        if is_km:
            return "KM_RODOVIA"
        return None

    # Suprime observações redundantes que contêm apenas dígitos (ex: '(1)', '(3)')
    if re.fullmatch(r"\d+", obs_norm):
        return None

    # Testa condomínios/vilas antes para evitar falsos positivos de fronteira ('Lot N Fronteira') ou rodovia ('Cj Estrada')
    if CONDO_REGEX.search(obs_norm):
        return "CONDOMINIO_VILA"

    if FRONTIER_REGEX.search(obs_norm):
        return "FRONTEIRA_MUNICIPAL"

    if is_km or KM_OBS_REGEX.search(obs_norm):
        return "KM_RODOVIA"

    return "LOCALIDADE_MARCO"


def parse_correios_complement(complemento: str | None) -> ParsedCorreiosComplement:
    """Parse a Correios complement string into structured range and observation fields."""
    if not complemento or not str(complemento).strip():
        return ParsedCorreiosComplement(
            tem_faixa=False,
            range_desc="RUA TODA",
            num_inicio=0,
            num_fim=999999999,
            lado=None,
            km_inicio=None,
            km_fim=None,
            observacao=None,
            obs_tipo=None,
        )

    raw = str(complemento).strip()
    obs_raw, range_raw = extract_observation_and_range(raw)
    obs_clean = clean_obs_text(obs_raw)

    range_desc = clean_range_desc(range_raw)
    tem_faixa = False
    num_inicio = 0
    num_fim = 999999999
    lado = None
    km_inicio = None
    km_fim = None

    is_km = "KM" in text_to_ascii(raw).upper()

    if range_raw and range_desc != "RUA TODA":
        tem_faixa = True
        r_ascii = text_to_ascii(range_raw).upper()

        # Check lado
        if RE_LADO_IMPAR.search(r_ascii):
            lado = "impar"
        elif RE_LADO_PAR.search(r_ascii):
            lado = "par"

        # Check KM
        if is_km:
            km_inicio, km_fim = parse_km_values(range_raw)
            num_inicio = 0
            num_fim = 999999999
        else:
            # de X a Y
            m_de_a = RE_RANGE_DE_A.search(r_ascii)
            if m_de_a:
                nums1 = [int(n) for n in RE_DIGITS.findall(m_de_a.group(1))]
                nums2 = [int(n) for n in RE_DIGITS.findall(m_de_a.group(2))]
                if nums1:
                    num_inicio = min(nums1)
                if nums2:
                    num_fim = max(nums2)
            else:
                # de X ao fim
                m_de_fim = RE_RANGE_DE_FIM.search(r_ascii)
                if m_de_fim:
                    nums1 = [int(n) for n in RE_DIGITS.findall(m_de_fim.group(1))]
                    if nums1:
                        num_inicio = min(nums1)
                    num_fim = 999999999
                else:
                    # ate Y
                    m_ate = RE_RANGE_ATE.search(r_ascii)
                    if m_ate:
                        nums2 = [int(n) for n in RE_DIGITS.findall(m_ate.group(1))]
                        num_inicio = 0
                        if nums2:
                            num_fim = max(nums2)
                    else:
                        # only side specified: '- lado par' or '- lado impar'
                        num_inicio = 0
                        num_fim = 999999999
    elif obs_clean and is_km:
        km_inicio, km_fim = parse_km_values(obs_clean)
        if km_inicio is not None:
            tem_faixa = True
            range_desc = (
                f"KM {km_inicio:g}"
                if km_inicio == km_fim
                else f"DO KM {km_inicio:g} AO KM {km_fim:g}"
            )
            if re.fullmatch(r"KM\s*[\d.,/]+", obs_clean, re.IGNORECASE):
                obs_clean = None

    # Observation classification
    obs_tipo = None
    if obs_clean:
        obs_tipo = classify_observation(obs_clean, is_km=is_km)
        if obs_tipo is None:
            obs_clean = None

    return ParsedCorreiosComplement(
        tem_faixa=tem_faixa,
        range_desc=range_desc,
        num_inicio=num_inicio,
        num_fim=num_fim,
        lado=lado,
        km_inicio=km_inicio,
        km_fim=km_fim,
        observacao=obs_clean,
        obs_tipo=obs_tipo,
    )
