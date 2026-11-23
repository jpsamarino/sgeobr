# Phase 1: Foundation, Utilities, and Initial Pipelines (01, 02, 03) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish the foundational Python package, shared utilities (`utils/`), and the first three data pipelines (`01_download_sources.py`, `02_ingest_raw_to_duckdb.py`, `03_normalize_cnefe_correios.py`) with comprehensive unit tests in `tests/`, creating the raw and normalized staging tables in DuckDB.

**Architecture:** A lightweight, modular pipeline running pure Python scripts backed by an embedded `data/staging.duckdb` database. Data flows from official raw CSV/ZIP files into DuckDB via parallel ingestion with `nv_geo_coord` quality filters and comma-to-dot coordinate parsing, followed by high-performance distinct-street normalization and radical extraction using shared utilities.

**Architecture Diagram:**

```mermaid
graph TD
    Sources["config/sources.json"] --> P01["pipelines/01_download_sources.py"]
    P01 --> Raw["data/raw/*.csv (Streaming Decompress)"]
    Raw --> P02["pipelines/02_ingest_raw_to_duckdb.py"]
    ExtRef["extrernal_reference/*.csv"] --> P02
    P02 --> StagingRaw["data/staging.duckdb (cnefe_raw, correios_raw, cities_raw)"]
    StagingRaw --> P03["pipelines/03_normalize_cnefe_correios.py"]
    UtilsText["utils/text.py & utils/prefixes.py & utils/numbers.py"] --> P03
    P03 --> StagingNorm["data/staging.duckdb (cnefe_normalized, correios_normalized)"]
```

**Tech Stack:** Python 3.12+, DuckDB, PyArrow, RapidFuzz, Requests, TQDM, Pytest.

## Global Constraints

- Do not use complex CLI frameworks (Typer/Click); keep pipeline scripts directly runnable with `python pipelines/XX_....py`.
- In tests, import numbered pipeline scripts using `importlib.import_module("pipelines.01_download_sources")`.
- Keep intermediate data strictly in `data/staging.duckdb` (no arbitrary temporary SQLite or Parquet dumps).
- DuckDB connections must be properly closed or used via context manager to avoid Windows file locks.
- Brazilian address domain rules: uppercase, unaccented, Roman numerals to Arabic, written numbers to Arabic, and preservation of street radicals.
- All heavy datasets and generated artifacts in `data/` must remain git-ignored.
- Every task follows TDD: write test first, verify failure, implement minimal code, verify pass, commit.

---

### Task 1: Environment & Project Configuration

**Files:**
- Create: `pyproject.toml`
- Create: `utils/__init__.py`
- Create: `utils/config.py`
- Create: `tests/__init__.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `utils.config.DATA_DIR`, `utils.config.RAW_DIR`, `utils.config.EXPORTS_DIR`, `utils.config.STAGING_DB_PATH`, `utils.config.SOURCES_JSON_PATH`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config.py
from pathlib import Path
from utils.config import DATA_DIR, RAW_DIR, EXPORTS_DIR, STAGING_DB_PATH, SOURCES_JSON_PATH

def test_config_paths_defined():
    assert isinstance(DATA_DIR, Path)
    assert isinstance(RAW_DIR, Path)
    assert isinstance(EXPORTS_DIR, Path)
    assert isinstance(STAGING_DB_PATH, Path)
    assert isinstance(SOURCES_JSON_PATH, Path)
    assert SOURCES_JSON_PATH.exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_config.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'utils'`

- [ ] **Step 3: Write minimal implementation**

```toml
# pyproject.toml
[project]
name = "sgeobr"
version = "0.1.0"
description = "Geographic reference database for Brazil (OpenAddrBR data pipeline)"
readme = "README.md"
requires-python = ">=3.12"
dependencies = [
    "duckdb>=1.1.0",
    "pyarrow>=17.0.0",
    "rapidfuzz>=3.9.0",
    "requests>=2.32.0",
    "tqdm>=4.66.0",
    "openpyxl>=3.1.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "ruff>=0.5.0",
]

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"
```

```python
# utils/__init__.py
"""sgeobr utility package."""
```

```python
# utils/config.py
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
```

```python
# tests/__init__.py
"""Test package."""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_config.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml utils/ tests/
git commit -m "feat: setup project environment, directory configuration and paths"
```

---

### Task 2: Text Normalization Utilities

