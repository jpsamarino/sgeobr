"""Testes de Integração: Pipeline 5N - Cruzamento Consensual ibge_logr_5n com Correios.

Valida a Etapa 1 (construção da base de vias agregadas) e a Etapa 2 (cruzamento com lookups vetorizados).
"""

import importlib
from pathlib import Path

import duckdb

from utils.db import table_exists

p5n = importlib.import_module("pipelines.5n_process_ibge_logr")
step1_build_ibge_logr_5n = p5n.step1_build_ibge_logr_5n
step2_match_with_correios_5n = p5n.step2_match_with_correios_5n


def test_5n_process_ibge_logr_pipeline_integration(tmp_path: Path):
    """Executa as etapas 1 e 2 do Pipeline 5N em um banco DuckDB de teste."""
    test_db = tmp_path / "test_5n.duckdb"
    conn = duckdb.connect(str(test_db))

    try:
        # 1. Cria tabela cnefe_address_processed_4n
        conn.execute("""
        CREATE TABLE cnefe_address_processed_4n (
            uf VARCHAR,
            cod_municipio BIGINT,
            municipio_normalizado VARCHAR,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            dsc_localidade_normalizado VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            tipo_canonico VARCHAR,
            titulo_canonico VARCHAR,
            radical_canonico VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            num_endereco INTEGER,
            lado VARCHAR,
            dsc_modificador VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord BIGINT,
            qtd_domicilios BIGINT
        );
        INSERT INTO cnefe_address_processed_4n VALUES
        -- Via 1: Afonso Pena em BH
        ('MG', 3106200, 'BELO HORIZONTE', '30130000', 'SAVASSI', 'SAVASSI', 'AV', NULL, 'AFONSO PENA', 'AVENIDA', NULL, 'AFONSO PENA', 'AFONSO PENA', 'AV AFONSO PENA', 100, 'PAR', NULL, -19.9320, -43.9380, 1, 2),
        -- Via 2: Doutor Arnaldo com título recuperado
        ('MG', 3106200, 'BELO HORIZONTE', '30130000', 'SAVASSI', 'SAVASSI', 'AV', NULL, 'DOUTOR ARNALDO', 'AVENIDA', 'DOUTOR', 'ARNALDO', 'ARNALDO', 'AV DOUTOR ARNALDO', 200, 'PAR', NULL, -19.9325, -43.9385, 1, 1);
        """)

        # 2. Cria tabela correios_processed
        conn.execute("""
        CREATE TABLE correios_processed (
            cep VARCHAR,
            uf VARCHAR,
            municipio_normalizado VARCHAR,
            bairro_normalizado VARCHAR,
            tipo_cep VARCHAR,
            cep_especifico BOOLEAN,
            tipo_logradouro VARCHAR,
            titulo_logradouro VARCHAR,
            nome_logradouro VARCHAR,
            logradouro_normalizado VARCHAR,
            logradouro_completo VARCHAR,
            tipo_logradouro_oficial VARCHAR,
            tem_numero_sn VARCHAR,
            num_inicial INTEGER,
            num_final INTEGER,
            lado VARCHAR,
            radical_normalizado VARCHAR,
            radical_sem_numero VARCHAR,
            tem_numero_logr BOOLEAN,
            numero_logr INTEGER,
            tipo_numero_logr VARCHAR,
            obs_fronteira VARCHAR,
            obs_condominio VARCHAR,
            is_municipio_unico BOOLEAN
        );
        INSERT INTO correios_processed VALUES
        ('30130000', 'MG', 'BELO HORIZONTE', 'SAVASSI', 'LOGRADOURO', TRUE, 'AVENIDA', NULL, 'AFONSO PENA', 'AVENIDA AFONSO PENA', 'Avenida Afonso Pena', 'AVENIDA', 'AMBOS', 1, 1000, 'AMBOS', 'AFONSO PENA', 'AFONSO PENA', FALSE, NULL, NULL, NULL, NULL, FALSE),
        ('30130000', 'MG', 'BELO HORIZONTE', 'SAVASSI', 'LOGRADOURO', TRUE, 'AVENIDA', 'DOUTOR', 'ARNALDO', 'AVENIDA DOUTOR ARNALDO', 'Avenida Doutor Arnaldo', 'AVENIDA', 'AMBOS', 1, 1000, 'AMBOS', 'ARNALDO', 'ARNALDO', FALSE, NULL, NULL, NULL, NULL, FALSE);
        """)

        # 3. Executa Etapa 1: Construção de ibge_logr_5n
        total_created = step1_build_ibge_logr_5n(conn)
        assert total_created == 2
        assert table_exists(conn, "ibge_logr_5n")

        # 4. Executa Etapa 2: Cruzamento com Correios
        stats = step2_match_with_correios_5n(conn)
        assert stats["total"] == 2
        assert stats["cruzados"] >= 1

        # Valida que as vias receberam logradouro_ajuste oficial
        matched = conn.execute("""
            SELECT logr, logradouro_ajuste, match_method
            FROM ibge_logr_5n
            WHERE match_method IS NOT NULL
        """).fetchall()
        assert len(matched) >= 1

    finally:
        conn.close()
