"""Pipeline oficial Passo 5N: Construção e cruzamento consensual da tabela canônica ibge_logr_5n.

Aplica as melhorias acordadas:
- Sem regexes feios no SQL: lookups em Arrow de numerais, siglas do DF e bairros harmonizados.
- Utilização direta das colunas canônicas enriquecidas no Passo 4N (tipo_canonico, titulo_canonico, radical_canonico).
- Comparação estatística minuciosa com a tabela original ibge_logr no DuckDB.
"""

import re
import time
from pathlib import Path
from typing import Any, NamedTuple

import duckdb
import pyarrow as pa

from utils.config import STAGING_DB_PATH, ensure_directories
from utils.db import duckdb_session, get_row_count, table_exists
from utils.guardrails import purge_consensus_anomalies
from utils.numbers import normalize_numeric_radical
from utils.prefixes import strip_neighborhood_prefix

# Caminhos dos scripts SQL externos
SQLS_DIR = Path(__file__).parent / "sqls"
SQL_STEP1_PATH = SQLS_DIR / "5n_build_ibge_logr_base.sql"
SQL_STEP2_PATH = SQLS_DIR / "5n_match_with_correios.sql"

DF_ABBREVS = {
    "QD": "QUADRA",
    "Q": "QUADRA",
    "CJ": "CONJUNTO",
    "CONJ": "CONJUNTO",
    "BL": "BLOCO",
    "AE": "AREA ESPECIAL",
    "CL": "COMERCIO LOCAL",
}

RE_COLLAPSE_LETTER = re.compile(r"(\d+)\s+([A-Z])\b")
RE_COND = re.compile(
    r"^(?:COND|CONDOMINIO|SH|SETOR HABITACIONAL)\s+.+?\s+(QUADRA|CONJUNTO|RUA|AVENIDA)\b"
)


class DFStreetNormalized(NamedTuple):
    id: int
    rad_norm_df: str
    rad_sem_cond: str


def normalize_df_street(radical: str, row_id: int = 0) -> DFStreetNormalized:
    """Normaliza radical do DF: expande abreviações (QD, Q, CJ, etc.), colapsa letras soltas e remove prefixos de condomínio."""
    if not radical:
        return DFStreetNormalized(row_id, "", "")

    # 1. Expansão de abreviações e colapso de letras soltas
    tokens = radical.split()
    norm_tokens = [DF_ABBREVS.get(t, t) for t in tokens]
    norm_df = " ".join(norm_tokens)
    norm_df = RE_COLLAPSE_LETTER.sub(r"\1\2", norm_df)

    # 2. Supressão de condomínio se presente
    sem_cond = ""
    m = RE_COND.search(radical)
    if m:
        sem_cond = radical[m.start(1) :].strip()

    return DFStreetNormalized(row_id, norm_df, sem_cond)


# =============================================================================
# ETAPA 1: Construção da Base ibge_logr_5n a partir de cnefe_address_processed_4n
# =============================================================================


def step1_build_ibge_logr_5n(conn: duckdb.DuckDBPyConnection) -> int:
    """Etapa 1: Agrega cnefe_address_processed_4n e cria a tabela ibge_logr_5n."""
    if not table_exists(conn, "cnefe_address_processed_4n"):
        raise ValueError("Tabela cnefe_address_processed_4n não encontrada no DuckDB.")
    if not SQL_STEP1_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado: {SQL_STEP1_PATH}")

    print("=" * 70)
    print("  PIPELINE 5N (ETAPA 1): CRIAÇÃO DA TABELA BASE ibge_logr_5n")
    print("  Fonte: cnefe_address_processed_4n (com colunas canônicas)")
    print("=" * 70)

    t0 = time.time()
    sql = SQL_STEP1_PATH.read_text(encoding="utf-8")
    conn.execute(sql)
    elapsed = time.time() - t0

    total = get_row_count(conn, "ibge_logr_5n")
    print(
        f"   [OK] Tabela ibge_logr_5n criada com {total:,} logradouros únicos em {elapsed:.2f}s"
    )
    return total


# =============================================================================
# ETAPA 2: Preparação de Lookups Vetorizados em Arrow (Sem Regexes no SQL)
# =============================================================================