**Files:**
- Create: `utils/text.py`
- Test: `tests/test_text.py`

**Interfaces:**
- Produces: `utils.text.text_to_ascii(text: str) -> str`
- Produces: `utils.text.normalize_text(text: str) -> str`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_text.py
from utils.text import text_to_ascii, normalize_text

def test_text_to_ascii():
    assert text_to_ascii("São Paulo") == "Sao Paulo"
    assert text_to_ascii("Praça da Sé, 100 - Centro") == "Praca da Se, 100 - Centro"
    assert text_to_ascii("ÁÉÍÓÚçãõ") == "AEIOUcao"
    assert text_to_ascii(None) == ""

def test_normalize_text():
    assert normalize_text("  rua   são paulo  ") == "RUA SAO PAULO"
    assert normalize_text("Avenida Dr. Arnaldo, nº 123") == "AVENIDA DR ARNALDO 123"
    assert normalize_text(None) == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_text.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'utils.text'`

- [ ] **Step 3: Write minimal implementation**

```python
# utils/text.py
import re
import unicodedata

ACCENT_MAP = {
    ord('á'): 'a', ord('à'): 'a', ord('â'): 'a', ord('ã'): 'a', ord('ä'): 'a',
    ord('é'): 'e', ord('è'): 'e', ord('ê'): 'e', ord('ë'): 'e',
    ord('í'): 'i', ord('ì'): 'i', ord('î'): 'i', ord('ï'): 'i',
    ord('ó'): 'o', ord('ò'): 'o', ord('ô'): 'o', ord('õ'): 'o', ord('ö'): 'o',
    ord('ú'): 'u', ord('ù'): 'u', ord('û'): 'u', ord('ü'): 'u',
    ord('ç'): 'c', ord('ñ'): 'n',
    ord('Á'): 'A', ord('À'): 'A', ord('Â'): 'A', ord('Ã'): 'A', ord('Ä'): 'A',
    ord('É'): 'E', ord('È'): 'E', ord('Ê'): 'E', ord('Ë'): 'E',
    ord('Í'): 'I', ord('Ì'): 'I', ord('Î'): 'I', ord('Ï'): 'I',
    ord('Ó'): 'O', ord('Ò'): 'O', ord('Ô'): 'O', ord('Õ'): 'O', ord('Ö'): 'O',
    ord('Ú'): 'U', ord('Ù'): 'U', ord('Û'): 'U', ord('Ü'): 'U',
    ord('Ç'): 'C', ord('Ñ'): 'N',
}

def text_to_ascii(text: str | None) -> str:
    """Fast ASCII conversion replacing accented characters."""
    if not text:
        return ""
    translated = text.translate(ACCENT_MAP)
    normalized = unicodedata.normalize('NFKD', translated)
    return "".join(c for c in normalized if not unicodedata.combining(c))

def normalize_text(text: str | None) -> str:
    """Normalize text to uppercase ASCII, removing punctuation and multiple spaces."""
    if not text:
        return ""
    ascii_text = text_to_ascii(text).upper()
    cleaned = re.sub(r'[^A-Z0-9\s]', ' ', ascii_text)
    return re.sub(r'\s+', ' ', cleaned).strip()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_text.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add utils/text.py tests/test_text.py
