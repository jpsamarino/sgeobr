"""Testes unitários para utils/text.py."""

from utils.text import normalize_text, sanitize_street_name, text_to_ascii


def test_text_to_ascii():
    assert text_to_ascii("São Paulo") == "Sao Paulo"
    assert text_to_ascii("Praça da Sé, 100 - Centro") == "Praca da Se, 100 - Centro"
    assert text_to_ascii("ÁÉÍÓÚçãõ") == "AEIOUcao"
    assert text_to_ascii(None) == ""
    assert text_to_ascii("") == ""
    assert text_to_ascii("áàâãäéèêëíìîïóòôõöúùûüçñ") == "aaaaaeeeeiiiiooooouuuucn"
    assert text_to_ascii("ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑ") == "AAAAAEEEEIIIIOOOOOUUUUCN"


def test_normalize_text():
    assert normalize_text("  rua   são paulo  ") == "RUA SAO PAULO"
    assert normalize_text("Avenida Dr. Arnaldo, nº 123") == "AVENIDA DR ARNALDO 123"
    assert normalize_text(None) == ""
    assert normalize_text("") == ""
    assert normalize_text("   ") == ""
    assert normalize_text("Rua 9 de Julho, n° 45") == "RUA 9 DE JULHO 45"
    assert (
        normalize_text("Alameda Santos, N. 1000, Bloco B")
        == "ALAMEDA SANTOS 1000 BLOCO B"
    )
    assert normalize_text("Rua Nova, no. 50") == "RUA NOVA 50"
    assert (
        normalize_text("Praça da Sé, 100 - Centro (SP)") == "PRACA DA SE 100 CENTRO SP"
    )


def test_sanitize_street_name():
    assert (
        sanitize_street_name("Rua Alexandre Sendim, nº 100 - Parque Bitarú")
        == "Rua Alexandre Sendim"
    )
    assert sanitize_street_name("Avenida Brasil, 500") == "Avenida Brasil"
    assert sanitize_street_name("Praça Inácio S/N") == "Praça Inácio"
    assert sanitize_street_name("Rodovia BR-101 s/n.") == "Rodovia BR-101"
    assert sanitize_street_name("Rua das Flores S N") == "Rua das Flores"
    assert sanitize_street_name("Rua 15 de Novembro") == "Rua 15 de Novembro"
    assert sanitize_street_name(None) == ""
    assert sanitize_street_name("") == ""