def _register_numeric_radicals_lookup(conn: duckdb.DuckDBPyConnection) -> None:
    """Gera e registra a tabela Arrow temporária 'radical_num_lookup' para match de numerais sem regex."""
    query = """
        SELECT DISTINCT radical_canonico 
        FROM ibge_logr_5n 
        WHERE radical_canonico IS NOT NULL AND radical_canonico != ''
        UNION
        SELECT DISTINCT radical_normalizado 
        FROM ibge_logr_5n 
        WHERE radical_normalizado IS NOT NULL AND radical_normalizado != ''
    """
    unique_radicals = [r[0] for r in conn.execute(query).fetchall()]

    orig_list: list[str] = []
    num_list: list[str] = []

    for rad in unique_radicals:
        norm = normalize_numeric_radical(rad)
        if norm and norm != rad:
            orig_list.append(rad)
            num_list.append(norm)

    tbl_arrow = pa.table(
        {
            "radical_orig": orig_list,
            "radical_num_norm": num_list,
        }
    )
    conn.register("radical_num_lookup", tbl_arrow)
    print(
        f"   [LOOKUP] radical_num_lookup registrado com {len(orig_list):,} pares numéricos normalizados."
    )


def _register_df_normalized_lookup(conn: duckdb.DuckDBPyConnection) -> None:
    """Gera e registra 'df_normalized_lookup' para logradouros do Distrito Federal sem regex feio no SQL."""
    df_rows = conn.execute("""
        SELECT id, radical_normalizado, logr 
        FROM ibge_logr_5n 
        WHERE uf = 'DF' AND nom_tipo_seglogr = 'EDF'
    """).fetchall()

    df_items = [
        normalize_df_street(rad, row_id) for row_id, rad, _logr in df_rows if rad
    ]

    tbl_arrow = pa.table(
        {
            "id": [item.id for item in df_items],
            "rad_norm_df": [item.rad_norm_df for item in df_items],
            "rad_sem_cond": [item.rad_sem_cond for item in df_items],
        }
    )
    conn.register("df_normalized_lookup", tbl_arrow)
    print(
        f"   [LOOKUP] df_normalized_lookup registrado com {len(df_items):,} vias do DF pré-normalizadas."
    )


def _register_bairro_clean_lookup(conn: duckdb.DuckDBPyConnection) -> None:
    """Gera e registra 'bairro_clean_lookup' para matching de bairros harmonizados sem regex SQL."""
    query = """
        SELECT DISTINCT dsc_localidade_normalizado AS bairro_raw 
        FROM ibge_logr_5n 
        WHERE dsc_localidade_normalizado IS NOT NULL
        UNION
        SELECT DISTINCT bairro_normalizado AS bairro_raw 
        FROM correios_processed 
        WHERE bairro_normalizado IS NOT NULL
    """
    bairros = [r[0] for r in conn.execute(query).fetchall()]

    raw_list: list[str] = []
    clean_list: list[str] = []

    for b in bairros:
        clean = strip_neighborhood_prefix(b)
        raw_list.append(b)
        clean_list.append(clean)

    tbl_arrow = pa.table(
        {
            "bairro_raw": raw_list,
            "bairro_clean": clean_list,
        }
    )
    conn.register("bairro_clean_lookup", tbl_arrow)
    print(
        f"   [LOOKUP] bairro_clean_lookup registrado com {len(raw_list):,} bairros harmonizados."
    )


# =============================================================================
# ETAPA 2: Cruzamento Otimizado com Correios (Consensus Engine V3)
# =============================================================================


def _validate_step2_prerequisites(conn: duckdb.DuckDBPyConnection) -> None:
    """Valida pré-requisitos para a Etapa 2."""
    if not table_exists(conn, "ibge_logr_5n"):
        raise ValueError("Tabela ibge_logr_5n não encontrada.")
    if not table_exists(conn, "correios_processed"):
        raise ValueError("Tabela correios_processed não encontrada.")
    if not SQL_STEP2_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado: {SQL_STEP2_PATH}")


class MatchOverview(NamedTuple):
    total: int
    cruzados: int
    nao_cruzados: int
    taxa_match_pct: float
    ceps_corrigidos: int


