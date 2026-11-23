"""Pipeline oficial Passo 5: Construção e cruzamento da tabela canônica ibge_logr (CNEFE × Correios).

Executado em 2 etapas limpas:
- Etapa 1: Agregação da base a partir de cnefe_address_processed (gera ~4.26M logradouros únicos) via SQL externo
- Etapa 2: Cruzamento auditável com correios_processed via Spatial-Postal Consensus Engine V2 via SQL externo
"""

import time
from pathlib import Path
from typing import Any, NamedTuple

import duckdb
import pyarrow as pa

from utils.config import STAGING_DB_PATH, ensure_directories
from utils.db import duckdb_session, get_row_count, table_exists
from utils.guardrails import purge_consensus_anomalies
from utils.numbers import build_numeric_radicals_lookup

# Caminhos dos scripts SQL externos
SQLS_DIR = Path(__file__).parent / "sqls"
SQL_STEP1_PATH = SQLS_DIR / "05_build_ibge_logr_base.sql"
SQL_STEP2_PATH = SQLS_DIR / "05_match_with_correios.sql"


# =============================================================================
# ETAPA 1: Construção da Base ibge_logr
# =============================================================================


def step1_build_ibge_logr_base(conn: duckdb.DuckDBPyConnection) -> int:
    """Etapa 1: Agrega cnefe_address_processed e cria a tabela ibge_logr."""
    if not table_exists(conn, "cnefe_address_processed"):
        raise ValueError("Tabela cnefe_address_processed não encontrada.")
    if not SQL_STEP1_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado: {SQL_STEP1_PATH}")

    print("=" * 65)
    print("  ETAPA 1: CRIAÇÃO DA TABELA BASE ibge_logr")
    print("=" * 65)

    t0 = time.time()
    sql = SQL_STEP1_PATH.read_text(encoding="utf-8")
    conn.execute(sql)
    elapsed = time.time() - t0

    total = get_row_count(conn, "ibge_logr")
    print(
        f"   [OK] Tabela ibge_logr criada com {total:,} logradouros únicos em {elapsed:.2f}s"
    )
    return total


# =============================================================================
# ETAPA 2: Cruzamento Otimizado com Correios
# =============================================================================


def _validate_step2_prerequisites(conn: duckdb.DuckDBPyConnection) -> None:
    """Valida se as tabelas e arquivos necessários para a Etapa 2 estão disponíveis."""
    if not table_exists(conn, "ibge_logr"):
        raise ValueError("Tabela ibge_logr não encontrada.")
    if not table_exists(conn, "correios_processed"):
        raise ValueError("Tabela correios_processed não encontrada.")
    if not SQL_STEP2_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado: {SQL_STEP2_PATH}")


def _register_numeric_radicals_lookup(conn: duckdb.DuckDBPyConnection) -> None:
    """Gera e registra a tabela Arrow temporária 'radical_num_lookup' para match de numerais."""
    unique_radicals = [
        r[0]
        for r in conn.execute("""
        SELECT DISTINCT radical_normalizado 
        FROM ibge_logr 
        WHERE logradouro_ajuste IS NULL AND radical_normalizado IS NOT NULL
    """).fetchall()
    ]

    pairs = build_numeric_radicals_lookup(unique_radicals)
    if pairs:
        orig_list = [p[0] for p in pairs]
        num_list = [p[1] for p in pairs]
        arrow_tbl = pa.table({"radical_orig": orig_list, "radical_num": num_list})
    else:
        arrow_tbl = pa.table(
            {
                "radical_orig": pa.array([], type=pa.string()),
                "radical_num": pa.array([], type=pa.string()),
            }
        )
    conn.register("radical_num_lookup", arrow_tbl)


class MatchOverview(NamedTuple):
    total: int
    cruzados: int
    nao_cruzados: int
    taxa_match_pct: float
    ceps_corrigidos: int


class MethodStat(NamedTuple):
    method_name: str
    matched_count: int
    pct: float


def _log_and_return_match_stats(
    conn: duckdb.DuckDBPyConnection, elapsed: float
) -> dict[str, Any]:
    """Calcula estatísticas de cobertura, exibe relatório no console e retorna dicionário."""
    row = conn.execute("""
        SELECT 
            COUNT(*) AS total,
            COUNT(logradouro_ajuste) AS cruzados,
            COUNT(*) - COUNT(logradouro_ajuste) AS nao_cruzados,
            ROUND(COUNT(logradouro_ajuste) * 100.0 / COUNT(*), 2) AS taxa_match_pct,
            COUNT(CASE WHEN cep_corrigido THEN 1 END) AS qtd_ceps_corrigidos
        FROM ibge_logr;
    """).fetchone()

    if not row:
        raise RuntimeError("Falha ao calcular estatísticas da tabela ibge_logr.")

    stats = MatchOverview(*row)

    by_method_raw = conn.execute("""
        SELECT match_method, COUNT(*) AS qtd, ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct
        FROM ibge_logr
        WHERE match_method IS NOT NULL
        GROUP BY 1
        ORDER BY 2 DESC;
    """).fetchall()
    method_stats = [MethodStat(*r) for r in by_method_raw]

    print(f"   [OK] Cruzamento otimizado concluído em {elapsed:.2f}s!")
    print(f"   Total de logradouros: {stats.total:,}")
    print(f"   Qualificados/Cruzados: {stats.cruzados:,} ({stats.taxa_match_pct}%)")
    print(f"   Vias pendentes (rurais/novas): {stats.nao_cruzados:,}")
    print(
        f"   CEPs divergentes do CNEFE corrigidos (oficiais Correios): {stats.ceps_corrigidos:,}"
    )
    print("   Por método:")
    for m in method_stats:
        print(f"     - {m.method_name}: {m.matched_count:,} ({m.pct}%)")
    print("=" * 65)

    return stats._asdict() | {"tempo_s": elapsed}


def step2_match_with_correios(conn: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Etapa 2: Executa cruzamento auditado contra correios_processed via Consensus Engine V2."""
    _validate_step2_prerequisites(conn)

    print("=" * 65)
    print(
        "  ETAPA 2: CRUZAMENTO OTIMIZADO E AUDITÁVEL (ibge_logr × correios_processed)"
    )
    print("=" * 65)

    t0_total = time.time()

    # Prepara tabela de lookup de numerais para a Etapa 2.1b (Match numérico)
    _register_numeric_radicals_lookup(conn)

    # Executa todas as etapas do Consensus Engine V2 a partir do script SQL externo
    sql = SQL_STEP2_PATH.read_text(encoding="utf-8")
    conn.execute(sql)

    # Pós-processamento: Audita e expurga anomalias toponímicas e geodésicas > 5.0km
    purge_consensus_anomalies(conn)

    elapsed = time.time() - t0_total
    return _log_and_return_match_stats(conn, elapsed)


def run_pipeline() -> None:
    """Ponto de entrada do pipeline Passo 5."""
    ensure_directories()
    db_path = STAGING_DB_PATH
    if not db_path.exists():
        raise FileNotFoundError(f"Banco não encontrado em {db_path}")

    with duckdb_session(db_path) as conn:
        step1_build_ibge_logr_base(conn)
        step2_match_with_correios(conn)


if __name__ == "__main__":
    run_pipeline()
