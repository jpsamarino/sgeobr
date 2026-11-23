from pathlib import Path

import duckdb

from utils.config import EXTERNAL_REF_DIR, RAW_DIR, ensure_directories
from utils.db import duckdb_session, get_row_count, table_exists


def ingest_cnefe_csv(
    conn: duckdb.DuckDBPyConnection, csv_files: list[Path], force: bool = False
):
    """Ingest CNEFE CSV files into cnefe_raw table preserving all 34 columns with comma-to-dot float conversion."""
    if not csv_files:
        print("[AVISO] Nenhum CSV do CNEFE encontrado para ingestão.")
        return

    if not force and table_exists(conn, "cnefe_raw"):
        count = get_row_count(conn, "cnefe_raw")
        # Check if table already has all 34 columns
        cols = [c[0].lower() for c in conn.execute("DESCRIBE cnefe_raw").fetchall()]
        if (
            count >= 111_000_000
            and "dsc_modificador" in cols
            and "cod_unico_endereco" in cols
        ):
            print(
                f"[OK] cnefe_raw já existe com todas as 34 colunas e {count:,} registros. Pulando ingestão."
            )
            return

    conn.execute("DROP TABLE IF EXISTS cnefe_raw")
    file_patterns = [str(f).replace("\\", "/") for f in csv_files]

    print(
        f"Ingerindo {len(csv_files)} arquivos CNEFE (34 colunas completas) para staging.cnefe_raw..."
    )
    query = f"""
    CREATE TABLE cnefe_raw AS
    SELECT 
        TRY_CAST(cod_unico_endereco AS BIGINT) AS cod_unico_endereco,
        TRY_CAST(cod_uf AS INTEGER) AS cod_uf,
        TRY_CAST(cod_municipio AS INTEGER) AS cod_municipio,
        TRY_CAST(cod_distrito AS BIGINT) AS cod_distrito,
        TRY_CAST(cod_subdistrito AS BIGINT) AS cod_subdistrito,
        TRIM(cod_setor) AS cod_setor,
        TRY_CAST(num_quadra AS INTEGER) AS num_quadra,
        TRY_CAST(num_face AS INTEGER) AS num_face,
        REGEXP_REPLACE(CAST(cep AS VARCHAR), '[^0-9]', '') AS cep,
        TRIM(dsc_localidade) AS dsc_localidade,
        TRIM(nom_tipo_seglogr) AS nom_tipo_seglogr,
        TRIM(nom_titulo_seglogr) AS nom_titulo_seglogr,
        TRIM(nom_seglogr) AS nom_seglogr,
        TRIM(num_endereco) AS num_endereco,
        TRIM(dsc_modificador) AS dsc_modificador,
        TRIM(nom_comp_elem1) AS nom_comp_elem1,
        TRIM(val_comp_elem1) AS val_comp_elem1,
        TRIM(nom_comp_elem2) AS nom_comp_elem2,
        TRIM(val_comp_elem2) AS val_comp_elem2,
        TRIM(nom_comp_elem3) AS nom_comp_elem3,
        TRIM(val_comp_elem3) AS val_comp_elem3,
        TRIM(nom_comp_elem4) AS nom_comp_elem4,
        TRIM(val_comp_elem4) AS val_comp_elem4,
        TRIM(nom_comp_elem5) AS nom_comp_elem5,
        TRIM(val_comp_elem5) AS val_comp_elem5,
        TRY_CAST(REPLACE(latitude, ',', '.') AS DOUBLE) AS latitude,
        TRY_CAST(REPLACE(longitude, ',', '.') AS DOUBLE) AS longitude,
        TRY_CAST(nv_geo_coord AS INTEGER) AS nv_geo_coord,
        TRY_CAST(cod_especie AS INTEGER) AS cod_especie,
        TRIM(dsc_estabelecimento) AS dsc_estabelecimento,
        TRY_CAST(cod_indicador_estab_endereco AS INTEGER) AS cod_indicador_estab_endereco,
        TRY_CAST(cod_indicador_const_endereco AS INTEGER) AS cod_indicador_const_endereco,
        TRY_CAST(cod_indicador_finalidade_const AS INTEGER) AS cod_indicador_finalidade_const,
        TRY_CAST(cod_tipo_especi AS INTEGER) AS cod_tipo_especi
    FROM read_csv_auto({file_patterns}, delim=';', header=True, all_varchar=True);
    """
    conn.execute(query)
    count = get_row_count(conn, "cnefe_raw")
    print(f"[OK] cnefe_raw criada com {count:,} registros e todas as 34 colunas.")


