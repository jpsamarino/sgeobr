"""Testes de Integração: Passo 07 - Migração de Coordenadas Prediais (geo_locations).

Testa a criação da tabela geo_locations a partir do cruzamento relacional entre
os pontos do CNEFE (cnefe_address_processed) e as vias únicas (ibge_logr) no DuckDB.
"""

import importlib

import pytest

from utils.db import duckdb_session, get_row_count, table_exists

p07 = importlib.import_module("pipelines.07_migrate_geo_locations")
migrate_geo_locations = p07.migrate_geo_locations


def test_migrate_geo_locations_pipeline(tmp_path):
    """Valida o hash-join entre cnefe_address_processed e ibge_logr criando geo_locations."""
    test_db = tmp_path / "staging_test.duckdb"

    with duckdb_session(test_db) as conn:
        # 1. Cria mock de cnefe_address_processed_4n
        conn.execute("""
        CREATE TABLE cnefe_address_processed_4n (
            cod_municipio INTEGER,
            dsc_localidade_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            cep VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            num_endereco INTEGER,
            latitude DOUBLE,
            longitude DOUBLE
        );
        INSERT INTO cnefe_address_processed_4n VALUES
        (3106200, 'CENTRO', 'AVENIDA AFONSO PENA', '30130000', 'AVENIDA', NULL, 'AFONSO PENA', 100, -19.9310, -43.9380),
        (3106200, 'CENTRO', 'AVENIDA AFONSO PENA', '30130000', 'AVENIDA', NULL, 'AFONSO PENA', 200, -19.9320, -43.9380),
        (3106200, 'SAVASSI', 'RUA SAO PEDRO', '30130001', 'RUA', 'SAO', 'PEDRO', 50, -19.9350, -43.9400),
        -- Ponto com coordenadas nulas (deve ser ignorado)
        (3106200, 'SAVASSI', 'RUA SAO PEDRO', '30130001', 'RUA', 'SAO', 'PEDRO', 99, NULL, NULL),
        -- Ponto órfão sem par em ibge_logr_5n (deve ser descartado pelo INNER JOIN)
        (3106200, 'SAVASSI', 'RUA INEXISTENTE', '30130999', 'RUA', NULL, 'INEXISTENTE', 1, -19.9999, -43.9999);
        """)

        # 2. Cria mock de ibge_logr_5n
        conn.execute("""
        CREATE TABLE ibge_logr_5n (
            id BIGINT,
            cod_municipio INTEGER,
            dsc_localidade_normalizado VARCHAR,
            logr VARCHAR,
            cep VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR
        );
        INSERT INTO ibge_logr_5n VALUES
        (1001, 3106200, 'CENTRO', 'AVENIDA AFONSO PENA', '30130000', 'AVENIDA', NULL, 'AFONSO PENA'),
        (1002, 3106200, 'SAVASSI', 'RUA SAO PEDRO', '30130001', 'RUA', 'SAO', 'PEDRO');
        """)

        # 3. Executa a migração
        total = migrate_geo_locations(conn)

        assert table_exists(conn, "geo_locations")
        # 2 pontos da Afonso Pena + 1 ponto da São Pedro = 3 pontos (o nulo foi filtrado)
        assert total == 3
        assert get_row_count(conn, "geo_locations") == 3

        # 4. Verifica colunas e integridade referencial
        rows = conn.execute("""
            SELECT address_id, street_id, address_number, latitude, longitude
            FROM geo_locations
            ORDER BY address_id, address_number
        """).fetchall()

        # Afonso Pena nº 100 (street_id = 1001)
        assert rows[0][0] == 1001
        assert rows[0][1] == 1001
        assert rows[0][2] == 100
        assert pytest.approx(rows[0][3], 0.0001) == -19.9310
        assert pytest.approx(rows[0][4], 0.0001) == -43.9380

        # Afonso Pena nº 200 (street_id = 1001)
        assert rows[1][0] == 1001
        assert rows[1][1] == 1001
        assert rows[1][2] == 200

        # São Pedro nº 50 (street_id = 1002)
        assert rows[2][0] == 1002
        assert rows[2][1] == 1002
        assert rows[2][2] == 50


def test_migrate_geo_locations_fallback_tables(tmp_path):
    """Valida compatibilidade quando as tabelas possuem os nomes legados cnefe_address_processed e ibge_logr."""
    test_db = tmp_path / "staging_fallback.duckdb"

    with duckdb_session(test_db) as conn:
        conn.execute("""
        CREATE TABLE cnefe_address_processed (
            cod_municipio INTEGER,
            dsc_localidade_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            cep VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            num_endereco INTEGER,
            latitude DOUBLE,
            longitude DOUBLE
        );
        INSERT INTO cnefe_address_processed VALUES
        (1100015, 'CENTRO', 'RUA BRASIL', '76954000', 'RUA', NULL, 'BRASIL', 10, -11.92, -61.99);

        CREATE TABLE ibge_logr (
            id BIGINT,
            cod_municipio INTEGER,
            dsc_localidade_normalizado VARCHAR,
            logr VARCHAR,
            cep VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR
        );
        INSERT INTO ibge_logr VALUES
        (5001, 1100015, 'CENTRO', 'RUA BRASIL', '76954000', 'RUA', NULL, 'BRASIL');
        """)

        total = migrate_geo_locations(conn)
        assert total == 1
        row = conn.execute(
            "SELECT address_id, street_id, address_number FROM geo_locations"
        ).fetchone()
        assert row[0] == 5001
        assert row[1] == 5001
        assert row[2] == 10
