import re

from utils.text import normalize_text

STREET_PREFIXES = {
    "RUA",
    "R",
    "AVENIDA",
    "AV",
    "TRAVESSA",
    "TRAV",
    "TRV",
    "ALAMEDA",
    "AL",
    "PRACA",
    "PC",
    "RODOVIA",
    "ROD",
    "ESTRADA",
    "EST",
    "VIADUTO",
    "VIA",
    "BECO",
    "BC",
    "PASSARELA",
    "PASSAGEM",
    "PAS",
    "LARGO",
    "LG",
    "LOTEAMENTO",
    "CONDOMINIO",
    "COND",
    "RESIDENCIAL",
    "RES",
    "QUADRA",
    "QD",
    "SETOR",
    "ST",
    # Tipos urbanos identificados na auditoria nacional dos Correios
    "VILA",
    "VIELA",
    "SERVIDAO",
    "SRV",
    "CAMINHO",
    "CAM",
    "ESCADARIA",
    "ESC",
    "CONJUNTO",
    "CONJ",
    "CJ",
    "ACESSO",
    "ACS",
    "AREA",
    "LADEIRA",
    "LAD",
    "MODULO",
    "MOD",
    "TRECHO",
    "TRC",
    "NUCLEO",
    "NUC",
    "CHACARA",
    "CHAC",
    "CH",
    "BLOCO",
    "BL",
    "RAMAL",
    "JARDINETE",
    "PRAIA",
    "EIXO",
    "GALERIA",
    "COLONIA",
    "VEREDA",
    "FAVELA",
    "ESPLANADA",
    "CORREDOR",
    "PASSO",
    "PARQUE",
    "PQ",
    "BOULEVARD",
    "BVD",
}

TITLES = {
    # Títulos acadêmicos e profissionais
    "DOUTOR",
    "DR",
    "DOUTORA",
    "DRA",
    "PROFESSOR",
    "PROF",
    "PROFESSORA",
    "PROFA",
    "ENGENHEIRO",
    "ENG",
    "ARQUITETO",
    "ARQ",
    "MESTRE",
    "POETA",
    "MAESTRO",
    # Religiosos
    "PADRE",
    "PE",
    "PASTOR",
    "PR",
    "FREI",
    "MONSENHOR",
    "MONS",
    "CONEGO",
    "MADRE",
    "IRMA",
    "IRMAO",
    "CARDEAL",
    "PAPA",
    "BISPO",
    "ARCEBISPO",
    "SANTO",
    "SANTA",
    "STA",
    "SAO",
    "DOM",
    "DONA",
    "NSA",
    "NOSSA SENHORA",
    # Militares e Segurança
    "MARECHAL",
    "MAL",
    "ALMIRANTE",
    "ALM",
    "BRIGADEIRO",
    "BRIG",
    "GENERAL",
    "GEN",
    "CORONEL",
    "CEL",
    "TENENTE CORONEL",
    "TEN CEL",
    "MAJOR",
    "MAJ",
    "CAPITAO",
    "CAP",
    "TENENTE",
    "TEN",
    "SUBTENENTE",
    "SUBTEN",
    "SARGENTO",
    "SGT",
    "CABO",
    "CB",
    "SOLDADO",
    "SD",
    "COMANDANTE",
    "CMTE",
    "DELEGADO",
    "DEL",
    # Nobreza e Honoríficos
    "BARAO",
    "BARONESA",
    "VISCONDE",
    "VISCONDESSA",
    "CONDE",
    "CONDESSA",
    "MARQUES",
    "MARQUESA",
    "DUQUE",
    "DUQUESA",
    "PRINCESA",
    "PRINCIPE",
    "INFANTE",
    "COMENDADOR",
    # Cargos Públicos e Políticos
    "PRESIDENTE",
    "PRES",
    "GOVERNADOR",
    "GOV",
    "SENADOR",
    "SEN",
    "DEPUTADO",
    "DEP",
    "PREFEITO",
    "PREF",
    "VEREADOR",
    "VER",
    "MINISTRO",
    "MIN",
    "DESEMBARGADOR",
    "DES",
    "JUIZ",
    "CONSELHEIRO",
}

