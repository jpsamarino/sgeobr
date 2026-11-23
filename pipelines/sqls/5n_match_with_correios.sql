-- ============================================================================
-- SGeoBR - PIPELINE 5N (ETAPA 2): Cruzamento Consensual com os Correios
-- Tabela Alvo: ibge_logr_5n (cruzamento auditado contra correios_processed)
-- Metodologia: Consensus Engine V3 - Sem Regexes Feios, Orientado a Lookups
--              Toponímicos em PyArrow, Fail-Fast e Guardrails Espaciais
-- ============================================================================

-- ----------------------------------------------------------------------------
-- ETAPA 2.1a: Match Exato por CEP e Radical Canônico / Normalizado
-- - Valida quando o CEP do CNEFE bate com o CEP dos Correios e o nome coincide
-- - Beneficia-se diretamente do radical_canonico (resgate de títulos esquecidos)
-- - Confiança: 1.0 (Máxima)
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_AND_RADICAL',
    match_confidence = 1.0
FROM correios_processed c
WHERE ibge_logr_5n.cep = c.cep
  AND (
      ibge_logr_5n.radical_canonico = c.radical_normalizado
      OR ibge_logr_5n.logr = c.logradouro_normalizado
      OR ibge_logr_5n.radical_normalizado = c.radical_normalizado
      OR ibge_logr_5n.nom_seglogr = c.radical_normalizado
      OR ibge_logr_5n.radical_normalizado = c.logradouro_normalizado
  )
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.1b: Match no mesmo CEP por Conversão de Numerais e Zeros à Esquerda
-- - Usa a tabela Arrow 'radical_num_lookup' (pré-normalizada em Python, sem regex SQL)
-- - Resgata: 'PRIMEIRO DE MAIO' <-> '1 DE MAIO', 'RUA 01' <-> 'RUA 1', '05' <-> '5'
-- - Confiança: 1.0 (Máxima)
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_NUMERIC',
    match_confidence = 1.0
FROM correios_processed c, radical_num_lookup r
WHERE ibge_logr_5n.cep = c.cep
  AND (ibge_logr_5n.radical_canonico = r.radical_orig OR ibge_logr_5n.radical_normalizado = r.radical_orig)
  AND r.radical_num_norm = c.radical_normalizado
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.1c: Match no mesmo CEP unívoco por Contenção/Abreviação (length >= 5)
-- - Exige que o CEP tenha apenas 1 rua nos Correios (evita ambiguidades)
-- - Confiança: 0.98
-- ----------------------------------------------------------------------------
CREATE TEMP TABLE IF NOT EXISTS _cep_unico_rua AS
SELECT 
    cep, 
    MIN(logradouro_normalizado) AS logradouro_normalizado,
    MIN(radical_normalizado) AS radical_normalizado,
    MIN(bairro_normalizado) AS bairro_normalizado
FROM correios_processed
WHERE tipo_cep = 'LOGRADOURO'
GROUP BY cep
HAVING COUNT(DISTINCT logradouro_normalizado) = 1;

UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_NAME_CONTAINMENT',
    match_confidence = 0.98
FROM _cep_unico_rua c
WHERE ibge_logr_5n.cep = c.cep
  AND LENGTH(ibge_logr_5n.radical_canonico) >= 5
  AND LENGTH(c.radical_normalizado) >= 5
  AND RIGHT(ibge_logr_5n.cep, 3) NOT IN ('000', '001', '002', '003', '004', '005')
  AND ibge_logr_5n.cep NOT LIKE '%970'
  AND (
      c.radical_normalizado LIKE ibge_logr_5n.radical_canonico || ' %'
      OR ibge_logr_5n.radical_canonico LIKE c.radical_normalizado || ' %'
      OR c.logradouro_normalizado LIKE '%' || ibge_logr_5n.radical_canonico || '%'
      OR c.radical_normalizado LIKE ibge_logr_5n.radical_normalizado || ' %'
      OR ibge_logr_5n.radical_normalizado LIKE c.radical_normalizado || ' %'
      OR c.logradouro_normalizado LIKE '%' || ibge_logr_5n.radical_normalizado || '%'
  )
  AND ibge_logr_5n.radical_canonico NOT IN ('SEM DENOMINACAO', 'PROJETADA', 'PRINCIPAL', 'CENTRAL')
  AND ibge_logr_5n.logradouro_ajuste IS NULL;

