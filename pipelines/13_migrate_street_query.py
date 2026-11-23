"""Pipeline 13: Criação da Tabela street_query para Busca e Desambiguação.

Migrado e adaptado de 8-migrate_street_query.ipynb para rodar sobre o DuckDB.
Gera a tabela otimizada de consultas por nome de via e município com agregação
de street_ids unificados para consultas instantâneas na API/SDK.
Suporta geração de formas duplas para números (extenso <-> algarismos).
"""

import re
import time
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session
from utils.numbers import convert_written_and_roman_numbers


class RawStreetQueryRow(NamedTuple):
    city_code: str
    street_normalized: str
    street_ids: str


class CityStreetQueryKey(NamedTuple):
    city_code: str
    street_normalized: str


class StreetQuerySample(NamedTuple):
    query_id: int
    street_normalized: str
    city_code: str | None
    street_ids: str | None


def num2word(n: int) -> str | None:
    u = {
        1: "UM",
        2: "DOIS",
        3: "TRES",
        4: "QUATRO",
        5: "CINCO",
        6: "SEIS",
        7: "SETE",
        8: "OITO",
        9: "NOVE",
    }
    d1 = {
        10: "DEZ",
        11: "ONZE",
        12: "DOZE",
        13: "TREZE",
        14: "QUATORZE",
        15: "QUINZE",
        16: "DEZESSEIS",
        17: "DEZESSETE",
        18: "DEZOITO",
        19: "DEZENOVE",
    }
    d2 = {
        20: "VINTE",
        30: "TRINTA",
        40: "QUARENTA",
        50: "CINQUENTA",
        60: "SESSENTA",
        70: "SETENTA",
        80: "OITENTA",
        90: "NOVENTA",
    }
    if n in u:
        return u[n]
    if n in d1:
        return d1[n]
    if n in d2:
        return d2[n]
    if 21 <= n <= 99:
        dezena = (n // 10) * 10
        unidade = n % 10
        return f"{d2[dezena]} E {u[unidade]}"
    return None


def convert_digits_to_words(text: str) -> str:
    def _repl(m):
        w = num2word(int(m.group(1)))
        return w if w else m.group(1)

    return re.sub(r"\b([1-9][0-9]?)\b", _repl, text)


def migrate_street_query(
    conn: duckdb.DuckDBPyConnection, include_dual_numbers: bool = True
) -> int:
    """Cria e preenche a tabela street_query no DuckDB."""
    print("=== Pipeline 13: Criação da Tabela street_query no DuckDB ===")
    t0 = time.time()

    conn.execute("DROP TABLE IF EXISTS street_query;")
    conn.execute("DROP TABLE IF EXISTS _street_query_raw;")

    conn.execute("""
    CREATE TABLE street_query (
        query_id BIGINT PRIMARY KEY,
        street_normalized VARCHAR,
        city_code VARCHAR,
        street_ids VARCHAR
    );
    """)

    print("Extraindo logradouros distintos por município de address...")
    conn.execute("""
    CREATE TEMP TABLE _street_query_raw AS
    SELECT
        CAST(city_code AS VARCHAR) AS city_code,
        street_normalized,
        string_agg(DISTINCT CAST(street_id AS VARCHAR), ',') AS street_ids
    FROM address
    WHERE street_normalized IS NOT NULL
    GROUP BY street_normalized, city_code;
    """)

    res_base = conn.execute("SELECT COUNT(*) FROM _street_query_raw").fetchone()
    base_count = int(res_base[0]) if res_base else 0
    print(f"Linhas base por (via, município): {base_count:,}")

    if include_dual_numbers:
        print("Gerando variantes duplas (extenso <-> algarismos)...")
        raw_rows = conn.execute(
            "SELECT city_code, street_normalized, street_ids FROM _street_query_raw"
        ).fetchall()
        query_rows = [RawStreetQueryRow(*r) for r in raw_rows]
        existing = {
            CityStreetQueryKey(r.city_code, r.street_normalized) for r in query_rows
        }
        aliases: list[RawStreetQueryRow] = []

        for r in query_rows:
            # 1. digits to words
            if re.search(r"\b[1-9][0-9]?\b", r.street_normalized):
                wrd = convert_digits_to_words(r.street_normalized)
                key_wrd = CityStreetQueryKey(r.city_code, wrd)
                if wrd != r.street_normalized and key_wrd not in existing:
                    aliases.append(RawStreetQueryRow(r.city_code, wrd, r.street_ids))
                    existing.add(key_wrd)
            # 2. words to digits
            dig = convert_written_and_roman_numbers(r.street_normalized)
            key_dig = CityStreetQueryKey(r.city_code, dig)
            if dig != r.street_normalized and key_dig not in existing:
                aliases.append(RawStreetQueryRow(r.city_code, dig, r.street_ids))
                existing.add(key_dig)

        print(f"Novas variantes numéricas geradas: {len(aliases):,}")
        if aliases:
            # Inserir aliases no temp table
            conn.executemany("INSERT INTO _street_query_raw VALUES (?, ?, ?)", aliases)

    print("Inserindo na tabela street_query final com query_id sequencial...")
    conn.execute("""
    INSERT INTO street_query
    SELECT
        ROW_NUMBER() OVER (ORDER BY city_code, street_normalized) AS query_id,
        street_normalized,
        city_code,
        street_ids
    FROM _street_query_raw;
    """)

    res_city = conn.execute("SELECT COUNT(*) FROM street_query").fetchone()
    by_city_count = int(res_city[0]) if res_city else 0
    print(f"Total com vias municipais e variantes: {by_city_count:,}")

    print("Inserindo complemento de vias únicas nacionais (busca global)...")
    conn.execute("""
    INSERT INTO street_query
    SELECT
        (SELECT COALESCE(MAX(query_id), 0) FROM street_query) + 
        ROW_NUMBER() OVER (ORDER BY street_normalized) AS query_id,
        street_normalized,
        NULL AS city_code,
        NULL AS street_ids
    FROM _street_query_raw
    GROUP BY street_normalized;
    """)

    res_total = conn.execute("SELECT COUNT(*) FROM street_query").fetchone()
    total_queries = int(res_total[0]) if res_total else 0
    elapsed = time.time() - t0

    print(f"[OK] Tabela street_query criada em {elapsed:.1f}s!")
    print(f"Total de registros na tabela street_query: {total_queries:,}")

    sample_rows = conn.execute("SELECT * FROM street_query LIMIT 5").fetchall()
    print("\nAmostra (primeiras 5 linhas):")
    for row in [StreetQuerySample(*r) for r in sample_rows]:
        print(
            f"  ID {row.query_id}: {row.street_normalized} (Cidade: {row.city_code}, Vias: {row.street_ids})"
        )

    return total_queries


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session(STAGING_DB_PATH) as conn:
        migrate_street_query(conn, include_dual_numbers=True)


if __name__ == "__main__":
    main()