git commit -m "feat: add text normalization and fast unaccent utilities"
```

---

### Task 3: Prefixes and Number Conversion Utilities

**Files:**
- Create: `utils/prefixes.py`
- Create: `utils/numbers.py`
- Test: `tests/test_prefixes_numbers.py`

**Interfaces:**
- Produces: `utils.prefixes.extract_street_radical(street_name: str) -> tuple[str, str, str]`
- Produces: `utils.numbers.convert_written_and_roman_numbers(text: str) -> str`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_prefixes_numbers.py
from utils.prefixes import extract_street_radical
from utils.numbers import convert_written_and_roman_numbers

def test_extract_street_radical():
    prefix, title, radical = extract_street_radical("RUA DOUTOR ARNALDO")
    assert prefix == "RUA"
    assert title == "DOUTOR"
    assert radical == "ARNALDO"

    prefix, title, radical = extract_street_radical("AVENIDA BRASIL")
    assert prefix == "AVENIDA"
    assert title == ""
    assert radical == "BRASIL"

    prefix, title, radical = extract_street_radical("QUINZE DE NOVEMBRO")
    assert prefix == ""
    assert title == ""
    assert radical == "QUINZE DE NOVEMBRO"

def test_convert_written_and_roman_numbers():
    assert convert_written_and_roman_numbers("RUA PEDRO II") == "RUA PEDRO 2"
    assert convert_written_and_roman_numbers("RUA DOIS DE JULHO") == "RUA 2 DE JULHO"
    assert convert_written_and_roman_numbers("AVENIDA SETE DE SETEMBRO") == "AVENIDA 7 DE SETEMBRO"
    assert convert_written_and_roman_numbers("RUA VINTE E QUATRO DE MAIO") == "RUA 24 DE MAIO"
    assert convert_written_and_roman_numbers("RUA QUARENTA E DOIS") == "RUA 42"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_prefixes_numbers.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# utils/prefixes.py
from utils.text import normalize_text

STREET_PREFIXES = {
    "RUA", "R", "AVENIDA", "AV", "TRAVESSA", "TRAV", "TRV", "ALAMEDA", "AL",
    "PRACA", "PC", "RODOVIA", "ROD", "ESTRADA", "EST", "VIADUTO", "VIA",
    "BECO", "BC", "PASSARELA", "PASSAGEM", "PAS", "LARGO", "LG", "LOTEAMENTO",
    "CONDOMINIO", "COND", "RESIDENCIAL", "RES", "QUADRA", "QD", "SETOR", "ST"
}

TITLES = {
    "DOUTOR", "DR", "DOUTORA", "DRA", "PROFESSOR", "PROF", "PROFESSORA", "PROFA",
    "PADRE", "PE", "PASTOR", "PR", "CORONEL", "CEL", "GENERAL", "GEN", "MAJOR", "MAJ",
    "CAPITAO", "CAP", "SARGENTO", "SGT", "PRESIDENTE", "PRES", "GOVERNADOR", "GOV",
    "SENADOR", "SEN", "DEPUTADO", "DEP", "VEREADOR", "VER", "SANTO", "SANTA", "STA",
    "SAO", "DOM", "DONA", "NSA", "NOSSA SENHORA"
}

def extract_street_radical(street_name: str | None) -> tuple[str, str, str]:
    """Split street into (prefix, title, radical)."""
    norm = normalize_text(street_name)
    if not norm:
        return "", "", ""
    tokens = norm.split()
    prefix = ""
    title = ""
    start_idx = 0

    if tokens and tokens[0] in STREET_PREFIXES:
        prefix = tokens[0]
        start_idx = 1

    if len(tokens) > start_idx and tokens[start_idx] in TITLES:
        title = tokens[start_idx]
        start_idx += 1
    elif len(tokens) > start_idx + 1 and f"{tokens[start_idx]} {tokens[start_idx+1]}" in TITLES:
        title = f"{tokens[start_idx]} {tokens[start_idx+1]}"
        start_idx += 2

    radical = " ".join(tokens[start_idx:]) if start_idx < len(tokens) else norm
    return prefix, title, radical
```