DROP TABLE IF EXISTS _cep_unico_rua;


-- ----------------------------------------------------------------------------
-- ETAPA 2.1d: Match no mesmo CEP para Distrito Federal (DF) - Abreviações Estruturadas
-- - Usa lookup 'df_normalized_lookup' gerado via ToponymicConceptRegistry sem regex SQL
-- - Expande QD->QUADRA, CJ->CONJUNTO, BL->BLOCO, AE->AREA ESPECIAL, colapsa '10 A'->'10A'
-- - Confiança: 1.0 (Máxima)
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_DF_ABBREV',
    match_confidence = 1.0
FROM df_normalized_lookup df, correios_processed c
WHERE ibge_logr_5n.id = df.id
  AND ibge_logr_5n.cep = c.cep
  AND (df.rad_norm_df = c.logradouro_normalizado OR df.rad_norm_df = c.radical_normalizado)
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.1e: Match no mesmo CEP para Distrito Federal (DF) - Supressão de Condomínio
-- - Usa campo pré-processado rad_sem_cond em 'df_normalized_lookup' sem regex SQL
-- - Confiança: 0.98
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_DF_CONDOMINIO_STRIP',
    match_confidence = 0.98
FROM df_normalized_lookup df, correios_processed c
WHERE ibge_logr_5n.id = df.id
  AND ibge_logr_5n.cep = c.cep
  AND df.rad_sem_cond != ''
  AND LENGTH(df.rad_sem_cond) >= 5
  AND (
      df.rad_sem_cond = c.logradouro_normalizado
      OR df.rad_sem_cond = c.radical_normalizado
      OR c.logradouro_normalizado LIKE '%' || df.rad_sem_cond || '%'
  )
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.1f: Match no mesmo CEP unívoco para Distrito Federal (DF) - Contenção
-- - Resgata vias do DF com sufixos prediais em CEPs de logradouro único
-- - Confiança: 0.98
-- ----------------------------------------------------------------------------
CREATE TEMP TABLE IF NOT EXISTS _df_cep_unico AS
SELECT 
    cep, 
    MIN(logradouro_normalizado) AS logradouro_normalizado,
    MIN(bairro_normalizado) AS bairro_normalizado,
    MIN(radical_normalizado) AS radical_normalizado
FROM correios_processed
WHERE uf = 'DF' AND tipo_cep = 'LOGRADOURO'
GROUP BY cep
HAVING COUNT(DISTINCT logradouro_normalizado) = 1;

UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_CEP_DF_CONTAINMENT',
    match_confidence = 0.98
FROM _df_cep_unico c
WHERE ibge_logr_5n.uf = 'DF'
  AND ibge_logr_5n.nom_tipo_seglogr = 'EDF'
  AND ibge_logr_5n.cep = c.cep
  AND LENGTH(c.radical_normalizado) >= 5
  AND (
      ibge_logr_5n.radical_canonico LIKE '%' || c.radical_normalizado || '%'
      OR ibge_logr_5n.logr LIKE '%' || c.logradouro_normalizado || '%'
      OR ibge_logr_5n.radical_normalizado LIKE '%' || c.radical_normalizado || '%'
      OR ibge_logr_5n.radical_normalizado LIKE '%' || c.logradouro_normalizado || '%'
  )
  AND ibge_logr_5n.logradouro_ajuste IS NULL;

DROP TABLE IF EXISTS _df_cep_unico;


