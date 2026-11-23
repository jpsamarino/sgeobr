"""Testes Unitários Puros: Passo 06 - Migração de Logradouros (address).

Testa isoladamente em memória a lógica de normalização e processamento linha a linha
de logradouros (`process_logradouro_row` e `normalize_for_comparison`) sem dependência
de banco de dados DuckDB, arquivos em disco ou workers paralelos.
"""

import importlib

p06 = importlib.import_module("pipelines.06_migrate_logradouros")
normalize_for_comparison = p06.normalize_for_comparison
process_logradouro_row = p06.process_logradouro_row
_process_chunk_worker = p06._process_chunk_worker


def test_normalize_for_comparison():
    """Valida normalização de strings para comparação sem acento e maiúsculas."""
    assert normalize_for_comparison("São Paulo") == "SAO PAULO"
    assert normalize_for_comparison("Praça da Sé") == "PRACA DA SE"
    assert normalize_for_comparison(None) == ""
    assert normalize_for_comparison("") == ""


def test_process_row_empty_or_missing_fields():
    """Valida descarte quando logradouro ou localidade são nulos ou vazios."""
    # Logradouro vazio
    row_no_street = (
        "",
        "CENTRO",
        3106200,
        "30130000",
        "",
        "CENTRO",
        "30130000",
        1,
        -19.9,
        -43.9,
        10,
    )
    assert process_logradouro_row(row_no_street) == []

    # Localidade vazia
    row_no_neigh = (
        "RUA A",
        "",
        3106200,
        "30130000",
        "RUA A",
        "",
        "30130000",
        2,
        -19.9,
        -43.9,
        10,
    )
    assert process_logradouro_row(row_no_neigh) == []


def test_process_row_exact_match_generates_single_u():
    """Quando o registro original e o ajustado são idênticos, gera apenas 1 registro único ('U')."""
    row_exact = (
        "RUA SAO PAULO",  # logr
        "CENTRO",  # dsc_localidade
        3106200,  # cod_municipio
        "30130000",  # cep
        "RUA SAO PAULO",  # logradouro_ajuste
        "CENTRO",  # bairro_ajuste
        "30130000",  # cep_ajuste
        100,  # id_row
        -19.9320,  # ref_lat
        -43.9380,  # ref_lon
        5,  # qt_refs
    )
    res = process_logradouro_row(row_exact)
    assert len(res) == 1
    item = res[0]
    assert isinstance(item, p06.MigratedAddressRow)
    assert item.id == 100
    assert item.street_id == 100
    assert item.street_normalized == "RUA SAO PAULO"
    assert item.neighborhood_normalized == "CENTRO"
    assert item.city_code == 3106200
    assert item.zip_code == 30130000
    assert item.source_type == "U"
    assert item.qt_refs == 5


def test_process_row_adjusted_match_generates_o_and_a():
    """Quando o registro sofre ajuste de rua/bairro/CEP válido, gera 2 registros: 'O' (original) e 'A' (ajustado)."""
    row_adjusted = (
        "RUA AFONSO PENA",  # logr original
        "SAVASSI",  # dsc_localidade original
        3106200,  # cod_municipio
        "30130000",  # cep original
        "AVENIDA AFONSO PENA",  # logradouro_ajuste (mudou tipo)
        "FUNCIONARIOS",  # bairro_ajuste (mudou bairro)
        "30130002",  # cep_ajuste (mudou cep)
        200,  # id_row
        -19.9350,  # ref_lat
        -43.9400,  # ref_lon
        8,  # qt_refs
    )
    res = process_logradouro_row(row_adjusted)
    assert len(res) == 2

    orig, ajust = res[0], res[1]
    assert isinstance(orig, p06.MigratedAddressRow)
    assert isinstance(ajust, p06.MigratedAddressRow)
    # Original 'O'
    assert orig.source_type == "O"
    assert orig.street_normalized == "RUA AFONSO PENA"
    assert orig.neighborhood_normalized == "SAVASSI"
    assert orig.zip_code == 30130000

    # Ajustado 'A'
    assert ajust.source_type == "A"
    assert ajust.street_normalized == "AVENIDA AFONSO PENA"
    assert ajust.neighborhood_normalized == "FUNCIONARIOS"
    assert ajust.zip_code == 30130002


def test_process_row_ignores_fix_on_number_conflict():
    """Se o ajuste adicionar/mudar dígitos numéricos (ex: Rua 1 virando Rua 12), ignora o fix e gera 'U'."""
    row_conflict = (
        "RUA 1",  # logr original (1 dígito)
        "CENTRO",  # dsc_localidade
        3106200,  # cod_municipio
        "30130000",  # cep
        "RUA 12",  # logradouro_ajuste (2 dígitos -> qtd_new != qtd_old)
        "CENTRO",  # bairro_ajuste
        "30130001",  # cep_ajuste
        300,  # id_row
        -19.9400,  # ref_lat
        -43.9500,  # ref_lon
        2,  # qt_refs
    )
    res = process_logradouro_row(row_conflict)
    # Como os dígitos divergem (1 != 2), ignore_fix vira True -> gera apenas 'U'
    assert len(res) == 1
    assert res[0][10] == "U"
    assert res[0][2] == "RUA 1"


def test_process_row_ignores_fix_when_cep_ajuste_is_none():
    """Se cep_ajuste for nulo, ignora o fix e gera 'U'."""
    row_none_cep = (
        "RUA A",
        "CENTRO",
        3106200,
        "30130000",
        "RUA B",
        "CENTRO",
        None,  # cep_ajuste nulo
        400,
        -19.9400,
        -43.9500,
        1,
    )
    res = process_logradouro_row(row_none_cep)
    assert len(res) == 1
    assert res[0][10] == "U"
    assert res[0][2] == "RUA A"


def test_process_chunk_worker_batch():
    """Valida processamento em lote pelo worker."""
    batch = [
        (
            "RUA A",
            "CENTRO",
            3106200,
            "30130000",
            "RUA A",
            "CENTRO",
            "30130000",
            1,
            -19.9,
            -43.9,
            1,
        ),
        (
            "RUA B",
            "CENTRO",
            3106200,
            "30130000",
            "AVENIDA B",
            "CENTRO",
            "30130005",
            2,
            -19.9,
            -43.9,
            2,
        ),
    ]
    out = _process_chunk_worker(batch)
    # 1 'U' da primeira linha + 2 ('O' e 'A') da segunda linha = 3 tuplas
    assert len(out) == 3
