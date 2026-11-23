"""Testes Unitários Puros: Passo 03 - Processamento dos Correios.

Testa isoladamente em memória a função de normalização `normalize_correios_row`
sem dependência de banco de dados DuckDB, arquivos em disco ou I/O.
"""

import importlib

import pytest

p03 = importlib.import_module("pipelines.03_process_correios")
RawCorreiosRow = p03.RawCorreiosRow
normalize_correios_row = p03.normalize_correios_row


def test_normalize_standard_street_with_number_range():
    """Valida logradouro comum com faixa numérica e lado par."""
    raw = RawCorreiosRow(
        cep="30130000",
        logradouro="Avenida Afonso Pena",
        complemento="- de 1002 a 2000 - lado par",
        bairro="Centro",
        municipio="Belo Horizonte",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.cep == "30130000"
    assert norm.tipo_cep == "LOGRADOURO"
    assert norm.cep_especifico is False
    assert norm.logradouro == "AVENIDA AFONSO PENA"
    assert norm.tipo_logradouro == "AVENIDA"
    assert norm.radical_logradouro == "AFONSO PENA"
    assert norm.num_inicio == 1002
    assert norm.num_fim == 2000
    assert norm.lado == "par"
    assert norm.range_desc == "DE 1002 A 2000 - LADO PAR"
    assert norm.bairro == "CENTRO"
    assert norm.municipio == "BELO HORIZONTE"
    assert norm.uf == "MG"
    assert norm.observacao is None


def test_normalize_highway_with_km():
    """Valida rodovia com trecho por quilometragem fracionada."""
    raw = RawCorreiosRow(
        cep="32000000",
        logradouro="Rodovia Fernão Dias",
        complemento="- do Km 519,002 ao Km 529,998 - lado par",
        bairro="Industrial",
        municipio="Contagem",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.tipo_logradouro == "RODOVIA"
    assert norm.radical_logradouro == "FERNAO DIAS"
    assert pytest.approx(norm.km_inicio, 0.001) == 519.002
    assert pytest.approx(norm.km_fim, 0.001) == 529.998
    assert norm.lado == "par"


def test_normalize_municipio_unico_without_street():
    """Valida município de CEP único onde o logradouro e bairro são nulos."""
    raw = RawCorreiosRow(
        cep="69935000",
        logradouro=None,
        complemento=None,
        bairro=None,
        municipio="Assis Brasil",
        uf="AC",
    )
    norm = normalize_correios_row(raw)

    assert norm.tipo_cep == "MUNICIPIO_UNICO"
    assert norm.cep_especifico is False
    assert norm.logradouro == ""
    assert norm.bairro == ""
    assert norm.municipio == "ASSIS BRASIL"
    assert norm.range_desc == "MUNICIPIO"
    assert norm.num_inicio == 0
    assert norm.num_fim == 999999999


def test_normalize_special_address_agency_with_number():
    """Valida unidade dos Correios que traz o número predial no nome da via."""
    raw = RawCorreiosRow(
        cep="35200970",
        logradouro="Avenida Raul Soares 17",
        complemento=None,
        bairro="Centro",
        municipio="Aimorés",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.tipo_cep == "UNIDADE_CORREIOS"
    assert norm.cep_especifico is True
    assert norm.logradouro == "AVENIDA RAUL SOARES"
    assert norm.num_inicio == 17
    assert norm.num_fim == 17
    assert norm.range_desc == "NUMERO 17"


def test_normalize_special_address_large_user_with_number():
    """Valida grande usuário dos Correios com número no nome."""
    raw = RawCorreiosRow(
        cep="48005905",
        logradouro="Rua Manoel Vitorino 368",
        complemento=None,
        bairro="Catu",
        municipio="Alagoinhas",
        uf="BA",
    )
    norm = normalize_correios_row(raw)

    assert norm.tipo_cep == "GRANDE_USUARIO"
    assert norm.cep_especifico is True
    assert norm.logradouro == "RUA MANOEL VITORINO"
    assert norm.num_inicio == 368
    assert norm.num_fim == 368
    assert norm.range_desc == "NUMERO 368"


def test_normalize_special_address_agency_sn():
    """Valida agência comunitária sem número (s/n)."""
    raw = RawCorreiosRow(
        cep="35212970",
        logradouro="Rua Principal, s/n",
        complemento=None,
        bairro="Penha do Capim",
        municipio="Aimorés",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.tipo_cep == "UNIDADE_CORREIOS"
    assert norm.cep_especifico is True
    assert norm.logradouro == "RUA PRINCIPAL"
    assert norm.num_inicio == 0
    assert norm.num_fim == 0
    assert norm.range_desc == "S/N"


def test_normalize_with_frontier_observation():
    """Valida extração de observação semântica de fronteira municipal."""
    raw = RawCorreiosRow(
        cep="32000001",
        logradouro="Rua Rio Comprido",
        complemento="- até 399/400 (trecho posterior pertence a(o) Belo Horizonte)",
        bairro="Eldorado",
        municipio="Contagem",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.num_fim == 400
    assert norm.obs_tipo == "FRONTEIRA_MUNICIPAL"
    assert norm.observacao == "TRECHO POSTERIOR PERTENCE A BELO HORIZONTE"


def test_normalize_with_condo_observation():
    """Valida complemento com anotação de condomínio/vila residencial."""
    raw = RawCorreiosRow(
        cep="32000002",
        logradouro="Rua das Palmeiras",
        complemento="(Residencial Parque Arrudas)",
        bairro="Eldorado",
        municipio="Contagem",
        uf="MG",
    )
    norm = normalize_correios_row(raw)

    assert norm.obs_tipo == "CONDOMINIO_VILA"
    assert norm.observacao == "RESIDENCIAL PARQUE ARRUDAS"
    assert norm.range_desc == "RUA TODA"


def test_normalize_numbers_to_digits_conversion():
    """Valida conversão de números por extenso para algarismos arábicos."""
    raw = RawCorreiosRow(
        cep="12345678",
        logradouro="Rua Sete de Setembro",
        complemento=None,
        bairro="Centro",
        municipio="Juazeiro",
        uf="BA",
    )
    norm = normalize_correios_row(raw)

    assert norm.logradouro == "RUA 7 DE SETEMBRO"
    assert norm.radical_logradouro == "7 DE SETEMBRO"