def _log_and_return_match_stats(
    conn: duckdb.DuckDBPyConnection, elapsed: float
) -> dict[str, Any]:
    """Calcula estatísticas de cobertura de ibge_logr_5n."""
    row = conn.execute("""
        SELECT 
            COUNT(*) AS total,
            COUNT(logradouro_ajuste) AS cruzados,
            COUNT(*) - COUNT(logradouro_ajuste) AS nao_cruzados,
            ROUND(COUNT(logradouro_ajuste) * 100.0 / COUNT(*), 2) AS taxa_match_pct,
            COUNT(CASE WHEN cep_corrigido THEN 1 END) AS qtd_ceps_corrigidos
        FROM ibge_logr_5n;
    """).fetchone()

    if not row:
        raise RuntimeError("Falha ao calcular estatísticas da tabela ibge_logr_5n.")

    stats = MatchOverview(*row)

    by_method = conn.execute("""
        SELECT match_method, COUNT(*) AS qtd, ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct
        FROM ibge_logr_5n
        WHERE match_method IS NOT NULL
        GROUP BY 1
        ORDER BY 2 DESC;
    """).fetchall()

    print(f"\n   [OK] Cruzamento 5N concluído em {elapsed:.2f}s!")
    print(f"   Total de logradouros: {stats.total:,}")
    print(f"   Qualificados/Cruzados: {stats.cruzados:,} ({stats.taxa_match_pct}%)")
    print(f"   Vias pendentes (rurais/novas): {stats.nao_cruzados:,}")
    print(
        f"   CEPs divergentes do CNEFE corrigidos (oficiais Correios): {stats.ceps_corrigidos:,}"
    )
    print("   Por método:")
    for method_name, count, pct in by_method:
        print(f"     - {method_name:42}: {count:8,d} ({pct:5.2f}%)")

    return stats._asdict() | {"tempo_s": elapsed}


