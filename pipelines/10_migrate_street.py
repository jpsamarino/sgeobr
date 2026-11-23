"""Pipeline 10: Criação e Agregação da Tabela street.

Migrado e adaptado de 5-migrate_street.ipynb para rodar sobre o DuckDB.
Gera a tabela consolidada de logradouros por street_id e city_code,
com coordenadas representativas e contagem de registros.
"""

import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session


class StreetSample(NamedTuple):
    street_id: int
    street_normalized: str
    city_code: int
    qt_register_per_street: int
    qtd_register: int
    ref_latitude: float | None
    ref_longitude: float | None


def migrate_street(conn: duckdb.DuckDBPyConnection) -> int:
    """Cria a tabela street agregada a partir da tabela address no DuckDB."""
    print("=== Pipeline 10: Criação da Tabela street no DuckDB ===")
    t0 = time.time()

    conn.execute("DROP TABLE IF EXISTS street;")

    create_sql = """
    CREATE TABLE street AS
    SELECT DISTINCT
        a.street_id,
        a.street_normalized,
        a.city_code,
        agg.qt_register_per_street,
        CAST(agg.qtd_register AS BIGINT) AS qtd_register,
        a.ref_latitude,
        a.ref_longitude
    FROM (
        SELECT 
            street_id,
            city_code,
            COUNT(*) as qt_register_per_street,
            CAST(SUM(qt_refs) AS BIGINT) as qtd_register,
            MAX(qt_refs) as max_qt_refs
        FROM address
        GROUP BY street_id, city_code
    ) agg
    JOIN address a ON a.street_id = agg.street_id 
                  AND a.city_code = agg.city_code 
                  AND a.qt_refs = agg.max_qt_refs;
    """

    conn.execute(create_sql)

    res_total = conn.execute("SELECT COUNT(*) FROM street").fetchone()
    total_streets = int(res_total[0]) if res_total else 0
    elapsed = time.time() - t0

    print(f"[OK] Tabela street criada em {elapsed:.1f}s!")
    print(f"Total de logradouros unificados na tabela street: {total_streets:,}")

    sample_rows = conn.execute("SELECT * FROM street LIMIT 5").fetchall()
    print("\nAmostra (primeiras 5 linhas):")
    for row in [StreetSample(*r) for r in sample_rows]:
        print(
            f"  ID {row.street_id} ({row.street_normalized}, Cidade {row.city_code}): {row.qt_register_per_street} refs, {row.qtd_register} doms"
        )

    return total_streets


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session(STAGING_DB_PATH) as conn:
        migrate_street(conn)


if __name__ == "__main__":
    main()