RE_ORDINAL_PREFIX = re.compile(r"^(\d+)(?:A|O|RA|RO|ª|º)$")


NEIGHBORHOOD_PREFIXES = {
    "VILA",
    "JARDIM",
    "PARQUE",
    "RESIDENCIAL",
    "CONJUNTO",
    "BAIRRO",
    "SETOR",
    "CHACARA",
    "LOTEAMENTO",
    "ALTO",
    "NOVO",
    "NOVA",
}


def strip_neighborhood_prefix(bairro: str | None) -> str:
    """Remove standard neighborhood prefixes while preserving single-token names.
    Examples:
      - 'VILA MARIANA' -> 'MARIANA'
      - 'CONJUNTO RESIDENCIAL STORIL' -> 'STORIL'
      - 'JARDIM DAS FLORES' -> 'DAS FLORES'
      - 'CENTRO' -> 'CENTRO'
      - 'VILA' -> 'VILA'
    """
    if not bairro:
        return ""
    tokens = normalize_text(bairro).split()
    while len(tokens) > 1 and tokens[0] in NEIGHBORHOOD_PREFIXES:
        tokens.pop(0)
    return " ".join(tokens)


def extract_street_radical(street_name: str | None) -> tuple[str, str, str]:
    """Split street into (prefix, title, radical)."""
    norm = normalize_text(street_name)
    if not norm:
        return "", "", ""
    tokens = norm.split()
    prefix = ""
    start_idx = 0

    # 1. Prefixo com ordinal (ex: '1A TRAVESSA', '2A AVENIDA')
    if (
        len(tokens) > 1
        and RE_ORDINAL_PREFIX.match(tokens[0])
        and tokens[1] in STREET_PREFIXES
    ):
        prefix = f"{tokens[0]} {tokens[1]}"
        start_idx = 2
    elif tokens and tokens[0] in STREET_PREFIXES:
        prefix = tokens[0]
        start_idx = 1

    # 2. Títulos múltiplos/compostos consecutivos (ex: 'PROFESSOR DOUTOR', 'PADRE MONSENHOR')
    title_tokens = []
    while start_idx < len(tokens):
        if (
            len(tokens) > start_idx + 1
            and f"{tokens[start_idx]} {tokens[start_idx + 1]}" in TITLES
        ):
            title_tokens.append(f"{tokens[start_idx]} {tokens[start_idx + 1]}")
            start_idx += 2
        elif tokens[start_idx] in TITLES:
            title_tokens.append(tokens[start_idx])
            start_idx += 1
        else:
            break

    title = " ".join(title_tokens)

    # 3. Deduplicar prefixo repetido no início do radical (ex: 'QUADRA QUADRA 31' -> '31')
    if prefix and start_idx < len(tokens) and tokens[start_idx] == prefix.split()[-1]:
        start_idx += 1

    radical = " ".join(tokens[start_idx:]) if start_idx < len(tokens) else norm
    return prefix, title, radical


def deduplicate_street_prefix(street_name: str | None) -> str:
    """Remove duplicação acidental de tipo de logradouro na base postal (ex: DNE Correios).
    Exemplos:
      - 'Quadra Quadra 101' -> 'Quadra 101'
      - 'Rua Rua 3' -> 'Rua 3'
      - 'Avenida Avenida Flamboyant' -> 'Avenida Flamboyant'
    Preserva palavras não-idênticas:
      - 'Rua Ruanda' -> 'Rua Ruanda' (preservado)
      - 'Quadra 307 Norte Alameda 10' -> preservado
    """
    if not street_name:
        return ""
    tokens = street_name.strip().split()
    while len(tokens) >= 2:
        norm_first = normalize_text(tokens[0])
        norm_second = normalize_text(tokens[1])
        if norm_first in STREET_PREFIXES and norm_first == norm_second:
            tokens.pop(0)
        else:
            break
    return " ".join(tokens)
