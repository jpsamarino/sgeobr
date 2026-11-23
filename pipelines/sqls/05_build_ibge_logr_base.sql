-- ============================================================================
-- SGeoBR - PIPELINE 05 (ETAPA 1): Construção da Tabela Base ibge_logr
-- Tabela Destino: ibge_logr
-- Objetivo: Agrupar 54,6M de números prediais em 4,26M de vias únicas do Brasil,
--           calculando centroide da via, amplitude numérica e campos de ajuste.
-- ============================================================================

CREATE OR REPLACE TABLE ibge_logr AS
SELECT 
    -- 1. IDENTIFICAÇÃO E GEOGRAFIA ADMINISTRATIVA
    ROW_NUMBER() OVER (
        ORDER BY cod_municipio, dsc_localidade_normalizado, logradouro_normalizado, cep
    ) AS id,
    uf,
    cod_municipio,
    municipio_normalizado,

    -- 2. LOGRADOURO CNEFE (Campos brutos seguidos imediatamente dos normalizados)
    nom_tipo_seglogr,
    nom_titulo_seglogr,
    nom_seglogr,
    radical_normalizado,
    logradouro_normalizado AS logr,

    -- 3. BAIRRO E CEP CNEFE (Campo bruto seguido imediatamente do normalizado)
    dsc_localidade,
    dsc_localidade_normalizado,
    cep,

    -- 4. MÉTRICAS PREDIAIS E CENTROIDE GEOESPACIAL (CNEFE)
    AVG(latitude) AS ref_latitude,
    AVG(longitude) AS ref_longitude,
    COUNT(DISTINCT num_endereco) AS qtd_numeros,
    SUM(qtd_domicilios) AS qtd_domicilios_total,
    -- Ignora número 0 (sem número / SN) para registrar o primeiro número predial oficial
    MIN(CASE WHEN num_endereco > 0 THEN num_endereco END) AS num_min,
    MAX(num_endereco) AS num_max,
    BOOL_OR(num_endereco = 0) AS tem_sn,

    -- 5. ENRIQUECIMENTO POSTAL OFICIAL (DNE Correios) - Preenchido na Etapa 2
    CAST(NULL AS VARCHAR) AS logradouro_ajuste,
    CAST(NULL AS VARCHAR) AS bairro_ajuste,
    CAST(NULL AS VARCHAR) AS cep_ajuste,
    CAST(NULL AS VARCHAR) AS match_method,
    CAST(NULL AS DOUBLE) AS match_confidence,
    CAST(FALSE AS BOOLEAN) AS cep_corrigido

FROM cnefe_address_processed
GROUP BY 
    cod_municipio, uf, municipio_normalizado, cep, 
    dsc_localidade, dsc_localidade_normalizado, 
    logradouro_normalizado, nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr, radical_normalizado;
