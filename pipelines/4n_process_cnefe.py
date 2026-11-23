"""Pipeline 4N: Processamento e Consolidação do CNEFE com Fail-Fast, INNER JOIN e Derivação Canônica.

Executa a versão 4N da consolidação predial em nível de medoide espacial e
compara minuciosamente com a tabela anterior cnefe_address_processed.
"""

import time
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import NamedTuple

import duckdb
import pyarrow as pa

from utils.config import STAGING_DB_PATH, ensure_directories
from utils.db import duckdb_session, get_row_count, table_exists
from utils.synonyms import ToponymicConceptRegistry

SQL_FILE_PATH = Path(__file__).parent / "sqls" / "4n_process_cnefe.sql"


class CanonicalDerivation(NamedTuple):
    tipo_raw: str
    titulo_raw: str
    radical_raw: str
    tipo_canonico: str
    titulo_canonico: str
    radical_canonico: str


def derive_canonical_street(
    tipo_raw: str,
    titulo_raw: str,
    radical_raw: str,
    registry: ToponymicConceptRegistry | None = None,
    canon_titles: Collection[str] | Mapping[str, str] | None = None,
) -> CanonicalDerivation:
    """Deriva tipo, título e radical canônicos a partir das colunas originais do CNEFE.

    Recupera títulos omitidos pelo IBGE embutidos no radical (ex: 'NOSSA SENHORA', 'DOUTOR'),
    respeitando termos ambíguos bloqueados e exceções geográficas (ex: 'JUIZ DE FORA').
    """
    if registry is None:
        registry = ToponymicConceptRegistry.from_default()
    titles: Collection[str] | Mapping[str, str] = (
        canon_titles
        if canon_titles is not None
        else registry.get_terms_for_category("titulo")
    )

    tipo_canon = registry.get_canonical(tipo_raw, "tipo") or tipo_raw
    titulo_canon = registry.get_canonical(titulo_raw, "titulo") or titulo_raw
    radical_clean = radical_raw

    # Se o IBGE não preencheu o título (nom_titulo_seglogr em branco),
    # verifica se o início do radical contém título canônico
    if not titulo_canon and radical_raw:
        tokens = radical_raw.split()
        # Título composto de 2 palavras (ex: NOSSA SENHORA, TENENTE CORONEL)
        if len(tokens) >= 3 and f"{tokens[0]} {tokens[1]}" in titles:
            potential_title = f"{tokens[0]} {tokens[1]}"
            if not registry.is_blocked_ambiguous(potential_title):
                titulo_canon = (
                    registry.get_canonical(potential_title, "titulo") or potential_title
                )
                radical_clean = " ".join(tokens[2:])
        # Título simples de 1 palavra (ex: DOUTOR, DR, PADRE, PROFESSOR, PREFEITO)
        elif len(tokens) >= 2 and tokens[0] in titles:
            potential_title = tokens[0]
            # Não expande termos bloqueados (ex: VERA, DEL, SD, PR, CB, COM, PE, MAR)
            if not registry.is_blocked_ambiguous(potential_title):
                # Exceção geográfica: Juiz de Fora (nome de cidade, não título isolado)
                if not (
                    potential_title == "JUIZ"
                    and len(tokens) >= 3
                    and tokens[1] == "DE"
                    and tokens[2] == "FORA"
                ):
                    titulo_canon = (
                        registry.get_canonical(potential_title, "titulo")
                        or potential_title
                    )
                    radical_clean = " ".join(tokens[1:])

    return CanonicalDerivation(
        tipo_raw=tipo_raw,
        titulo_raw=titulo_raw,
        radical_raw=radical_raw,
        tipo_canonico=tipo_canon,
        titulo_canonico=titulo_canon,
        radical_canonico=radical_clean,
    )


