"""Testes de integração para o Pipeline 10: Criação e Agregação da Tabela street.

Valida a lógica de agregação SQL sobre a tabela address:
- Agrupamento por (street_id, city_code)
- Cálculo de qt_register_per_street (COUNT) e qtd_register (SUM qt_refs)
- Seleção do logradouro representativo e coordenadas via MAX(qt_refs)
- Isolamento correto entre diferentes municípios com o mesmo street_id
"""

import importlib

import duckdb
import pytest

pipe10 = importlib.import_module("pipelines.10_migrate_street")


@pytest.fixture
def mem_db():
    conn = duckdb.connect(":memory:")
    yield conn
    conn.close()


def test_migrate_street_aggregation_and_representative_coords(mem_db):
    """Testa se a agregação de street consolida contagens e elege a variante com maior qt_refs."""
    mem_db.execute("""
    CREATE TABLE address (
        street_id BIGINT,
        street_normalized VARCHAR,
        city_code BIGINT,
        qt_refs INTEGER,
        ref_latitude DOUBLE,
        ref_longitude DOUBLE
    );
    """)

    # Inserção de dados de teste:
    # street_id=1, city_code=3118601 (Contagem) com 3 registros:
    # A variante com max_qt_refs=150 ("R AFONSO PENA") deve ser a eleita
    mem_db.execute("""
    INSERT INTO address VALUES
        (1, 'RUA AFONSO PENA', 3118601, 50, -19.900, -43.900),
        (1, 'R AFONSO PENA',   3118601, 150, -19.920, -43.920),
        (1, 'RUA AFONSO PENA', 3118601, 20, -19.910, -43.910),
        (2, 'AVENIDA AMAZONAS', 3118601, 80, -19.800, -43.800);
    """)

    total_streets = pipe10.migrate_street(mem_db)

    assert total_streets == 2

    # Verifica o registro agregado do street_id=1
    row_street_1 = mem_db.execute("""
        SELECT street_id, street_normalized, city_code, qt_register_per_street, qtd_register, ref_latitude, ref_longitude
        FROM street
        WHERE street_id = 1
    """).fetchone()

    assert row_street_1 is not None
    assert row_street_1[0] == 1
    assert row_street_1[1] == "R AFONSO PENA"  # Variante com max_qt_refs (150)
    assert row_street_1[2] == 3118601
    assert row_street_1[3] == 3  # 3 registros agrupados
    assert row_street_1[4] == 220  # 50 + 150 + 20
    assert row_street_1[5] == pytest.approx(-19.920)
    assert row_street_1[6] == pytest.approx(-43.920)

    # Verifica o registro do street_id=2
    row_street_2 = mem_db.execute("""
        SELECT street_id, street_normalized, city_code, qt_register_per_street, qtd_register, ref_latitude, ref_longitude
        FROM street
        WHERE street_id = 2
    """).fetchone()

    assert row_street_2 is not None
    assert row_street_2[0] == 2
    assert row_street_2[1] == "AVENIDA AMAZONAS"
    assert row_street_2[2] == 3118601
    assert row_street_2[3] == 1
    assert row_street_2[4] == 80


def test_migrate_street_groups_by_city_code(mem_db):
    """Testa se o mesmo street_id em municípios distintos gera linhas separadas na tabela street."""
    mem_db.execute("""
    CREATE TABLE address (
        street_id BIGINT,
        street_normalized VARCHAR,
        city_code BIGINT,
        qt_refs INTEGER,
        ref_latitude DOUBLE,
        ref_longitude DOUBLE
    );
    """)

    # Mesmo street_id=10 em cidades diferentes
    mem_db.execute("""
    INSERT INTO address VALUES
        (10, 'RUA BRASIL', 3118601, 100, -19.90, -43.90),
        (10, 'RUA BRASIL', 3550308, 200, -23.55, -46.63);
    """)

    total_streets = pipe10.migrate_street(mem_db)
    assert total_streets == 2

    rows = mem_db.execute(
        "SELECT city_code, qtd_register FROM street ORDER BY city_code"
    ).fetchall()
    assert rows == [(3118601, 100), (3550308, 200)]
