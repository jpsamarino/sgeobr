"""Testes unitários para utils/guardrails.py."""

import duckdb

from utils.guardrails import (
    METHODS_REQUIRING_TITLE_AUDIT,
    SPATIAL_GUARDRAIL_RULES,
    purge_invalid_matches,
)


def test_guardrails_definitions():
    assert "EXACT_UNIQUE_RADICAL_CITY" in METHODS_REQUIRING_TITLE_AUDIT
    assert "EXACT_RADICAL_AND_NEIGHBORHOOD" in METHODS_REQUIRING_TITLE_AUDIT
    assert ("EXACT_UNIQUE_RADICAL_CITY", 5.0) in SPATIAL_GUARDRAIL_RULES
    assert ("EXACT_CEP_NUMERIC", 5.0) in SPATIAL_GUARDRAIL_RULES


def test_purge_invalid_matches_execution():
    conn = duckdb.connect(":memory:")
    conn.execute("""
        CREATE TABLE ibge_logr (
            id BIGINT,
            logr VARCHAR,
            logradouro_ajuste VARCHAR,
            bairro_ajuste VARCHAR,
            cep_ajuste VARCHAR,
            match_method VARCHAR,
            match_confidence DOUBLE,
            cep_corrigido BOOLEAN
        );
        INSERT INTO ibge_logr VALUES 
        (1, 'RUA A', 'RUA A', 'CENTRO', '12345678', 'EXACT_UNIQUE_RADICAL_CITY', 1.0, FALSE),
        (2, 'RUA B', 'RUA B', 'CENTRO', '12345679', 'EXACT_UNIQUE_RADICAL_CITY', 1.0, FALSE);
    """)

    # Purge ID 2
    purge_invalid_matches(conn, [2], table_name="ibge_logr")

    row1 = conn.execute(
        "SELECT logradouro_ajuste, match_method FROM ibge_logr WHERE id = 1"
    ).fetchone()
    row2 = conn.execute(
        "SELECT logradouro_ajuste, match_method FROM ibge_logr WHERE id = 2"
    ).fetchone()

    assert row1 == ("RUA A", "EXACT_UNIQUE_RADICAL_CITY")
    assert row2 == (None, None)
