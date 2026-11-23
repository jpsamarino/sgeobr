"""Testes Unitários Puros: Pipeline 4N - Derivação Toponímica Canônica CNEFE.

Valida a lógica em memória de recuperação e canonicidade de tipo, título e radical
(ex: derivação de 'NOSSA SENHORA', 'DOUTOR', exceção 'JUIZ DE FORA' e termos bloqueados).
"""

import importlib

p4n = importlib.import_module("pipelines.4n_process_cnefe")
derive_canonical_street = p4n.derive_canonical_street


def test_derive_canonical_street_with_explicit_title():
    """Valida derivação quando o IBGE já forneceu o título explicitamente."""
    res = derive_canonical_street(
        tipo_raw="R",
        titulo_raw="DR",
        radical_raw="ARNALDO",
    )
    assert res.tipo_canonico == "RUA"
    assert res.titulo_canonico == "DOUTOR"
    assert res.radical_canonico == "ARNALDO"


def test_derive_canonical_street_recovers_single_word_title():
    """Valida recuperação de títulos de 1 palavra omitidos no campo nom_titulo_seglogr."""
    res = derive_canonical_street(
        tipo_raw="RUA",
        titulo_raw="",
        radical_raw="DOUTOR ARNALDO",
    )
    assert res.titulo_canonico == "DOUTOR"
    assert res.radical_canonico == "ARNALDO"

    res_padre = derive_canonical_street(
        tipo_raw="AV",
        titulo_raw="",
        radical_raw="PADRE ANCHIETA",
    )
    assert res_padre.tipo_canonico == "AVENIDA"
    assert res_padre.titulo_canonico == "PADRE"
    assert res_padre.radical_canonico == "ANCHIETA"


def test_derive_canonical_street_recovers_two_word_title():
    """Valida recuperação de títulos compostos de 2 palavras (ex: NOSSA SENHORA, TENENTE CORONEL)."""
    res = derive_canonical_street(
        tipo_raw="AV",
        titulo_raw="",
        radical_raw="NOSSA SENHORA DE COPACABANA",
    )
    assert res.tipo_canonico == "AVENIDA"
    assert res.titulo_canonico == "NOSSA SENHORA"
    assert res.radical_canonico == "DE COPACABANA"


def test_derive_canonical_street_ignores_blocked_ambiguous_terms():
    """Garante que termos ambíguos bloqueados (ex: VERA, PR, MAR, DEL) não sejam extraídos como títulos."""
    res = derive_canonical_street(
        tipo_raw="RUA",
        titulo_raw="",
        radical_raw="VERA CRUZ",
    )
    assert res.titulo_canonico == ""
    assert res.radical_canonico == "VERA CRUZ"


def test_derive_canonical_street_geographic_exception_juiz_de_fora():
    """Garante a exceção geográfica de Juiz de Fora (não deve interpretar 'JUIZ' como título)."""
    res = derive_canonical_street(
        tipo_raw="RUA",
        titulo_raw="",
        radical_raw="JUIZ DE FORA",
    )
    assert res.titulo_canonico == ""
    assert res.radical_canonico == "JUIZ DE FORA"


def test_derive_canonical_street_standard_street_without_title():
    """Valida vias comuns sem títulos."""
    res = derive_canonical_street(
        tipo_raw="RUA",
        titulo_raw="",
        radical_raw="SETE DE SETEMBRO",
    )
    assert res.tipo_canonico == "RUA"
    assert res.titulo_canonico == ""
    assert res.radical_canonico == "SETE DE SETEMBRO"
