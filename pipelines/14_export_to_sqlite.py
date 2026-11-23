"""Pipeline 14: Exportação Final do DuckDB para o SQLite (sgeobr.db) com Índices.

Exporta as tabelas processadas e consolidadas no DuckDB para o banco SQLite de produção
utilizando a extensão de alta performance 'sqlite' do DuckDB, e em seguida cria
todos os índices necessários para a API/SDK em produção.
"""

import os
import sqlite3
import time
from pathlib import Path

import duckdb

from utils.config import DATA_DIR, STAGING_DB_PATH

SQLITE_OUTPUT_PATH = DATA_DIR / "sgeobr.db"

INDEX_COMMANDS = [
    # address
    "CREATE INDEX IF NOT EXISTS idx_address_city_street ON address(city_code, street_normalized);",
    "CREATE INDEX IF NOT EXISTS idx_address_id ON address(id);",
    "CREATE INDEX IF NOT EXISTS idx_address_zip_code ON address(zip_code);",
    "CREATE INDEX IF NOT EXISTS idx_address_street_id_qt_refs ON address(street_id, qt_refs DESC);",
    # cities
    "CREATE INDEX IF NOT EXISTS idx_cities_state_normalized ON cities(state_code, city_normalized);",
    # geo_locations
    "CREATE INDEX IF NOT EXISTS idx_geo_address_id ON geo_locations(address_id);",
    "CREATE INDEX IF NOT EXISTS geo_locations_street_id_IDX ON geo_locations(street_id, address_number);",
    # multi_street_ceps
    "CREATE INDEX IF NOT EXISTS idx_multi_street_ceps_count ON multi_street_ceps(street_count);",
    # street_query
    "CREATE INDEX IF NOT EXISTS idx_street_city ON street_query(street_normalized, city_code);",
    "CREATE INDEX IF NOT EXISTS idx_city ON street_query(city_code);",
]

# Esquemas com INTEGER PRIMARY KEY para garantir B-Tree rowid direta idêntica à lib
PREDEFINED_TABLE_DDL = {
    "multi_street_ceps": "CREATE TABLE sqlite_db.multi_street_ceps (zip_code INTEGER PRIMARY KEY, street_count INTEGER NOT NULL);",
    "street_query": "CREATE TABLE sqlite_db.street_query (query_id INTEGER PRIMARY KEY, street_normalized TEXT, city_code TEXT, street_ids TEXT);",
}


def export_to_sqlite(
    duckdb_path: Path = STAGING_DB_PATH, sqlite_path: Path = SQLITE_OUTPUT_PATH
) -> None:
    """Exporta as tabelas do DuckDB para o SQLite e gera todos os índices de produção."""
    print("=" * 70)
    print("  PIPELINE 14: EXPORTAÇÃO DEFINITIVA DUCKDB -> SQLITE COM ÍNDICES")
    print(f"  Origem DuckDB:  {duckdb_path}")
    print(f"  Destino SQLite: {sqlite_path}")
    print("=" * 70)

    t0 = time.time()
    if sqlite_path.exists():
        print(f"Removendo banco SQLite pré-existente: {sqlite_path}")
        os.remove(sqlite_path)

    # 1. Conexão DuckDB e cópia via extensão sqlite
    print("\n1. Conectando ao DuckDB e carregando extensão sqlite...")
    conn = duckdb.connect(str(duckdb_path))
    conn.execute("INSTALL sqlite;")
    conn.execute("LOAD sqlite;")
    conn.execute(f"ATTACH '{sqlite_path.as_posix()}' AS sqlite_db (TYPE SQLITE);")

    tables_to_export = [
        "cities",
        "neighborhood",
        "address",
        "geo_locations",
        "street",
        "multi_street_ceps",
        "street_query",
    ]

    for table in tables_to_export:
        t_sub = time.time()
        print(f"   -> Exportando tabela '{table}' para SQLite...")
        if table in PREDEFINED_TABLE_DDL:
            conn.execute(PREDEFINED_TABLE_DDL[table])
            conn.execute(f"INSERT INTO sqlite_db.{table} SELECT * FROM {table};")
        else:
            conn.execute(f"CREATE TABLE sqlite_db.{table} AS SELECT * FROM {table};")
        res_cnt = conn.execute(f"SELECT COUNT(*) FROM sqlite_db.{table}").fetchone()
        cnt = int(res_cnt[0]) if res_cnt else 0
        print(f"      [OK] {table}: {cnt:,} linhas em {time.time() - t_sub:.1f}s")

    conn.execute("DETACH sqlite_db;")
    conn.close()

    # 2. Criação dos índices diretamente no SQLite
    print("\n2. Conectando ao SQLite para criação dos índices de busca...")
    t_idx = time.time()
    sqlite_conn = sqlite3.connect(str(sqlite_path))
    sqlite_conn.execute("PRAGMA journal_mode = WAL;")
    sqlite_conn.execute("PRAGMA synchronous = NORMAL;")

    for idx_sql in INDEX_COMMANDS:
        t_i = time.time()
        idx_name = idx_sql.split("EXISTS")[1].split("ON")[0].strip()
        print(f"   -> Criando índice {idx_name}...")
        sqlite_conn.execute(idx_sql)
        print(f"      [OK] em {time.time() - t_i:.1f}s")

    sqlite_conn.commit()
    print("   -> Executando ANALYZE para otimização de estatísticas do SQLite...")
    sqlite_conn.execute("ANALYZE;")
    sqlite_conn.commit()
    print("   -> Executando VACUUM e PRAGMA optimize...")
    sqlite_conn.execute("VACUUM;")
    sqlite_conn.execute("PRAGMA optimize;")
    sqlite_conn.close()
    print(f"   [OK] Índices e otimização concluídos em {time.time() - t_idx:.1f}s")

    total_elapsed = time.time() - t0
    file_size_mb = sqlite_path.stat().st_size / (1024 * 1024)
    print("\n[SUCESSO] Banco SQLite de produção gerado com sucesso!")
    print(f"Arquivo final: {sqlite_path} ({file_size_mb:,.1f} MB)")
    print(f"Tempo total de exportação e indexação: {total_elapsed:.1f}s")


def main() -> None:
    export_to_sqlite()


if __name__ == "__main__":
    main()
