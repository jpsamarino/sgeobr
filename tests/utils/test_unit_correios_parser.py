"""Testes unitários para utils/correios_parser.py."""

import pytest

from utils.correios_parser import (
    classify_cep_type,
    parse_correios_complement,
    parse_special_address,
)


def test_parse_null_and_empty():
    res = parse_correios_complement(None)
    assert res.tem_faixa is False
    assert res.range_desc == "RUA TODA"
    assert res.num_inicio == 0
    assert res.num_fim == 999999999
    assert res.lado is None
    assert res.km_inicio is None
    assert res.km_fim is None
    assert res.observacao is None
    assert res.obs_tipo is None

    res_empty = parse_correios_complement("")
    assert res_empty.tem_faixa is False
    assert res_empty.range_desc == "RUA TODA"


def test_parse_standard_number_ranges():
    # de 1002 a 2000 - lado par
    r1 = parse_correios_complement("- de 1002 a 2000 - lado par")
    assert r1.tem_faixa is True
    assert r1.range_desc == "DE 1002 A 2000 - LADO PAR"
    assert r1.num_inicio == 1002
    assert r1.num_fim == 2000
    assert r1.lado == "par"
    assert r1.observacao is None
    assert r1.obs_tipo is None

    # ate 500
    r2 = parse_correios_complement("- até 500")
    assert r2.tem_faixa is True
    assert r2.range_desc == "ATE 500"
    assert r2.num_inicio == 0
    assert r2.num_fim == 500
    assert r2.lado is None

    # de 101/102 ao fim
    r3 = parse_correios_complement("- de 101/102 ao fim")
    assert r3.tem_faixa is True
    assert r3.range_desc == "DE 101/102 AO FIM"
    assert r3.num_inicio == 101
    assert r3.num_fim == 999999999
    assert r3.lado is None

    # de 2375 a 3119 - lado impar
    r4 = parse_correios_complement("- de 2375 a 3119 - lado ímpar")
    assert r4.tem_faixa is True
    assert r4.range_desc == "DE 2375 A 3119 - LADO IMPAR"
    assert r4.num_inicio == 2375
    assert r4.num_fim == 3119
    assert r4.lado == "impar"

    # only side: - lado ímpar
    r5 = parse_correios_complement("- lado ímpar")
    assert r5.tem_faixa is True
    assert r5.range_desc == "LADO IMPAR"
    assert r5.num_inicio == 0
    assert r5.num_fim == 999999999
    assert r5.lado == "impar"


def test_parse_highway_km():
    # do Km 519,002 ao Km 529,998 - lado par
    r1 = parse_correios_complement("- do Km 519,002 ao Km 529,998 - lado par")
    assert r1.tem_faixa is True
    assert "DO KM 519" in r1.range_desc
    assert r1.num_inicio == 0
    assert r1.num_fim == 999999999
    assert r1.lado == "par"
    assert pytest.approx(r1.km_inicio, 0.001) == 519.002
    assert pytest.approx(r1.km_fim, 0.001) == 529.998
    assert r1.obs_tipo is None
    assert r1.observacao is None

    # ate Km 13,600
    r2 = parse_correios_complement("- até Km 13,600")
    assert r2.tem_faixa is True
    assert pytest.approx(r2.km_inicio, 0.001) == 0.0
    assert pytest.approx(r2.km_fim, 0.001) == 13.6
    assert r2.obs_tipo is None
    assert r2.observacao is None

    # (SP 147) - do Km 27,000 ao Km 37,000
    r3 = parse_correios_complement("(SP 147) - do Km 27,000 ao Km 37,000")
    assert r3.tem_faixa is True
    assert pytest.approx(r3.km_inicio, 0.001) == 27.0
    assert pytest.approx(r3.km_fim, 0.001) == 37.0
    assert r3.observacao == "SP 147"
    assert r3.obs_tipo == "KM_RODOVIA"

    # (KM 05 da Rod. JK)
    r4 = parse_correios_complement("(KM 05 da Rod. JK)")
    assert r4.tem_faixa is True
    assert pytest.approx(r4.km_inicio, 0.001) == 5.0
    assert pytest.approx(r4.km_fim, 0.001) == 5.0
    assert r4.observacao is not None and "KM 05" in r4.observacao
    assert r4.obs_tipo == "KM_RODOVIA"


