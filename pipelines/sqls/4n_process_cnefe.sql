-- ============================================================================
-- SGeoBR - PIPELINE 4N: Processamento e Consolidação Predial do CNEFE (V2 Unificada)
-- Tabela Destino: cnefe_address_processed_4n
-- Metodologia: Fail-Fast (sem regexes permissivos), INNER JOIN estrito com cidades,
--              partições higienizadas e campos enriquecidos com derivação toponímica.
-- ============================================================================

CREATE OR REPLACE TABLE cnefe_address_processed_4n AS

-- CTE 1: Filtragem e padronização primária
-- - Descarta coordenadas nulas ou imprecisas (mantém apenas nv_geo_coord 1, 2 e 3)
-- - Converte número predial com CAST estrito (fail-fast: quebra se houver lixo textual)
WITH filtered AS (
    SELECT 
        cod_municipio,
        cep,
        TRIM(dsc_localidade) AS dsc_localidade,
        TRIM(nom_tipo_seglogr) AS nom_tipo_seglogr,
        TRIM(nom_titulo_seglogr) AS nom_titulo_seglogr,
        TRIM(nom_seglogr) AS nom_seglogr,
        TRIM(dsc_modificador) AS dsc_modificador,
        -- Conversão estrita sem regex: se for string com letra que não seja número, o CAST falha imediatamente
        CAST(COALESCE(NULLIF(TRIM(num_endereco), ''), '0') AS INTEGER) AS num_endereco,
        latitude,
        longitude,
        nv_geo_coord
    FROM cnefe_raw
    WHERE nv_geo_coord IN (1, 2, 3)     -- 1=Domicílio, 2=Segmento, 3=Face da quadra
      AND latitude IS NOT NULL 
      AND longitude IS NOT NULL
),

-- CTE 2: Estatísticas espaciais da janela do número predial
-- - Agrupa todos os domicílios de um mesmo número na mesma rua/bairro
-- - Partições blindadas contra armadilhas de NULL vs string vazia ''
with_stats AS (
    SELECT 
        *,
        COUNT(*) OVER w AS qtd_domicilios,
        AVG(latitude) OVER w AS avg_lat,
        AVG(longitude) OVER w AS avg_lon
    FROM filtered
    WINDOW w AS (
        PARTITION BY cod_municipio, cep, 
                     COALESCE(nom_tipo_seglogr, ''), 
                     COALESCE(nom_titulo_seglogr, ''), 
                     COALESCE(nom_seglogr, ''), 
                     COALESCE(dsc_localidade, ''), 
                     num_endereco
    )
),

-- CTE 3: Seleção do MEDOIDE geoespacial
-- - Ponto GPS real mais próximo da média espacial na maior precisão cadastral
ranked AS (
    SELECT 
        cod_municipio,
        cep,
        dsc_localidade,
        nom_tipo_seglogr,
        nom_titulo_seglogr,
        nom_seglogr,
        dsc_modificador,
        num_endereco,
        latitude,
        longitude,
        nv_geo_coord,
        qtd_domicilios,
        ROW_NUMBER() OVER (
            PARTITION BY cod_municipio, cep, 
                         COALESCE(nom_tipo_seglogr, ''), 
                         COALESCE(nom_titulo_seglogr, ''), 
                         COALESCE(nom_seglogr, ''), 
                         COALESCE(dsc_localidade, ''), 
                         num_endereco
            ORDER BY 
                nv_geo_coord ASC, 
                ((latitude - avg_lat)*(latitude - avg_lat) + (longitude - avg_lon)*(longitude - avg_lon)) ASC
        ) AS rn
    FROM with_stats
)

-- Seleção Final com INNER JOIN estrito em cities_raw (falha se houver município inexistente)
-- e enriquecimento canônico a partir do lookup toponímico pré-compilado (lk)
SELECT 
    ci.state_code AS uf,
    r.cod_municipio,
    ci.city_normalized AS municipio_normalizado,
    r.cep,
    r.dsc_localidade,
    r.dsc_localidade AS dsc_localidade_normalizado,
    r.nom_tipo_seglogr,
    r.nom_titulo_seglogr,
    r.nom_seglogr,
    lk.tipo_canonico,
    lk.titulo_canonico,
    lk.radical_canonico,
    TRIM(CONCAT_WS(' ', NULLIF(r.nom_titulo_seglogr, ''), NULLIF(r.nom_seglogr, ''))) AS radical_normalizado,
    TRIM(CONCAT_WS(' ', NULLIF(r.nom_tipo_seglogr, ''), NULLIF(r.nom_titulo_seglogr, ''), NULLIF(r.nom_seglogr, ''))) AS logradouro_normalizado,
    r.num_endereco,
    -- Classificação da paridade do número predial
    CASE 
        WHEN r.num_endereco = 0 THEN NULL
        WHEN r.num_endereco % 2 = 0 THEN 'PAR'
        ELSE 'IMPAR'
    END AS lado,
    r.dsc_modificador,
    r.latitude,
    r.longitude,
    r.nv_geo_coord,
    r.qtd_domicilios
FROM ranked r
INNER JOIN cities_raw ci ON r.cod_municipio = ci.city_code AND ci.is_variant = 0
LEFT JOIN cnefe_canonical_derivation_lookup lk
       ON COALESCE(r.nom_tipo_seglogr, '') = lk.tipo_raw
      AND COALESCE(r.nom_titulo_seglogr, '') = lk.titulo_raw
      AND COALESCE(r.nom_seglogr, '') = lk.radical_raw
WHERE r.rn = 1;
