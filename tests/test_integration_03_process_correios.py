import importlib

import pytest

from utils.db import duckdb_session, get_row_count, table_exists

p03 = importlib.import_module("pipelines.03_process_correios")
build_correios_processed = p03.build_correios_processed


def test_process_correios_pipeline(tmp_path):
    test_db = tmp_path / "staging_test.duckdb"

    with duckdb_session(test_db) as conn:
        conn.execute("""
        CREATE TABLE correios_raw (
            cep VARCHAR,
            logradouro VARCHAR,
            complemento VARCHAR,
            bairro VARCHAR,
            municipio VARCHAR,
            uf VARCHAR
        );
        INSERT INTO correios_raw VALUES
        ('01001000', 'Praça da Sé', NULL, 'Sé', 'São Paulo', 'SP'),
        ('30130000', 'Avenida Afonso Pena', '- de 1002 a 2000 - lado par', 'Centro', 'Belo Horizonte', 'MG'),
        ('30130001', 'Avenida Afonso Pena', '- de 1001 a 1999 - lado ímpar', 'Centro', 'Belo Horizonte', 'MG'),
        ('30130002', 'Avenida Afonso Pena', '- de 2001 ao fim', 'Funcionários', 'Belo Horizonte', 'MG'),
        ('32000000', 'Rodovia Fernão Dias', '- do Km 519,002 ao Km 529,998 - lado par', 'Industrial', 'Contagem', 'MG'),
        ('32000001', 'Rua Rio Comprido', '- até 399/400 (trecho posterior pertence a(o) Belo Horizonte)', 'Eldorado', 'Contagem', 'MG'),
        ('32000002', 'Rua das Palmeiras', '(Residencial Parque Arrudas)', 'Eldorado', 'Contagem', 'MG'),
        ('69935000', NULL, NULL, NULL, 'Assis Brasil', 'AC'),
        ('35200970', 'Avenida Raul Soares 17', NULL, 'Centro', 'Aimorés', 'MG'),
        ('48005905', 'Rua Manoel Vitorino 368', NULL, 'Catu', 'Alagoinhas', 'BA'),
        ('35212970', 'Rua Principal, s/n', NULL, 'Penha do Capim', 'Aimorés', 'MG');
        """)

        build_correios_processed(conn)

        assert table_exists(conn, "correios_processed")
        assert get_row_count(conn, "correios_processed") == 11

        # 1. Check Afonso Pena (tem múltiplos CEPs -> logradouro_cep_unico = False)
        rows_afonso = conn.execute("""
            SELECT cep, logradouro_normalizado, radical_normalizado, bairro_normalizado, logradouro_cep_unico,
                   range_desc, num_inicio, num_fim, lado
            FROM correios_processed
            WHERE cep = '30130000'
        """).fetchone()

        assert rows_afonso[1] == "AVENIDA AFONSO PENA"
        assert rows_afonso[2] == "AFONSO PENA"
        assert rows_afonso[3] == "CENTRO"
        assert (
            rows_afonso[4] is False
        )  # logradouro_cep_unico is False because there are 3 CEPs
        assert rows_afonso[5] == "DE 1002 A 2000 - LADO PAR"
        assert rows_afonso[6] == 1002
        assert rows_afonso[7] == 2000
        assert rows_afonso[8] == "par"

        # 2. Check Praça da Sé (tem 1 CEP só -> logradouro_cep_unico = True)
        row_se = conn.execute("""
            SELECT logradouro_normalizado, logradouro_cep_unico, range_desc
            FROM correios_processed
            WHERE cep = '01001000'
        """).fetchone()
        assert row_se[0] == "PRACA DA SE"
        assert row_se[1] is True
        assert row_se[2] == "RUA TODA"

        # 3. Check Fernão Dias (Highway KM)
        row_km = conn.execute("""
            SELECT km_inicio, km_fim, obs_tipo, observacao, lado, logradouro_cep_unico
            FROM correios_processed
            WHERE cep = '32000000'
        """).fetchone()
        assert pytest.approx(row_km[0], 0.001) == 519.002
        assert pytest.approx(row_km[1], 0.001) == 529.998
        assert row_km[2] is None
        assert row_km[3] is None
        assert row_km[4] == "par"
        assert (
            row_km[5] is False
        )  # Restrição de KM e Lado -> logradouro_cep_unico é False

        # 4. Check Frontier observation
        row_front = conn.execute("""
            SELECT observacao, obs_tipo, num_fim
            FROM correios_processed
            WHERE cep = '32000001'
        """).fetchone()
        assert row_front[0] == "TRECHO POSTERIOR PERTENCE A BELO HORIZONTE"
        assert row_front[1] == "FRONTEIRA_MUNICIPAL"
        assert row_front[2] == 400

        # 5. Check Condo observation
        row_condo = conn.execute("""
            SELECT observacao, obs_tipo, range_desc
            FROM correios_processed
            WHERE cep = '32000002'
        """).fetchone()
        assert row_condo[0] == "RESIDENCIAL PARQUE ARRUDAS"
        assert row_condo[1] == "CONDOMINIO_VILA"
        assert row_condo[2] == "RUA TODA"

        # 6. Check NULL logradouro (Assis Brasil)
        row_null = conn.execute("""
            SELECT municipio_normalizado, logradouro_normalizado, range_desc, logradouro_cep_unico, tipo_cep, cep_especifico
            FROM correios_processed
            WHERE cep = '69935000'
        """).fetchone()
        assert row_null[0] == "ASSIS BRASIL"
        assert row_null[1] == ""
        assert row_null[2] == "MUNICIPIO"
        assert row_null[3] is False
        assert row_null[4] == "MUNICIPIO_UNICO"
        assert row_null[5] is False

        # 7. Check Agência dos Correios com número (Aimorés - 35200970)
        row_aimores = conn.execute("""
            SELECT logradouro_normalizado, num_inicio, num_fim, range_desc, tipo_cep, cep_especifico, logradouro_cep_unico
            FROM correios_processed
            WHERE cep = '35200970'
        """).fetchone()
        assert row_aimores[0] == "AVENIDA RAUL SOARES"
        assert row_aimores[1] == 17
        assert row_aimores[2] == 17
        assert row_aimores[3] == "NUMERO 17"
        assert row_aimores[4] == "UNIDADE_CORREIOS"
        assert row_aimores[5] is True
        assert row_aimores[6] is False

        # 8. Check Grande Usuário com número (Alagoinhas - 48005905)
        row_alagoinhas = conn.execute("""
            SELECT logradouro_normalizado, num_inicio, num_fim, range_desc, tipo_cep, cep_especifico, logradouro_cep_unico
            FROM correios_processed
            WHERE cep = '48005905'
        """).fetchone()
        assert row_alagoinhas[0] == "RUA MANOEL VITORINO"
        assert row_alagoinhas[1] == 368
        assert row_alagoinhas[2] == 368
        assert row_alagoinhas[3] == "NUMERO 368"
        assert row_alagoinhas[4] == "GRANDE_USUARIO"
        assert row_alagoinhas[5] is True
        assert row_alagoinhas[6] is False

        # 9. Check Agência Comunitária s/n (Penha do Capim - 35212970)
        row_penha = conn.execute("""
            SELECT logradouro_normalizado, num_inicio, num_fim, range_desc, tipo_cep, cep_especifico, logradouro_cep_unico
            FROM correios_processed
            WHERE cep = '35212970'
        """).fetchone()
        assert row_penha[0] == "RUA PRINCIPAL"
        assert row_penha[1] == 0
        assert row_penha[2] == 0
        assert row_penha[3] == "S/N"
        assert row_penha[4] == "UNIDADE_CORREIOS"
        assert row_penha[5] is True
        assert row_penha[6] is False
