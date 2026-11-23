import importlib

from utils.db import duckdb_session, table_exists

p05 = importlib.import_module("pipelines.05_process_ibge_logr")
step1_build_ibge_logr_base = p05.step1_build_ibge_logr_base
step2_match_with_correios = p05.step2_match_with_correios


def test_05_process_ibge_logr_pipeline(tmp_path):
    test_db = tmp_path / "staging_test.duckdb"

    with duckdb_session(test_db) as conn:
        # 1. Cria cnefe_address_processed mock
        conn.execute("""
        CREATE TABLE cnefe_address_processed (
            uf VARCHAR,
            cod_municipio INTEGER,
            municipio_normalizado VARCHAR,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            dsc_localidade_normalizado VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            num_endereco INTEGER,
            lado VARCHAR,
            dsc_modificador VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord INTEGER,
            qtd_domicilios BIGINT
        );
        INSERT INTO cnefe_address_processed VALUES
        -- Rua Afonso Pena em BH (2 endereços com números 100 e 200)
        ('MG', 3106200, 'BELO HORIZONTE', '30130000', 'CENTRO', 'CENTRO', 'AVENIDA', NULL, 'AFONSO PENA', 'AFONSO PENA', 'AVENIDA AFONSO PENA', 100, 'PAR', NULL, -19.931, -43.938, 1, 2),
        ('MG', 3106200, 'BELO HORIZONTE', '30130000', 'CENTRO', 'CENTRO', 'AVENIDA', NULL, 'AFONSO PENA', 'AFONSO PENA', 'AVENIDA AFONSO PENA', 200, 'PAR', NULL, -19.932, -43.938, 1, 3),

        -- Rua São Pedro em BH com CEP divergente do recenseador (CNEFE: 30130999, Correios oficial: 30130001)
        ('MG', 3106200, 'BELO HORIZONTE', '30130999', 'SAVASSI', 'SAVASSI', 'RUA', 'SAO', 'PEDRO', 'SAO PEDRO', 'RUA SAO PEDRO', 50, 'PAR', NULL, -19.935, -43.940, 1, 1),

        -- Rua Única na Cidade (Rua dos Andradas em cidade pequena de CEP único)
        ('RO', 1100015, 'ALTA FLORESTA D''OESTE', '76954000', 'CENTRO', 'CENTRO', 'RUA', NULL, 'DOS ANDRADAS', 'DOS ANDRADAS', 'RUA DOS ANDRADAS', 10, 'PAR', NULL, -12.000, -62.000, 1, 1),

        -- Rua Rural Sem Match nos Correios (Linha 45 Rural)
        ('RO', 1100015, 'ALTA FLORESTA D''OESTE', '76954000', 'ZONA RURAL', 'ZONA RURAL', 'LINHA', NULL, '45 RURAL', '45 RURAL', 'LINHA 45 RURAL', 0, NULL, 'SN', -12.100, -62.100, 1, 5);
        """)

        # 2. Cria correios_processed mock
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
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            logradouro_cep_unico BOOLEAN,
            range_desc VARCHAR,
            num_inicio INTEGER,
            num_fim INTEGER,
            lado VARCHAR,
            km_inicio DOUBLE,
            km_fim DOUBLE,
            observacao VARCHAR,
            obs_tipo VARCHAR,
            logradouro_raw VARCHAR,
            bairro_raw VARCHAR,
            municipio_raw VARCHAR,
            complemento_raw VARCHAR
        );
        INSERT INTO correios_processed VALUES
        ('30130000', 'MG', 'BELO HORIZONTE', 'CENTRO', 'LOGRADOURO', FALSE, 'AVENIDA', NULL, 'AFONSO PENA', 'AVENIDA AFONSO PENA', FALSE, 'DE 1 A 500', 1, 500, 'par', NULL, NULL, NULL, NULL, 'Avenida Afonso Pena', 'Centro', 'Belo Horizonte', NULL),
        ('30130001', 'MG', 'BELO HORIZONTE', 'SAVASSI', 'LOGRADOURO', FALSE, 'RUA', 'SAO', 'SAO PEDRO', 'RUA SAO PEDRO', FALSE, 'RUA TODA', 0, 999999, 'ambos', NULL, NULL, NULL, NULL, 'Rua São Pedro', 'Savassi', 'Belo Horizonte', NULL),
        ('76954000', 'RO', 'ALTA FLORESTA D''OESTE', 'CENTRO', 'MUNICIPIO_UNICO', FALSE, 'RUA', NULL, 'DOS ANDRADAS', 'RUA DOS ANDRADAS', TRUE, 'MUNICIPIO', 0, 999999, 'ambos', NULL, NULL, NULL, NULL, 'Rua dos Andradas', 'Centro', 'Alta Floresta D''Oeste', NULL);
        """)

        # Executa Etapa 1
        total_base = step1_build_ibge_logr_base(conn)
        assert total_base == 4  # 4 logradouros únicos
        assert table_exists(conn, "ibge_logr")

        # Verifica dados da Etapa 1 para Afonso Pena
        row_afonso_base = conn.execute("""
            SELECT logr, qtd_numeros, qtd_domicilios_total, num_min, num_max, tem_sn, logradouro_ajuste
            FROM ibge_logr
            WHERE logr = 'AVENIDA AFONSO PENA'
        """).fetchone()
        assert row_afonso_base[0] == "AVENIDA AFONSO PENA"
        assert row_afonso_base[1] == 2  # 2 números (100 e 200)
        assert row_afonso_base[2] == 5  # 2 + 3 domicílios
        assert row_afonso_base[3] == 100
        assert row_afonso_base[4] == 200
        assert row_afonso_base[5] is False
        assert row_afonso_base[6] is None  # ainda não cruzado

        # Executa Etapa 2
        res_match = step2_match_with_correios(conn)
        assert res_match["cruzados"] == 4  # 3 por ruas + 1 qualificado por CEP único
        assert res_match["nao_cruzados"] == 0
        assert res_match["taxa_match_pct"] == 100.0

        # Verifica cruzamento 1: Afonso Pena (Match exato por CEP e Radical)
        row_afonso_match = conn.execute("""
            SELECT logradouro_ajuste, bairro_ajuste, cep_ajuste, match_method, match_confidence
            FROM ibge_logr
            WHERE logr = 'AVENIDA AFONSO PENA'
        """).fetchone()
        assert row_afonso_match[0] == "AVENIDA AFONSO PENA"
        assert row_afonso_match[1] == "CENTRO"
        assert row_afonso_match[2] == "30130000"
        assert row_afonso_match[3] == "EXACT_CEP_AND_RADICAL"
        assert row_afonso_match[4] == 1.0

        # Verifica cruzamento 2: São Pedro (Resgate de CEP divergente por Bairro + Radical)
        row_pedro_match = conn.execute("""
            SELECT cep, logradouro_ajuste, bairro_ajuste, cep_ajuste, match_method
            FROM ibge_logr
            WHERE logr = 'RUA SAO PEDRO'
        """).fetchone()
        assert row_pedro_match[0] == "30130999"  # CEP original do CNEFE preservado
        assert row_pedro_match[1] == "RUA SAO PEDRO"
        assert row_pedro_match[2] == "SAVASSI"
        assert (
            row_pedro_match[3] == "30130001"
        )  # CEP corrigido para o oficial dos Correios!
        assert row_pedro_match[4] == "EXACT_RADICAL_AND_NEIGHBORHOOD"

        # Verifica cruzamento 3: Rua Única (Match por Radical Único ou CEP)
        row_andradas_match = conn.execute("""
            SELECT logradouro_ajuste, match_method
            FROM ibge_logr
            WHERE logr = 'RUA DOS ANDRADAS'
        """).fetchone()
        assert row_andradas_match[0] == "RUA DOS ANDRADAS"
        assert row_andradas_match[1] in (
            "EXACT_CEP_AND_RADICAL",
            "EXACT_RADICAL_AND_NEIGHBORHOOD",
            "EXACT_UNIQUE_RADICAL_CITY",
        )

        # Verifica Qualificação de Município de CEP Único: Linha 45 Rural
        row_rural = conn.execute("""
            SELECT logradouro_ajuste, match_method, match_confidence, cep_corrigido
            FROM ibge_logr
            WHERE logr = 'LINHA 45 RURAL'
        """).fetchone()
        assert row_rural[0] == "LINHA 45 RURAL"
        assert row_rural[1] == "MUNICIPIO_CEP_UNICO"
        assert row_rural[2] == 0.50
        assert row_rural[3] is False

        # Verifica flag cep_corrigido em São Pedro (30130999 -> 30130001)
        row_pedro_corrigido = conn.execute("""
            SELECT cep_corrigido FROM ibge_logr WHERE logr = 'RUA SAO PEDRO'
        """).fetchone()[0]
        assert row_pedro_corrigido is True

        # Verifica flag cep_corrigido em Afonso Pena (30130000 -> 30130000)
        row_afonso_corrigido = conn.execute("""
            SELECT cep_corrigido FROM ibge_logr WHERE logr = 'AVENIDA AFONSO PENA'
        """).fetchone()[0]
        assert row_afonso_corrigido is False


def test_05_rescue_mechanisms(tmp_path):
    """Testa os 3 mecanismos de resgate seguro: Rodovias, Bairro Harmonizado e Haversine."""
    test_db = tmp_path / "staging_rescue_test.duckdb"

    with duckdb_session(test_db) as conn:
        conn.execute("""
        CREATE TABLE cnefe_address_processed (
            uf VARCHAR,
            cod_municipio INTEGER,
            municipio_normalizado VARCHAR,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            dsc_localidade_normalizado VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            num_endereco INTEGER,
            lado VARCHAR,
            dsc_modificador VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord INTEGER,
            qtd_domicilios BIGINT
        );
        INSERT INTO cnefe_address_processed VALUES
        -- Base âncora para centroide de CEP de alta confiança
        ('MG', 3106200, 'CONTAGEM', '32000010', 'CENTRO', 'CENTRO', 'RUA', NULL, 'MATRIZ', 'MATRIZ', 'RUA MATRIZ', 10, 'PAR', NULL, -19.9300, -44.0500, 1, 1),

        -- Caso 1: Rodovia com Nome Exato no CNEFE e Correios (mas CEP genérico no CNEFE)
        ('MG', 3106200, 'CONTAGEM', '32000999', 'DISTRITO INDUSTRIAL', 'DISTRITO INDUSTRIAL', 'RODOVIA', NULL, 'BR 381', 'BR 381', 'RODOVIA BR 381', 100, 'PAR', NULL, -19.9500, -44.0600, 1, 5),

        -- Caso 2: Bairro com divergência de prefixo (CNEFE: VERA CRUZ vs Correios: CIDADE VERA CRUZ)
        ('MG', 3106200, 'CONTAGEM', '32000888', 'VERA CRUZ', 'VERA CRUZ', 'RUA', NULL, 'TIRADENTES', 'TIRADENTES', 'RUA TIRADENTES', 50, 'PAR', NULL, -19.9400, -44.0400, 1, 2),

        -- Caso 3: Bairro totalmente diferente, mas mesma rua física a 300 metros do centroide do CEP
        ('MG', 3106200, 'CONTAGEM', '32000777', 'VILA ESPERANCA', 'VILA ESPERANCA', 'RUA', NULL, 'MATRIZ', 'MATRIZ', 'RUA MATRIZ', 15, 'PAR', NULL, -19.9320, -44.0510, 1, 2);
        """)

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
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            logradouro_cep_unico BOOLEAN,
            range_desc VARCHAR,
            num_inicio INTEGER,
            num_fim INTEGER,
            lado VARCHAR,
            km_inicio DOUBLE,
            km_fim DOUBLE,
            observacao VARCHAR,
            obs_tipo VARCHAR,
            logradouro_raw VARCHAR,
            bairro_raw VARCHAR,
            municipio_raw VARCHAR,
            complemento_raw VARCHAR
        );
        INSERT INTO correios_processed VALUES
        -- Âncora Matriz no Centro
        ('32000010', 'MG', 'CONTAGEM', 'CENTRO', 'LOGRADOURO', FALSE, 'RUA', NULL, 'MATRIZ', 'RUA MATRIZ', FALSE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Rua Matriz', 'Centro', 'Contagem', NULL),
        -- Segunda Matriz em bairro distante (faz com que MATRIZ não seja radical único no município)
        ('32099999', 'MG', 'CONTAGEM', 'PETROPOLIS', 'LOGRADOURO', FALSE, 'RUA', NULL, 'MATRIZ', 'RUA MATRIZ', FALSE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Rua Matriz', 'Petropolis', 'Contagem', NULL),

        -- Rodovia BR 381
        ('32040100', 'MG', 'CONTAGEM', 'AMAZONAS', 'LOGRADOURO', FALSE, 'RODOVIA', NULL, 'BR 381', 'RODOVIA BR 381', FALSE, 'RODOVIA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Rodovia BR 381', 'Amazonas', 'Contagem', NULL),

        -- Rua Tiradentes na Cidade Vera Cruz
        ('32050200', 'MG', 'CONTAGEM', 'CIDADE VERA CRUZ', 'LOGRADOURO', FALSE, 'RUA', NULL, 'TIRADENTES', 'RUA TIRADENTES', FALSE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Rua Tiradentes', 'Cidade Vera Cruz', 'Contagem', NULL),
        -- Segunda Tiradentes no Eldorado (faz com que TIRADENTES não seja radical único no município)
        ('32050999', 'MG', 'CONTAGEM', 'ELDORADO', 'LOGRADOURO', FALSE, 'RUA', NULL, 'TIRADENTES', 'RUA TIRADENTES', FALSE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Rua Tiradentes', 'Eldorado', 'Contagem', NULL);
        """)

        step1_build_ibge_logr_base(conn)
        step2_match_with_correios(conn)

        # Caso 1 deve ser resgatado via EXACT_ROAD_NAME_MATCH
        row_rodovia = conn.execute(
            "SELECT cep_ajuste, match_method, cep_corrigido FROM ibge_logr WHERE logr = 'RODOVIA BR 381'"
        ).fetchone()
        assert row_rodovia[0] == "32040100"
        assert row_rodovia[1] == "EXACT_ROAD_NAME_MATCH"
        assert row_rodovia[2] is True

        # Caso 2 deve ser resgatado via EXACT_RADICAL_AND_NEIGHBORHOOD_HARMONIZED
        row_harmonized = conn.execute(
            "SELECT cep_ajuste, match_method, cep_corrigido FROM ibge_logr WHERE logr = 'RUA TIRADENTES'"
        ).fetchone()
        assert row_harmonized[0] == "32050200"
        assert row_harmonized[1] == "EXACT_RADICAL_AND_NEIGHBORHOOD_HARMONIZED"
        assert row_harmonized[2] is True

        # Caso 3 deve ser resgatado via GEO_HAVERSINE_PROXIMITY (< 1.5 km do centróide da Rua Matriz)
        row_geo = conn.execute(
            "SELECT cep_ajuste, match_method, cep_corrigido FROM ibge_logr WHERE logr = 'RUA MATRIZ' AND dsc_localidade_normalizado = 'VILA ESPERANCA'"
        ).fetchone()
        assert row_geo[0] == "32000010"
        assert row_geo[1] == "GEO_HAVERSINE_PROXIMITY"
        assert row_geo[2] is True


