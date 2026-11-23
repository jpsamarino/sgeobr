"""Pipeline 16: Construção dos Índices de Busca Vetorial USearch (HNSW Embeddings).

Gera índices vetoriais HNSW compactos (.usearch) com métrica de cosseno para:
1. Cada um dos 5.570 municípios brasileiros (busca contextual por cidade)
2. Âmbito nacional unificado (brazil.usearch) para busca global

Utiliza embeddings pré-calculados do banco base e gera embeddings faltantes via
modelo sentence-transformers/paraphrase-xlm-r-multilingual-v1.
"""

import argparse
import base64
import gc
import os
import pickle
import sqlite3
import time
from pathlib import Path

import numpy as np
from usearch.index import Index as usearch_Index

from utils.config import DATA_DIR

SQLITE_PATH = DATA_DIR / "sgeobr.db"
USEARCH_DIR = DATA_DIR / "usearch_v2"
BASE_EMBEDDINGS_DB = Path(
    r"D:\projetos\SD-External-Data\Scripts-Scraping\Get-Lat-Long\get_geo_info_new\geo_location_providers\ibge_cnefe\db_ibge_cnefe_std.db"
)
LOCAL_MODEL_PATH = Path(
    r"D:\projetos\SD-External-Data\Scripts-Scraping\Get-Lat-Long\ibge_cnefe_v2\data\model_paraphrase_xlmr"
)
MODEL_NAME = "sentence-transformers/paraphrase-xlm-r-multilingual-v1"
EMBEDDING_DIM = 768
METRIC = "cos"


def decode_embedding(b64_str: str) -> np.ndarray | None:
    """Decodifica embedding serializado em base64/pickle."""
    try:
        emb_bytes = base64.b64decode(b64_str)
        emb = pickle.loads(emb_bytes)
        arr = np.array(emb, dtype=np.float32)
        if len(arr) == EMBEDDING_DIM:
            return arr
        return None
    except Exception:
        return None


def get_model():
    """Carrega o modelo de SentenceTransformers (local se disponível, ou via Hugging Face Hub)."""
    from sentence_transformers import SentenceTransformer

    if LOCAL_MODEL_PATH.exists():
        print(
            f"  -> Carregando modelo SentenceTransformers local de {LOCAL_MODEL_PATH}..."
        )
        model = SentenceTransformer(str(LOCAL_MODEL_PATH))
    else:
        print(f"  -> Carregando modelo SentenceTransformers: {MODEL_NAME}...")
        model = SentenceTransformer(MODEL_NAME)
    model.max_seq_length = 128
    return model


def get_cities_in_street_query(con: sqlite3.Connection) -> list[str]:
    """Retorna lista de códigos de municípios presentes na tabela street_query."""
    rows = con.execute("""
        SELECT DISTINCT city_code
        FROM street_query
        WHERE city_code IS NOT NULL
        ORDER BY city_code;
    """).fetchall()
    return [str(r[0]) for r in rows]


def bulk_get_embeddings_by_city(
    con_old: sqlite3.Connection, city_code: str
) -> dict[str, np.ndarray]:
    """Busca embeddings em lote do banco base para uma cidade específica."""
    query = """
        SELECT UPPER(logr) AS street_norm, embedding_logr_b64
        FROM ibge_logr
        WHERE logr IS NOT NULL AND logr != ''
          AND embedding_logr_b64 IS NOT NULL
          AND cod_municipio = ?
        GROUP BY logr;
    """
    try:
        rows = con_old.execute(query, (city_code,)).fetchall()
        result: dict[str, np.ndarray] = {}
        for st, b64 in rows:
            emb = decode_embedding(b64)
            if emb is not None:
                result[st] = emb
        return result
    except Exception as e:
        print(f"  [AVISO] Erro ao buscar embeddings base para cidade {city_code}: {e}")
        return {}


def generate_embeddings_batch(
    model, street_names: list[str], batch_size: int = 128
) -> dict[str, np.ndarray]:
    """Gera embeddings sob demanda para logradouros ausentes no cache."""
    if not street_names:
        return {}
    embeddings = model.encode(
        street_names, show_progress_bar=False, batch_size=batch_size
    )
    embeddings = embeddings.astype(np.float32)
    return {name: embeddings[i] for i, name in enumerate(street_names)}


