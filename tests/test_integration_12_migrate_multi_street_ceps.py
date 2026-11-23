"""Testes de integração para o Pipeline 12: Criação da Tabela multi_street_ceps.

Valida a identificação de CEPs genéricos / múltiplos sobre a tabela address:
- Detecção e contagem correta de logradouros distintos (COUNT DISTINCT street_id)
- Respeito ao limiar padrão (> 10 logradouros) e casos de borda (exatamente 10)
- Descarte de CEPs nulos, negativos ou zerados
- Suporte a limiar parametrizável
"""

import importlib

import duckdb
import pytest

pipe12 = importlib.import_module("pipelines.12_migrate_multi_street_ceps")


@pytest.fixture
def mem_db():
    conn = duckdb.connect(":memory:")
    yield conn
    conn.close()


def test_migrate_multi_street_ceps_default_threshold(mem_db):
    """Testa se apenas CEPs com mais de 10 vias distintas são selecionados."""
    mem_db.execute("""
    CREATE TABLE address (
        zip_code BIGINT,
        street_id BIGINT
    );
    """)

    # CEP 32000000 tem 11 vias distintas (deve entrar)
    # Inclui linhas repetidas com o mesmo street_id para testar o COUNT(DISTINCT)
    inserts = []
    for s_id in range(1, 12):
        inserts.append(f"(32000000, {s_id})")
        inserts.append(f"(32000000, {s_id})")  # Duplicata intencional

    # CEP 32000001 tem exatamente 10 vias distintas (deve ficar de fora pois > 10)
    for s_id in range(1, 11):
        inserts.append(f"(32000001, {s_id})")

    # CEP 32000002 tem apenas 2 vias distintas (deve ficar de fora)
    inserts.append("(32000002, 1)")
    inserts.append("(32000002, 2)")

    mem_db.execute(f"INSERT INTO address VALUES {', '.join(inserts)};")

    total_ceps = pipe12.migrate_multi_street_ceps(mem_db)
    assert total_ceps == 1

    row = mem_db.execute(
        "SELECT zip_code, street_count FROM multi_street_ceps"
    ).fetchone()
    assert row is not None
    assert row[0] == 32000000
    assert row[1] == 11


def test_migrate_multi_street_ceps_filters_invalid_zips_and_custom_threshold(mem_db):
    """Testa descarte de CEPs inválidos e funcionamento com limiar customizado."""
    mem_db.execute("""
    CREATE TABLE address (
        zip_code BIGINT,
        street_id BIGINT
    );
    """)

    # CEPs inválidos (NULL, 0, negativo) com múltiplas vias
    mem_db.execute("""
    INSERT INTO address VALUES
        (NULL, 1), (NULL, 2), (NULL, 3),
        (0, 1), (0, 2), (0, 3),
        (-1, 1), (-1, 2), (-1, 3),
        -- CEP válido com 3 vias distintas
        (31186000, 101), (31186000, 102), (31186000, 103);
    """)

    # Com limiar default (10), nenhum deve entrar
    total_default = pipe12.migrate_multi_street_ceps(mem_db)
    assert total_default == 0

    # Com limiar customizado min_street_count=2, apenas o 31186000 deve entrar
    total_custom = pipe12.migrate_multi_street_ceps(mem_db, min_street_count=2)
    assert total_custom == 1

    rows = mem_db.execute(
        "SELECT zip_code, street_count FROM multi_street_ceps"
    ).fetchall()
    assert rows == [(31186000, 3)]
