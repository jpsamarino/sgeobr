# Relatório de Ingestão e Referência dos Dados Brutos (Camada Raw / Bronze)

**Data de Ingestão:** 14/11/2026  
**Banco Analítico:** `data/staging.duckdb` (DuckDB v1.0.0+ compatível com DBeaver e engines analíticas)  
**Pipeline de Execução:** [`pipelines/02_ingest_raw_to_duckdb.py`](file:///d:/projetos/sgeobr/pipelines/02_ingest_raw_to_duckdb.py)

---

## 1. Resumo Quantitativo das Tabelas Brutas

Todas as fontes brutas foram carregadas com fidelidade total (100% dos dados mantidos sem filtros preliminares de descarte na camada raw):

| Tabela no DuckDB | Quantidade de Registros | Colunas | Descrição e Observações |
| :--- | :---: | :---: | :--- |
| **`cnefe_raw`** | **111.102.875** | **34** | Base completa do CNEFE 2022 (todos os 27 estados da federação). Zero linhas descartadas. |
| **`correios_raw`** | **1.137.150** | **6** | Base do CEP Aberto / Correios. Preserva CEPs gerais de município (5.088), CEPs de bairro (5.064) e CEPs de logradouro (1.126.998), sem IDs internos de sistema (`id_municipio`, `id_uf`). |
| **`cities_raw`** | **5.594** | **6** | Base consolidada de municípios (5.570 municípios canônicos IBGE + 24 variantes oficiais/comuns de grafia) com DDD. |
| **`states_raw`** | **27** | **3** | Cadastro das 27 Unidades da Federação (`id_uf`, `state_name`, `state_code`). |
| **`cepaberto_cities_raw`** | **10.662** | **3** | Localidades e distritos da base do CEP Aberto (`id_municipio`, `city_name`, `id_uf`). |

---

## 2. Distribuição e Precisão das Coordenadas (`nv_geo_coord`) no CNEFE

No CNEFE 2022, o IBGE classifica a precisão da coordenada geográfica georreferenciada pelo indicador `nv_geo_coord`. A análise na base bruta revelou a seguinte distribuição exata:

| `nv_geo_coord` | Descrição Oficial IBGE | Registros | % da Base | Status para Camada Processada |
| :---: | :--- | :---: | :---: | :--- |
| **1** | Coordenada original do Censo (no ponto da edificação) | **103.943.000** | 93,56% | Alta precisão $\to$ Mantido no `cnefe_normalized` |
| **2** | Coordenada modificada pós-verificação em campo | **6.054.561** | 5,45% | Alta precisão $\to$ Mantido no `cnefe_normalized` |
| **3** | Coordenada estimada (próxima à face do logradouro) | **747.276** | 0,67% | Alta precisão $\to$ Mantido no `cnefe_normalized` |
| **4** | Centroide de Face de Quadra (aproximação geométrica) | **333.132** | 0,30% | Resolução grosseira (não usar como endereço pontual) |
| **5** | Centroide de Localidade / Povoado | **9.969** | 0,01% | Resolução grosseira |
| **6** | Centroide de Setor Censitário | **14.937** | 0,01% | Resolução grosseira |

### Subtotais de Resolução:
- **Alta Resolução (Níveis 1, 2 e 3):** **110.744.837** registros (99,68% da base nacional).
- **Centroides Aproximados (Níveis 4, 5 e 6):** **358.038** registros (0,32% da base nacional).

---

## 3. Validação de Integridade e Limites Geográficos

Foi realizada uma varredura sobre todas as 111.102.875 linhas para detectar coordenadas nulas ou fora dos limites do território nacional:

- **Coordenadas Nulas (`latitude IS NULL OR longitude IS NULL`):** **EXATAMENTE 0** (todas as 111.102.875 linhas foram convertidas com sucesso para `DOUBLE`).
- **Limites Geográficos Observados (Bounding Box):**
  - **Latitude Mínima:** `-33.745409` (Extremo Sul: Chuí / RS)
  - **Latitude Máxima:** `+5.154685` (Extremo Norte: Monte Caburaí / RR)
  - **Longitude Mínima:** `-73.665009` (Extremo Oeste: Serra do Divisor / AC)
  - **Longitude Máxima:** `-32.398187` (Extremo Leste: Fernando de Noronha / PE)
  - **Coordenadas Fora dos Limites do Brasil:** **0**

---

## 4. Dicionário das 34 Colunas Preservadas em `cnefe_raw`

| # | Coluna DuckDB | Tipo | Descrição IBGE |
| :---: | :--- | :--- | :--- |
| 1 | `cod_unico_endereco` | BIGINT | Identificador único nacional do endereço no CNEFE |
| 2 | `cod_uf` | INTEGER | Código IBGE da Unidade da Federação (2 dígitos) |
| 3 | `cod_municipio` | INTEGER | Código IBGE do município (5 ou 7 dígitos) |
| 4 | `cod_distrito` | BIGINT | Código IBGE do distrito |
| 5 | `cod_subdistrito` | BIGINT | Código IBGE do subdistrito |
| 6 | `cod_setor` | VARCHAR | Código do setor censitário |
| 7 | `num_quadra` | INTEGER | Número da quadra no setor censitário |
| 8 | `num_face` | INTEGER | Número da face da quadra |
| 9 | `cep` | VARCHAR | CEP com 8 dígitos sanitizados |
| 10 | `dsc_localidade` | VARCHAR | Nome do bairro, localidade ou povoado |
| 11 | `nom_tipo_seglogr` | VARCHAR | Tipo do segmento de logradouro (ex: RUA, AVENIDA, TRAVESSA) |
| 12 | `nom_titulo_seglogr` | VARCHAR | Título honorífico ou descritivo (ex: DOUTOR, PADRE, CORONEL) |
| 13 | `nom_seglogr` | VARCHAR | Nome próprio do logradouro |
| 14 | `num_endereco` | VARCHAR | Número do endereço predial |
| 15 | `dsc_modificador` | VARCHAR | Modificador do número (ex: SN, KM 14, BLOCO A, LOTE 5) |
| 16 | `nom_comp_elem1` | VARCHAR | Tipo do complemento 1 (ex: APTO, BLOCO, SALA) |
| 17 | `val_comp_elem1` | VARCHAR | Valor do complemento 1 (ex: 101, B, 302) |
| 18 | `nom_comp_elem2` | VARCHAR | Tipo do complemento 2 |
| 19 | `val_comp_elem2` | VARCHAR | Valor do complemento 2 |
| 20 | `nom_comp_elem3` | VARCHAR | Tipo do complemento 3 |
| 21 | `val_comp_elem3` | VARCHAR | Valor do complemento 3 |
| 22 | `nom_comp_elem4` | VARCHAR | Tipo do complemento 4 |
| 23 | `val_comp_elem4` | VARCHAR | Valor do complemento 4 |
| 24 | `nom_comp_elem5` | VARCHAR | Tipo do complemento 5 |
| 25 | `val_comp_elem5` | VARCHAR | Valor do complemento 5 |
| 26 | `latitude` | DOUBLE | Latitude em formato decimal |
| 27 | `longitude` | DOUBLE | Longitude em formato decimal |
| 28 | `nv_geo_coord` | INTEGER | Nível de precisão da coordenada (1 a 6) |
| 29 | `cod_especie` | INTEGER | Espécie do endereço (domicílio particular, coletivo, estabelecimento) |
| 30 | `dsc_estabelecimento` | VARCHAR | Nome fantasia ou razão social do estabelecimento |
| 31 | `cod_indicador_estab_endereco` | INTEGER | Indicador de estabelecimento no endereço |
| 32 | `cod_indicador_const_endereco` | INTEGER | Indicador de endereço em construção |
| 33 | `cod_indicador_finalidade_const` | INTEGER | Finalidade da construção |
| 34 | `cod_tipo_especi` | INTEGER | Tipo específico de domicílio/estabelecimento |

---

## 5. Estrutura Preservada em `correios_raw`

| Coluna | Tipo | Descrição |
| :--- | :--- | :--- |
| `cep` | VARCHAR | CEP com 8 dígitos |
| `logradouro` | VARCHAR | Nome da via oficial dos Correios (NULL para CEP de cidade/bairro) |
| `complemento` | VARCHAR | Faixa de numeração (ex: `- de 151/152 ao fim`) |
| `bairro` | VARCHAR | Nome do bairro dos Correios |
| `municipio` | VARCHAR | Nome do município resolvido via JOIN com `cepaberto_cities_raw` |
| `uf` | VARCHAR | Sigla da Unidade da Federação (2 letras) via JOIN com `states_raw` |

---

## 6. Referências das Fontes e Arquivos Originais

1. **IBGE - Censo Demográfico 2022 (CNEFE):**
   - **Origem:** Servidor FTP do Instituto Brasileiro de Geografia e Estatística.
   - **URL Base:** `https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Cadastro_Nacional_de_Enderecos_para_Fins_Estatisticos/CSV/UF/`
   - **Arquivos:** 27 arquivos compactados por UF (`AC.zip` a `TO.zip`), totalizando **18,18 GB** de CSVs descompactados em `data/raw/`.

2. **Base de CEPs (CEP Aberto / Correios):**
   - **Origem:** `extrernal_reference/cep_aberto/`
   - **Conteúdo:** 135 arquivos CSV particionados por UF (`ac.cepaberto_parte_1.csv` a `to.cepaberto_parte_2.csv`), mais as tabelas relacionais `cities.csv` (10.662 distritos/localidades) e `states.csv` (27 UFs).

3. **Cadastro Consolidado de Cidades e DDD:**
   - **Origem:** `extrernal_reference/cities_complete.csv`
   - **Conteúdo:** 5.594 municípios consolidados com código IBGE de 7 dígitos, sigla da UF, nome oficial, nome normalizado, DDD associado e indicador de variantes toponímicas (`is_variant`).

4. **Regras e Consultas Históricas de Migração:**
   - Arquivos legados de referência do projeto: `extrernal_reference/process_ibge_cnefe.json` e `extrernal_reference/migration_ibge_cnefe.json`, que consolidavam as transformações analíticas originais de unaccent, junção dos Correios e filtragem de resolução (`WHERE cnf.nv_geo_coord IN (1, 2, 3)`).
