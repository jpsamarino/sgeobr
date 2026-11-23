# Especificação Técnica: Pipeline de Dados sgeobr

**Data:** 14/11/2026  
**Status:** Aprovado para Planejamento  
**Objetivo:** Reescrever e consolidar a engenharia de dados e geração das bases geográficas de endereçamento nacional consumidas pela biblioteca `OpenAddrBR`, substituindo os scripts e notebooks legados de `SD-External-Data` por uma arquitetura moderna, modular e de alta performance.

---

## 1. Visão Geral e Escopo

O repositório `sgeobr` é o único responsável pelo ciclo de vida de dados (ETL, padronização, clusterização espacial, geração de índices vetoriais e de texto, e empacotamento) que abastece o projeto `OpenAddrBR`.

### Artefatos Finais Produzidos (Contrato de Saída com OpenAddrBR):
1. **`sgeobr.db`**: Banco SQLite otimizado para consultas OLTP com latência < 0,5 ms contendo ~53,2M de coordenadas georreferenciadas (`geo_locations`), ~1,72M de endereços (`address`), logradouros (`street`), bairros (`neighborhood`), cidades (`cities`), estados (`states`), CEPs com múltiplas ruas (`multi_street_ceps`) e consultas de busca (`street_query`).
2. **`tantivy.tar.zst`**: Índices de texto n-gram (2 a 4) para autocomplete instantâneo de ruas, bairros e cidades.
3. **`usearch_v2.tar.zst`**: Índices vetoriais HNSW por município gerados a partir do modelo `sentence-transformers/paraphrase-xlm-r-multilingual-v1` (768 dimensões, métrica `cos`).
4. **Exportação Hugging Face**: Script automatizado de upload para o dataset `jpsamarino/OpenAddrBR`.

---

## 2. Arquitetura e Estrutura de Diretórios

O projeto adota scripts Python executáveis diretamente (`.py`), centralização de staging analítico em **DuckDB**, utilitários compartilhados na pasta `utils/`, e suíte de testes unitários em `tests/`.

```text
sgeobr/
├── data/                               # Dados locais (100% no .gitignore)
│   ├── raw/                            # ZIPs e CSVs originais (IBGE CNEFE, Correios, DDD)
│   ├── staging.duckdb                  # Banco analítico DuckDB que mantém todas as tabelas intermediárias
│   └── exports/                        # Artefatos prontos (sgeobr.db, tantivy/, usearch_v2/, *.tar.zst)
│
├── pipelines/                          # Scripts executáveis numerados e independentes
│   ├── 01_download_sources.py          # Download opcional de dados brutos (IBGE FTP / Correios)
│   ├── 02_ingest_raw_to_duckdb.py      # Carga de CSVs brutos para staging.duckdb com filtros iniciais
│   ├── 03_normalize_cnefe_correios.py  # Normalização textual (unaccent, caixa alta, radicais e prefixos)
│   ├── 04_merge_address.py             # Matching em camadas (Exato -> Fuzzy Radical -> Vetorial) (O/A)
│   ├── 05_migrate_geo_locations.py     # Migração dos pontos de latitude/longitude válidos
│   ├── 06_cluster_street_ids.py        # Clusterização espacial com Union-Find e limiares por tipo de via
│   ├── 07_migrate_cities_states.py     # Cidades e estados IBGE / DDD
│   ├── 08_migrate_street.py            # Consolidação da tabela street
│   ├── 09_migrate_neighborhoods.py     # Cálculo de centroides geográficos de bairros
│   ├── 10_migrate_multi_street_ceps.py # Detecção de CEPs multi-rua (>= 10 ruas)
│   ├── 11_migrate_street_query.py      # Tabela unificada street_query
│   ├── 12_build_tantivy_indexes.py     # Construção dos 3 índices ngram Tantivy
│   ├── 13_build_usearch_indexes.py     # Geração de embeddings e índices HNSW usearch
│   ├── 14_package_and_export.py        # Validação de integridade, compressão Zstandard e upload HF
│   └── run_all.py                      # Execução sequencial completa com checagem de erros
│
├── utils/                              # Código compartilhado entre pipelines e testes
│   ├── __init__.py
│   ├── text.py                         # unaccent, maiúsculas, sanitização de espaços e pontuação
│   ├── prefixes.py                     # Dicionários de tipos de logradouro (Rua, Av, Rod) e títulos (Dr, Pe)
│   ├── numbers.py                      # Conversão de numerais romanos e números por extenso para dígitos
│   ├── matching.py                     # Funções de matching em camadas (RapidFuzz WRatio)
│   ├── spatial.py                      # Funções de distância (Haversine) e Union-Find espacial
│   └── db.py                           # Utilitários de conexão para DuckDB e exportador SQLite
│
├── tests/                              # Testes unitários focados
│   ├── test_text_utils.py              # Teste das rotinas de normalização e unaccent
│   ├── test_prefixes_numbers.py        # Teste de extração de radicais e conversão numérica
│   ├── test_01_download.py             # Teste de validação e verificação de arquivos locais
│   ├── test_02_ingest.py               # Teste de carga e parsing do CNEFE em DuckDB
│   ├── test_03_normalize.py            # Teste de padronização de campos de logradouro
│   └── test_spatial_clustering.py      # Teste do Union-Find com pontos de amostra
│
├── docs/                               # Documentação técnica e especificações
│   └── superpowers/specs/              # Especificações de arquitetura
├── .gitignore                          # Ignorando data/, *.duckdb, *.db, *.tar.zst, etc.
├── pyproject.toml                      # Dependências do projeto (uv/pip)
└── README.md                           # Documentação executiva e instruções
```

