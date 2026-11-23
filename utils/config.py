from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
EXPORTS_DIR = DATA_DIR / "exports"
STAGING_DB_PATH = DATA_DIR / "staging.duckdb"
CONFIG_DIR = BASE_DIR / "config"
SOURCES_JSON_PATH = CONFIG_DIR / "sources.json"
EXTERNAL_REF_DIR = BASE_DIR / "extrernal_reference"


def ensure_directories():
    """Ensure data directories exist."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
