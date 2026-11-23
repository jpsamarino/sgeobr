"""Testes unitários para utils/br_special_characters.py."""

from utils.br_special_characters import (
    add_br_special_address,
    add_br_special_characters,
    title_case,
)


def test_add_br_special_characters():
    # Palavras com acentuação brasileira restaurada
    assert add_br_special_characters("paixao") == "paixão"
    assert add_br_special_characters("sao") == "são"
    assert add_br_special_characters("praca") == "praça"

    # Palavras sem acento mantidas
    assert add_br_special_characters("brasil") == "brasil"
    assert add_br_special_characters("rua") == "rua"


def test_title_case_preserves_connectors():
    # Conectores ("da", "de", "do", "e", etc.) devem permanecer em minúsculas
    assert title_case("Praça da Sé") == "Praça da Sé"
    assert title_case("Rua do Carmo") == "Rua do Carmo"
    assert title_case("Avenida Sete de Setembro") == "Avenida Sete de Setembro"
    assert title_case("Rua Vinte e Quatro de Maio") == "Rua Vinte e Quatro de Maio"


def test_add_br_special_address():
    # Endereços em caixa alta sem acento convertidos para Title Case acentuado
    assert add_br_special_address("RUA DA PAIXAO") == "Rua da Paixão"
    assert add_br_special_address("AVENIDA BRASIL") == "Avenida Brasil"
    assert add_br_special_address("RUA DA CONCEICAO") == "Rua da Conceição"
    assert add_br_special_address("RUA SAO PAULO") == "Rua São Paulo"