def test_audit_identified_edge_cases():
    # 1. (L Impar) treated as side, not observation
    r1 = parse_correios_complement("(L Impar)")
    assert r1.tem_faixa is True
    assert r1.lado == "impar"
    assert r1.observacao is None
    assert r1.obs_tipo is None

    # 2. Quadra ranges
    r2 = parse_correios_complement("- de Quadra 6 a Quadra 14")
    assert r2.tem_faixa is True
    assert r2.num_inicio == 6
    assert r2.num_fim == 14

    r2b = parse_correios_complement("- até Quadra 10")
    assert r2b.tem_faixa is True
    assert r2b.num_inicio == 0
    assert r2b.num_fim == 10

    # 3. Frontier: Continua em
    r3 = parse_correios_complement("(Continua em São Gonçalo) - lado par")
    assert r3.lado == "par"
    assert r3.obs_tipo == "FRONTEIRA_MUNICIPAL"
    assert r3.observacao == "CONTINUA EM SAO GONCALO"

    # 4. Condo with 'Fronteira' in name
    r4 = parse_correios_complement("(Lot N Fronteira)")
    assert r4.obs_tipo == "CONDOMINIO_VILA"

    # 5. Redundant digits like (1) or (3)
    r5 = parse_correios_complement("(1)")
    assert r5.observacao is None
    assert r5.obs_tipo is None

    # 6. KM in parentheses (Km 12)
    r6 = parse_correios_complement("(Km 12)")
    assert r6.tem_faixa is True
    assert pytest.approx(r6.km_inicio, 0.001) == 12.0
    assert pytest.approx(r6.km_fim, 0.001) == 12.0
    assert r6.range_desc == "KM 12"

    # Slashed KM range (e.g. odd/even meter boundaries)
    r5 = parse_correios_complement("- do Km 400,201/400,202 ao Km 400,699/400,700")
    assert r5.tem_faixa is True
    assert pytest.approx(r5.km_inicio, 0.001) == 400.201
    assert pytest.approx(r5.km_fim, 0.001) == 400.700
    assert r5.obs_tipo is None
    assert r5.observacao is None


def test_km_parser_fail_fast_on_invalid():
    from utils.correios_parser import _parse_km_float

    with pytest.raises(ValueError):
        _parse_km_float("abc")

    with pytest.raises(ValueError):
        _parse_km_float("")


def test_parse_condo_and_vilas():
    r1 = parse_correios_complement("(Residencial Parque Arrudas)")
    assert r1.tem_faixa is False
    assert r1.range_desc == "RUA TODA"
    assert r1.observacao == "RESIDENCIAL PARQUE ARRUDAS"
    assert r1.obs_tipo == "CONDOMINIO_VILA"

    r2 = parse_correios_complement("(Vila Itália)")
    assert r2.tem_faixa is False
    assert r2.observacao == "VILA ITALIA"
    assert r2.obs_tipo == "CONDOMINIO_VILA"

    r3 = parse_correios_complement("(Conjunto Columbia)")
    assert r3.tem_faixa is False
    assert r3.observacao == "CONJUNTO COLUMBIA"
    assert r3.obs_tipo == "CONDOMINIO_VILA"

    # (Jd Nazareth) - até 420/421
    r4 = parse_correios_complement("(Jd Nazareth) - até 420/421")
    assert r4.tem_faixa is True
    assert r4.range_desc == "ATE 420/421"
    assert r4.num_inicio == 0
    assert r4.num_fim == 421
    assert r4.observacao == "JD NAZARETH"
    assert r4.obs_tipo == "CONDOMINIO_VILA"