```python
# utils/numbers.py
import re

ROMAN_MAP = {
    "I": "1", "II": "2", "III": "3", "IV": "4", "V": "5",
    "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10",
    "XI": "11", "XII": "12", "XIII": "13", "XIV": "14", "XV": "15",
    "XVI": "16", "XVII": "17", "XVIII": "18", "XIX": "19", "XX": "20",
    "XXI": "21", "XXII": "22", "XXIII": "23", "XXIV": "24", "XXV": "25"
}

ONES = {
    "UM": 1, "UMA": 1, "DOIS": 2, "DUAS": 2, "TRES": 3, "QUATRO": 4,
    "CINCO": 5, "SEIS": 6, "SETE": 7, "OITO": 8, "NOVE": 9
}

TENS = {
    "VINTE": 20, "TRINTA": 30, "QUARENTA": 40, "CINQUENTA": 50,
    "SESSENTA": 60, "SETENTA": 70, "OITENTA": 80, "NOVENTA": 90
}

WRITTEN_NUMBERS = {
    "ZERO": "0", "PRIMEIRO": "1", "PRIMEIRA": "1", "UM": "1", "UMA": "1",
    "SEGUNDO": "2", "SEGUNDA": "2", "DOIS": "2", "DUAS": "2",
    "TERCEIRO": "3", "TERCEIRA": "3", "TRES": "3",
    "QUARTO": "4", "QUARTA": "4", "QUATRO": "4",
    "QUINTO": "5", "QUINTA": "5", "CINCO": "5",
    "SEXTO": "6", "SEXTA": "6", "SEIS": "6",
    "SETIMO": "7", "SETIMA": "7", "SETE": "7",
    "OITAVO": "8", "OITAVA": "8", "OITO": "8",
    "NONO": "9", "NONA": "9", "NOVE": "9",
    "DECIMO": "10", "DECIMA": "10", "DEZ": "10",
    "ONZE": "11", "DOZE": "12", "TREZE": "13", "QUATORZE": "14", "CATORZE": "14",
    "QUINZE": "15", "DEZESSEIS": "16", "DEZESSETE": "17", "DEZOITO": "18", "DEZENOVE": "19"
}

# Dynamically generate compound numbers 21 to 99
COMPOUND_WRITTEN = []
for t_word, t_val in TENS.items():
    WRITTEN_NUMBERS[t_word] = str(t_val)
    for o_word, o_val in ONES.items():
        COMPOUND_WRITTEN.append((f"{t_word} E {o_word}", str(t_val + o_val)))

# Common historical date streets
HISTORICAL_DATES = [
    ("QUINZE DE NOVEMBRO", "15 DE NOVEMBRO"),
    ("SETE DE SETEMBRO", "7 DE SETEMBRO"),
    ("DOIS DE JULHO", "2 DE JULHO"),
    ("VINTE E QUATRO DE MAIO", "24 DE MAIO"),
    ("PRIMEIRO DE MAIO", "1 DE MAIO"),
    ("VINTE E CINCO DE MARCO", "25 DE MARCO"),
    ("TREZE DE MAIO", "13 DE MAIO")
]

def convert_written_and_roman_numbers(text: str) -> str:
    """Convert written numbers and Roman numerals to digits."""
    if not text:
        return ""
    result = text.upper()
    for phrase, replacement in HISTORICAL_DATES:
        result = re.sub(rf'\b{phrase}\b', replacement, result)
    for phrase, replacement in COMPOUND_WRITTEN:
        result = re.sub(rf'\b{phrase}\b', replacement, result)

    tokens = result.split()
    converted_tokens = []
    for t in tokens:
        if t in ROMAN_MAP:
            converted_tokens.append(ROMAN_MAP[t])
        elif t in WRITTEN_NUMBERS:
            converted_tokens.append(WRITTEN_NUMBERS[t])
        else:
            converted_tokens.append(t)
    return " ".join(converted_tokens)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_prefixes_numbers.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add utils/prefixes.py utils/numbers.py tests/test_prefixes_numbers.py
git commit -m "feat: add street prefix extraction and robust number conversion"
```

---

### Task 4: DuckDB Staging Database Manager

**Files:**
- Create: `utils/db.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Produces: `utils.db.get_duckdb_connection(db_path=None) -> duckdb.DuckDBPyConnection`
- Produces: `utils.db.duckdb_session(db_path=None) -> ContextManager[duckdb.DuckDBPyConnection]`
- Produces: `utils.db.table_exists(conn, table_name) -> bool`
- Produces: `utils.db.get_row_count(conn, table_name) -> int`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_db.py
from utils.db import get_duckdb_connection, duckdb_session, table_exists, get_row_count
import duckdb

def test_duckdb_session(tmp_path):
    test_db = tmp_path / "test.duckdb"
    with duckdb_session(test_db) as conn:
        conn.execute("CREATE TABLE test_tbl (id INT, val TEXT)")
        conn.execute("INSERT INTO test_tbl VALUES (1, 'A'), (2, 'B')")
        assert table_exists(conn, "test_tbl") is True
        assert table_exists(conn, "non_existent") is False
        assert get_row_count(conn, "test_tbl") == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_db.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# utils/db.py
from pathlib import Path
from contextlib import contextmanager
import duckdb
from utils.config import STAGING_DB_PATH

def get_duckdb_connection(db_path: Path | str | None = None) -> duckdb.DuckDBPyConnection:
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
    return res[0] if res else 0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_db.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add utils/db.py tests/test_db.py
git commit -m "feat: add DuckDB staging manager with context manager support"
```

---

### Task 5: Pipeline 01 - Download & Source Acquisition

**Files:**
- Create: `pipelines/01_download_sources.py`
- Test: `tests/test_01_download.py`

