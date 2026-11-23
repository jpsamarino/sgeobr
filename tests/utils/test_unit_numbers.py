"""Testes unitários para utils/numbers.py."""

from utils.numbers import (
    build_numeric_radicals_lookup,
    contains_written_or_roman_numbers,
    convert_written_and_roman_numbers,
    extract_street_numbers,
    has_road_code,
    is_date_context,
)


def test_convert_written_and_roman_numbers():
    assert convert_written_and_roman_numbers("RUA PEDRO II") == "RUA PEDRO 2"
    assert convert_written_and_roman_numbers("RUA DOIS DE JULHO") == "RUA 2 DE JULHO"
    assert (
        convert_written_and_roman_numbers("AVENIDA SETE DE SETEMBRO")
        == "AVENIDA 7 DE SETEMBRO"
    )
    assert (
        convert_written_and_roman_numbers("RUA VINTE E QUATRO DE MAIO")
        == "RUA 24 DE MAIO"
    )
    assert convert_written_and_roman_numbers("RUA QUARENTA E DOIS") == "RUA 42"


def test_convert_written_and_roman_numbers_edge_cases():
    assert convert_written_and_roman_numbers("") == ""
    assert convert_written_and_roman_numbers(None) == ""


def test_audit_numbers_and_single_roman():
    # Proteção de letras isoladas (Blocos, Conjuntos, Ruas alfabéticas e Iniciais)
    assert convert_written_and_roman_numbers("SQS 415 BLOCO I") == "SQS 415 BLOCO I"
    assert convert_written_and_roman_numbers("CONJUNTO I") == "CONJUNTO I"
    assert convert_written_and_roman_numbers("MODULO I") == "MODULO I"
    assert convert_written_and_roman_numbers("AREA ESPECIAL V") == "AREA ESPECIAL V"
    assert convert_written_and_roman_numbers("RUA I") == "RUA I"
    assert convert_written_and_roman_numbers("RUA V") == "RUA V"
    assert convert_written_and_roman_numbers("RUA X") == "RUA X"
    assert (
        convert_written_and_roman_numbers("RUA PAULO V MOREIRA")
        == "RUA PAULO V MOREIRA"
    )

    # Conversão legítima de Romanos
    assert convert_written_and_roman_numbers("DOM PEDRO I") == "DOM PEDRO 1"
    assert convert_written_and_roman_numbers("DOM PEDRO II") == "DOM PEDRO 2"
    assert convert_written_and_roman_numbers("PAPA PAULO VI") == "PAPA PAULO 6"
    assert convert_written_and_roman_numbers("PIO XII") == "PIO 12"

    # Centenas e Milhares por extenso
    assert convert_written_and_roman_numbers("RUA CENTO E VINTE E SEIS") == "RUA 126"
    assert convert_written_and_roman_numbers("RUA TREZENTOS E TRES") == "RUA 303"
    assert (
        convert_written_and_roman_numbers("RUA QUATROCENTOS E SESSENTA E TRES")
        == "RUA 463"
    )
    assert convert_written_and_roman_numbers("RUA MIL QUINHENTOS E SETE") == "RUA 1507"
    assert (
        convert_written_and_roman_numbers("RUA OITO MIL DUZENTOS E CATORZE")
        == "RUA 8214"
    )
    assert convert_written_and_roman_numbers("RUA DECIMA QUINTA") == "RUA 15"
    assert (
        convert_written_and_roman_numbers("AVENIDA VINTE QUATRO DE MAIO")
        == "AVENIDA 24 DE MAIO"
    )


def test_contains_written_or_roman_numbers():
    assert contains_written_or_roman_numbers("QUINZE DE NOVEMBRO") is True
    assert contains_written_or_roman_numbers("PEDRO II") is True
    assert contains_written_or_roman_numbers("RUA VINTE E QUATRO") is True
    assert contains_written_or_roman_numbers("BRASIL") is False
    assert contains_written_or_roman_numbers("") is False
    assert contains_written_or_roman_numbers(None) is False


def test_build_numeric_radicals_lookup():
    radicals = ["BRASIL", "PEDRO II", "SETE DE SETEMBRO", "CENTRO"]
    lookup = build_numeric_radicals_lookup(radicals)
    assert ("PEDRO II", "PEDRO 2") in lookup
    assert ("SETE DE SETEMBRO", "7 DE SETEMBRO") in lookup
    assert not any(p[0] == "BRASIL" for p in lookup)
    assert not any(p[0] == "CENTRO" for p in lookup)


def test_is_date_context():
    assert is_date_context("RUA QUINZE DE NOVEMBRO") is True
    assert is_date_context("AVENIDA SETE DE SETEMBRO") is True
    assert is_date_context("DOIS DE JULHO") is True
    assert is_date_context("RUA 24 DE MAIO") is True
    assert is_date_context("RUA DEZESSEIS") is False
    assert is_date_context("AVENIDA BRASIL") is False
    assert is_date_context("") is False
    assert is_date_context(None) is False


def test_has_road_code():
    assert has_road_code("RODOVIA BR 101") is True
    assert has_road_code("BR-116") is True
    assert has_road_code("RODOVIA SP 330") is True
    assert has_road_code("MG 010") is True
    assert has_road_code("RS 118") is True
    assert has_road_code("SC-401") is True
    assert has_road_code("GO 020") is True
    assert has_road_code("RUA SAO PAULO") is False
    assert has_road_code("AVENIDA MINAS GERAIS") is False
    assert has_road_code("") is False
    assert has_road_code(None) is False


def test_extract_street_numbers():
    assert extract_street_numbers("RUA 14") == [14]
    assert extract_street_numbers("RUA 14A") == [14]
    assert extract_street_numbers("RUA 14B") == [14]
    assert extract_street_numbers("QUADRA 12 LOTE 5") == [12, 5]
    assert extract_street_numbers("RUA DEZESSEIS") == [16]
    assert extract_street_numbers("RUA TRINTA E DOIS") == [32]
    assert extract_street_numbers("RUA XIV") == [14]
    assert extract_street_numbers("DOM PEDRO II") == [2]
    # Contexto de data não extrai números de dia/mês
    assert extract_street_numbers("RUA QUINZE DE NOVEMBRO") == []
    assert extract_street_numbers("RUA 24 DE MAIO") == []
    assert extract_street_numbers("AVENIDA BRASIL") == []
    assert extract_street_numbers("") == []
    assert extract_street_numbers(None) == []