def test_parse_frontier_municipal():
    r1 = parse_correios_complement(
        "- até 399/400 (trecho posterior pertence a(o) Belo Horizonte)"
    )
    assert r1.tem_faixa is True
    assert r1.range_desc == "ATE 399/400"
    assert r1.num_inicio == 0
    assert r1.num_fim == 400
    assert r1.observacao == "TRECHO POSTERIOR PERTENCE A BELO HORIZONTE"
    assert r1.obs_tipo == "FRONTEIRA_MUNICIPAL"

    r2 = parse_correios_complement(
        "- de 1503 ao fim - lado ímpar (lado par pertence a(o) São Paulo)"
    )
    assert r2.tem_faixa is True
    assert r2.range_desc == "DE 1503 AO FIM - LADO IMPAR"
    assert r2.num_inicio == 1503
    assert r2.num_fim == 999999999
    assert r2.lado == "impar"
    assert r2.observacao == "LADO PAR PERTENCE A SAO PAULO"
    assert r2.obs_tipo == "FRONTEIRA_MUNICIPAL"

    # Border between Olinda and Recife without 'pertence'
    r3 = parse_correios_complement("(Trecho inicial, Recife) - de 204/205 ao fim")
    assert r3.tem_faixa is True
    assert r3.obs_tipo == "FRONTEIRA_MUNICIPAL"
    assert r3.observacao is not None and "RECIFE" in r3.observacao


def test_parse_localidade_marco():
    r1 = parse_correios_complement("Comércio")
    assert r1.tem_faixa is False
    assert r1.range_desc == "RUA TODA"
    assert r1.observacao == "COMERCIO"
    assert r1.obs_tipo == "LOCALIDADE_MARCO"

    r2 = parse_correios_complement("Centro")
    assert r2.tem_faixa is False
    assert r2.observacao == "CENTRO"
    assert r2.obs_tipo == "LOCALIDADE_MARCO"

    r3 = parse_correios_complement("(Terminal Rodoviário)")
    assert r3.tem_faixa is False
    assert r3.observacao == "TERMINAL RODOVIARIO"
    assert r3.obs_tipo == "LOCALIDADE_MARCO"


def test_classify_cep_type():
    assert classify_cep_type("35200000", has_street=False) == ("MUNICIPIO_UNICO", False)
    assert classify_cep_type("30130000", has_street=True) == ("LOGRADOURO", False)
    assert classify_cep_type("69901130", has_street=True) == ("LOGRADOURO", False)
    assert classify_cep_type("48005905", has_street=True) == ("GRANDE_USUARIO", True)
    assert classify_cep_type("35200970", has_street=True) == ("UNIDADE_CORREIOS", True)
    assert classify_cep_type("35212970", has_street=True) == ("UNIDADE_CORREIOS", True)
    assert classify_cep_type("69902992", has_street=True) == ("CAIXA_POSTAL", True)
    assert classify_cep_type("01000999", has_street=True) == ("UNIDADE_CORREIOS", True)
    assert classify_cep_type("12345965", has_street=True) == ("PROMOCIONAL", True)


def test_parse_special_address():
    # Number with space: Avenida Raul Soares 17
    st, n1, n2, desc = parse_special_address("Avenida Raul Soares 17")
    assert st == "Avenida Raul Soares"
    assert n1 == 17
    assert n2 == 17
    assert desc == "NUMERO 17"

    # Number with unit: Praça Raul Soares 16 Loja 01
    st, n1, n2, desc = parse_special_address("Praça Raul Soares 16 Loja 01")
    assert st == "Praça Raul Soares"
    assert n1 == 16
    assert n2 == 16
    assert desc == "NUMERO 16 LOJA 01"

    # Number with comma: Rua São José, 202
    st, n1, n2, desc = parse_special_address("Rua São José, 202")
    assert st == "Rua São José"
    assert n1 == 202
    assert n2 == 202
    assert desc == "NUMERO 202"

    # Without number (s/n): Rua Principal, s/n
    st, n1, n2, desc = parse_special_address("Rua Principal, s/n")
    assert st == "Rua Principal"
    assert n1 == 0
    assert n2 == 0
    assert desc == "S/N"

    # Grande Usuário: Rua Manoel Vitorino 368
    st, n1, n2, desc = parse_special_address("Rua Manoel Vitorino 368")
    assert st == "Rua Manoel Vitorino"
    assert n1 == 368
    assert n2 == 368
    assert desc == "NUMERO 368"
