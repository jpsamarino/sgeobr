"""Pipeline oficial Passo 3: Processamento e padronização dos Correios."""

import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

import duckdb

from utils.config import ensure_directories
from utils.correios_parser import (
    classify_cep_type,
    classify_observation,
    clean_obs_text,
    parse_correios_complement,
    parse_special_address,
)
from utils.db import duckdb_session, get_row_count, table_exists
from utils.numbers import convert_written_and_roman_numbers
from utils.prefixes import deduplicate_street_prefix, extract_street_radical
from utils.text import normalize_text, sanitize_street_name


class RawCorreiosRow(NamedTuple):
    cep: str
    logradouro: str | None
    complemento: str | None
    bairro: str | None
    municipio: str | None
    uf: str


class NormalizedCorreiosRow(NamedTuple):
    cep: str
    tipo_cep: str
    cep_especifico: bool
    logradouro_raw: str | None
    logradouro: str
    tipo_logradouro: str
    titulo_logradouro: str
    radical_logradouro: str
    bairro_raw: str | None
    bairro: str
    municipio_raw: str | None
    municipio: str
    uf: str
    complemento_raw: str | None
    range_desc: str
    num_inicio: int
    num_fim: int
    lado: str | None
    km_inicio: float | None
    km_fim: float | None
    observacao: str | None
    obs_tipo: str | None


class ProcessedCorreiosRow(NamedTuple):
    cep: str
    uf: str
    municipio_normalizado: str
    bairro_normalizado: str
    tipo_cep: str
    cep_especifico: bool
    tipo_logradouro: str
    titulo_logradouro: str
    radical_normalizado: str
    logradouro_normalizado: str
    logradouro_cep_unico: bool
    range_desc: str
    num_inicio: int
    num_fim: int
    lado: str | None
    km_inicio: float | None
    km_fim: float | None
    observacao: str | None
    obs_tipo: str | None
    logradouro_raw: str | None
    bairro_raw: str | None
    municipio_raw: str | None
    complemento_raw: str | None


class ViaKey(NamedTuple):
    uf: str
    municipio: str
    logradouro: str


def normalize_correios_row(r: RawCorreiosRow) -> NormalizedCorreiosRow:
    """Normaliza um único registro bruto dos Correios de forma direta e legível."""
    has_street = bool(r.logradouro and r.logradouro.strip())
    tipo_cep, cep_especifico = classify_cep_type(r.cep, has_street=has_street)

    # 1. Tratamento de Faixas, Complementos e Endereços Específicos
    if cep_especifico:
        clean_street_raw, num_inicio, num_fim, range_desc = parse_special_address(
            r.logradouro
        )
        s_clean = sanitize_street_name(clean_street_raw)
        comp_obs = clean_obs_text(r.complemento)
        obs_tipo = classify_observation(comp_obs) if comp_obs else None
        lado, km_inicio, km_fim = None, None, None
    elif tipo_cep == "MUNICIPIO_UNICO":
        s_clean = sanitize_street_name(r.logradouro)
        range_desc = "MUNICIPIO"
        num_inicio, num_fim = 0, 999999999
        comp_obs, obs_tipo = None, None
        lado, km_inicio, km_fim = None, None, None
    else:
        s_clean = sanitize_street_name(r.logradouro)
        comp = parse_correios_complement(r.complemento)
        range_desc = comp.range_desc
        num_inicio, num_fim = comp.num_inicio, comp.num_fim
        lado, km_inicio, km_fim = comp.lado, comp.km_inicio, comp.km_fim
        comp_obs, obs_tipo = comp.observacao, comp.obs_tipo

    # 2. Logradouro
    s_dedup = deduplicate_street_prefix(s_clean) if s_clean else ""
    street_norm = (
        convert_written_and_roman_numbers(normalize_text(s_dedup)) if s_dedup else ""
    )
    tipo, titulo, radical = extract_street_radical(s_dedup) if s_dedup else ("", "", "")
    street_rad = convert_written_and_roman_numbers(radical) if radical else ""

    # 3. Bairro e Município
    bairro_norm = normalize_text(r.bairro) if r.bairro else ""
    municipio_norm = normalize_text(r.municipio) if r.municipio else ""

    return NormalizedCorreiosRow(
        cep=r.cep,
        tipo_cep=tipo_cep,
        cep_especifico=cep_especifico,
        logradouro_raw=r.logradouro,
        logradouro=street_norm,
        tipo_logradouro=tipo,
        titulo_logradouro=titulo,
        radical_logradouro=street_rad,
        bairro_raw=r.bairro,
        bairro=bairro_norm,
        municipio_raw=r.municipio,
        municipio=municipio_norm,
        uf=r.uf,
        complemento_raw=r.complemento,
        range_desc=range_desc,
        num_inicio=num_inicio,
        num_fim=num_fim,
        lado=lado,
        km_inicio=km_inicio,
        km_fim=km_fim,
        observacao=comp_obs,
        obs_tipo=obs_tipo,
    )


