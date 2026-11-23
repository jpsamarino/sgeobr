"""Testes unitários para utils/prefixes.py."""

from utils.prefixes import deduplicate_street_prefix, extract_street_radical


def test_extract_street_radical():
    prefix, title, radical = extract_street_radical("RUA DOUTOR ARNALDO")
    assert prefix == "RUA"
    assert title == "DOUTOR"
    assert radical == "ARNALDO"

    prefix, title, radical = extract_street_radical("AVENIDA BRASIL")
    assert prefix == "AVENIDA"
    assert title == ""
    assert radical == "BRASIL"

    prefix, title, radical = extract_street_radical("QUINZE DE NOVEMBRO")
    assert prefix == ""
    assert title == ""
    assert radical == "QUINZE DE NOVEMBRO"


def test_extract_street_radical_edge_cases():
    assert extract_street_radical("") == ("", "", "")
    assert extract_street_radical(None) == ("", "", "")

    prefix, title, radical = extract_street_radical(
        "AVENIDA NOSSA SENHORA DE COPACABANA"
    )
    assert prefix == "AVENIDA"
    assert title == "NOSSA SENHORA"
    assert radical == "DE COPACABANA"

    # Only prefix
    prefix, title, radical = extract_street_radical("RUA")
    assert prefix == "RUA"
    assert title == ""
    assert radical == "RUA"


def test_audit_titles_and_prefixes():
    # Militares, nobiliárquicos e eclesiásticos
    p, t, r = extract_street_radical("Rua Tenente Tobias")
    assert p == "RUA" and t == "TENENTE" and r == "TOBIAS"

    p, t, r = extract_street_radical("Avenida Marechal Deodoro")
    assert p == "AVENIDA" and t == "MARECHAL" and r == "DEODORO"

    p, t, r = extract_street_radical("Praça Barão de Mauá")
    assert p == "PRACA" and t == "BARAO" and r == "DE MAUA"

    p, t, r = extract_street_radical("Rua Frei Gabriel da Veiga")
    assert p == "RUA" and t == "FREI" and r == "GABRIEL DA VEIGA"

    # Títulos múltiplos consecutivos
    p, t, r = extract_street_radical("Rua Professor Doutor Nivaldo Zollner")
    assert p == "RUA" and t == "PROFESSOR DOUTOR" and r == "NIVALDO ZOLLNER"

    # Tipos com ordinais
    p, t, r = extract_street_radical("1ª Travessa São Roque")
    assert p == "1A TRAVESSA" and t == "SAO" and r == "ROQUE"

    p, t, r = extract_street_radical("2ª Avenida Central")
    assert p == "2A AVENIDA" and t == "" and r == "CENTRAL"

    # Tipos urbanos
    p, t, r = extract_street_radical("Servidão das Acácias")
    assert p == "SERVIDAO" and t == "" and r == "DAS ACACIAS"

    p, t, r = extract_street_radical("Viela Boa Esperança")
    assert p == "VIELA" and t == "" and r == "BOA ESPERANCA"

    # Deduplicação de prefixo repetido
    p, t, r = extract_street_radical("Quadra Quadra 31")
    assert p == "QUADRA" and t == "" and r == "31"


def test_deduplicate_street_prefix():
    # Duplicações comuns nos Correios
    assert deduplicate_street_prefix("Quadra Quadra 101") == "Quadra 101"
    assert deduplicate_street_prefix("Rua Rua 3") == "Rua 3"
    assert (
        deduplicate_street_prefix("Avenida Avenida Flamboyant") == "Avenida Flamboyant"
    )
    assert (
        deduplicate_street_prefix("Condomínio Condominio Residencial Jardins de Anahy")
        == "Condominio Residencial Jardins de Anahy"
    )
    assert deduplicate_street_prefix("Quadra Quadra Quadra 46") == "Quadra 46"

    # Preserva palavras não-duplicadas e nomes toponímicos com prefixos parecidos
    assert deduplicate_street_prefix("Rua Ruanda") == "Rua Ruanda"
    assert (
        deduplicate_street_prefix("Quadra 307 Norte Alameda 10")
        == "Quadra 307 Norte Alameda 10"
    )
    assert deduplicate_street_prefix("Avenida Brasil") == "Avenida Brasil"

    # Edge cases
    assert deduplicate_street_prefix("") == ""
    assert deduplicate_street_prefix(None) == ""
