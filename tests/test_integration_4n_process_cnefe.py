"""Testes de Integração: Pipeline 4N - Processamento e Consolidação do CNEFE com DuckDB.

Valida a criação do lookup toponímico em Arrow, a consolidação em nível de número predial/medoide
e a comparação estatística com o DuckDB.
"""

import importlib
from pathlib import Path

import duckdb

from utils.db import get_row_count, table_exists

p4n = importlib.import_module("pipelines.4n_process_cnefe")
prepare_canonical_lookup = p4n.prepare_canonical_lookup
build_cnefe_address_processed_4n = p4n.build_cnefe_address_processed_4n
compare_cnefe_processed_tables = p4n.compare_cnefe_processed_tables


def test_4n_process_cnefe_pipeline_integration(tmp_path: Path):
    """Executa as etapas do Pipeline 4N em um banco DuckDB em memória/temporário."""
    test_db = tmp_path / "test_4n.duckdb"
    conn = duckdb.connect(str(test_db))

    try:
        # 1. Cria tabela cities_raw
        conn.execute("""
        CREATE TABLE cities_raw (
            city_code INTEGER,
            state_code VARCHAR,
            city_name VARCHAR,
            city_normalized VARCHAR,
            ddd VARCHAR,
            is_variant INTEGER
        );
        INSERT INTO cities_raw VALUES
        (3106200, 'MG', 'Belo Horizonte', 'BELO HORIZONTE', '31', 0);
        """)

        # 2. Cria tabela cnefe_raw com casos de teste
        conn.execute("""
        CREATE TABLE cnefe_raw (
            cod_municipio BIGINT,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            num_endereco VARCHAR,
            dsc_modificador VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord BIGINT
        );
        INSERT INTO cnefe_raw VALUES
        -- Caso 1: Prédio com 2 domicílios no nº 100 com título recuperável no radical
        (3106200, '30130000', 'SAVASSI', 'AV', NULL, 'DOUTOR ARNALDO', '100', NULL, -19.9320, -43.9380, 1),
        (3106200, '30130000', 'SAVASSI', 'AV', NULL, 'DOUTOR ARNALDO', '100', NULL, -19.9322, -43.9382, 1),
        -- Caso 2: Endereço S/N (num_endereco vazio -> 0)
        (3106200, '30130000', 'SAVASSI', 'RUA', 'PADRE', 'ANCHIETA', '', NULL, -19.9330, -43.9390, 1);
        """)

        # 3. Executa prepare_canonical_lookup
        prepare_canonical_lookup(conn)

        # 4. Executa build_cnefe_address_processed_4n
        build_cnefe_address_processed_4n(conn)

        assert table_exists(conn, "cnefe_address_processed_4n")
        assert get_row_count(conn, "cnefe_address_processed_4n") == 2

        # Verifica dados consolidados
        rows = conn.execute("""
            SELECT num_endereco, qtd_domicilios, tipo_canonico, titulo_canonico, radical_canonico, lado
            FROM cnefe_address_processed_4n
            ORDER BY num_endereco DESC
        """).fetchall()

        # Nº 100: consolidou 2 domicílios, recuperou título 'DOUTOR' e tipo 'AVENIDA', paridade 'PAR'
        assert rows[0][0] == 100
        assert rows[0][1] == 2
        assert rows[0][2] == "AVENIDA"
        assert rows[0][3] == "DOUTOR"
        assert rows[0][4] == "ARNALDO"
        assert rows[0][5] == "PAR"

        # Nº 0 (S/N): consolidou 1 domicílio, paridade NULL
        assert rows[1][0] == 0
        assert rows[1][1] == 1
        assert rows[1][2] == "RUA"
        assert rows[1][3] == "PADRE"
        assert rows[1][4] == "ANCHIETA"
        assert rows[1][5] is None

        # 5. Executa compare_cnefe_processed_tables sem erros
        compare_cnefe_processed_tables(conn)

    finally:
        conn.close()