def test_df_edf_and_cep_000_rescue(tmp_path):
    test_db = tmp_path / "staging_df_test.duckdb"

    with duckdb_session(test_db) as conn:
        conn.execute("""
        CREATE TABLE cnefe_address_processed (
            uf VARCHAR,
            cod_municipio INTEGER,
            municipio_normalizado VARCHAR,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            dsc_localidade_normalizado VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            num_endereco INTEGER,
            lado VARCHAR,
            dsc_modificador VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord INTEGER,
            qtd_domicilios BIGINT
        );
        INSERT INTO cnefe_address_processed VALUES
        -- Caso 1: Avenida Flamboyant em Águas Claras com CEP terminando em 000 e nom_tipo_seglogr = 'EDF'
        ('DF', 5300108, 'BRASILIA', '71917000', 'AGUAS CLARAS', 'AGUAS CLARAS', 'EDF', NULL, 'AVENIDA FLAMBOYANT LOTE 20', 'AVENIDA FLAMBOYANT LOTE 20', 'EDF AVENIDA FLAMBOYANT LOTE 20', 20, 'PAR', NULL, -15.835, -48.025, 1, 100),
        
        -- Caso 2: Sigla 'CJ' e 'QI' no Lago Norte com nom_tipo_seglogr = 'EDF'
        ('DF', 5300108, 'BRASILIA', '71510090', 'LAGO NORTE', 'LAGO NORTE', 'EDF', NULL, 'SHIN QI 2 CJ 9', 'SHIN QI 2 CJ 9', 'EDF SHIN QI 2 CJ 9', 1, 'PAR', NULL, -15.720, -47.880, 1, 10),

        -- Caso 3: Condomínio com supressão de prefixo
        ('DF', 5300108, 'BRASILIA', '71590758', 'ITAPOA', 'ITAPOA', 'EDF', NULL, 'COND ITAPOA II QL 7 CONJUNTO F', 'COND ITAPOA II QL 7 CONJUNTO F', 'EDF COND ITAPOA II QL 7 CONJUNTO F', 5, 'PAR', NULL, -15.750, -47.770, 1, 5);

        CREATE TABLE correios_processed (
            cep VARCHAR,
            uf VARCHAR,
            municipio_normalizado VARCHAR,
            bairro_normalizado VARCHAR,
            tipo_cep VARCHAR,
            cep_especifico BOOLEAN,
            tipo_logradouro VARCHAR,
            titulo_logradouro VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            logradouro_cep_unico BOOLEAN,
            range_desc VARCHAR,
            num_inicio INTEGER,
            num_fim INTEGER,
            lado VARCHAR,
            km_inicio DOUBLE,
            km_fim DOUBLE,
            observacao VARCHAR,
            obs_tipo VARCHAR,
            logradouro_raw VARCHAR,
            bairro_raw VARCHAR,
            municipio_raw VARCHAR,
            complemento_raw VARCHAR
        );
        INSERT INTO correios_processed VALUES
        -- Flamboyant com CEP 71917000 terminando em 000, mas com tipo_cep = 'LOGRADOURO'
        ('71917000', 'DF', 'BRASILIA', 'AGUAS CLARAS', 'LOGRADOURO', FALSE, 'AVENIDA', NULL, 'FLAMBOYANT', 'AVENIDA FLAMBOYANT', TRUE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Avenida Flamboyant', 'Águas Claras', 'Brasília', NULL),
        -- Lago Norte com sigla expandida
        ('71510090', 'DF', 'BRASILIA', 'LAGO NORTE', 'LOGRADOURO', FALSE, 'QUADRA', NULL, 'SHIN QI 2 CONJUNTO 9', 'QUADRA SHIN QI 2 CONJUNTO 9', TRUE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Quadra SHIN QI 2 Conjunto 9', 'Lago Norte', 'Brasília', NULL),
        -- Itapoã com condomínio limpo
        ('71590758', 'DF', 'BRASILIA', 'ITAPOA', 'LOGRADOURO', FALSE, 'QUADRA', NULL, 'QL 7 CONJUNTO F', 'QUADRA QL 7 CONJUNTO F', TRUE, 'RUA TODA', 0, 9999, 'ambos', NULL, NULL, NULL, NULL, 'Quadra QL 7 Conjunto F', 'Itapoã', 'Brasília', NULL);
        """)

        step1_build_ibge_logr_base(conn)
        step2_match_with_correios(conn)

        # Flamboyant DEVE casar como EXACT_CEP_DF_CONTAINMENT recebendo o nome canônico dos Correios!
        row_flamboyant = conn.execute(
            "SELECT logradouro_ajuste, match_method, match_confidence FROM ibge_logr WHERE cep = '71917000'"
        ).fetchone()
        assert row_flamboyant[0] == "AVENIDA FLAMBOYANT"
        assert row_flamboyant[1] == "EXACT_CEP_DF_CONTAINMENT"
        assert row_flamboyant[2] == 0.98

        # Lago Norte DEVE casar via EXACT_CEP_DF_ABBREV
        row_lago = conn.execute(
            "SELECT logradouro_ajuste, match_method, match_confidence FROM ibge_logr WHERE cep = '71510090'"
        ).fetchone()
        assert row_lago[0] == "QUADRA SHIN QI 2 CONJUNTO 9"
        assert row_lago[1] == "EXACT_CEP_DF_ABBREV"
        assert row_lago[2] == 1.0

        # Itapoã DEVE casar via EXACT_CEP_DF_CONDOMINIO_STRIP
        row_itapoa = conn.execute(
            "SELECT logradouro_ajuste, match_method, match_confidence FROM ibge_logr WHERE cep = '71590758'"
        ).fetchone()
        assert row_itapoa[0] == "QUADRA QL 7 CONJUNTO F"
        assert row_itapoa[1] == "EXACT_CEP_DF_CONDOMINIO_STRIP"
        assert row_itapoa[2] == 0.98