def prepare_canonical_lookup(conn: duckdb.DuckDBPyConnection) -> None:
    """Prepara a tabela Arrow de derivação toponímica canônica a partir das colunas originais do CNEFE."""
    print("=" * 70)
    print("  ETAPA 1: COMPILAÇÃO DO LOOKUP TOPONÍMICO CANÔNICO")
    print(
        "  Base: Colunas originais (nom_tipo_seglogr, nom_titulo_seglogr, nom_seglogr)"
    )
    print("=" * 70)
    t0 = time.time()

    registry = ToponymicConceptRegistry.from_default()
    canon_titles = registry.get_terms_for_category("titulo")

    print("1. Lendo combinações únicas de logradouros em cnefe_raw...")
    query_uniques = """
        SELECT DISTINCT 
            COALESCE(nom_tipo_seglogr, '') AS tipo_raw,
            COALESCE(nom_titulo_seglogr, '') AS titulo_raw,
            COALESCE(nom_seglogr, '') AS radical_raw
        FROM cnefe_raw
    """
    rows = conn.execute(query_uniques).fetchall()
    print(
        f"   Combinações únicas encontradas: {len(rows):,} em {time.time() - t0:.2f}s"
    )

    t1 = time.time()
    print("2. Derivando tipos, títulos e radicais canônicos via catálogo unificado...")
    derivations = [
        derive_canonical_street(r[0], r[1], r[2], registry, canon_titles) for r in rows
    ]
    count_recovered = sum(
        1 for d in derivations if not d.titulo_raw and d.titulo_canonico
    )

    # Registra no DuckDB como PyArrow Table temporária para join vetorizado direto
    tbl_arrow = pa.table(
        {
            "tipo_raw": [d.tipo_raw for d in derivations],
            "titulo_raw": [d.titulo_raw for d in derivations],
            "radical_raw": [d.radical_raw for d in derivations],
            "tipo_canonico": [d.tipo_canonico for d in derivations],
            "titulo_canonico": [d.titulo_canonico for d in derivations],
            "radical_canonico": [d.radical_canonico for d in derivations],
        }
    )
    conn.register("cnefe_canonical_derivation_lookup", tbl_arrow)
    print(
        f"   [OK] Lookup registrado: {len(rows):,} vias ({count_recovered:,} títulos recuperados) em {time.time() - t1:.2f}s"
    )


def build_cnefe_address_processed_4n(conn: duckdb.DuckDBPyConnection) -> None:
    """Executa a consolidação em nível de número predial e medoide 4N."""
    if not table_exists(conn, "cnefe_raw"):
        raise ValueError("Tabela cnefe_raw não encontrada no DuckDB.")
    if not table_exists(conn, "cities_raw"):
        raise ValueError("Tabela cities_raw não encontrada no DuckDB.")
    if not SQL_FILE_PATH.exists():
        raise FileNotFoundError(f"Arquivo SQL não encontrado em: {SQL_FILE_PATH}")

    print("\n" + "=" * 70)
    print("  ETAPA 2: CONSOLIDAÇÃO DO CNEFE (cnefe_address_processed_4n)")
    print("  Regras: Fail-Fast (sem regex), INNER JOIN cidades, partições limpas")
    print("=" * 70)

    total_raw = get_row_count(conn, "cnefe_raw")
    print(f"1. Total de domicílios brutos no cnefe_raw: {total_raw:,}")

    t0 = time.time()
    print(f"2. Executando {SQL_FILE_PATH.name}...")
    sql = SQL_FILE_PATH.read_text(encoding="utf-8")
    conn.execute(sql)
    elapsed = time.time() - t0

    total_4n = get_row_count(conn, "cnefe_address_processed_4n")
    print("   [OK] Tabela cnefe_address_processed_4n gerada com sucesso!")
    print(f"   Total de endereços consolidados: {total_4n:,}")
    print(f"   Tempo de execução da Etapa SQL: {elapsed:.2f}s")
    print("=" * 70)


def _fetch_scalar_int(conn: duckdb.DuckDBPyConnection, sql: str) -> int:
    """Retorna um valor escalar inteiro de uma consulta DuckDB de forma type-safe."""
    res = conn.execute(sql).fetchone()
    if res is not None and res[0] is not None:
        return int(res[0])
    return 0