def build_correios_processed(
    conn: duckdb.DuckDBPyConnection, table_name: str = "correios_processed"
) -> None:
    """Transforma correios_raw na tabela oficial correios_processed em uma única tabela direta."""
    if not table_exists(conn, "correios_raw"):
        raise RuntimeError("Tabela correios_raw não encontrada no banco de dados.")

    t_start = time.time()
    print("=" * 65)
    print(f"  PROCESSAMENTO DOS CORREIOS ({table_name})")
    print("=" * 65)

    print("1. Lendo registros brutos...")
    raw_tuples = conn.execute("""
        SELECT cep, logradouro, complemento, bairro, municipio, uf 
        FROM correios_raw order by municipio, bairro, logradouro
    """).fetchall()
    total_raw = len(raw_tuples)
    raw_rows = [RawCorreiosRow(*t) for t in raw_tuples]
    print(f"   Total de registros a processar: {total_raw:,}")

    t0 = time.time()
    print("2. Normalizando linhas...")
    if total_raw > 10000:
        with ProcessPoolExecutor() as executor:
            normalized = list(
                executor.map(normalize_correios_row, raw_rows, chunksize=5000)
            )
    else:
        normalized = [normalize_correios_row(r) for r in raw_rows]
    print(f"   [OK] Normalização concluída em {time.time() - t0:.2f}s")

    t0 = time.time()
    print("3. Calculando logradouro_cep_unico em memória...")
    via_ceps: dict[ViaKey, set[str]] = defaultdict(set)

    for r in normalized:
        if r.logradouro:
            key = ViaKey(r.uf, r.municipio, r.logradouro)
            via_ceps[key].add(r.cep)

    final_rows: list[ProcessedCorreiosRow] = []
    for r in normalized:
        key = ViaKey(r.uf, r.municipio, r.logradouro)
        # Se tem múltiplos CEPs cadastrados na cidade OU se a linha possui uma faixa/lado/KM restrito OU fronteira municipal:
        # a via NÃO possui CEP único!
        has_multiple_ceps = len(via_ceps[key]) > 1 if r.logradouro else False
        is_partial_segment = (
            r.range_desc != "RUA TODA"
            or r.lado is not None
            or r.km_inicio is not None
            or r.obs_tipo == "FRONTEIRA_MUNICIPAL"
        )
        if r.cep_especifico or r.tipo_cep == "MUNICIPIO_UNICO":
            cep_unico = False
        else:
            cep_unico = (
                not (has_multiple_ceps or is_partial_segment) if r.logradouro else True
            )
        final_rows.append(
            ProcessedCorreiosRow(
                cep=r.cep,
                uf=r.uf,
                municipio_normalizado=r.municipio,
                bairro_normalizado=r.bairro,
                tipo_cep=r.tipo_cep,
                cep_especifico=r.cep_especifico,
                tipo_logradouro=r.tipo_logradouro,
                titulo_logradouro=r.titulo_logradouro,
                radical_normalizado=r.radical_logradouro,
                logradouro_normalizado=r.logradouro,
                logradouro_cep_unico=cep_unico,
                range_desc=r.range_desc,
                num_inicio=r.num_inicio,
                num_fim=r.num_fim,
                lado=r.lado,
                km_inicio=r.km_inicio,
                km_fim=r.km_fim,
                observacao=r.observacao,
                obs_tipo=r.obs_tipo,
                logradouro_raw=r.logradouro_raw,
                bairro_raw=r.bairro_raw,
                municipio_raw=r.municipio_raw,
                complemento_raw=r.complemento_raw,
            )
        )
    print(f"   [OK] logradouro_cep_unico calculado em {time.time() - t0:.2f}s")

    t0 = time.time()
    print(
        f"4. Gravando no DuckDB em lotes de 100k via DuckDB Appender nativo na tabela '{table_name}'..."
    )
    conn.execute(f"DROP TABLE IF EXISTS {table_name}")
    conn.execute(f"""
        CREATE TABLE {table_name} (
            cep VARCHAR,
            uf VARCHAR,
            municipio_normalizado VARCHAR,
            bairro_normalizado VARCHAR,
            tipo_cep VARCHAR,
            cep_especifico BOOLEAN,
            tipo_logradouro VARCHAR,
            titulo_logradouro VARCHAR,
            radical_normalizado VARCHAR,
            logradouro_normalizado VARCHAR,
            logradouro_cep_unico BOOLEAN,
            range_desc VARCHAR,
            num_inicio INTEGER,
            num_fim INTEGER,
            lado VARCHAR,
            km_inicio DOUBLE,
            km_fim DOUBLE,
            observacao VARCHAR,
            obs_tipo VARCHAR,
            logradouro_raw VARCHAR,
            bairro_raw VARCHAR,
            municipio_raw VARCHAR,
            complemento_raw VARCHAR
        )
    """)
    app = conn.appender(table_name)
    chunk_size = 100_000
    for i in range(0, len(final_rows), chunk_size):
        app.append_rows(final_rows[i : i + chunk_size])
    app.flush()
    total_processed = get_row_count(conn, table_name)
    print(
        f"   [OK] {table_name} criada com {total_processed:,} registros em {time.time() - t0:.2f}s"
    )
    print("=" * 65)
    print(f"  PROCESSAMENTO CONCLUÍDO EM {time.time() - t_start:.2f}s")
    print("=" * 65)


def main() -> None:
    ensure_directories()
    with duckdb_session() as conn:
        build_correios_processed(conn)


if __name__ == "__main__":
    main()
