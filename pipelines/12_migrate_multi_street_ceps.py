"""Pipeline 12: Criação da Tabela multi_street_ceps.

Migrado e adaptado de 7-migrate_multi_street_ceps.ipynb para rodar sobre o DuckDB.
Identifica e armazena os CEPs que cobrem mais de 10 logradouros distintos (CEPs genéricos / múltiplos).
"""

import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session


class MultiStreetCep(NamedTuple):
    zip_code: int
    street_count: int


def migrate_multi_street_ceps(
    conn: duckdb.DuckDBPyConnection, min_street_count: int = 10
) -> int:
    """Cria a tabela multi_street_ceps no DuckDB."""
    print("=== Pipeline 12: Criação da Tabela multi_street_ceps no DuckDB ===")
    t0 = time.time()

    conn.execute("DROP TABLE IF EXISTS multi_street_ceps;")

    create_sql = f"""
    CREATE TABLE multi_street_ceps AS
    SELECT 
        zip_code, 
        COUNT(DISTINCT street_id) AS street_count
    FROM address
    WHERE zip_code IS NOT NULL AND zip_code > 0
    GROUP BY zip_code
    HAVING COUNT(DISTINCT street_id) > {int(min_street_count)};
    """

    conn.execute(create_sql)

    res_total = conn.execute("SELECT COUNT(*) FROM multi_street_ceps").fetchone()
    total_ceps = int(res_total[0]) if res_total else 0
    elapsed = time.time() - t0

    print(f"[OK] Tabela multi_street_ceps criada em {elapsed:.1f}s!")
    print(f"Total de CEPs com mais de {min_street_count} logradouros: {total_ceps:,}")

    sample_rows = conn.execute(
        "SELECT * FROM multi_street_ceps ORDER BY street_count DESC LIMIT 5"
    ).fetchall()
    print("\nAmostra (Top 5 CEPs com maior multiplicidade de vias):")
    for row in [MultiStreetCep(*r) for r in sample_rows]:
        print(f"  CEP {row.zip_code:08d}: {row.street_count:,} logradouros")

    return total_ceps


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session(STAGING_DB_PATH) as conn:
        migrate_multi_street_ceps(conn)


if __name__ == "__main__":
    main()
