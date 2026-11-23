"""Pipeline 09: Migração e Centroide da Tabela cities.

Migrado e adaptado de 4-migrate_cities.ipynb para rodar sobre o DuckDB.
Carrega as cidades a partir de cities_raw e calcula ref_latitude e ref_longitude
baseando-se no bairro mais adensado e na via com mais referências de cada município.
"""

import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session


class CitySample(NamedTuple):
    state_code: int
    city_code: int
    city_name: str
    city_normalized: str
    ref_latitude: float
    ref_longitude: float


def migrate_cities(conn: duckdb.DuckDBPyConnection) -> int:
    """Cria e atualiza as coordenadas da tabela cities no DuckDB."""
    print("=== Pipeline 09: Migração da Tabela cities no DuckDB ===")
    t0 = time.time()

    conn.execute("DROP TABLE IF EXISTS cities;")

    # 1. Cria a tabela cities a partir de cities_raw (incluindo todas as 5.594 grafias históricas e variantes)
    conn.execute("""
    CREATE TABLE cities AS
    SELECT 
        state_code,
        city_code,
        city_name,
        city_normalized,
        0.0::DOUBLE AS ref_latitude,
        0.0::DOUBLE AS ref_longitude
    FROM cities_raw
    ORDER BY city_code;
    """)

    res_count = conn.execute("SELECT COUNT(*) FROM cities").fetchone()
    total_cities = int(res_count[0]) if res_count else 0
    print(f"Cidades base carregadas de cities_raw: {total_cities:,}")

    # 2. Calcula centroide representativo da cidade (via de maior densidade no bairro mais populoso)
    print("Calculando centroide geoespacial de cada cidade a partir de address...")
    update_sql = """
    WITH
    bairro_stats AS (
        SELECT
            city_code,
            neighborhood_normalized,
            neighborhood_name,
            SUM(qt_refs)        AS total_refs,
            AVG(ref_latitude)   AS centroid_lat,
            AVG(ref_longitude)  AS centroid_lon
        FROM address
        WHERE neighborhood_normalized IS NOT NULL
          AND ref_latitude             IS NOT NULL
          AND ref_longitude            IS NOT NULL
        GROUP BY city_code, neighborhood_normalized, neighborhood_name
    ),
    top_bairro AS (
        SELECT *
        FROM (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY city_code
                    ORDER BY total_refs DESC
                ) AS rn
            FROM bairro_stats
        )
        WHERE rn = 1
    ),
    top_street AS (
        SELECT *
        FROM (
            SELECT
                a.city_code,
                a.neighborhood_normalized,
                a.neighborhood_name,
                a.ref_latitude,
                a.ref_longitude,
                a.qt_refs,
                ROW_NUMBER() OVER (
                    PARTITION BY a.city_code
                    ORDER BY a.qt_refs DESC
                ) AS rn
            FROM address a
            JOIN top_bairro t
                ON a.city_code               = t.city_code
               AND a.neighborhood_normalized = t.neighborhood_normalized
            WHERE a.ref_latitude  IS NOT NULL
              AND a.ref_longitude IS NOT NULL
        )
        WHERE rn = 1
    )
    UPDATE cities
    SET 
        ref_latitude = ts.ref_latitude,
        ref_longitude = ts.ref_longitude
    FROM top_street ts
    WHERE cities.city_code = ts.city_code;
    """
    conn.execute(update_sql)

    res_up = conn.execute(
        "SELECT COUNT(*) FROM cities WHERE ref_latitude != 0.0"
    ).fetchone()
    updated_count = int(res_up[0]) if res_up else 0
    elapsed = time.time() - t0

    print(f"[OK] Tabela cities concluída em {elapsed:.1f}s!")
    print(
        f"Total de cidades com coordenadas atribuídas: {updated_count:,} / {total_cities:,}"
    )

    sample_rows = conn.execute("SELECT * FROM cities LIMIT 5").fetchall()
    print("\nAmostra (primeiras 5 cidades):")
    for row in [CitySample(*r) for r in sample_rows]:
        print(
            f"  {row.city_code} - {row.city_name}/{row.state_code}: ({row.ref_latitude}, {row.ref_longitude})"
        )

    return updated_count


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session() as conn:
        migrate_cities(conn)


if __name__ == "__main__":
    main()