# -----------------------------------------------------------------------------
# 1. Migração Municipal (Índice por cidade)
# -----------------------------------------------------------------------------


def build_city_usearch_index(
    con_sge: sqlite3.Connection,
    con_old: sqlite3.Connection | None,
    city_code: str,
    output_dir: Path = USEARCH_DIR,
    model=None,
    generate_missing: bool = False,
) -> dict:
    """Cria o índice .usearch para um município específico."""
    rows = con_sge.execute(
        """
        SELECT query_id, street_normalized
        FROM street_query
        WHERE city_code = ?
        ORDER BY street_normalized;
    """,
        (city_code,),
    ).fetchall()

    if not rows:
        return {"city": city_code, "processed": 0, "skipped": True}

    embeddings_map: dict[str, np.ndarray] = {}
    if con_old:
        embeddings_map = bulk_get_embeddings_by_city(con_old, city_code)

    missing = [st for _, st in rows if st not in embeddings_map]

    if missing and generate_missing and model is not None:
        new_embs = generate_embeddings_batch(model, missing)
        embeddings_map.update(new_embs)

    keys: list[int] = []
    vectors: list[np.ndarray] = []
    for q_id, st in rows:
        if st in embeddings_map:
            keys.append(int(q_id))
            vectors.append(embeddings_map[st])

    if not keys:
        return {
            "city": city_code,
            "processed": 0,
            "invalid": len(rows),
            "skipped": True,
        }

    index = usearch_Index(ndim=EMBEDDING_DIM, metric=METRIC)
    for k, v in zip(keys, vectors):
        index.add(int(k), v)

    out_file = output_dir / f"{city_code}.usearch"
    index.save(str(out_file))

    return {
        "city": city_code,
        "processed": len(keys),
        "invalid": len(rows) - len(keys),
        "skipped": False,
        "path": str(out_file),
    }


# -----------------------------------------------------------------------------
# 2. Migração Nacional (brazil.usearch)
# -----------------------------------------------------------------------------


def build_brazil_usearch_index(
    con_sge: sqlite3.Connection,
    con_old: sqlite3.Connection | None,
    output_dir: Path = USEARCH_DIR,
    chunk_size: int = 75000,
    model=None,
    generate_missing: bool = True,
) -> dict:
    """Cria o índice nacional brazil.usearch para todas as vias sem restrição de cidade."""
    print("\n" + "=" * 70)
    print("  CONSTRUINDO ÍNDICE NACIONAL: brazil.usearch")
    print("=" * 70)
    t0 = time.time()

    total_streets = con_sge.execute("""
        SELECT COUNT(*) FROM street_query WHERE city_code IS NULL;
    """).fetchone()[0]

    print(f"Total de vias nacionais na street_query: {total_streets:,}")
    index = usearch_Index(ndim=EMBEDDING_DIM, metric=METRIC)

    total_processed = 0
    total_invalid = 0
    total_chunks = (total_streets + chunk_size - 1) // chunk_size

    for chunk_idx in range(total_chunks):
        offset = chunk_idx * chunk_size
        rows = con_sge.execute(
            """
            SELECT query_id, street_normalized
            FROM street_query
            WHERE city_code IS NULL
            ORDER BY query_id
            LIMIT ? OFFSET ?;
        """,
            (chunk_size, offset),
        ).fetchall()

        if not rows:
            continue

        street_names = [r[1] for r in rows]
        embeddings_map: dict[str, np.ndarray] = {}

        if con_old:
            # Consulta em blocos menores no banco base
            placeholders = ",".join(["?"] * len(street_names))
            try:
                base_rows = con_old.execute(
                    f"""
                    SELECT UPPER(logr), embedding_logr_b64
                    FROM ibge_logr
                    WHERE UPPER(logr) IN ({placeholders}) AND embedding_logr_b64 IS NOT NULL
                    GROUP BY UPPER(logr);
                """,
                    street_names,
                ).fetchall()
                for st, b64 in base_rows:
                    emb = decode_embedding(b64)
                    if emb is not None:
                        embeddings_map[st] = emb
            except Exception as e:
                print(
                    f"     [AVISO] Erro na consulta base do chunk {chunk_idx + 1}: {e}"
                )

        missing = [st for st in street_names if st not in embeddings_map]
        if missing and generate_missing and model is not None:
            new_embs = generate_embeddings_batch(model, missing)
            embeddings_map.update(new_embs)

        keys: list[int] = []
        vectors: list[np.ndarray] = []
        for q_id, st in rows:
            if st in embeddings_map:
                keys.append(int(q_id))
                vectors.append(embeddings_map[st])

        if keys:
            keys_np = np.array(keys, dtype=np.int64)
            vectors_np = np.array(vectors, dtype=np.float32)
            index.add(keys_np, vectors_np, threads=min(16, os.cpu_count() or 4))
            total_processed += len(keys)
            total_invalid += len(rows) - len(keys)

        pct = ((chunk_idx + 1) / total_chunks) * 100
        print(
            f"  Chunk {chunk_idx + 1}/{total_chunks} ({pct:.1f}%): +{len(keys):,} inseridos (Total: {total_processed:,})"
        )

        del embeddings_map
        del rows
        gc.collect()

    out_file = output_dir / "brazil.usearch"
    print(f"\nSalvando índice nacional em: {out_file}...")
    index.save(str(out_file))

    elapsed = time.time() - t0
    size_mb = out_file.stat().st_size / (1024**2)
    print(
        f"  [OK] brazil.usearch: {total_processed:,} vias indexadas em {elapsed:.1f}s ({size_mb:.1f} MB)!"
    )

    return {
        "processed": total_processed,
        "invalid": total_invalid,
        "path": str(out_file),
    }


