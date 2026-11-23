"""Testes unitários para utils/db.py."""

import duckdb
import pytest

from utils.db import duckdb_session, get_duckdb_connection, get_row_count, table_exists


def test_duckdb_connection(tmp_path):
    test_db = tmp_path / "test.duckdb"
    conn = get_duckdb_connection(test_db)
    assert isinstance(conn, duckdb.DuckDBPyConnection)
    conn.execute("CREATE TABLE test_tbl (id INT, val TEXT)")
    conn.execute("INSERT INTO test_tbl VALUES (1, 'A'), (2, 'B')")

    assert table_exists(conn, "test_tbl") is True
    assert table_exists(conn, "non_existent") is False
    assert get_row_count(conn, "test_tbl") == 2
    conn.close()


def test_duckdb_session(tmp_path):
    test_db = tmp_path / "test_session.duckdb"
    with duckdb_session(test_db) as conn:
        conn.execute("CREATE TABLE test_tbl (id INT, val TEXT)")
        conn.execute("INSERT INTO test_tbl VALUES (1, 'A'), (2, 'B')")
        assert table_exists(conn, "test_tbl") is True
        assert get_row_count(conn, "test_tbl") == 2


def test_duckdb_session_closes_on_error(tmp_path):
    test_db = tmp_path / "test_error.duckdb"
    captured_conn = None
    with pytest.raises(RuntimeError), duckdb_session(test_db) as conn:
        captured_conn = conn
        raise RuntimeError("simulated error")

    # DuckDB raises an exception when attempting to execute against a closed connection
    with pytest.raises(duckdb.Error):
        captured_conn.execute("SELECT 1")


def test_table_exists_and_row_count_edge_cases(tmp_path):
    test_db = tmp_path / "edge_cases.duckdb"
    with duckdb_session(test_db) as conn:
        conn.execute("CREATE TABLE empty_tbl (id INT)")
        assert table_exists(conn, "empty_tbl") is True
        assert get_row_count(conn, "empty_tbl") == 0


def test_duckdb_default_path(tmp_path, monkeypatch):
    custom_staging = tmp_path / "custom_staging" / "staging.duckdb"
    monkeypatch.setattr("utils.db.STAGING_DB_PATH", custom_staging)
    with duckdb_session() as conn:
        conn.execute("CREATE TABLE default_path_tbl (id INT)")
        assert table_exists(conn, "default_path_tbl") is True
    assert custom_staging.exists()