def _ingest_cities_raw(conn: duckdb.DuckDBPyConnection, ext_dir: Path) -> None:
    """Ingere tabela de cidades (cities_raw) a partir do catálogo completo ou legado."""
    cities_complete = ext_dir / "cities_complete.csv"
    cities_legacy = ext_dir / "cities_and_ddd.csv"

    if cities_complete.exists():
        conn.execute("DROP TABLE IF EXISTS cities_raw")
        cities_path = str(cities_complete).replace("\\", "/")
        conn.execute(f"""
        CREATE TABLE cities_raw AS
        SELECT 
            CAST(city_code AS INTEGER) AS city_code,
            TRIM(state_code) AS state_code,
            TRIM(city_name) AS city_name,
            TRIM(city_normalized) AS city_normalized,
            CAST(ddd AS VARCHAR) AS ddd,
            CAST(is_variant AS INTEGER) AS is_variant
        FROM read_csv_auto('{cities_path}', delim=';', header=True);
        """)
        print(
            f"[OK] cities_raw criada a partir de cities_complete.csv com {get_row_count(conn, 'cities_raw')} municípios."
        )
    elif cities_legacy.exists():
        conn.execute("DROP TABLE IF EXISTS cities_raw")
        cities_path = str(cities_legacy).replace("\\", "/")
        conn.execute(f"""
        CREATE TABLE cities_raw AS
        SELECT 
            CAST(CO_MUNICIPIO AS INTEGER) AS city_code,
            TRIM(SG_UF) AS state_code,
            TRIM(NO_MUNICIPIO) AS city_name,
            UPPER(TRIM(NO_MUNICIPIO)) AS city_normalized,
            CAST(CO_CODIGO_NACIONAL AS VARCHAR) AS ddd,
            0 AS is_variant
        FROM read_csv_auto('{cities_path}', delim=';', header=True);
        """)
        print(
            f"[OK] cities_raw criada a partir de cities_and_ddd.csv com {get_row_count(conn, 'cities_raw')} municípios."
        )


def _ingest_correios_raw(conn: duckdb.DuckDBPyConnection, ext_dir: Path) -> None:
    """Ingere CEPs e logradouros (correios_raw) integrando CEP Aberto com estados e municípios."""
    cep_dir = ext_dir / "cep_aberto"
    states_csv = cep_dir / "states.csv"
    if not states_csv.exists():
        states_csv = ext_dir / "states.csv"

    if states_csv.exists():
        conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE _temp_states AS
        SELECT 
            CAST(column0 AS INTEGER) AS id_uf,
            TRIM(column1) AS state_name,
            TRIM(column2) AS state_code
        FROM read_csv_auto('{str(states_csv).replace("\\", "/")}', header=False);
        """)
    else:
        conn.execute(
            "CREATE OR REPLACE TEMP TABLE _temp_states (id_uf INTEGER, state_name VARCHAR, state_code VARCHAR)"
        )

    cities_cepaberto_csv = cep_dir / "cities.csv"
    if cities_cepaberto_csv.exists():
        conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE _temp_cepaberto_cities AS
        SELECT 
            CAST(column0 AS INTEGER) AS id_municipio,
            TRIM(column1) AS city_name,
            CAST(column2 AS INTEGER) AS id_uf
        FROM read_csv_auto('{str(cities_cepaberto_csv).replace("\\", "/")}', header=False);
        """)
    else:
        conn.execute(
            "CREATE OR REPLACE TEMP TABLE _temp_cepaberto_cities (id_municipio INTEGER, city_name VARCHAR, id_uf INTEGER)"
        )

    if cep_dir.exists():
        cep_files = [
            f
            for f in cep_dir.glob("*.csv")
            if f.name not in ("states.csv", "cities.csv")
        ]
        if cep_files:
            file_patterns = [str(f).replace("\\", "/") for f in cep_files]
            conn.execute("DROP TABLE IF EXISTS correios_raw")
            conn.execute(f"""
            CREATE TABLE correios_raw AS
            SELECT 
                REGEXP_REPLACE(c.column0, '[^0-9]', '') AS cep,
                TRIM(c.column1) AS logradouro,
                TRIM(c.column2) AS complemento,
                TRIM(c.column3) AS bairro,
                cid.city_name AS municipio,
                s.state_code AS uf
            FROM read_csv_auto({file_patterns}, header=False, escape='"', ignore_errors=true, all_varchar=True) c
            LEFT JOIN _temp_cepaberto_cities cid ON TRY_CAST(c.column4 AS INTEGER) = cid.id_municipio
            LEFT JOIN _temp_states s ON TRY_CAST(c.column5 AS INTEGER) = s.id_uf;
            """)
            print(
                f"[OK] correios_raw criada com {get_row_count(conn, 'correios_raw')} CEPs."
            )
            # Remove tabelas legadas permanentes que não são mais necessárias
            conn.execute("DROP TABLE IF EXISTS cepaberto_cities_raw")
            conn.execute("DROP TABLE IF EXISTS states_raw")


def ingest_auxiliary_tables(conn: duckdb.DuckDBPyConnection, ext_dir: Path):
    """Ingest auxiliary reference data: cities, ddd, and cep aberto."""
    _ingest_cities_raw(conn, ext_dir)
    _ingest_correios_raw(conn, ext_dir)


if __name__ == "__main__":
    ensure_directories()
    with duckdb_session() as conn:
        cnefe_files = sorted(RAW_DIR.glob("*.csv"))
        ingest_cnefe_csv(conn, cnefe_files)
        ingest_auxiliary_tables(conn, EXTERNAL_REF_DIR)
