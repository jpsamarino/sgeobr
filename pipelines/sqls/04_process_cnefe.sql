-- ============================================================================
-- SGeoBR - PIPELINE 04: Processamento e Consolidação Predial do CNEFE
-- Tabela Destino: cnefe_address_processed
-- Objetivo: Colapsar 111M de domicílios brutos em 54,6M de endereços prediais
--           únicos com cálculo do ponto MEDOIDE espacial por porta.
-- ============================================================================

CREATE OR REPLACE TABLE cnefe_address_processed AS

-- CTE 1: Filtragem e padronização primária
-- - Descarta coordenadas nulas ou imprecisas (mantém apenas nv_geo_coord 1, 2 e 3)
-- - Converte números prediais string ('S/N', 'SN', '0', vazios) em 0 inteiro
WITH filtered AS (
    SELECT 
        cod_municipio,
        cep,
        dsc_localidade,
        nom_tipo_seglogr,
        nom_titulo_seglogr,
        nom_seglogr,
        dsc_modificador,
        -- Padronização numérica do número predial:
        CASE 
            WHEN num_endereco IS NULL OR TRIM(num_endereco) IN ('', '0', 'S/N', 'SN') THEN 0
            WHEN REGEXP_MATCHES(TRIM(num_endereco), '^[0-9]+$') THEN TRY_CAST(TRIM(num_endereco) AS INTEGER)
            ELSE 0
        END AS num_endereco,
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
-- - Calcula a contagem total de unidades (apartamentos/salas) agrupadas naquele número
-- - Calcula o centroide matemático médio (avg_lat, avg_lon)
with_stats AS (
    SELECT 
        *,
        COUNT(*) OVER w AS qtd_domicilios,
        AVG(latitude) OVER w AS avg_lat,
        AVG(longitude) OVER w AS avg_lon
    FROM filtered
    WINDOW w AS (
        PARTITION BY cod_municipio, cep, nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr, dsc_localidade, num_endereco
    )
),

-- CTE 3: Seleção do MEDOIDE geoespacial
-- - O medoide é o ponto GPS REAL existente que está mais próximo da média espacial
-- - Prioriza pontos com nv_geo_coord menor (maior precisão cadastral)
-- - Em caso de empate de precisão, escolhe a menor distância euclidiana ao centroide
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
            PARTITION BY cod_municipio, cep, nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr, dsc_localidade, num_endereco
            ORDER BY 
                nv_geo_coord ASC, 
                ((latitude - avg_lat)*(latitude - avg_lat) + (longitude - avg_lon)*(longitude - avg_lon)) ASC
        ) AS rn
    FROM with_stats
)

-- Seleção Final:
-- - Faz join com cities_raw para obter UF oficial (2 letras) e município normalizado
-- - Cria radical_normalizado e logradouro_normalizado para paridade com correios_processed
-- - Classifica paridade do número predial (PAR, IMPAR ou NULL para S/N)
SELECT 
    ci.state_code AS uf,
    r.cod_municipio,
    ci.city_normalized AS municipio_normalizado,
    r.cep,
    r.dsc_localidade,
    TRIM(r.dsc_localidade) AS dsc_localidade_normalizado,
    r.nom_tipo_seglogr,
    r.nom_titulo_seglogr,
    r.nom_seglogr,
    TRIM(CONCAT_WS(' ', r.nom_titulo_seglogr, r.nom_seglogr)) AS radical_normalizado,
    TRIM(CONCAT_WS(' ', r.nom_tipo_seglogr, r.nom_titulo_seglogr, r.nom_seglogr)) AS logradouro_normalizado,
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
LEFT JOIN cities_raw ci ON r.cod_municipio = ci.city_code AND ci.is_variant = 0
WHERE r.rn = 1;
