import json
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from tqdm import tqdm

from utils.config import RAW_DIR, SOURCES_JSON_PATH, ensure_directories


def load_sources_config() -> list[dict]:
    """Load sources metadata from sources.json."""
    with open(SOURCES_JSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def check_sources_status(raw_dir: Path | None = None) -> dict[str, bool]:
    """Check existence and non-empty status of all expected source files."""
    target_dir = raw_dir or RAW_DIR
    sources = load_sources_config()
    status = {}
    for item in sources:
        expected_file = target_dir / item["file_name_final"]
        status[item["file_name_final"]] = (
            expected_file.exists() and expected_file.stat().st_size > 0
        )
    return status


def verify_all_sources_ready(raw_dir: Path | None = None) -> bool:
    """Verify if all sources are downloaded and ready."""
    status = check_sources_status(raw_dir)
    return all(status.values())


def download_and_extract_single(
    item: dict, target_dir: Path, force: bool = False
) -> str:
    """Download and extract a single source item atomically."""
    final_name = item["file_name_final"]
    final_path = target_dir / final_name

    if final_path.exists() and final_path.stat().st_size > 0 and not force:
        print(f"[OK] Já existe: {final_name}")
        return str(final_path)

    url = item["url"]
    zip_path = target_dir / f"{final_name}.zip"
    temp_zip = target_dir / f"{final_name}.zip.tmp"
    temp_final = target_dir / f"{final_name}.tmp"

    if not zip_path.exists() or force:
        print(f"Baixando {final_name} de {url}...")
        response = requests.get(url, stream=True, timeout=120)
        response.raise_for_status()
        total_size = int(response.headers.get("content-length", 0))

        if temp_zip.exists():
            temp_zip.unlink()

        with (
            open(temp_zip, "wb") as f,
            tqdm(
                desc=zip_path.name,
                total=total_size,
                unit="iB",
                unit_scale=True,
                unit_divisor=1024,
                leave=False,
            ) as bar,
        ):
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                size = f.write(chunk)
                bar.update(size)

        if zip_path.exists():
            zip_path.unlink()
        temp_zip.rename(zip_path)

    if item.get("process") == "zip":
        print(f"Descompactando {zip_path.name} com streaming...")
        if temp_final.exists():
            temp_final.unlink()
        with zipfile.ZipFile(zip_path, "r") as z:
            csv_members = [m for m in z.namelist() if m.lower().endswith(".csv")]
            if csv_members:
                with z.open(csv_members[0]) as zf, open(temp_final, "wb") as of:
                    shutil.copyfileobj(zf, of, length=16 * 1024 * 1024)
        zip_path.unlink()
        if final_path.exists():
            final_path.unlink()
        temp_final.rename(final_path)

    print(f"[OK] Concluído: {final_name}")
    return str(final_path)


def download_and_extract_all(
    raw_dir: Path | None = None,
    force: bool = False,
    states: list[str] | None = None,
    max_workers: int = 3,
) -> list[str]:
    """Download and extract raw sources from IBGE.

    Args:
        raw_dir: Target directory for raw files. Defaults to RAW_DIR.
        force: If True, re-download and re-extract even if files exist.
        states: Optional list of state codes/prefixes to filter (e.g. ['RO', 'SP']).
        max_workers: Number of concurrent download workers (default: 3).

    Returns:
        List of paths to completed CSV files.
    """
    target_dir = raw_dir or RAW_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    sources = load_sources_config()

    items_to_process = []
    for item in sources:
        final_name = item["file_name_final"]
        if states and not any(
            final_name.startswith(s) or s in final_name for s in states
        ):
            continue
        items_to_process.append(item)

    if not items_to_process:
        return []

    if max_workers <= 1:
        return [
            download_and_extract_single(item, target_dir, force)
            for item in items_to_process
        ]

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        completed = list(
            executor.map(
                lambda it: download_and_extract_single(it, target_dir, force),
                items_to_process,
            )
        )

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