# -----------------------------------------------------------------------------
# Main Runner
# -----------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Constrói índices vetoriais USearch para o SGeoBR."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--city", type=str, help="Código do município específico (ex: 3550308)"
    )
    group.add_argument(
        "--all-cities",
        action="store_true",
        help="Construir índices para todos os 5.570 municípios",
    )
    group.add_argument(
        "--brazil",
        action="store_true",
        help="Construir o índice unificado nacional (brazil.usearch)",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Construir todas as cidades E o índice nacional",
    )

    parser.add_argument(
        "--generate",
        action="store_true",
        help="Gerar embeddings faltantes com SentenceTransformers",
    )
    args = parser.parse_args()

    USEARCH_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("  PIPELINE 16: CONSTRUÇÃO DOS ÍNDICES VETORIAIS USEARCH")
    print(f"  Origem SQLite: {SQLITE_PATH}")
    print(f"  Destino:       {USEARCH_DIR}")
    print("=" * 70)

    con_sge = sqlite3.connect(SQLITE_PATH)
    con_old = (
        sqlite3.connect(BASE_EMBEDDINGS_DB) if BASE_EMBEDDINGS_DB.exists() else None
    )

    model = None
    if args.generate:
        model = get_model()

    t_total = time.time()

    if args.city:
        res = build_city_usearch_index(
            con_sge,
            con_old,
            args.city,
            USEARCH_DIR,
            model=model,
            generate_missing=args.generate,
        )
        print(f"Resultado: {res}")

    if args.all_cities or args.all:
        cities = get_cities_in_street_query(con_sge)
        print(f"Iniciando construção de {len(cities):,} índices municipais...")
        total_p = 0
        for i, code in enumerate(cities, 1):
            res = build_city_usearch_index(
                con_sge,
                con_old,
                code,
                USEARCH_DIR,
                model=model,
                generate_missing=args.generate,
            )
            total_p += res.get("processed", 0)
            if i % 500 == 0 or i == len(cities):
                print(
                    f"  Progresso: {i:,}/{len(cities):,} cidades ({i / len(cities) * 100:.1f}%) — {total_p:,} vias"
                )

    if args.brazil or args.all:
        build_brazil_usearch_index(
            con_sge, con_old, USEARCH_DIR, model=model, generate_missing=args.generate
        )

    con_sge.close()
    if con_old:
        con_old.close()

    print("\n" + "=" * 70)
    print(f"  [SUCESSO] Pipeline 16 concluído em {time.time() - t_total:.1f}s!")
    print("=" * 70)


if __name__ == "__main__":
    main()
