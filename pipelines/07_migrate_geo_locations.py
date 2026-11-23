"""Pipeline 07: Migração de Coordenadas Prediais para a tabela geo_locations.

Migrado e adaptado de 2-migrate_geo_locations.ipynb para rodar sobre o DuckDB.
Relaciona os 54,6M de pontos do CNEFE (cnefe_address_processed_4n) com o ID único
de cada via da tabela de logradouros (ibge_logr_5n).
"""

import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session


class GeoLocationSample(NamedTuple):
    address_id: int
    street_id: int
    address_number: str | None
    latitude: float
    longitude: float


def migrate_geo_locations(conn: duckdb.DuckDBPyConnection) -> int:
    """Cria a tabela geo_locations no DuckDB mapeando os pontos prediais aos IDs de via."""
    print("=== Pipeline 07: Criando tabela geo_locations no DuckDB ===")
    t0 = time.time()

    # Validação das tabelas fonte
    tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
    cnefe_table = (
        "cnefe_address_processed_4n"
        if "cnefe_address_processed_4n" in tables
        else "cnefe_address_processed"
    )
    logr_table = "ibge_logr_5n" if "ibge_logr_5n" in tables else "ibge_logr"

    print(f"Fonte de pontos: {cnefe_table}")
    print(f"Fonte de vias:   {logr_table}")

    conn.execute("DROP TABLE IF EXISTS geo_locations;")

    create_sql = f"""
    CREATE TABLE geo_locations AS
    SELECT 
        l.id AS address_id,
        l.id AS street_id,
        c.num_endereco AS address_number,
        c.latitude,
        c.longitude
    FROM {cnefe_table} c
    JOIN {logr_table} l
      ON c.cod_municipio = l.cod_municipio
     AND c.dsc_localidade_normalizado = l.dsc_localidade_normalizado
     AND c.logradouro_normalizado = l.logr
     AND c.cep = l.cep
     AND COALESCE(c.nom_tipo_seglogr, '') = COALESCE(l.nom_tipo_seglogr, '')
     AND COALESCE(c.nom_titulo_seglogr, '') = COALESCE(l.nom_titulo_seglogr, '')
     AND COALESCE(c.nom_seglogr, '') = COALESCE(l.nom_seglogr, '')
    WHERE c.latitude IS NOT NULL AND c.longitude IS NOT NULL;
    """

    print("Executando hash join e inserção em massa...")
    conn.execute(create_sql)

    res_total = conn.execute("SELECT COUNT(*) FROM geo_locations").fetchone()
    total_inserted = int(res_total[0]) if res_total else 0
    elapsed = time.time() - t0

    print(f"[OK] geo_locations criada em {elapsed:.1f}s!")
    print(f"Total de registros inseridos: {total_inserted:,}")

    # Amostra para verificação
    sample_rows = conn.execute("SELECT * FROM geo_locations LIMIT 5").fetchall()
    print("\nAmostra (primeiras 5 linhas):")
    for row in [GeoLocationSample(*r) for r in sample_rows]:
        print(
            f"  ID {row.address_id} (Rua {row.street_id}, Nº {row.address_number}): ({row.latitude}, {row.longitude})"
        )

    return total_inserted


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session() as conn:
        migrate_geo_locations(conn)


if __name__ == "__main__":
    main()