def step2_match_with_correios_5n(conn: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Etapa 2: Executa cruzamento auditado contra correios_processed via Consensus Engine V3."""
    _validate_step2_prerequisites(conn)

    print("\n" + "=" * 70)
    print("  PIPELINE 5N (ETAPA 2): CRUZAMENTO CONSENSUAL COM OS CORREIOS")
    print("  Regras: Sem Regexes Feios, Lookups PyArrow, Radical Canônico Enriquecido")
    print("=" * 70)

    t0 = time.time()

    # Prepara lookups temporários vetorizados
    _register_numeric_radicals_lookup(conn)
    _register_df_normalized_lookup(conn)
    _register_bairro_clean_lookup(conn)

    # Executa as regras de match a partir do script SQL externo limpo
    sql = SQL_STEP2_PATH.read_text(encoding="utf-8")
    conn.execute(sql)

    # Pós-processamento: Audita e expurga anomalias toponímicas e geodésicas > 5.0km
    purge_consensus_anomalies(conn, table_name="ibge_logr_5n")

    elapsed = time.time() - t0
    return _log_and_return_match_stats(conn, elapsed)


# =============================================================================
# RELATÓRIO COMPARATIVO: ibge_logr (05 Antiga) vs ibge_logr_5n (5N Nova)
# =============================================================================


def compare_ibge_logr_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Compara minuciosamente a tabela anterior ibge_logr vs a nova ibge_logr_5n."""
    print("\n" + "=" * 70)
    print(
        "  RELATÓRIO COMPARATIVO DEFINITIVO: ibge_logr (05 Antiga) vs ibge_logr_5n (5N Nova)"
    )
    print("=" * 70)

    if not table_exists(conn, "ibge_logr") or not table_exists(conn, "ibge_logr_5n"):
        print(
            "   [INFO] Ambas as tabelas ibge_logr e ibge_logr_5n devem existir para o comparativo."
        )
        return

    row_old = conn.execute("""
        SELECT 
            COUNT(*) AS total,
            COUNT(logradouro_ajuste) AS cruzados,
            COUNT(*) - COUNT(logradouro_ajuste) AS nao_cruzados,
            ROUND(COUNT(logradouro_ajuste) * 100.0 / COUNT(*), 2) AS taxa_pct,
            COUNT(CASE WHEN cep_corrigido THEN 1 END) AS ceps_corrigidos
        FROM ibge_logr;
    """).fetchone()

    row_new = conn.execute("""
        SELECT 
            COUNT(*) AS total,
            COUNT(logradouro_ajuste) AS cruzados,
            COUNT(*) - COUNT(logradouro_ajuste) AS nao_cruzados,
            ROUND(COUNT(logradouro_ajuste) * 100.0 / COUNT(*), 2) AS taxa_pct,
            COUNT(CASE WHEN cep_corrigido THEN 1 END) AS ceps_corrigidos
        FROM ibge_logr_5n;
    """).fetchone()

    if not row_old or not row_new:
        return

    stats_old = MatchOverview(*row_old)
    stats_new = MatchOverview(*row_new)

    print("1. Quadro Geral de Qualificação Nacional:")
    print(
        f"   - Total de Vias:         Antiga={stats_old.total:,} | Nova={stats_new.total:,}"
    )
    print(
        f"   - Vias Qualificadas:     Antiga={stats_old.cruzados:,} ({stats_old.taxa_match_pct}%) | Nova={stats_new.cruzados:,} ({stats_new.taxa_match_pct}%)"
    )
    print(
        f"   - Ganho Líquido:         {stats_new.cruzados - stats_old.cruzados:+,} vias qualificadas (+{stats_new.taxa_match_pct - stats_old.taxa_match_pct:+.2f} p.p.)"
    )
    print(
        f"   - Vias Pendentes:        Antiga={stats_old.nao_cruzados:,} | Nova={stats_new.nao_cruzados:,}"
    )
    print(
        f"   - CEPs Corrigidos:       Antiga={stats_old.ceps_corrigidos:,} | Nova={stats_new.ceps_corrigidos:,}"
    )

    # Comparação por método
    methods_old = dict(
        conn.execute(
            "SELECT COALESCE(match_method, 'NAO_CRUZADO'), COUNT(*) FROM ibge_logr GROUP BY 1"
        ).fetchall()
    )
    methods_new = dict(
        conn.execute(
            "SELECT COALESCE(match_method, 'NAO_CRUZADO'), COUNT(*) FROM ibge_logr_5n GROUP BY 1"
        ).fetchall()
    )

    all_methods = sorted(set(methods_old.keys()) | set(methods_new.keys()))
    print("\n2. Distribuição Comparativa por Método de Cruzamento:")
    print(
        f"   {'Método de Cruzamento':<42} | {'Antiga (05)':<12} | {'Nova (5N)':<12} | {'Diferença':<10}"
    )
    print("   " + "-" * 80)
    for m in all_methods:
        c_old = methods_old.get(m, 0)
        c_new = methods_new.get(m, 0)
        diff = c_new - c_old
        print(f"   {m:<42} | {c_old:12,d} | {c_new:12,d} | {diff:+10,d}")

    # Exemplos de vias resgatadas que antes eram nulas
    rescued_samples = conn.execute("""
        SELECT 
            n.uf, n.municipio_normalizado, n.dsc_localidade_normalizado, 
            n.nom_tipo_seglogr, n.nom_seglogr, n.radical_canonico, 
            n.logradouro_ajuste, n.cep_ajuste, n.match_method
        FROM ibge_logr_5n n
        JOIN ibge_logr o ON n.id = o.id
        WHERE o.match_method IS NULL AND n.match_method IS NOT NULL
        LIMIT 5;
    """).fetchall()

    if rescued_samples:
        print(
            "\n3. Exemplos Reais de Vias Resgatadas pelo 5N (Eram Não-Cruzadas no 05):"
        )
        for s in rescued_samples:
            print(f"   - Local: {s[1]}/{s[0]} - Bairro: {s[2]}")
            print(f"     Antes: [{s[3]}] {s[4]} (Pendente no 05)")
            print(f"     Depois: Ajuste=[{s[6]}] | CEP=[{s[7]}] | Método=[{s[8]}]")

    print("=" * 70)


def run_pipeline() -> None:
    """Ponto de entrada do Pipeline 5N."""
    ensure_directories()
    if not STAGING_DB_PATH.exists():
        raise FileNotFoundError(f"Banco não encontrado em {STAGING_DB_PATH}")

    with duckdb_session(STAGING_DB_PATH) as conn:
        step1_build_ibge_logr_5n(conn)
        step2_match_with_correios_5n(conn)
        compare_ibge_logr_tables(conn)


if __name__ == "__main__":
    run_pipeline()
