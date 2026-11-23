"""Pipeline 15: Construção dos Índices de Busca Textual Tantivy (Rust Engine).

Gera os 4 índices de busca textual e autocomplete tolerante a erros de digitação (n-gramas 2-4)
na pasta data/tantivy:
1. city_index: Autocomplete rápido de municípios
2. neighborhood_index: Autocomplete de bairros por município
3. city_street_index: Busca de logradouros por município
4. street_index: Busca de logradouros em âmbito nacional
"""

import argparse
import shutil
import sqlite3
import time
from pathlib import Path

import tantivy
from tantivy import TextAnalyzerBuilder, Tokenizer

from utils.config import DATA_DIR

SQLITE_PATH = DATA_DIR / "sgeobr.db"
TANTIVY_DIR = DATA_DIR / "tantivy"


def get_ngram_analyzer() -> tantivy.TextAnalyzer:
    """Configura o tokenizer n-gram(2, 4) com prefix_only=False para tolerância a erros."""
    ngram_tokenizer = Tokenizer.ngram(2, 4, prefix_only=False)
    return TextAnalyzerBuilder(ngram_tokenizer).build()


# -----------------------------------------------------------------------------
# 1. Índice de Cidades (city_index)
# -----------------------------------------------------------------------------


def build_city_index(
    sqlite_path: Path = SQLITE_PATH, tantivy_dir: Path = TANTIVY_DIR
) -> int:
    index_path = tantivy_dir / "city_index"
    print("\n" + "=" * 70)
    print("  [1/4] CONSTRUINDO city_index...")
    print(f"  Destino: {index_path}")
    print("=" * 70)
    t0 = time.time()

    schema_builder = tantivy.SchemaBuilder()
    schema_builder.add_unsigned_field("city_code", stored=True)
    schema_builder.add_text_field("city_search", stored=False, tokenizer_name="ngram")
    schema_builder.add_text_field("city_name", stored=True, tokenizer_name="raw")
    schema_builder.add_text_field("state_code", stored=True, tokenizer_name="raw")
    schema_builder.add_float_field("ref_latitude", stored=True)
    schema_builder.add_float_field("ref_longitude", stored=True)
    schema = schema_builder.build()

    if index_path.exists():
        shutil.rmtree(index_path)

    index_path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(schema, path=str(index_path))
    index.register_tokenizer("ngram", get_ngram_analyzer())

    conn = sqlite3.connect(sqlite_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT state_code, city_code, city_name, city_normalized, ref_latitude, ref_longitude 
        FROM cities
        ORDER BY city_code;
    """)

    writer = index.writer()
    count = 0
    for state_code, city_code, city_name, city_norm, lat, lon in cursor.fetchall():
        doc = tantivy.Document()
        doc.add_unsigned("city_code", int(city_code))
        doc.add_text("city_search", city_norm or "")
        doc.add_text("city_name", city_name or "")
        doc.add_text("state_code", state_code or "")
        doc.add_float("ref_latitude", float(lat or 0.0))
        doc.add_float("ref_longitude", float(lon or 0.0))
        writer.add_document(doc)
        count += 1

    writer.commit()
    conn.close()

    elapsed = time.time() - t0
    print(f"  [OK] city_index: {count:,} municípios indexados em {elapsed:.2f}s!")
    return count


# -----------------------------------------------------------------------------
# 2. Índice de Bairros (neighborhood_index)
# -----------------------------------------------------------------------------


def build_neighborhood_index(
    sqlite_path: Path = SQLITE_PATH, tantivy_dir: Path = TANTIVY_DIR
) -> int:
    index_path = tantivy_dir / "neighborhood_index"
    print("\n" + "=" * 70)
    print("  [2/4] CONSTRUINDO neighborhood_index...")
    print(f"  Destino: {index_path}")
    print("=" * 70)
    t0 = time.time()

    schema_builder = tantivy.SchemaBuilder()
    schema_builder.add_text_field("neighborhood_code", stored=True)
    schema_builder.add_integer_field("city_code", stored=True, indexed=True, fast=True)
    schema_builder.add_text_field(
        "neighborhood_search", stored=False, tokenizer_name="ngram"
    )
    schema_builder.add_text_field(
        "neighborhood_name", stored=True, tokenizer_name="raw"
    )
    schema_builder.add_float_field("ref_latitude", stored=True)
    schema_builder.add_float_field("ref_longitude", stored=True)
    schema = schema_builder.build()

    if index_path.exists():
        shutil.rmtree(index_path)

    index_path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(schema, path=str(index_path))
    index.register_tokenizer("ngram", get_ngram_analyzer())

    conn = sqlite3.connect(sqlite_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT neighborhood_name, neighborhood_normalized, city_code, ref_latitude, ref_longitude
        FROM neighborhood
        WHERE neighborhood_normalized NOT IN ('0', '00', '000', '0000', '00000', '000000', '0000000')
          AND neighborhood_normalized GLOB '*[a-zA-Z]*'
          AND LENGTH(neighborhood_normalized) > 2
        ORDER BY city_code, neighborhood_normalized;
    """)

    writer = index.writer()
    count = 0
    for name, norm, city_code, lat, lon in cursor.fetchall():
        code = f"{city_code}_{norm[:20]}"
        doc = tantivy.Document()
        doc.add_text("neighborhood_code", code)
        doc.add_integer("city_code", int(city_code))
        doc.add_text("neighborhood_search", norm or "")
        doc.add_text("neighborhood_name", name or "")
        doc.add_float("ref_latitude", float(lat or 0.0))
        doc.add_float("ref_longitude", float(lon or 0.0))
        writer.add_document(doc)
        count += 1

    writer.commit()
    conn.close()

    elapsed = time.time() - t0
    print(f"  [OK] neighborhood_index: {count:,} bairros indexados em {elapsed:.2f}s!")
    return count