---

## 3. Detalhamento dos Primeiros 3 Módulos (Fase 1)

### Módulo 1: `pipelines/01_download_sources.py`
- **Responsabilidade:** Gerenciar o download ou localização dos arquivos brutos necessários.
- **Fontes:**
  - CNEFE 2022: 27 arquivos ZIP correspondentes aos estados (`https://ftp.ibge.gov.br/.../CSV/UF/{uf}.zip`).
  - Municípios e DDD: `cities_and_ddd.csv` (já disponível em `extrernal_reference/`).
  - Estados: `states.csv` (já disponível em `extrernal_reference/`).
  - Base Correios / CEP Aberto: CSVs de referência já disponíveis em `extrernal_reference/cep_aberto/`.
- **Comportamento:**
  - Suporta flag `--data-dir` ou variável de ambiente. Se os arquivos já existirem em `data/raw/` (ou forem apontados em outra pasta local), valida sua existência e integridade (tamanho) sem refazer download.
  - Oferece opção de download automático com streaming e barra de progresso caso os arquivos não existam localmente.

### Módulo 2: `pipelines/02_ingest_raw_to_duckdb.py`
- **Responsabilidade:** Ingerir os CSVs brutos diretamente para o banco `data/staging.duckdb`.
- **Estratégia:**
  - O DuckDB faz a leitura de CSVs com detecção paralela de tipos e múltiplos threads (`read_csv_auto`).
  - Aplica filtro de qualidade de coordenadas do CNEFE: `nv_geo_coord IN (1, 2, 3)` (descarta coordenadas de baixa resolução como localidade geral ou centro de setor censitário quando houver coordenada de face/endereço).
  - Cria as tabelas de staging no DuckDB:
    - `cnefe_raw`: colunas essenciais `cod_municipio`, `cep`, `dsc_localidade`, `nom_tipo_seglogr`, `nom_titulo_seglogr`, `nom_seglogr`, `num_endereco`, `latitude`, `longitude`, `nv_geo_coord`.
    - `correios_raw`: colunas `cep`, `uf`, `municipio`, `bairro`, `logradouro`.
    - `cities_raw`: `cd_municipio`, `sg_uf`, `nm_municipio`.

### Módulo 3: `pipelines/03_normalize_cnefe_correios.py`
- **Responsabilidade:** Higienizar os dados textuais de forma determinística antes do matching.
- **Regras de Normalização:**
  - Remoção de acentuação gráfica (`text_to_ascii`).
  - Conversão para maiúsculas e limpeza de pontuação residual.
  - Extração do **radical** da via (exemplo: "AVENIDA DOUTOR ARNALDO" $\to$ Prefixo: "AVENIDA", Título: "DOUTOR", Radical: "ARNALDO").
  - Substituição de numerais romanos ("RUA X" $\to$ "RUA 10") e numerais escritos por extenso ("RUA SETE" $\to$ "RUA 7").
  - Gera as tabelas intermediárias no DuckDB:
    - `cnefe_normalized`: com `street_name`, `street_normalized`, `street_radical`, `neighborhood_normalized`.
    - `correios_normalized`: com `street_name`, `street_normalized`, `street_radical`, `neighborhood_normalized`.

---

## 4. Utilitários Compartilhados (`utils/`)

- `utils/text.py`: Funções rápidas de substituição de acentos (usando tabela de tradução ASCII nativa e rápida em C/Python) e sanitização de strings.
- `utils/prefixes.py`: Lista padronizada de tipos de logradouros oficiais e títulos com mapeamento para siglas padrão.
- `utils/numbers.py`: Mapeamento de numerais romanos e texto por extenso.
- `utils/db.py`: Conector para `data/staging.duckdb` garantindo fechamento correto e configuração de threads.

---

## 5. Estratégia de Testes (`tests/`)

- **`test_text_utils.py`**:
  - Testa se acentos são removidos perfeitamente: "São Paulo" $\to$ "SAO PAULO", "Praça" $\to$ "PRACA".
- **`test_prefixes_numbers.py`**:
  - Testa extração de prefixos e numerais: "Rua Dois de Julho" $\to$ radical "2 DE JULHO".
  - Testa numerais romanos: "Rua Pedro II" $\to$ "RUA PEDRO 2".
- **`test_01_download.py`**:
  - Testa validação de arquivos locais e simulação de download com mock.
- **`test_02_ingest.py`**:
  - Testa a ingestão de um CSV sintético de teste do CNEFE com 50 linhas para verificar se as colunas e filtros de `nv_geo_coord` funcionam.
- **`test_03_normalize.py`**:
  - Testa a tabela gerada no DuckDB com casos reais de endereços brasileiros.

---

## 6. Próximos Passos
Após a aprovação desta especificação, acionaremos o skill de planejamento (`writing-plans`) e a implementação orientada a subagentes para os utilitários, testes e os 3 primeiros pipelines.