**Interfaces:**
- Produces: `pipelines.01_download_sources.check_sources_status(raw_dir=None) -> dict[str, bool]`
- Produces: `pipelines.01_download_sources.download_and_extract_all(raw_dir=None, force=False) -> list[str]`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_01_download.py
import importlib
from pathlib import Path

p01 = importlib.import_module("pipelines.01_download_sources")
check_sources_status = p01.check_sources_status
verify_all_sources_ready = p01.verify_all_sources_ready

def test_check_sources_status_missing(tmp_path):
    status = check_sources_status(raw_dir=tmp_path)
    assert len(status) == 27
    assert all(val is False for val in status.values())

def test_verify_all_sources_ready_with_mock_files(tmp_path):
    for i in range(11, 14):
        (tmp_path / f"{i}_RO.csv").touch()
    status = check_sources_status(raw_dir=tmp_path)
    assert status.get("11_RO.csv") is True
    assert status.get("14_RR.csv") is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_01_download.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# pipelines/01_download_sources.py
import os
import sys
import json
import zipfile
import shutil
from pathlib import Path
import requests
from tqdm import tqdm

from utils.config import RAW_DIR, SOURCES_JSON_PATH, ensure_directories

def load_sources_config() -> list[dict]:
    with open(SOURCES_JSON_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)

def check_sources_status(raw_dir: Path | None = None) -> dict[str, bool]:
    target_dir = raw_dir or RAW_DIR
    sources = load_sources_config()
    status = {}
    for item in sources:
        expected_file = target_dir / item["file_name_final"]
        status[item["file_name_final"]] = expected_file.exists() and expected_file.stat().st_size > 0
    return status

def verify_all_sources_ready(raw_dir: Path | None = None) -> bool:
    status = check_sources_status(raw_dir)
    return all(status.values())

def download_and_extract_all(raw_dir: Path | None = None, force: bool = False) -> list[str]:
    target_dir = raw_dir or RAW_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    sources = load_sources_config()
    completed = []

    for item in sources:
        final_name = item["file_name_final"]
        final_path = target_dir / final_name
        if final_path.exists() and not force:
            print(f"[OK] Já existe: {final_name}")
            completed.append(str(final_path))
            continue

        url = item["url"]
        zip_path = target_dir / f"{final_name}.zip"

        # Check if local zip exists before downloading
        if not zip_path.exists() or force:
            print(f"Baixando {url} -> {zip_path.name}...")
            response = requests.get(url, stream=True, timeout=60)
            response.raise_for_status()
            total_size = int(response.headers.get('content-length', 0))

            with open(zip_path, 'wb') as f, tqdm(
                desc=zip_path.name,
                total=total_size,
                unit='iB',
                unit_scale=True,
                unit_divisor=1024,
            ) as bar:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    size = f.write(chunk)
                    bar.update(size)

        if item.get("process") == "zip":
            print(f"Descompactando {zip_path.name} com streaming...")
            with zipfile.ZipFile(zip_path, 'r') as z:
                csv_members = [m for m in z.namelist() if m.lower().endswith('.csv')]
                if csv_members:
                    with z.open(csv_members[0]) as zf, open(final_path, 'wb') as of:
                        shutil.copyfileobj(zf, of, length=16 * 1024 * 1024)
            zip_path.unlink()

        completed.append(str(final_path))
        print(f"[OK] Concluído: {final_name}")

    return completed

if __name__ == "__main__":
    ensure_directories()
    print("=== Pipeline 01: Verificação e Download de Fontes Brutas ===")
    status = check_sources_status()
    total = len(status)
    ready = sum(1 for v in status.values() if v)
    print(f"Status inicial: {ready}/{total} arquivos prontos em {RAW_DIR}")

    if ready < total:
        print("Iniciando download dos arquivos faltantes...")
        download_and_extract_all()
    else:
        print("Todos os 27 arquivos do CNEFE já estão presentes!")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_01_download.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipelines/01_download_sources.py tests/test_01_download.py