# -----------------------------------------------------------------------------
# 3. Índice de Ruas por Município (city_street_index)
# -----------------------------------------------------------------------------


def build_city_street_index(
    sqlite_path: Path = SQLITE_PATH, tantivy_dir: Path = TANTIVY_DIR
) -> int:
    index_path = tantivy_dir / "city_street_index"
    print("\n" + "=" * 70)
    print("  [3/4] CONSTRUINDO city_street_index...")
    print(f"  Destino: {index_path}")
    print("=" * 70)
    t0 = time.time()

    schema_builder = tantivy.SchemaBuilder()
    schema_builder.add_integer_field("query_id", stored=True, indexed=False)
    schema_builder.add_integer_field("city_code", stored=True, indexed=True, fast=True)
    schema_builder.add_text_field("street_search", stored=False, tokenizer_name="ngram")
    schema_builder.add_text_field("street_name", stored=True, tokenizer_name="raw")
    schema = schema_builder.build()

    if index_path.exists():
        shutil.rmtree(index_path)

    index_path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(schema, path=str(index_path))
    index.register_tokenizer("ngram", get_ngram_analyzer())
    writer = index.writer(heap_size=1_500_000_000)

    conn = sqlite3.connect(sqlite_path)
    print("  -> Carregando mapa de street_id -> street_name a partir de address...")
    rows_names = conn.execute("""
        SELECT street_id, MAX(street_name) AS street_name
        FROM address
        GROUP BY street_id
        ORDER BY street_id;
    """).fetchall()
    names_dict = {row[0]: row[1] for row in rows_names}
    print(f"     Carregados {len(names_dict):,} nomes de vias.")

    print("  -> Consultando street_query por município...")
    rows = conn.execute("""
        SELECT query_id, street_normalized, city_code, street_ids
        FROM street_query
        WHERE street_normalized NOT IN ('0','00','000','0000','00000','000000','0000000')
          AND city_code IS NOT NULL
          AND LENGTH(street_normalized) > 2
        ORDER BY city_code;
    """).fetchall()
    conn.close()

    total = len(rows)
    print(f"  -> Inserindo {total:,} registros no índice Tantivy...")

    t_ins = time.time()
    for i, (query_id, street_norm, city_code, street_ids) in enumerate(rows):
        first_id = int(street_ids.split(",")[0]) if street_ids else None
        st_name = names_dict.get(first_id, street_norm)

        doc = tantivy.Document()
        doc.add_integer("query_id", int(query_id))
        doc.add_integer("city_code", int(city_code))
        doc.add_text("street_search", street_norm)
        doc.add_text("street_name", st_name or "")
        writer.add_document(doc)

        if (i + 1) % 500_000 == 0 or (i + 1) == total:
            el = time.time() - t_ins
            rate = (i + 1) / el
            print(
                f"     Progresso: {i + 1:,}/{total:,} ({((i + 1) / total) * 100:.1f}%) — {rate:,.0f} docs/s"
            )

    print("  -> Commitando e mesclando segmentos no disco...")
    writer.commit()
    writer.wait_merging_threads()

    elapsed = time.time() - t0
    print(
        f"  [OK] city_street_index: {total:,} vias indexadas em {elapsed:.1f}s ({total / elapsed:,.0f} docs/s)!"
    )
    return total


# -----------------------------------------------------------------------------
# 4. Índice de Ruas Nacional (street_index)
# -----------------------------------------------------------------------------


