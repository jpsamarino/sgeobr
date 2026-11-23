"""Pipeline 11: Criação e Extração da Tabela neighborhood.

Migrado e adaptado de 6-migrate_neighborhoods.ipynb para rodar sobre o DuckDB.
Extrai todos os bairros únicos por município a partir da tabela address,
calculando a coordenada central (centroide) mais representativa de cada bairro.
"""

import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session


class NeighborhoodSample(NamedTuple):
    neighborhood_normalized: str
    neighborhood_name: str
    city_code: int
    ref_latitude: float | None
    ref_longitude: float | None


def migrate_neighborhoods(conn: duckdb.DuckDBPyConnection) -> int:
    """Cria a tabela neighborhood a partir de address no DuckDB."""
    print("=== Pipeline 11: Criação da Tabela neighborhood no DuckDB ===")
    t0 = time.time()

    conn.execute("DROP TABLE IF EXISTS neighborhood;")

    create_sql = """
    CREATE TABLE neighborhood AS
    SELECT neighborhood_normalized, neighborhood_name, city_code, ref_latitude, ref_longitude
    FROM (
        WITH address_with_centroid AS (
            SELECT 
                neighborhood_normalized,
                neighborhood_name,
                city_code,
                ref_latitude,
                ref_longitude,
                AVG(ref_latitude) OVER (
                    PARTITION BY neighborhood_normalized, city_code
                ) AS centroid_lat,
                AVG(ref_longitude) OVER (
                    PARTITION BY neighborhood_normalized, city_code
                ) AS centroid_lon
            FROM address
            WHERE neighborhood_name IS NOT NULL
              AND ref_latitude IS NOT NULL
              AND ref_longitude IS NOT NULL
        ),
        address_ranked AS (
            SELECT 
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY neighborhood_normalized, city_code 
                    ORDER BY (ref_latitude - centroid_lat) * (ref_latitude - centroid_lat) +
                             (ref_longitude - centroid_lon) * (ref_longitude - centroid_lon)
                ) AS rn
            FROM address_with_centroid
        )
        SELECT neighborhood_normalized, neighborhood_name, city_code, ref_latitude, ref_longitude
        FROM address_ranked
        WHERE rn = 1
    );
    """

    conn.execute(create_sql)

    res_total = conn.execute("SELECT COUNT(*) FROM neighborhood").fetchone()
    total_neighborhoods = int(res_total[0]) if res_total else 0
    elapsed = time.time() - t0

    print(f"[OK] Tabela neighborhood criada em {elapsed:.1f}s!")
    print(f"Total de bairros cadastrados: {total_neighborhoods:,}")

    sample_rows = conn.execute("SELECT * FROM neighborhood LIMIT 5").fetchall()
    print("\nAmostra (primeiros 5 bairros):")
    for row in [NeighborhoodSample(*r) for r in sample_rows]:
        print(
            f"  {row.neighborhood_name} ({row.neighborhood_normalized}, Cidade {row.city_code}): ({row.ref_latitude}, {row.ref_longitude})"
        )

    return total_neighborhoods


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session(STAGING_DB_PATH) as conn:
        migrate_neighborhoods(conn)


if __name__ == "__main__":
    main()
