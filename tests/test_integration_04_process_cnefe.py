import importlib

import pytest

from utils.db import duckdb_session, get_row_count, table_exists

p04 = importlib.import_module("pipelines.04_process_cnefe")
build_cnefe_address_processed = p04.build_cnefe_address_processed


def test_04_process_cnefe_pipeline(tmp_path):
    test_db = tmp_path / "staging_test.duckdb"

    with duckdb_session(test_db) as conn:
        # 1. Cria cities_raw mock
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
        (1100015, 'RO', 'Alta Floresta D''Oeste', 'ALTA FLORESTA D''OESTE', '69', 0),
        (3106200, 'MG', 'Belo Horizonte', 'BELO HORIZONTE', '31', 0);
        """)

        # 2. Cria cnefe_raw mock com vários cenários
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
        -- Prédio com 3 apartamentos no nº 500 (deve colapsar para 1 linha com qtd_domicilios = 3 e medoide)
        -- Centroide: avg_lat = -19.9320, avg_lon = -43.9380
        -- Ponto 1: dist_sq = (-19.9310 - (-19.9320))^2 + (-43.9380 - (-43.9380))^2 = 0.000001
        -- Ponto 2 (medoide exato): dist_sq = 0
        -- Ponto 3: dist_sq = (-19.9330 - (-19.9320))^2 + (-43.9380 - (-43.9380))^2 = 0.000001
        (3106200, '30130000', 'SAVASSI', 'AVENIDA', NULL, 'AFONSO PENA', '500', NULL, -19.9310, -43.9380, 1),
        (3106200, '30130000', 'SAVASSI', 'AVENIDA', NULL, 'AFONSO PENA', '500', NULL, -19.9320, -43.9380, 1),
        (3106200, '30130000', 'SAVASSI', 'AVENIDA', NULL, 'AFONSO PENA', '500', NULL, -19.9330, -43.9380, 1),

        -- Casa ímpar comum com título (Rua São Pedro, 101)
        (3106200, '30130000', 'CENTRO', 'RUA', 'SAO', 'PEDRO', '101', NULL, -19.9350, -43.9400, 1),

        -- Endereço sem número ('S/N' e '0' devem virar num_endereco = 0, lado = NULL)
        (1100015, '76954000', 'PRINCESA ISABEL', 'RUA', NULL, 'SALVADOR', 'S/N', 'SN', -11.9288, -62.0072, 1),
        (1100015, '76954000', 'PRINCESA ISABEL', 'RUA', NULL, 'SALVADOR', '0', 'SN', -11.9289, -62.0073, 1),

        -- Rodovia com KM estruturado
        (1100015, '76954000', 'RURAL', 'RODOVIA', NULL, 'BR 364', '18', 'KM', -11.9500, -62.0100, 1),

        -- Registro com nv_geo_coord = 4 (deve ser IGNORADO pelo filtro nv_geo_coord IN (1, 2, 3))
        (3106200, '30130000', 'CENTRO', 'RUA', NULL, 'INVALIDA', '999', NULL, -19.9999, -43.9999, 4),

        -- Registro com latitude nula (deve ser ignorado)
        (3106200, '30130000', 'CENTRO', 'RUA', NULL, 'SEM COORD', '10', NULL, NULL, NULL, 1);
        """)

        # Executa o pipeline
        build_cnefe_address_processed(conn)

        assert table_exists(conn, "cnefe_address_processed")

        # Total esperado:
        # 1 (Afonso Pena 500) + 1 (São Pedro 101) + 1 (Salvador 0) + 1 (BR 364 18) = 4 endereços consolidados
        assert get_row_count(conn, "cnefe_address_processed") == 4

        # 1. Verifica Prédio na Afonso Pena 500 (Medoide, contagem e lado par)
        row_predio = conn.execute("""
            SELECT uf, cod_municipio, municipio_normalizado, cep, dsc_localidade,
                   dsc_localidade_normalizado, nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr,
                   radical_normalizado, logradouro_normalizado, num_endereco, lado,
                   latitude, longitude, nv_geo_coord, qtd_domicilios
            FROM cnefe_address_processed
            WHERE cod_municipio = 3106200 AND num_endereco = 500
        """).fetchone()

        assert row_predio[0] == "MG"
        assert row_predio[1] == 3106200
        assert row_predio[2] == "BELO HORIZONTE"
        assert row_predio[3] == "30130000"
        assert row_predio[4] == "SAVASSI"
        assert row_predio[5] == "SAVASSI"
        assert row_predio[6] == "AVENIDA"
        assert row_predio[7] is None
        assert row_predio[8] == "AFONSO PENA"
        assert row_predio[9] == "AFONSO PENA"
        assert row_predio[10] == "AVENIDA AFONSO PENA"
        assert row_predio[11] == 500
        assert row_predio[12] == "PAR"
        # O medoide selecionado deve ser exatamente o ponto central (-19.9320, -43.9380)
        assert pytest.approx(row_predio[13], 0.0001) == -19.9320
        assert pytest.approx(row_predio[14], 0.0001) == -43.9380
        assert row_predio[15] == 1
        assert row_predio[16] == 3  # 3 apartamentos agrupados!

        # 2. Verifica Rua São Pedro (Título, radical e lado ímpar)
        row_pedro = conn.execute("""
            SELECT nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr,
                   radical_normalizado, logradouro_normalizado, num_endereco, lado, qtd_domicilios
            FROM cnefe_address_processed
            WHERE cod_municipio = 3106200 AND num_endereco = 101
        """).fetchone()

        assert row_pedro[0] == "RUA"
        assert row_pedro[1] == "SAO"
        assert row_pedro[2] == "PEDRO"
        assert row_pedro[3] == "SAO PEDRO"
        assert row_pedro[4] == "RUA SAO PEDRO"
        assert row_pedro[5] == 101
        assert row_pedro[6] == "IMPAR"
        assert row_pedro[7] == 1

        # 3. Verifica Sem-Número (S/N -> num_endereco = 0, lado = NULL, qtd_domicilios = 2)
        row_sn = conn.execute("""
            SELECT num_endereco, lado, qtd_domicilios, dsc_modificador
            FROM cnefe_address_processed
            WHERE cod_municipio = 1100015 AND nom_seglogr = 'SALVADOR'
        """).fetchone()

        assert row_sn[0] == 0
        assert row_sn[1] is None
        assert row_sn[2] == 2
        assert row_sn[3] == "SN"

        # 4. Verifica Rodovia KM (dsc_modificador = 'KM', num_endereco = 18)
        row_km = conn.execute("""
            SELECT num_endereco, dsc_modificador, logradouro_normalizado
            FROM cnefe_address_processed
            WHERE cod_municipio = 1100015 AND nom_seglogr = 'BR 364'
        """).fetchone()

        assert row_km[0] == 18
        assert row_km[1] == "KM"
        assert row_km[2] == "RODOVIA BR 364"