def build_street_index(
    sqlite_path: Path = SQLITE_PATH, tantivy_dir: Path = TANTIVY_DIR
) -> int:
    index_path = tantivy_dir / "street_index"
    print("\n" + "=" * 70)
    print("  [4/4] CONSTRUINDO street_index (Nacional)...")
    print(f"  Destino: {index_path}")
    print("=" * 70)
    t0 = time.time()

    schema_builder = tantivy.SchemaBuilder()
    schema_builder.add_text_field("query_id", stored=True)
    schema_builder.add_text_field("street_search", stored=False, tokenizer_name="ngram")
    schema_builder.add_text_field("street_name", stored=True, tokenizer_name="raw")
    schema = schema_builder.build()

    if index_path.exists():
        shutil.rmtree(index_path)

    index_path.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(schema, path=str(index_path))
    index.register_tokenizer("ngram", get_ngram_analyzer())
    writer = index.writer(heap_size=1_500_000_000)

    conn = sqlite3.connect(sqlite_path)
    print("  -> Carregando nomes preferenciais de vias a partir de address...")
    rows_names = conn.execute("""
        WITH ranked_streets AS (
            SELECT 
                street_normalized,
                street_name,
                source_type,
                ROW_NUMBER() OVER (
                    PARTITION BY street_normalized 
                    ORDER BY source_type ASC
                ) as rn
            FROM address
        )
        SELECT street_normalized, street_name
        FROM ranked_streets
        WHERE rn = 1
        ORDER BY street_normalized;
    """).fetchall()
    names_dict = {norm: name for norm, name in rows_names}
    print(f"     Carregados {len(names_dict):,} nomes preferenciais.")

    print("  -> Consultando vias únicas de street_query (âmbito nacional)...")
    rows = conn.execute("""
        SELECT query_id, street_normalized
        FROM street_query
        WHERE street_normalized NOT IN ('0','00','000','0000','00000','000000','0000000')
          AND city_code IS NULL
          AND LENGTH(street_normalized) > 2
        ORDER BY street_normalized;
    """).fetchall()
    conn.close()

    total = len(rows)
    print(f"  -> Inserindo {total:,} vias nacionais no índice Tantivy...")

    t_ins = time.time()
    for i, (query_id, street_norm) in enumerate(rows):
        st_name = names_dict.get(street_norm, street_norm)

        doc = tantivy.Document()
        doc.add_text("query_id", str(query_id))
        doc.add_text("street_search", street_norm)
        doc.add_text("street_name", st_name or "")
        writer.add_document(doc)

        if (i + 1) % 500_000 == 0 or (i + 1) == total:
            el = time.time() - t_ins
            rate = (i + 1) / el
            print(
                f"     Progresso: {i + 1:,}/{total:,} ({((i + 1) / total) * 100:.1f}%) — {rate:,.0f} docs/s"
            )

    print("  -> Commitando e mesclando segmentos no disco...")
    writer.commit()
    writer.wait_merging_threads()

    elapsed = time.time() - t0
    print(
        f"  [OK] street_index: {total:,} vias indexadas em {elapsed:.1f}s ({total / elapsed:,.0f} docs/s)!"
    )
    return total


# -----------------------------------------------------------------------------
# Main Runner
# -----------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Constrói os índices de busca textual Tantivy."
    )
    parser.add_argument(
        "--index",
        choices=["city", "neighborhood", "city_street", "street", "all"],
        default="all",
        help="Qual índice construir (default: all)",
    )
    args = parser.parse_args()

    t_total = time.time()
    print("=" * 70)
    print("  PIPELINE 15: CONSTRUÇÃO DOS ÍNDICES DE BUSCA TEXTUAL TANTIVY")
    print(f"  Origem SQLite: {SQLITE_PATH}")
    print(f"  Diretório Tantivy: {TANTIVY_DIR}")
    print("=" * 70)

    if not SQLITE_PATH.exists():
        raise FileNotFoundError(
            f"Banco SQLite não encontrado em {SQLITE_PATH}. Execute o Pipeline 14 primeiro."
        )

    TANTIVY_DIR.mkdir(parents=True, exist_ok=True)

    if args.index in ("city", "all"):
        build_city_index()

    if args.index in ("neighborhood", "all"):
        build_neighborhood_index()

    if args.index in ("city_street", "all"):
        build_city_street_index()

    if args.index in ("street", "all"):
        build_street_index()

    print("\n" + "=" * 70)
    print(f"  [SUCESSO] Pipeline 15 concluído em {time.time() - t_total:.1f}s!")
    print(f"  Todos os índices gerados com sucesso em {TANTIVY_DIR}")
    print("=" * 70)


if __name__ == "__main__":
    main()
