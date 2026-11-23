"""Testes de integração para o Pipeline 11: Criação e Extração da Tabela neighborhood.

Valida a lógica de agregação SQL sobre a tabela address:
- Extração de bairros únicos por município
- Cálculo de centroide geodésico representativo (ponto mais próximo da média espacial)
- Descarte correto de registros sem nome de bairro ou sem coordenadas válidas
- Particionamento correto entre diferentes bairros e municípios
"""

import importlib

import duckdb
import pytest

pipe11 = importlib.import_module("pipelines.11_migrate_neighborhoods")


@pytest.fixture
def mem_db():
    conn = duckdb.connect(":memory:")
    yield conn
    conn.close()


def test_migrate_neighborhoods_centroid_selection(mem_db):
    """Testa se o ponto mais próximo do centroide médio do bairro é eleito como representativo."""
    mem_db.execute("""
    CREATE TABLE address (
        neighborhood_normalized VARCHAR,
        neighborhood_name VARCHAR,
        city_code BIGINT,
        ref_latitude DOUBLE,
        ref_longitude DOUBLE
    );
    """)

    # Bairro CENTRO em Contagem (3118601) com 3 pontos alinhados:
    # Ponto 1: (-19.90, -43.90)
    # Ponto 2: (-19.92, -43.92)  <-- Centroide exato
    # Ponto 3: (-19.94, -43.94)
    # Média: lat=-19.92, lon=-43.92. Ponto 2 tem distância 0 ao centroide.
    mem_db.execute("""
    INSERT INTO address VALUES
        ('CENTRO', 'Centro', 3118601, -19.90, -43.90),
        ('CENTRO', 'Centro', 3118601, -19.92, -43.92),
        ('CENTRO', 'Centro', 3118601, -19.94, -43.94);
    """)

    total_neighborhoods = pipe11.migrate_neighborhoods(mem_db)
    assert total_neighborhoods == 1

    row = mem_db.execute("""
        SELECT neighborhood_normalized, neighborhood_name, city_code, ref_latitude, ref_longitude
        FROM neighborhood
        WHERE neighborhood_normalized = 'CENTRO'
    """).fetchone()

    assert row is not None
    assert row[0] == "CENTRO"
    assert row[1] == "Centro"
    assert row[2] == 3118601
    assert row[3] == pytest.approx(-19.92)
    assert row[4] == pytest.approx(-43.92)


def test_migrate_neighborhoods_filters_nulls_and_partitions_cities(mem_db):
    """Testa se registros nulos são descartados e municípios distintos são isolados."""
    mem_db.execute("""
    CREATE TABLE address (
        neighborhood_normalized VARCHAR,
        neighborhood_name VARCHAR,
        city_code BIGINT,
        ref_latitude DOUBLE,
        ref_longitude DOUBLE
    );
    """)

    mem_db.execute("""
    INSERT INTO address VALUES
        -- Bairro válido Cidade 1
        ('ELDORADO', 'Eldorado', 3118601, -19.93, -44.03),
        -- Mesmo bairro na Cidade 2
        ('ELDORADO', 'Eldorado', 3550308, -23.60, -46.70),
        -- Outro bairro Cidade 1
        ('CENTRO', 'Centro', 3118601, -19.91, -43.91),
        -- Registros inválidos (devem ser ignorados)
        (NULL, NULL, 3118601, -19.90, -43.90),
        ('SEM COORD', 'Sem Coord', 3118601, NULL, -43.90),
        ('SEM COORD 2', 'Sem Coord 2', 3118601, -19.90, NULL);
    """)

    total_neighborhoods = pipe11.migrate_neighborhoods(mem_db)
    assert total_neighborhoods == 3

    rows = mem_db.execute("""
        SELECT neighborhood_normalized, city_code
        FROM neighborhood
        ORDER BY city_code, neighborhood_normalized
    """).fetchall()

    assert rows == [("CENTRO", 3118601), ("ELDORADO", 3118601), ("ELDORADO", 3550308)]