git commit -m "feat: implement pipeline 01 download with streaming extraction and checks"
```

---

### Task 6: Pipeline 02 - Ingest Raw CSVs into DuckDB

**Files:**
- Create: `pipelines/02_ingest_raw_to_duckdb.py`
- Test: `tests/test_02_ingest.py`

**Interfaces:**
- Produces: Table `cnefe_raw` in `staging.duckdb` (with `,` to `.` float conversion and `nv_geo_coord IN (1, 2, 3)`)
- Produces: Table `cities_raw` in `staging.duckdb` (mapping `CO_MUNICIPIO`, `SG_UF`, `NO_MUNICIPIO`, `CO_CODIGO_NACIONAL`)
- Produces: Table `correios_raw` in `staging.duckdb`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_02_ingest.py
import importlib
from utils.db import duckdb_session, table_exists, get_row_count

p02 = importlib.import_module("pipelines.02_ingest_raw_to_duckdb")
ingest_cnefe_csv = p02.ingest_cnefe_csv

def test_ingest_cnefe_csv_with_filter_and_comma_decimal(tmp_path):
    test_db = tmp_path / "staging.duckdb"
    
    csv_file = tmp_path / "test_cnefe.csv"
    csv_file.write_text(
        "cod_unico_endereco;cod_uf;cod_municipio;cod_distrito;cod_subdistrito;cod_setor;num_quadra;num_face;cep;dsc_localidade;nom_tipo_seglogr;nom_titulo_seglogr;nom_seglogr;num_endereco;dsc_modificador;nom_comp_elem1;val_comp_elem1;nom_comp_elem2;val_comp_elem2;nom_comp_elem3;val_comp_elem3;nom_comp_elem4;val_comp_elem4;nom_comp_elem5;val_comp_elem5;latitude;longitude;nv_geo_coord;cod_especie;dsc_estabelecimento;cod_indicador_estab_endereco;cod_indicador_const_endereco;cod_indicador_finalidade_const;cod_tipo_especi\n"
        "1;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;100;;;;;;;;;;;;-11,925822;-61,990175;1;1;;;;;\n"
        "2;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;102;;;;;;;;;;;;-11,925822;-61,990175;2;1;;;;;\n"
        "3;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;104;;;;;;;;;;;;-11,925822;-61,990175;5;1;;;;;\n"
    )
    
    with duckdb_session(test_db) as conn:
        ingest_cnefe_csv(conn, [csv_file])
        assert table_exists(conn, "cnefe_raw")
        assert get_row_count(conn, "cnefe_raw") == 2
        row = conn.execute("SELECT latitude, longitude FROM cnefe_raw LIMIT 1").fetchone()
        assert row[0] < -11.0
        assert row[1] < -61.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_02_ingest.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# pipelines/02_ingest_raw_to_duckdb.py
import sys
from pathlib import Path
import duckdb
from utils.config import RAW_DIR, STAGING_DB_PATH, EXTERNAL_REF_DIR, ensure_directories
from utils.db import duckdb_session, table_exists, get_row_count

def ingest_cnefe_csv(conn: duckdb.DuckDBPyConnection, csv_files: list[Path]):
    """Ingest CNEFE CSV files into cnefe_raw table with comma-to-dot float conversion and nv_geo_coord filter."""
    if not csv_files:
        print("[AVISO] Nenhum CSV do CNEFE encontrado para ingestão.")
        return

    conn.execute("DROP TABLE IF EXISTS cnefe_raw")
    file_patterns = [str(f).replace("\\", "/") for f in csv_files]
    files_sql = str(file_patterns)
    
    print(f"Ingerindo {len(csv_files)} arquivos CNEFE para staging.cnefe_raw...")
    query = f"""
    CREATE TABLE cnefe_raw AS
    SELECT 
        CAST(cod_municipio AS INTEGER) AS cod_municipio,
        CAST(cod_uf AS INTEGER) AS cod_uf,
        REGEXP_REPLACE(CAST(cep AS VARCHAR), '[^0-9]', '') AS cep,
        dsc_localidade,
        nom_tipo_seglogr,
        nom_titulo_seglogr,
        nom_seglogr,
        num_endereco,
        TRY_CAST(REPLACE(latitude, ',', '.') AS DOUBLE) AS latitude,
        TRY_CAST(REPLACE(longitude, ',', '.') AS DOUBLE) AS longitude,
        CAST(nv_geo_coord AS INTEGER) AS nv_geo_coord
    FROM read_csv_auto({files_sql}, delim=';', header=True, all_varchar=True)
    WHERE nv_geo_coord IN ('1', '2', '3')
      AND latitude IS NOT NULL
      AND longitude IS NOT NULL;
    """
    conn.execute(query)
    count = get_row_count(conn, "cnefe_raw")
    print(f"[OK] cnefe_raw criada com {count:,} registros de alta precisão.")

def ingest_auxiliary_tables(conn: duckdb.DuckDBPyConnection, ext_dir: Path):
    """Ingest auxiliary reference data: cities, ddd, and cep aberto."""
    cities_csv = ext_dir / "cities_and_ddd.csv"
    if cities_csv.exists():
        conn.execute("DROP TABLE IF EXISTS cities_raw")
        cities_path = str(cities_csv).replace("\\", "/")
        conn.execute(f"""
        CREATE TABLE cities_raw AS
        SELECT 
            CAST(CO_MUNICIPIO AS INTEGER) AS city_code,
            TRIM(SG_UF) AS state_code,
            TRIM(NO_MUNICIPIO) AS city_name,
            CAST(CO_CODIGO_NACIONAL AS VARCHAR) AS ddd
        FROM read_csv_auto('{cities_path}', delim=';', header=True);
        """)
        print(f"[OK] cities_raw criada com {get_row_count(conn, 'cities_raw')} municípios.")

    cep_dir = ext_dir / "cep_aberto"
    if cep_dir.exists():
        cep_files = list(cep_dir.glob("*.csv"))
        if cep_files:
            file_patterns = [str(f).replace("\\", "/") for f in cep_files]
            conn.execute("DROP TABLE IF EXISTS correios_raw")
            conn.execute(f"""
            CREATE TABLE correios_raw AS
            SELECT 
                REGEXP_REPLACE(column0, '[^0-9]', '') AS cep,
                column1 AS logradouro,
                column2 AS bairro,
                column3 AS municipio,
                column4 AS uf
            FROM read_csv_auto({str(file_patterns)}, header=False);
            """)
            print(f"[OK] correios_raw criada com {get_row_count(conn, 'correios_raw')} CEPs.")

if __name__ == "__main__":
    ensure_directories()
    with duckdb_session() as conn:
        cnefe_files = sorted(list(RAW_DIR.glob("*.csv")))
        ingest_cnefe_csv(conn, cnefe_files)
        ingest_auxiliary_tables(conn, EXTERNAL_REF_DIR)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_02_ingest.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipelines/02_ingest_raw_to_duckdb.py tests/test_02_ingest.py
git commit -m "feat: implement pipeline 02 raw csv ingestion with decimal comma fix and schema mapping"
```

