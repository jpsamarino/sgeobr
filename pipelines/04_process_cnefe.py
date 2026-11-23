"""Pipeline oficial Passo 4: Processamento e consolidação do CNEFE em nível de número predial (cnefe_address_processed)."""

import time
from pathlib import Path

import duckdb

from utils.config import STAGING_DB_PATH, ensure_directories
from utils.db import duckdb_session, get_row_count, table_exists

SQL_FILE_PATH = Path(__file__).parent / "sqls" / "04_process_cnefe.sql"


def build_cnefe_address_processed(conn: duckdb.DuckDBPyConnection) -> None:
    """Executa a consolidação em nível de número predial e medoide no DuckDB a partir do script SQL."""
    if not table_exists(conn, "cnefe_raw"):
        raise ValueError("Tabela cnefe_raw não encontrada no DuckDB.")
    if not table_exists(conn, "cities_raw"):
        raise ValueError("Tabela cities_raw não encontrada no DuckDB.")
    if not SQL_FILE_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado em: {SQL_FILE_PATH}")

    print("=" * 65)
    print("  CONSOLIDAÇÃO OFICIAL DO CNEFE (cnefe_address_processed)")
    print("=" * 65)

    total_raw = get_row_count(conn, "cnefe_raw")
    print(f"1. Total de domicílios brutos no cnefe_raw: {total_raw:,}")

    t0 = time.time()
    print(
        f"2. Executando SQL em {SQL_FILE_PATH.name} (medoide, paridade, densidade)..."
    )
    sql = SQL_FILE_PATH.read_text(encoding="utf-8")
    conn.execute(sql)
    elapsed = time.time() - t0

    total_processed = get_row_count(conn, "cnefe_address_processed")
    print("   [OK] Tabela cnefe_address_processed gerada com sucesso!")
    print(f"   Total de endereços únicos consolidados: {total_processed:,}")
    print(f"   Tempo total de execução: {elapsed:.2f}s")
    print("=" * 65)


def run_pipeline() -> None:
    """Ponto de entrada do pipeline Passo 4."""
    ensure_directories()
    db_path = STAGING_DB_PATH
    if not db_path.exists():
        raise FileNotFoundError(f"Banco não encontrado em {db_path}")

    with duckdb_session(db_path) as conn:
        build_cnefe_address_processed(conn)


if __name__ == "__main__":
    run_pipeline()
