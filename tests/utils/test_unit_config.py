"""Testes unitários para utils/config.py."""

from pathlib import Path

from utils.config import (
    DATA_DIR,
    EXPORTS_DIR,
    EXTERNAL_REF_DIR,
    RAW_DIR,
    SOURCES_JSON_PATH,
    STAGING_DB_PATH,
    ensure_directories,
)


def test_config_paths_defined():
    assert isinstance(DATA_DIR, Path)
    assert isinstance(RAW_DIR, Path)
    assert isinstance(EXPORTS_DIR, Path)
    assert isinstance(STAGING_DB_PATH, Path)
    assert isinstance(SOURCES_JSON_PATH, Path)
    assert SOURCES_JSON_PATH.exists()
    assert isinstance(EXTERNAL_REF_DIR, Path)


def test_ensure_directories():
    ensure_directories()
    assert RAW_DIR.exists()
    assert EXPORTS_DIR.exists()
