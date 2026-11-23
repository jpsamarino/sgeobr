"""Sincronizador dos índices USearch com as novas chaves query_id do SGeoBR."""

import shutil
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

from usearch.index import Index


def sync_usearch_keys():
    t0 = time.time()
    print("=" * 70)
    print("  SINCRONIZAÇÃO DE CHAVES USEARCH (QUERY_ID) COM SGEODATABASE")
    print("=" * 70)

    orig_db = r"D:\projetos\SD-External-Data\Scripts-Scraping\Get-Lat-Long\ibge_cnefe_v2\data\sgeobr.db"
    new_db = r"D:\projetos\sgeobr\data\sgeobr.db"
    old_usearch_dir = Path(
        r"D:\projetos\SD-External-Data\Scripts-Scraping\Get-Lat-Long\ibge_cnefe_v2\data\usearch_v2"
    )
    new_usearch_dir = Path(r"D:\projetos\sgeobr\data\usearch_v2")

    new_usearch_dir.mkdir(parents=True, exist_ok=True)

    print("1. Carregando mapeamento de ruas legadas (query_id -> street_normalized)...")
    con_orig = sqlite3.connect(orig_db)
    old_map = {}
    for qid, st in con_orig.execute(
        "SELECT query_id, street_normalized FROM street_query WHERE city_code IS NOT NULL"
    ):
        old_map[qid] = st
    con_orig.close()
    print(f"   Carregadas {len(old_map):,} ruas legadas.")

    print(
        "2. Carregando mapeamento de novas ruas SGeoBR (city_code, street_normalized -> new_query_id)..."
    )
    con_new = sqlite3.connect(new_db)
    new_city_maps = defaultdict(dict)
    for qid, ccode, st in con_new.execute(
        "SELECT query_id, city_code, street_normalized FROM street_query WHERE city_code IS NOT NULL"
    ):
        new_city_maps[ccode][st] = qid
    con_new.close()
    print(f"   Carregadas vias para {len(new_city_maps):,} municípios.")

    files = sorted(old_usearch_dir.glob("*.usearch"))
    print(f"3. Sincronizando {len(files):,} arquivos de índice .usearch...")

    total_cities = 0
    total_vectors = 0
    t_start = time.time()

    for idx, f in enumerate(files, 1):
        city_code = f.stem
        if city_code == "brazil":
            continue

        city_new_map = new_city_maps.get(city_code)
        if not city_new_map:
            continue

        try:
            old_idx = Index(path=f, view=True)
            if len(old_idx) == 0:
                continue

            keys = list(old_idx.keys)
            new_keys = []
            vecs = []

            for k in keys:
                st = old_map.get(k)
                if st and st in city_new_map:
                    new_keys.append(city_new_map[st])
                    vecs.append(old_idx[k])
            del old_idx

            if new_keys:
                new_idx = Index(ndim=768, metric="cos")
                for k, v in zip(new_keys, vecs):
                    new_idx.add(int(k), v)

                temp_file = new_usearch_dir / f"{f.stem}.tmp"
                new_idx.save(str(temp_file))
                del new_idx

                target_file = new_usearch_dir / f.name
                shutil.move(str(temp_file), str(target_file))
                total_vectors += len(new_keys)

            total_cities += 1
        except Exception as e:
            print(f"   [ERRO] Falha no município {city_code}: {e}")

        if idx % 500 == 0 or idx == len(files):
            rate = idx / (time.time() - t_start)
            print(
                f"   Progresso: {idx:,}/{len(files):,} municípios ({idx / len(files) * 100:.1f}%) — {total_vectors:,} vetores — {rate:.1f} cidades/s"
            )

    elapsed = time.time() - t0
    print("=" * 70)
    print("Sincronização concluída com sucesso!")
    print(f"Total de municípios processados: {total_cities:,}")
    print(f"Total de vetores sincronizados: {total_vectors:,}")
    print(f"Tempo total: {elapsed:.2f}s ({total_cities / elapsed:.1f} cidades/s)")
    print("=" * 70)


if __name__ == "__main__":
    sync_usearch_keys()