-- ----------------------------------------------------------------------------
-- ETAPA 2.2: Match Exato por Município, Bairro e Radical Canônico
-- - Corrige o CEP quando o CNEFE tem CEP errado, mas Bairro e Rua coincidem 100%
-- - Confiança: 0.95
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = c.logradouro_normalizado,
    bairro_ajuste = c.bairro_normalizado,
    cep_ajuste = c.cep,
    match_method = 'EXACT_RADICAL_AND_NEIGHBORHOOD',
    match_confidence = 0.95
FROM correios_processed c
WHERE ibge_logr_5n.uf = c.uf
  AND ibge_logr_5n.municipio_normalizado = c.municipio_normalizado
  AND (
      ibge_logr_5n.radical_canonico = c.radical_normalizado
      OR ibge_logr_5n.logr = c.logradouro_normalizado
      OR ibge_logr_5n.radical_normalizado = c.radical_normalizado
      OR ibge_logr_5n.nom_seglogr = c.radical_normalizado
  )
  AND ibge_logr_5n.dsc_localidade_normalizado = c.bairro_normalizado
  AND LENGTH(ibge_logr_5n.radical_canonico) > 3
  AND ibge_logr_5n.nom_tipo_seglogr NOT IN ('ESTRADA', 'RODOVIA', 'RAMAL', 'LINHA', 'FAZENDA', 'SITIO', 'VICINAL')
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.3: Match por Radical Único Urbano no Município
-- - Vias com radical unívoco na cidade e sem concorrência postal
-- - Confiança: 0.90
-- ----------------------------------------------------------------------------
WITH unique_correios_streets AS (
    SELECT 
        uf,
        municipio_normalizado,
        radical_normalizado,
        MIN(logradouro_normalizado) AS logradouro_normalizado,
        MIN(bairro_normalizado) AS bairro_normalizado,
        MIN(cep) AS cep
    FROM correios_processed
    WHERE LENGTH(radical_normalizado) > 4
      AND tipo_logradouro IN ('RUA', 'AVENIDA', 'ALAMEDA', 'PRACA', 'LARGO', 'PASSARELA', 'VIADUTO')
    GROUP BY uf, municipio_normalizado, radical_normalizado
    HAVING COUNT(DISTINCT logradouro_normalizado) = 1
       AND COUNT(DISTINCT cep) = 1
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = u.logradouro_normalizado,
    bairro_ajuste = u.bairro_normalizado,
    cep_ajuste = u.cep,
    match_method = 'EXACT_UNIQUE_RADICAL_CITY',
    match_confidence = 0.90
FROM unique_correios_streets u
WHERE ibge_logr_5n.uf = u.uf
  AND ibge_logr_5n.municipio_normalizado = u.municipio_normalizado
  AND (
      ibge_logr_5n.radical_canonico = u.radical_normalizado 
      OR ibge_logr_5n.radical_normalizado = u.radical_normalizado 
      OR ibge_logr_5n.nom_seglogr = u.radical_normalizado
  )
  AND LENGTH(ibge_logr_5n.radical_canonico) > 4
  AND ibge_logr_5n.nom_tipo_seglogr IN ('RUA', 'AVENIDA', 'ALAMEDA', 'PRACA', 'LARGO', 'PASSARELA', 'VIADUTO')
  AND ibge_logr_5n.radical_canonico NOT IN (
      'SEM DENOMINACAO', 'PROJETADA', 'PRINCIPAL', 'CENTRAL', 'COMUNITARIA', 
      'BRASIL', 'DO CANAL', 'CANAL', 'DA PAZ', 'PAZ', 'CRUZEIRO', 'DO CRUZEIRO', 
      'DA MATRIZ', 'MATRIZ', 'SAO JOSE', 'SANTO ANTONIO', 'SAO PEDRO', 'SAO PAULO', 
      'SERVIDAO', 'DA SERVIDAO', 'SEM SAIDA', 'BELA VISTA', 'BOA VISTA', 'NOVA', 'NOVO'
  )
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.4: Qualificação Canônica de Cidades e Distritos de CEP Único (-000)
-- - Confiança: 0.50 (Qualificação geográfica distrital/municipal)
-- ----------------------------------------------------------------------------
WITH cidades_cep_unico AS (
    SELECT DISTINCT uf, municipio_normalizado, cep
    FROM correios_processed
    WHERE tipo_cep = 'MUNICIPIO_UNICO'
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = ibge_logr_5n.logr,
    bairro_ajuste = ibge_logr_5n.dsc_localidade_normalizado,
    cep_ajuste = c.cep,
    match_method = 'MUNICIPIO_CEP_UNICO',
    match_confidence = 0.50
FROM cidades_cep_unico c
WHERE ibge_logr_5n.uf = c.uf
  AND ibge_logr_5n.municipio_normalizado = c.municipio_normalizado
  AND ibge_logr_5n.logradouro_ajuste IS NULL;

WITH ceps_gerais AS (
    SELECT DISTINCT cep
    FROM correios_processed
    WHERE tipo_cep = 'MUNICIPIO_UNICO' OR cep LIKE '%000'
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = ibge_logr_5n.logr,
    bairro_ajuste = ibge_logr_5n.dsc_localidade_normalizado,
    cep_ajuste = cg.cep,
    match_method = 'MUNICIPIO_CEP_UNICO',
    match_confidence = 0.50
FROM ceps_gerais cg
WHERE ibge_logr_5n.cep = cg.cep
  AND ibge_logr_5n.logradouro_ajuste IS NULL;


-- ----------------------------------------------------------------------------
-- ETAPA 2.5a: Resgate de Rodovias e Estradas Oficiais com Nome Exato no Município
-- - Confiança: 0.90
-- ----------------------------------------------------------------------------
WITH ranked_roads AS (
    SELECT 
        ibge.id,
        c.logradouro_normalizado AS logradouro_ajuste,
        c.bairro_normalizado AS bairro_ajuste,
        c.cep AS cep_ajuste,
        'EXACT_ROAD_NAME_MATCH' AS match_method,
        0.90 AS match_confidence,
        ROW_NUMBER() OVER (
            PARTITION BY ibge.id 
            ORDER BY 
                CASE WHEN ibge.dsc_localidade_normalizado = c.bairro_normalizado THEN 3 ELSE 1 END DESC,
                c.cep ASC
        ) AS rn
    FROM ibge_logr_5n ibge
    JOIN correios_processed c
      ON ibge.uf = c.uf 
     AND ibge.municipio_normalizado = c.municipio_normalizado
     AND ibge.logr = c.logradouro_normalizado
    WHERE ibge.match_method IS NULL
      AND ibge.nom_tipo_seglogr IN ('RODOVIA', 'ESTRADA', 'RAMAL', 'LINHA', 'VICINAL')
      AND (ibge.uf != 'DF' OR ibge.dsc_localidade_normalizado = c.bairro_normalizado)
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = r.logradouro_ajuste,
    bairro_ajuste = r.bairro_ajuste,
    cep_ajuste = r.cep_ajuste,
    match_method = r.match_method,
    match_confidence = r.match_confidence
FROM ranked_roads r
WHERE ibge_logr_5n.id = r.id AND r.rn = 1;


-- ----------------------------------------------------------------------------
-- ETAPA 2.5b: Resgate por Bairro Harmonizado (Lookup em Arrow, sem regex SQL)
-- - Usa 'bairro_clean_lookup' pré-computado via strip_neighborhood_prefix
-- - Confiança: 0.92
-- ----------------------------------------------------------------------------
WITH candidates AS (
    SELECT 
        ibge.id,
        c.logradouro_normalizado AS logradouro_ajuste,
        c.bairro_normalizado AS bairro_ajuste,
        c.cep AS cep_ajuste,
        'EXACT_RADICAL_AND_NEIGHBORHOOD_HARMONIZED' AS match_method,
        0.92 AS match_confidence,
        b_ibge.bairro_clean AS ibge_bairro_clean,
        b_corr.bairro_clean AS correios_bairro_clean,
        (ibge.logr = c.logradouro_normalizado) AS is_exact_logr
    FROM ibge_logr_5n ibge
    JOIN bairro_clean_lookup b_ibge ON ibge.dsc_localidade_normalizado = b_ibge.bairro_raw
    JOIN correios_processed c
      ON ibge.uf = c.uf 
     AND ibge.municipio_normalizado = c.municipio_normalizado
     AND (ibge.radical_canonico = c.radical_normalizado OR ibge.radical_normalizado = c.radical_normalizado)
    JOIN bairro_clean_lookup b_corr ON c.bairro_normalizado = b_corr.bairro_raw
    WHERE ibge.match_method IS NULL
      AND LENGTH(ibge.radical_canonico) >= 4
      AND ibge.nom_tipo_seglogr IN ('RUA', 'AVENIDA', 'TRAVESSA', 'ALAMEDA', 'PRACA', 'BECO', 'VIELA', 'LARGO', 'PASSARELA', 'VIADUTO')
      AND (ibge.nom_tipo_seglogr = c.tipo_logradouro OR ibge.logr = c.logradouro_normalizado)
),
filtered AS (
    SELECT *,
        jaro_winkler_similarity(ibge_bairro_clean, correios_bairro_clean) AS jaro_clean,
        REPLACE(ibge_bairro_clean, ' ', '') = REPLACE(correios_bairro_clean, ' ', '') AS is_space_stripped,
        (LENGTH(ibge_bairro_clean) >= 5 AND correios_bairro_clean LIKE '%' || ibge_bairro_clean || '%') AS is_ibge_in_correios,
        (LENGTH(correios_bairro_clean) >= 5 AND ibge_bairro_clean LIKE '%' || correios_bairro_clean || '%') AS is_correios_in_ibge
    FROM candidates
    WHERE LENGTH(ibge_bairro_clean) >= 4 AND LENGTH(correios_bairro_clean) >= 4
),
valid AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY id 
            ORDER BY 
                CASE WHEN is_exact_logr THEN 2 ELSE 1 END DESC,
                jaro_clean DESC,
                CASE WHEN is_space_stripped THEN 3 WHEN is_ibge_in_correios OR is_correios_in_ibge THEN 2 ELSE 1 END DESC,
                cep_ajuste ASC
        ) AS rn
    FROM filtered
    WHERE is_space_stripped
       OR (is_ibge_in_correios AND LENGTH(ibge_bairro_clean) >= 5)
       OR (is_correios_in_ibge AND LENGTH(correios_bairro_clean) >= 5)
       OR (jaro_clean >= 0.88 AND LENGTH(ibge_bairro_clean) >= 5 AND LENGTH(correios_bairro_clean) >= 5)
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = v.logradouro_ajuste,
    bairro_ajuste = v.bairro_ajuste,
    cep_ajuste = v.cep_ajuste,
    match_method = v.match_method,
    match_confidence = v.match_confidence
FROM valid v
WHERE ibge_logr_5n.id = v.id AND v.rn = 1;


-- ----------------------------------------------------------------------------
-- ETAPA 2.5c: Resgate por Geovalidação Haversine (Distância <= 1.5 km)
-- - Confiança: 0.88
-- ----------------------------------------------------------------------------
CREATE TEMP TABLE IF NOT EXISTS cep_centroids_5n AS
SELECT 
    uf,
    municipio_normalizado,
    cep_ajuste AS cep,
    AVG(ref_latitude) AS cep_lat,
    AVG(ref_longitude) AS cep_lon
FROM ibge_logr_5n
WHERE match_method IN ('EXACT_CEP_AND_RADICAL', 'EXACT_RADICAL_AND_NEIGHBORHOOD', 'EXACT_UNIQUE_RADICAL_CITY')
  AND ref_latitude IS NOT NULL 
  AND ref_longitude IS NOT NULL
  AND ref_latitude BETWEEN -34 AND 5
  AND ref_longitude BETWEEN -74 AND -34
GROUP BY uf, municipio_normalizado, cep_ajuste;

WITH candidate_geo AS (
    SELECT 
        ibge.id,
        c.logradouro_normalizado AS logradouro_ajuste,
        c.bairro_normalizado AS bairro_ajuste,
        c.cep AS cep_ajuste,
        'GEO_HAVERSINE_PROXIMITY' AS match_method,
        0.88 AS match_confidence,
        2 * 6371.0088 * ASIN(SQRT(
            POWER(SIN(RADIANS(cent.cep_lat - ibge.ref_latitude) / 2), 2) +
            COS(RADIANS(ibge.ref_latitude)) * COS(RADIANS(cent.cep_lat)) *
            POWER(SIN(RADIANS(cent.cep_lon - ibge.ref_longitude) / 2), 2)
        )) AS dist_km,
        (ibge.logr = c.logradouro_normalizado) AS is_exact_logr,
        jaro_winkler_similarity(ibge.dsc_localidade_normalizado, c.bairro_normalizado) AS bairro_jaro
    FROM ibge_logr_5n ibge
    JOIN correios_processed c
      ON ibge.uf = c.uf 
     AND ibge.municipio_normalizado = c.municipio_normalizado
     AND (
         ibge.radical_canonico = c.radical_normalizado 
         OR ibge.radical_normalizado = c.radical_normalizado 
         OR ibge.nom_seglogr = c.radical_normalizado 
         OR ibge.logr = c.logradouro_normalizado
     )
    JOIN cep_centroids_5n cent
      ON c.uf = cent.uf 
     AND c.municipio_normalizado = cent.municipio_normalizado 
     AND c.cep = cent.cep
    WHERE ibge.match_method IS NULL
      AND LENGTH(ibge.radical_canonico) >= 4
      AND ibge.nom_tipo_seglogr IN ('RUA', 'AVENIDA', 'TRAVESSA', 'ALAMEDA', 'PRACA', 'BECO', 'VIELA', 'LARGO', 'PASSARELA', 'VIADUTO', 'PASSAGEM', 'QUADRA')
      AND (ibge.nom_tipo_seglogr = c.tipo_logradouro OR ibge.logr = c.logradouro_normalizado)
      AND ibge.ref_latitude IS NOT NULL 
      AND ibge.ref_longitude IS NOT NULL
      AND ibge.ref_latitude BETWEEN -34 AND 5 
      AND ibge.ref_longitude BETWEEN -74 AND -34
),
valid_geo AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY id 
            ORDER BY 
                CASE WHEN is_exact_logr THEN 2 ELSE 1 END DESC,
                dist_km ASC,
                bairro_jaro DESC,
                cep_ajuste ASC
        ) AS rn
    FROM candidate_geo
    WHERE dist_km <= 1.5
)
UPDATE ibge_logr_5n
SET 
    logradouro_ajuste = vg.logradouro_ajuste,
    bairro_ajuste = vg.bairro_ajuste,
    cep_ajuste = vg.cep_ajuste,
    match_method = vg.match_method,
    match_confidence = vg.match_confidence
FROM valid_geo vg
WHERE ibge_logr_5n.id = vg.id AND vg.rn = 1;

DROP TABLE IF EXISTS cep_centroids_5n;


-- ----------------------------------------------------------------------------
-- ETAPA 2.6: Flag Canônico de Auditoria de Correção de CEP
-- ----------------------------------------------------------------------------
UPDATE ibge_logr_5n
SET cep_corrigido = (cep_ajuste IS NOT NULL AND cep != cep_ajuste);
