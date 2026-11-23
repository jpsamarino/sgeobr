from contextlib import contextmanager
from pathlib import Path

import duckdb

from utils.config import STAGING_DB_PATH


def get_duckdb_connection(
    db_path: Path | str | None = None,
) -> duckdb.DuckDBPyConnection:
    """Create or connect to a DuckDB database with standard configuration."""
    target_path = Path(db_path) if db_path else STAGING_DB_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(target_path))
    conn.execute("PRAGMA threads=4")
    conn.execute("PRAGMA preserve_insertion_order=false")
    return conn


@contextmanager
def duckdb_session(db_path: Path | str | None = None):
    """Context manager for DuckDB connection ensuring proper closure and lock release."""
    conn = get_duckdb_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def table_exists(conn: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    """Check if a table or view exists in the DuckDB database."""
    res = conn.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name = ?", [table_name]
    ).fetchone()
    return res is not None


def get_row_count(conn: duckdb.DuckDBPyConnection, table_name: str) -> int:
    """Get total rows for a table."""
    res = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
    if res is None:
        raise RuntimeError(f"Could not retrieve row count for {table_name}")
    return res[0]