---

### Task 7: Pipeline 03 - Normalize CNEFE and Correios Addresses

**Files:**
- Create: `pipelines/03_normalize_cnefe_correios.py`
- Test: `tests/test_03_normalize.py`

**Interfaces:**
- Produces: Table `cnefe_normalized` in `staging.duckdb` (with `street_name`, `street_normalized`, `street_radical`, `neighborhood_normalized`)
- Produces: Table `correios_normalized` in `staging.duckdb`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_03_normalize.py
import importlib
from utils.db import duckdb_session, table_exists, get_row_count

p03 = importlib.import_module("pipelines.03_normalize_cnefe_correios")
normalize_tables = p03.normalize_tables

def test_normalize_tables(tmp_path):
    test_db = tmp_path / "staging.duckdb"
    
    with duckdb_session(test_db) as conn:
        conn.execute("""
        CREATE TABLE cnefe_raw (
            cod_municipio INT,
            cod_uf INT,
            cep VARCHAR,
            dsc_localidade VARCHAR,
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            num_endereco VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            nv_geo_coord INT
        );
        INSERT INTO cnefe_raw VALUES 
        (3550308, 35, '01001000', 'Sé', 'Praça', 'da', 'Sé', '100', -23.55, -46.63, 1),
        (3550308, 35, '01310100', 'Bela Vista', 'Avenida', '', 'Paulista', '1000', -23.56, -46.65, 1);
        """)
        
        normalize_tables(conn)
        assert table_exists(conn, "cnefe_normalized")
        assert get_row_count(conn, "cnefe_normalized") == 2
        
        row = conn.execute("SELECT street_name, street_normalized, neighborhood_normalized FROM cnefe_normalized WHERE num_endereco = '100'").fetchone()
        assert row[0] == "Praça da Sé"
        assert "PRACA" in row[1]
        assert row[2] == "SE"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_03_normalize.py`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

```python
# pipelines/03_normalize_cnefe_correios.py
import duckdb
from utils.config import STAGING_DB_PATH, ensure_directories
from utils.db import duckdb_session, table_exists, get_row_count
from utils.text import normalize_text
from utils.prefixes import extract_street_radical
from utils.numbers import convert_written_and_roman_numbers

