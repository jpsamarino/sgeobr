"""Pipeline 06: Migração de Logradouros para a tabela address com Multiprocessamento.

Migrado e adaptado de 1-migrate_logradouros.ipynb para rodar sobre o DuckDB
mantendo fidelidade máxima às regras de negócio e comparações originais,
otimizado com ProcessPoolExecutor (multiprocessing) para aproveitar todos os núcleos da CPU.
"""

import os
import time
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import duckdb

from utils.br_special_characters import add_br_special_address
from utils.config import STAGING_DB_PATH
from utils.numbers import extract_street_numbers, has_road_code
from utils.text import text_to_ascii

# -----------------------------------------------------------------------------
# 1. Estruturas de Dados Tipadas (NamedTuples)
# -----------------------------------------------------------------------------


class RawLogradouroInput(NamedTuple):
    logr: str | None
    dsc_localidade: str | None
    cod_municipio: int
    cep: str | None
    logradouro_ajuste: str | None
    bairro_ajuste: str | None
    cep_ajuste: str | None
    id_row: int
    ref_lat: float | None
    ref_lon: float | None
    qt_refs: int


class MigratedAddressRow(NamedTuple):
    id: int
    street_id: int
    street_normalized: str
    neighborhood_normalized: str
    city_code: int
    zip_code: int
    street_name: str
    neighborhood_name: str
    ref_latitude: float | None
    ref_longitude: float | None
    source_type: str
    qt_refs: int


# -----------------------------------------------------------------------------
# 2. Regras de Normalização (Centralizadas em utils)
# -----------------------------------------------------------------------------


def normalize_for_comparison(text: str | None) -> str:
    """Normaliza texto para comparação (ASCII maiúsculas)."""
    if text is None:
        return ""
    return text_to_ascii(text).upper()


# -----------------------------------------------------------------------------
# 3. Worker e Processamento Linha a Linha (Unitário e Testável)
# -----------------------------------------------------------------------------


def process_logradouro_row(row: RawLogradouroInput | tuple) -> list[MigratedAddressRow]:
    """Processa um único registro de logradouro e gera registros U (único) ou O/A (original e ajuste)."""
    r = row if isinstance(row, RawLogradouroInput) else RawLogradouroInput(*row)

    if not r.dsc_localidade or not r.logr:
        return []

    try:
        cep_int = int(r.cep) if r.cep else 0
    except (ValueError, TypeError):
        cep_int = 0

    try:
        cep_ajuste_int = int(r.cep_ajuste) if r.cep_ajuste else cep_int
    except (ValueError, TypeError):
        cep_ajuste_int = cep_int

    ignore_fix = False
    nums_new = extract_street_numbers(r.logradouro_ajuste)
    nums_old = extract_street_numbers(r.logr)
    qtd_new = sum(c.isdigit() for c in (r.logradouro_ajuste or ""))
    qtd_old = sum(c.isdigit() for c in (r.logr or ""))

    if (
        qtd_new == 0
        or has_road_code(r.logradouro_ajuste) != has_road_code(r.logr)
        or r.cod_municipio == 1721000
        or r.cod_municipio == 5300108
        or (qtd_new == qtd_old)
    ):
        ignore_fix = False
    elif nums_new != nums_old and nums_new:
        ignore_fix = True

    if r.cep_ajuste is None:
        ignore_fix = True

    is_exact = (
        r.dsc_localidade == normalize_for_comparison(r.bairro_ajuste)
        and r.logr == normalize_for_comparison(r.logradouro_ajuste)
        and (cep_ajuste_int == cep_int)
    )

    if is_exact or ignore_fix:
        _bairro = add_br_special_address(r.dsc_localidade)
        _logr = add_br_special_address(r.logr)
        return [
            MigratedAddressRow(
                id=r.id_row,
                street_id=r.id_row,
                street_normalized=r.logr,
                neighborhood_normalized=r.dsc_localidade,
                city_code=r.cod_municipio,
                zip_code=cep_int,
                street_name=_logr,
                neighborhood_name=_bairro,
                ref_latitude=r.ref_lat,
                ref_longitude=r.ref_lon,
                source_type="U",
                qt_refs=r.qt_refs,
            )
        ]

    logr_a = (
        add_br_special_address(r.logr)
        if r.logr != normalize_for_comparison(r.logradouro_ajuste)
        else add_br_special_address(r.logradouro_ajuste or "")
    )
    dsc_localidade_a = (
        add_br_special_address(r.dsc_localidade)
        if r.dsc_localidade != normalize_for_comparison(r.bairro_ajuste)
        else add_br_special_address(r.bairro_ajuste or "")
    )

    norm_ajuste_logr = normalize_for_comparison(r.logradouro_ajuste)
    norm_ajuste_bairro = normalize_for_comparison(r.bairro_ajuste)

    return [
        MigratedAddressRow(
            id=r.id_row,
            street_id=r.id_row,
            street_normalized=r.logr,
            neighborhood_normalized=r.dsc_localidade,
            city_code=r.cod_municipio,
            zip_code=cep_int,
            street_name=logr_a,
            neighborhood_name=dsc_localidade_a,
            ref_latitude=r.ref_lat,
            ref_longitude=r.ref_lon,
            source_type="O",
            qt_refs=r.qt_refs,
        ),
        MigratedAddressRow(
            id=r.id_row,
            street_id=r.id_row,
            street_normalized=norm_ajuste_logr,
            neighborhood_normalized=norm_ajuste_bairro,
            city_code=r.cod_municipio,
            zip_code=cep_ajuste_int,
            street_name=add_br_special_address(r.logradouro_ajuste or ""),
            neighborhood_name=add_br_special_address(r.bairro_ajuste or ""),
            ref_latitude=r.ref_lat,
            ref_longitude=r.ref_lon,
            source_type="A",
            qt_refs=r.qt_refs,
        ),
    ]


