"""Testes de Integração: Passo 09 - Migração e Centroide da Tabela cities.

Testa a criação da tabela cities no DuckDB a partir de cities_raw e o cálculo
do centroide municipal representativo baseado na maior densidade de vias em address.
"""

import importlib

import pytest

from utils.db import duckdb_session, get_row_count, table_exists

p09 = importlib.import_module("pipelines.09_migrate_cities")
migrate_cities = p09.migrate_cities


def test_migrate_cities_pipeline(tmp_path):
    """Valida carga de cities_raw e cálculo de coordenadas de referência pelo bairro/via mais densos."""
    test_db = tmp_path / "staging_test.duckdb"

    with duckdb_session(test_db) as conn:
        # 1. Cria mock de cities_raw
        conn.execute("""
        CREATE TABLE cities_raw (
            state_code VARCHAR,
            city_code INTEGER,
            city_name VARCHAR,
            city_normalized VARCHAR
        );
        INSERT INTO cities_raw VALUES
        ('MG', 3106200, 'Belo Horizonte', 'BELO HORIZONTE'),
        ('SP', 3550308, 'São Paulo', 'SAO PAULO'),
        ('AC', 1200013, 'Acrelândia', 'ACRELANDIA');
        """)

        # 2. Cria mock de address para BH e SP
        # Em BH:
        # - Bairro CENTRO tem 2 vias somando 150 qt_refs
        # - Bairro SAVASSI tem 1 via com 20 qt_refs
        # Logo, top_bairro é CENTRO.
        # No CENTRO:
        # - Via 1 (Afonso Pena): qt_refs = 100, lat = -19.9320, lon = -43.9380 (top_street)
        # - Via 2 (Amazonas): qt_refs = 50, lat = -19.9200, lon = -43.9400
        # Coordenada final de BH deve ser exatamente da Afonso Pena (-19.9320, -43.9380).
        conn.execute("""
        CREATE TABLE address (
            city_code INTEGER,
            neighborhood_normalized VARCHAR,
            neighborhood_name VARCHAR,
            street_normalized VARCHAR,
            ref_latitude DOUBLE,
            ref_longitude DOUBLE,
            qt_refs INTEGER
        );
        INSERT INTO address VALUES
        (3106200, 'CENTRO', 'Centro', 'AVENIDA AFONSO PENA', -19.9320, -43.9380, 100),
        (3106200, 'CENTRO', 'Centro', 'AVENIDA AMAZONAS', -19.9200, -43.9400, 50),
        (3106200, 'SAVASSI', 'Savassi', 'RUA SAO PEDRO', -19.9350, -43.9450, 20),
        (3550308, 'SE', 'Sé', 'PRACA DA SE', -23.5505, -46.6333, 500);
        """)

        # 3. Executa a migração
        updated_count = migrate_cities(conn)

        assert table_exists(conn, "cities")
        # 3 cidades no total
        assert get_row_count(conn, "cities") == 3
        # 2 cidades com coordenadas calculadas (BH e SP), Acrelândia sem vias permanece com 0.0
        assert updated_count == 2

        # 4. Verifica centroide de BH
        bh = conn.execute("""
            SELECT state_code, city_name, city_normalized, ref_latitude, ref_longitude
            FROM cities
            WHERE city_code = 3106200
        """).fetchone()

        assert bh[0] == "MG"
        assert bh[1] == "Belo Horizonte"
        assert bh[2] == "BELO HORIZONTE"
        assert pytest.approx(bh[3], 0.0001) == -19.9320
        assert pytest.approx(bh[4], 0.0001) == -43.9380

        # 5. Verifica centroide de SP
        sp = conn.execute("""
            SELECT ref_latitude, ref_longitude
            FROM cities
            WHERE city_code = 3550308
        """).fetchone()
        assert pytest.approx(sp[0], 0.0001) == -23.5505
        assert pytest.approx(sp[1], 0.0001) == -46.6333

        # 6. Verifica Acrelândia (sem endereços)
        ac = conn.execute("""
            SELECT ref_latitude, ref_longitude
            FROM cities
            WHERE city_code = 1200013
        """).fetchone()
        assert ac[0] == 0.0
        assert ac[1] == 0.0