def build_street_name(tipo, titulo, seglogr):
    parts = [str(p).strip() for p in (tipo, titulo, seglogr) if p and str(p).strip()]
    return " ".join(parts)

def normalize_tables(conn: duckdb.DuckDBPyConnection):
    """Normalize CNEFE and Correios data using distinct-street lookup table for high performance."""
    if not table_exists(conn, "cnefe_raw"):
        print("[ERRO] Tabela cnefe_raw não encontrada em staging.")
        return

    print("Construindo tabela de vias distintas para normalização ultra-rápida...")
    distinct_streets = conn.execute("""
        SELECT DISTINCT nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr
        FROM cnefe_raw
    """).fetchall()

    print(f"Normalizando {len(distinct_streets):,} vias distintas em memória...")
    normalized_lookup = []
    for tipo, titulo, seglogr in distinct_streets:
        s_name = build_street_name(tipo, titulo, seglogr)
        norm = normalize_text(s_name)
        s_norm = convert_written_and_roman_numbers(norm)
        _, _, radical = extract_street_radical(s_name)
        s_rad = convert_written_and_roman_numbers(radical)
        normalized_lookup.append((tipo, titulo, seglogr, s_name, s_norm, s_rad))

    conn.execute("DROP TABLE IF EXISTS distinct_cnefe_lookup")
    conn.execute("""
        CREATE TEMP TABLE distinct_cnefe_lookup (
            nom_tipo_seglogr VARCHAR,
            nom_titulo_seglogr VARCHAR,
            nom_seglogr VARCHAR,
            street_name VARCHAR,
            street_normalized VARCHAR,
            street_radical VARCHAR
        )
    """)
    conn.executemany("INSERT INTO distinct_cnefe_lookup VALUES (?, ?, ?, ?, ?, ?)", normalized_lookup)

    def py_normalize_text(text):
        return normalize_text(text)

    conn.create_function("py_normalize_text", py_normalize_text, ["VARCHAR"], "VARCHAR")

    print("Gerando tabela cnefe_normalized via JOIN nativo no DuckDB...")
    conn.execute("DROP TABLE IF EXISTS cnefe_normalized")
    conn.execute("""
    CREATE TABLE cnefe_normalized AS
    SELECT 
        c.cod_municipio,
        c.cod_uf,
        c.cep,
        c.dsc_localidade AS neighborhood_name,
        py_normalize_text(c.dsc_localidade) AS neighborhood_normalized,
        c.nom_tipo_seglogr,
        c.nom_titulo_seglogr,
        c.nom_seglogr,
        l.street_name,
        l.street_normalized,
        l.street_radical,
        c.num_endereco,
        c.latitude,
        c.longitude,
        c.nv_geo_coord
    FROM cnefe_raw c
    LEFT JOIN distinct_cnefe_lookup l
      ON COALESCE(c.nom_tipo_seglogr, '') = COALESCE(l.nom_tipo_seglogr, '')
     AND COALESCE(c.nom_titulo_seglogr, '') = COALESCE(l.nom_titulo_seglogr, '')
     AND COALESCE(c.nom_seglogr, '') = COALESCE(l.nom_seglogr, '');
    """)
    print(f"[OK] cnefe_normalized criada com {get_row_count(conn, 'cnefe_normalized'):,} registros.")

    if table_exists(conn, "correios_raw"):
        print("Criando tabela correios_normalized...")
        conn.execute("DROP TABLE IF EXISTS correios_normalized")
        conn.execute("""
        CREATE TABLE correios_normalized AS
        SELECT 
            cep,
            logradouro AS street_name,
            py_normalize_text(logradouro) AS street_normalized,
            bairro AS neighborhood_name,
            py_normalize_text(bairro) AS neighborhood_normalized,
            municipio AS city_name,
            py_normalize_text(municipio) AS city_normalized,
            uf AS state_code
        FROM correios_raw;
        """)
        print(f"[OK] correios_normalized criada com {get_row_count(conn, 'correios_normalized'):,} registros.")

if __name__ == "__main__":
    ensure_directories()
    with duckdb_session() as conn:
        normalize_tables(conn)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_03_normalize.py`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipelines/03_normalize_cnefe_correios.py tests/test_03_normalize.py
git commit -m "feat: implement pipeline 03 address normalization with high performance distinct lookup"
```