def _process_chunk_worker(
    rows: list[RawLogradouroInput | tuple],
) -> list[MigratedAddressRow]:
    """Processa um lote de registros em um worker isolado."""
    results: list[MigratedAddressRow] = []
    for row in rows:
        results.extend(process_logradouro_row(row))
    return results


# -----------------------------------------------------------------------------
# 3. Execução no DuckDB
# -----------------------------------------------------------------------------


def setup_address_table(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute("DROP TABLE IF EXISTS address;")
    conn.execute("""
    CREATE TABLE address (
        id BIGINT,
        street_id BIGINT,
        street_normalized VARCHAR,
        neighborhood_normalized VARCHAR,
        city_code BIGINT,
        zip_code BIGINT,
        street_name VARCHAR,
        neighborhood_name VARCHAR,
        ref_latitude DOUBLE,
        ref_longitude DOUBLE,
        source_type VARCHAR,
        qt_refs BIGINT
    );
    """)


def migrate_logradouros(
    conn: duckdb.DuckDBPyConnection,
    chunk_size: int = 250000,
    max_workers: int | None = None,
) -> int:
    table_source = "ibge_logr_5n"
    tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
    if table_source not in tables:
        if "ibge_logr" in tables:
            table_source = "ibge_logr"
        else:
            raise ValueError("Nenhuma tabela de logradouros encontrada no DuckDB.")

    workers = max_workers or min(24, max(4, (os.cpu_count() or 4) - 2))
    print("=" * 70)
    print("  PIPELINE 06: MIGRAÇÃO CONSENSUAL PARA address NO DUCKDB")
    print(f"  Fonte: {table_source} | Processos Paralelos (Workers): {workers}")
    print("=" * 70)

    setup_address_table(conn)

    res_count = conn.execute(f"SELECT COUNT(*) FROM {table_source}").fetchone()
    total_source = int(res_count[0]) if res_count else 0
    res_range = conn.execute(f"SELECT MIN(id), MAX(id) FROM {table_source}").fetchone()
    min_id, max_id = (res_range[0] or 0, res_range[1] or 0) if res_range else (0, 0)

    print(f"Total de vias na fonte: {total_source:,}")
    print(f"ID Range: {min_id:,} a {max_id:,}")

    start_id = min_id
    total_inserted = 0
    t0 = time.time()

    select_sql = f"""
    SELECT
        logr,
        dsc_localidade,
        cod_municipio,
        cep,
        logradouro_ajuste,
        bairro_ajuste,
        cep_ajuste,
        id,
        ref_latitude,
        ref_longitude,
        COALESCE(qt_refs, qtd_domicilios_total, 1) AS qt_refs
    FROM {table_source}
    WHERE id >= ? AND id < ?
    ORDER BY id
    """

    appender = conn.appender("address")
    with ProcessPoolExecutor(max_workers=workers) as executor:
        while start_id <= max_id:
            end_id = start_id + chunk_size
            rows = conn.execute(select_sql, [start_id, end_id]).fetchall()
            if not rows:
                start_id = end_id
                continue

            # Divide o chunk em sub-chunks de 10.000 para distribuir entre os workers
            subchunk_size = 10000
            subchunks = [
                rows[i : i + subchunk_size] for i in range(0, len(rows), subchunk_size)
            ]

            processed_subchunks = list(executor.map(_process_chunk_worker, subchunks))

            # Achata resultados e insere via C-API Appender nativo do DuckDB (Zero PyArrow)
            all_tuples = [item for sublist in processed_subchunks for item in sublist]
            if all_tuples:
                appender.append_rows(all_tuples)
                total_inserted += len(all_tuples)

            pct = min(100.0, (end_id / max_id) * 100)
            elapsed_chunk = time.time() - t0
            print(
                f"Progresso: ID {end_id:,} / {max_id:,} ({pct:.1f}%) - Total inserido: {total_inserted:,} ({elapsed_chunk:.1f}s)"
            )
            start_id = end_id

    appender.flush()
    del appender

    elapsed = time.time() - t0
    print(f"\n[OK] Migração concluída em {elapsed:.1f}s!")
    print(f"Total de registros na tabela address: {total_inserted:,}")

    stats = conn.execute("""
        SELECT source_type, COUNT(*) 
        FROM address 
        GROUP BY source_type 
        ORDER BY source_type
    """).fetchall()
    print("\nEstatísticas por tipo (source_type):")
    for st, cnt in stats:
        print(f"  Tipo '{st}': {cnt:,}")

    return total_inserted


def main() -> None:
    db_path = STAGING_DB_PATH
    print(f"Conectando ao DuckDB: {db_path}")
    conn = duckdb.connect(str(db_path))
    try:
        migrate_logradouros(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
