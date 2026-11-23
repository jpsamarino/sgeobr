"""Consensus Matching Guardrails for SGeoBR.

Provides toponymic title auditing and geodetic spatial outlier detection
to eliminate false positive matches and prevent cross-district collisions.
"""

import time
from typing import Any

import duckdb
import pyarrow as pa

from utils.geo import find_spatial_outliers
from utils.title_normalizer import TitleNormalizer

# Métodos de cruzamento submetidos à auditoria toponímica de títulos
METHODS_REQUIRING_TITLE_AUDIT: tuple[str, ...] = (
    "EXACT_UNIQUE_RADICAL_CITY",
    "EXACT_RADICAL_AND_NEIGHBORHOOD",
    "EXACT_CEP_NAME_CONTAINMENT",
    "GEO_HAVERSINE_PROXIMITY",
)

# Regras de auditoria geodésica: (método, teto_distancia_km)
SPATIAL_GUARDRAIL_RULES: list[tuple[str, float]] = [
    ("EXACT_UNIQUE_RADICAL_CITY", 5.0),
    ("EXACT_CEP_NUMERIC", 5.0),
]


def audit_toponymic_anomalies(
    conn: duckdb.DuckDBPyConnection,
    methods: tuple[str, ...] = METHODS_REQUIRING_TITLE_AUDIT,
    table_name: str = "ibge_logr",
) -> list[int]:
    """Identifica IDs de logradouros com incompatibilidades toponímicas de títulos."""
    tn = TitleNormalizer.get_instance()
    methods_clause = ", ".join(f"'{m}'" for m in methods)

    candidates = conn.execute(f"""
        SELECT id, logr, logradouro_ajuste
        FROM {table_name}
        WHERE match_method IN ({methods_clause})
          AND logradouro_ajuste IS NOT NULL
    """).fetchall()

    title_invalid_ids: list[int] = []
    for row_id, cnefe_logr, corr_logr in candidates:
        match_result = tn.match_street_names(cnefe_logr, corr_logr, allow_omission=True)
        if not match_result.is_match:
            title_invalid_ids.append(row_id)

    return title_invalid_ids


def audit_spatial_anomalies(
    conn: duckdb.DuckDBPyConnection,
    rules: list[tuple[str, float]] = SPATIAL_GUARDRAIL_RULES,
    table_name: str = "ibge_logr",
) -> list[int]:
    """Identifica IDs de cruzamentos que excedem o teto geodésico do CEP atribuído."""
    return find_spatial_outliers(
        conn,
        table_name=table_name,
        method_distance_rules=rules,
    )


def purge_invalid_matches(
    conn: duckdb.DuckDBPyConnection,
    invalid_ids: list[int],
    table_name: str = "ibge_logr",
) -> None:
    """Reseta colunas de cruzamento postal para registros rejeitados pelos guardrails."""
    if not invalid_ids:
        return
    id_table = pa.table({"id": invalid_ids})
    conn.register("invalid_match_ids", id_table)
    try:
        conn.execute(f"""
            UPDATE {table_name}
            SET 
                logradouro_ajuste = NULL,
                bairro_ajuste = NULL,
                cep_ajuste = NULL,
                match_method = NULL,
                match_confidence = NULL,
                cep_corrigido = FALSE
            WHERE id IN (SELECT id FROM invalid_match_ids);
        """)
    finally:
        conn.unregister("invalid_match_ids")


def purge_consensus_anomalies(
    conn: duckdb.DuckDBPyConnection,
    table_name: str = "ibge_logr",
    spatial_rules: list[tuple[str, float]] = SPATIAL_GUARDRAIL_RULES,
    title_methods: tuple[str, ...] = METHODS_REQUIRING_TITLE_AUDIT,
) -> dict[str, Any]:
    """Audita os cruzamentos do Consensus Engine e purga falsos positivos toponímicos e espaciais.

    Aplica dois guardrails de alta precisão:
    1. Guardrail Toponímico (TitleNormalizer):
       Audita métodos não-exatos e contenções contra títulos incompatíveis.
    2. Guardrail Geodésico (Teto de 5.0 km):
       Impede que distritos remotos colapsem com a sede urbana em municípios de grande extensão territorial.
    """
    t_start = time.time()

    title_invalid_ids = audit_toponymic_anomalies(
        conn, methods=title_methods, table_name=table_name
    )
    spatial_invalid_ids = audit_spatial_anomalies(
        conn, rules=spatial_rules, table_name=table_name
    )
    all_invalid_ids = list(set(title_invalid_ids + spatial_invalid_ids))

    if all_invalid_ids:
        purge_invalid_matches(conn, all_invalid_ids, table_name=table_name)

    elapsed = time.time() - t_start
    print(
        f"   [GUARDRAIL] Purgadas {len(all_invalid_ids):,} anomalias em {elapsed:.2f}s "
        f"({len(title_invalid_ids):,} toponímicas, {len(spatial_invalid_ids):,} geodésicas > 5km)!"
    )
    return {
        "total_purged": len(all_invalid_ids),
        "title_invalid": len(title_invalid_ids),
        "spatial_invalid": len(spatial_invalid_ids),
        "elapsed_seconds": elapsed,
    }