def compare_cnefe_processed_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Compara minuciosamente a tabela anterior cnefe_address_processed vs a nova cnefe_address_processed_4n."""
    print("\n" + "=" * 70)
    print("  RELATÓRIO COMPARATIVO: cnefe_address_processed (Antiga) vs 4N (Nova)")
    print("=" * 70)

    count_old = (
        get_row_count(conn, "cnefe_address_processed")
        if table_exists(conn, "cnefe_address_processed")
        else 0
    )
    count_new = get_row_count(conn, "cnefe_address_processed_4n")

    print("1. Total de Endereços Prediais Consolidados:")
    print(f"   - Tabela Antiga: {count_old:,}")
    print(f"   - Tabela Nova (4N): {count_new:,}")
    diff_rows = count_new - count_old
    print(f"   - Diferença absoluta: {diff_rows:+,} linhas")

    # Títulos recuperados que estavam em branco no IBGE
    recovered_titles = _fetch_scalar_int(
        conn,
        """
        SELECT COUNT(*)
        FROM cnefe_address_processed_4n
        WHERE (nom_titulo_seglogr IS NULL OR nom_titulo_seglogr = '')
          AND (titulo_canonico IS NOT NULL AND titulo_canonico != '')
    """,
    )

    recovered_domicilios = _fetch_scalar_int(
        conn,
        """
        SELECT SUM(qtd_domicilios)
        FROM cnefe_address_processed_4n
        WHERE (nom_titulo_seglogr IS NULL OR nom_titulo_seglogr = '')
          AND (titulo_canonico IS NOT NULL AND titulo_canonico != '')
    """,
    )

    print("\n2. Títulos Omitidos pelo IBGE e Recuperados pelo Catálogo Canônico:")
    print(f"   - Endereços com título recuperado: {recovered_titles:,}")
    print(f"   - Domicílios beneficiados: {recovered_domicilios:,}")

    # Top títulos recuperados
    top_recovered = conn.execute("""
        SELECT titulo_canonico, COUNT(*) as cnt
        FROM cnefe_address_processed_4n
        WHERE (nom_titulo_seglogr IS NULL OR nom_titulo_seglogr = '')
          AND (titulo_canonico IS NOT NULL AND titulo_canonico != '')
        GROUP BY titulo_canonico
        ORDER BY cnt DESC
        LIMIT 10
    """).fetchall()

    print("\n   Top 10 Títulos Recuperados no CNEFE:")
    for tit, cnt in top_recovered:
        print(f"   - {tit:20}: {cnt:7,d} endereços")

    # Amostras reais de melhoria
    samples = conn.execute("""
        SELECT nom_tipo_seglogr, nom_seglogr, tipo_canonico, titulo_canonico, radical_canonico, municipio_normalizado, uf
        FROM cnefe_address_processed_4n
        WHERE (nom_titulo_seglogr IS NULL OR nom_titulo_seglogr = '')
          AND (titulo_canonico IS NOT NULL AND titulo_canonico != '')
        LIMIT 5
    """).fetchall()

    print("\n3. Exemplos Reais de Correção no CNEFE:")
    for s in samples:
        print(f"   - Antes: [{s[0]}] {s[1]} ({s[5]}/{s[6]})")
        print(f"     Depois: Tipo=[{s[2]}] | Título=[{s[3]}] | Radical=[{s[4]}]")

    # Validação de integridade do num_endereco
    null_nums = _fetch_scalar_int(
        conn,
        "SELECT COUNT(*) FROM cnefe_address_processed_4n WHERE num_endereco IS NULL",
    )
    zero_nums = _fetch_scalar_int(
        conn,
        "SELECT COUNT(*) FROM cnefe_address_processed_4n WHERE num_endereco = 0",
    )
    valid_nums = _fetch_scalar_int(
        conn,
        "SELECT COUNT(*) FROM cnefe_address_processed_4n WHERE num_endereco > 0",
    )

    print("\n4. Auditoria Numérica (Fail-Fast):")
    print(f"   - Números válidos (> 0): {valid_nums:,}")
    print(f"   - Números S/N (= 0): {zero_nums:,}")
    print(f"   - Nulos (deve ser 0): {null_nums}")

    # Validação de cidades/UFs
    null_ufs = _fetch_scalar_int(
        conn,
        "SELECT COUNT(*) FROM cnefe_address_processed_4n WHERE uf IS NULL OR uf = ''",
    )
    print(f"   - Registros com UF nula (INNER JOIN garantiu 0): {null_ufs}")
    print("=" * 70)


def run_pipeline() -> None:
    """Execução do Pipeline 4N."""
    ensure_directories()
    if not STAGING_DB_PATH.exists():
        raise FileNotFoundError(f"Banco não encontrado em {STAGING_DB_PATH}")

    with duckdb_session(STAGING_DB_PATH) as conn:
        prepare_canonical_lookup(conn)
        build_cnefe_address_processed_4n(conn)
        compare_cnefe_processed_tables(conn)


if __name__ == "__main__":
    run_pipeline()
