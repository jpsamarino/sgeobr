"""Testes Unitários Puros: Pipeline 5N - Normalização e Harmonização de Vias do DF.

Valida a lógica em memória de normalização de siglas do Distrito Federal,
colapso de letras soltas e supressão de prefixos de condomínio.
"""

import importlib

p5n = importlib.import_module("pipelines.5n_process_ibge_logr")
normalize_df_street = p5n.normalize_df_street


def test_normalize_df_street_expands_abbreviations():
    """Valida a expansão padronizada de siglas toponímicas do DF (QD, Q, CJ, BL, AE, CL)."""
    res_qd = normalize_df_street("QD 10", row_id=1)
    assert res_qd.id == 1
    assert res_qd.rad_norm_df == "QUADRA 10"
    assert res_qd.rad_sem_cond == ""

    res_cj = normalize_df_street("CJ 5", row_id=2)
    assert res_cj.rad_norm_df == "CONJUNTO 5"

    res_bl = normalize_df_street("BL 3", row_id=3)
    assert res_bl.rad_norm_df == "BLOCO 3"

    res_ae = normalize_df_street("AE 2", row_id=4)
    assert res_ae.rad_norm_df == "AREA ESPECIAL 2"

    res_cl = normalize_df_street("CL 15", row_id=5)
    assert res_cl.rad_norm_df == "COMERCIO LOCAL 15"


def test_normalize_df_street_collapses_digit_and_letter():
    """Valida o colapso de letras soltas pós-números (ex: '10 A' -> '10A')."""
    res = normalize_df_street("QD 10 A", row_id=10)
    assert res.rad_norm_df == "QUADRA 10A"

    res_cj = normalize_df_street("CONJUNTO 3 B", row_id=11)
    assert res_cj.rad_norm_df == "CONJUNTO 3B"


def test_normalize_df_street_suppresses_condominium_prefix():
    """Valida a extração do radical limpo sem o prefixo de condomínio."""
    res_cond = normalize_df_street("COND SOLAR DA SERRA QUADRA 10", row_id=20)
    assert res_cond.rad_norm_df == "COND SOLAR DA SERRA QUADRA 10"
    assert res_cond.rad_sem_cond == "QUADRA 10"

    res_sh = normalize_df_street("SETOR HABITACIONAL JARDIM BOTANICO RUA 3", row_id=21)
    assert res_sh.rad_sem_cond == "RUA 3"

    res_conj = normalize_df_street("CONDOMINIO ALTO DA BOA VISTA CONJUNTO 5", row_id=22)
    assert res_conj.rad_sem_cond == "CONJUNTO 5"


def test_normalize_df_street_empty_or_no_condo():
    """Valida comportamento para strings vazias ou vias sem prefixo de condomínio."""
    res_empty = normalize_df_street("", row_id=0)
    assert res_empty.rad_norm_df == ""
    assert res_empty.rad_sem_cond == ""

    res_normal = normalize_df_street("RUA DAS FLORES", row_id=30)
    assert res_normal.rad_norm_df == "RUA DAS FLORES"
    assert res_normal.rad_sem_cond == ""
