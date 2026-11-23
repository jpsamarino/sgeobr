"""Runner de Benchmark Comparativo: Base Original da Lib vs. Nova Base SGeoBR.

Executa a validação oficial sobre os 4.000 endereços de referência do Google (google_ref_lat_long.json)
SEM modificar nenhuma linha da biblioteca ibge_cnefe_v2:
1. Execução 1: Utiliza a base SQLite e índices USearch originais da lib (ibge_cnefe_v2/data/)
2. Execução 2: Aponta para a nova base SQLite e índices USearch do repositório SGeoBR (data/)
3. Gera relatório comparativo tabular e métricas consolidadas (Acurácia, Distância média/mediana, <=100m, QPS).
"""

# pyright: reportMissingImports=false
import argparse
import math
import sys
import time
from pathlib import Path
from typing import Any

# Adiciona o diretório da lib ao sys.path para importações
LIB_DIR = Path(
    r"D:\projetos\SD-External-Data\Scripts-Scraping\Get-Lat-Long\ibge_cnefe_v2"
)
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import application.ibge_geocoder as geocoder_module  # noqa: E402
from application.ibge_geocoder import IBGEGeocoder  # noqa: E402
from domain.models import AddressRequest  # noqa: E402

# Paths de dados
DATA_PATH = LIB_DIR / "benchmarks" / "google_ref_lat_long.json"

ORIG_SGEODB = "D:/projetos/SD-External-Data/Scripts-Scraping/Get-Lat-Long/ibge_cnefe_v2/data/sgeobr.db"
ORIG_USEARCH = "D:/projetos/SD-External-Data/Scripts-Scraping/Get-Lat-Long/ibge_cnefe_v2/data/usearch_v2"

NEW_SGEODB = "D:/projetos/sgeobr/data/sgeobr.db"
NEW_USEARCH = "D:/projetos/sgeobr/data/usearch_v2"


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula a distância geodésica em metros pelo algoritmo Haversine."""
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * R * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def text_similarity_score(s1: str, s2: str) -> float:
    """Jaccard token similarity entre duas strings."""
    t1 = set(s1.upper().split())
    t2 = set(s2.upper().split())
    if not t1 or not t2:
        return 0.0
    return len(t1 & t2) / len(t1 | t2)


def _parse_number(val) -> int:
    if val is None:
        return 0
    if isinstance(val, int):
        return val
    s = str(val).strip()
    if s.upper() in ("S/N", "SN", ""):
        return 0
    try:
        return int(float(s))
    except (ValueError, TypeError):
        return 0


def load_records(path: Path, limit: int | None = 4000) -> list[dict]:
    import json

    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)
    if limit is not None:
        records = records[:limit]
    return records


def build_addresses(records: list[dict]) -> list[tuple[int, AddressRequest]]:
    addresses: list[tuple[int, AddressRequest]] = []
    for i, rec in enumerate(records):
        place = rec.get("place") or {}
        addr = AddressRequest(
            street=place.get("street", ""),
            street_number=_parse_number(place.get("street_number")),
            neighborhood=place.get("neighborhood", ""),
            city=place.get("city", ""),
            state=place.get("state", ""),
            zip_code=place.get("zip_code"),
        )
        addresses.append((i, addr))
    return addresses


def run_single_benchmark(
    name: str,
    sgeodb_path: str,
    usearch_dir: str,
    records: list[dict],
    addresses: list[tuple[int, AddressRequest]],
    batch_size: int = 1000,
    internal_batch_size: int = 32,
) -> tuple[dict[str, Any], list[Any]]:
    print("\n" + "=" * 70)
    print(f"  EXECUTANDO BENCHMARK: {name}")
    print(f"  SGEODB_PATH: {sgeodb_path}")
    print(f"  USEARCH_DIR: {usearch_dir}")
    print("=" * 70)

    # Configuração dinâmica sem alterar código da biblioteca
    geocoder_module.SGEODB_PATH = sgeodb_path
    geocoder_module.USEARCH_DIR = usearch_dir

    coder = IBGEGeocoder(verbose=False)
    # Limpa cache LRU de instâncias anteriores
    coder.get_city_info.cache_clear()
    coder.is_multi_street_cep.cache_clear()
    coder._get_vector_city_index.cache_clear()

    total = len(addresses)
    results = [None] * total
    start_time = time.perf_counter()

    for i in range(0, total, batch_size):
        chunk = addresses[i : i + batch_size]
        chunk_addrs = [a for _, a in chunk]
        chunk_idxs = [idx for idx, _ in chunk]
        t_chunk = time.perf_counter()

        ibge_res = coder.get_geo_info_batch(chunk_addrs, batch_size=internal_batch_size)
        elapsed_chunk = time.perf_counter() - t_chunk

        for idx, res in zip(chunk_idxs, ibge_res):
            results[idx] = res

        qps_chunk = len(chunk) / elapsed_chunk if elapsed_chunk > 0 else 0
        print(
            f"  Progresso: {min(i + batch_size, total)}/{total} | QPS chunk: {qps_chunk:.1f}"
        )

    total_elapsed = time.perf_counter() - start_time
    coder.close()

    # Estatísticas
    has_ibge = 0
    no_ibge = 0
    distances: list[float] = []
    street_sims: list[float] = []
    neighborhood_sims: list[float] = []
    zip_code_sims: list[float] = []

    for rec, ibge in zip(records, results):
        if ibge is None or (ibge.lat == 0.0 and ibge.long == 0.0):
            no_ibge += 1
            continue

        try:
            google_lat = float(rec["latitude"])
            google_lon = float(rec["longitude"])
        except (ValueError, TypeError):
            no_ibge += 1
            continue

        if not google_lat or not google_lon:
            no_ibge += 1
            continue

        has_ibge += 1
        dist = haversine(google_lat, google_lon, ibge.lat, ibge.long)
        distances.append(dist)

        street_sims.append(
            text_similarity_score(
                ibge.street_name or "", rec.get("place", {}).get("street", "")
            )
        )
        neighborhood_sims.append(
            text_similarity_score(
                ibge.neighborhood or "", rec.get("place", {}).get("neighborhood", "")
            )
        )
        zip_code_sims.append(
            text_similarity_score(
                ibge.zip_code or "", rec.get("place", {}).get("zip_code", "")
            )
        )

    within_100m = sum(1 for d in distances if d <= 100.0)
    within_1km = sum(1 for d in distances if d <= 1000.0)

    stats = {
        "name": name,
        "total": total,
        "has_ibge": has_ibge,
        "coverage_pct": (has_ibge / total * 100.0) if total > 0 else 0,
        "no_ibge": no_ibge,
        "elapsed": total_elapsed,
        "qps": total / total_elapsed if total_elapsed > 0 else 0,
        "ms_per_query": (total_elapsed / total * 1000.0) if total > 0 else 0,
        "mean_dist": (sum(distances) / len(distances)) if distances else 0,
        "median_dist": (sorted(distances)[len(distances) // 2]) if distances else 0,
        "max_dist": max(distances) if distances else 0,
        "within_100m": within_100m,
        "pct_100m": (within_100m / has_ibge * 100.0) if has_ibge > 0 else 0,
        "within_1km": within_1km,
        "pct_1km": (within_1km / has_ibge * 100.0) if has_ibge > 0 else 0,
        "avg_street_sim": (sum(street_sims) / len(street_sims)) if street_sims else 0,
        "avg_neigh_sim": (sum(neighborhood_sims) / len(neighborhood_sims))
        if neighborhood_sims
        else 0,
        "avg_zip_sim": (sum(zip_code_sims) / len(zip_code_sims))
        if zip_code_sims
        else 0,
    }

    print(f"\n[Resultado {name}]")
    print(
        f"  Cobertura (Got Result):  {stats['has_ibge']}/{total} ({stats['coverage_pct']:.1f}%)"
    )
    print(f"  Distância Média:         {stats['mean_dist']:.1f} m")
    print(f"  Distância Mediana:       {stats['median_dist']:.1f} m")
    print(
        f"  Acurácia <= 100m:        {stats['within_100m']} ({stats['pct_100m']:.1f}%)"
    )
    print(f"  Acurácia <= 1km:         {stats['within_1km']} ({stats['pct_1km']:.1f}%)")
    print(f"  Similaridade Logradouro: {stats['avg_street_sim']:.3f}")
    print(f"  Similaridade Bairro:     {stats['avg_neigh_sim']:.3f}")
    print(f"  Similaridade CEP:        {stats['avg_zip_sim']:.3f}")
    print(
        f"  Desempenho:              {stats['qps']:.1f} QPS ({stats['ms_per_query']:.2f} ms/query) em {stats['elapsed']:.2f}s"
    )

    return stats, results


def print_comparison_table(stats_orig: dict, stats_new: dict) -> None:
    print("\n" + "=" * 80)
    print("           RELATÓRIO COMPARATIVO OFICIAL: ORIGINAL VS. SGeoBR")
    print("=" * 80)
    print(
        f"{'Métrica':<32} | {'Original (Lib)':<20} | {'Novo (SGeoBR)':<20} | {'Diferença':<12}"
    )
    print("-" * 80)

    rows = [
        (
            "Total de Registros",
            f"{stats_orig['total']:,}",
            f"{stats_new['total']:,}",
            "-",
        ),
        (
            "Cobertura IBGE (Got Result)",
            f"{stats_orig['has_ibge']} ({stats_orig['coverage_pct']:.1f}%)",
            f"{stats_new['has_ibge']} ({stats_new['coverage_pct']:.1f}%)",
            f"{stats_new['coverage_pct'] - stats_orig['coverage_pct']:+.1f}%",
        ),
        (
            "Distância Média Erro",
            f"{stats_orig['mean_dist']:.1f} m",
            f"{stats_new['mean_dist']:.1f} m",
            f"{stats_new['mean_dist'] - stats_orig['mean_dist']:+.1f} m",
        ),
        (
            "Distância Mediana Erro",
            f"{stats_orig['median_dist']:.1f} m",
            f"{stats_new['median_dist']:.1f} m",
            f"{stats_new['median_dist'] - stats_orig['median_dist']:+.1f} m",
        ),
        (
            "Precisão Alta (<= 100m)",
            f"{stats_orig['within_100m']} ({stats_orig['pct_100m']:.1f}%)",
            f"{stats_new['within_100m']} ({stats_new['pct_100m']:.1f}%)",
            f"{stats_new['pct_100m'] - stats_orig['pct_100m']:+.1f}%",
        ),
        (
            "Precisão Média (<= 1km)",
            f"{stats_orig['within_1km']} ({stats_orig['pct_1km']:.1f}%)",
            f"{stats_new['within_1km']} ({stats_new['pct_1km']:.1f}%)",
            f"{stats_new['pct_1km'] - stats_orig['pct_1km']:+.1f}%",
        ),
        (
            "Similaridade de Logradouro",
            f"{stats_orig['avg_street_sim']:.3f}",
            f"{stats_new['avg_street_sim']:.3f}",
            f"{stats_new['avg_street_sim'] - stats_orig['avg_street_sim']:+.3f}",
        ),
        (
            "Similaridade de Bairro",
            f"{stats_orig['avg_neigh_sim']:.3f}",
            f"{stats_new['avg_neigh_sim']:.3f}",
            f"{stats_new['avg_neigh_sim'] - stats_orig['avg_neigh_sim']:+.3f}",
        ),
        (
            "Similaridade de CEP",
            f"{stats_orig['avg_zip_sim']:.3f}",
            f"{stats_new['avg_zip_sim']:.3f}",
            f"{stats_new['avg_zip_sim'] - stats_orig['avg_zip_sim']:+.3f}",
        ),
        (
            "Throughput (QPS)",
            f"{stats_orig['qps']:.1f} req/s",
            f"{stats_new['qps']:.1f} req/s",
            f"{stats_new['qps'] - stats_orig['qps']:+.1f} req/s",
        ),
        (
            "Latência Média por Consulta",
            f"{stats_orig['ms_per_query']:.2f} ms",
            f"{stats_new['ms_per_query']:.2f} ms",
            f"{stats_new['ms_per_query'] - stats_orig['ms_per_query']:+.2f} ms",
        ),
    ]

    for label, v_orig, v_new, diff in rows:
        print(f"{label:<32} | {v_orig:<20} | {v_new:<20} | {diff:<12}")
    print("=" * 80)


def main():
    parser = argparse.ArgumentParser(
        description="Executa o benchmark comparativo sem alterar a lib."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=4000,
        help="Quantidade de amostras para o benchmark (default: 4000)",
    )
    parser.add_argument(
        "--batch-size", type=int, default=1000, help="Batch size de impressão"
    )
    args = parser.parse_args()

    print(f"Carregando {args.limit} registros de referência do Google...")
    records = load_records(DATA_PATH, limit=args.limit)
    addresses = build_addresses(records)

    # 1. Execução na Base Original
    stats_orig, results_orig = run_single_benchmark(
        "Base Original (ibge_cnefe_v2)",
        sgeodb_path=ORIG_SGEODB,
        usearch_dir=ORIG_USEARCH,
        records=records,
        addresses=addresses,
        batch_size=args.batch_size,
    )

    # 2. Execução na Base Nova SGeoBR
    stats_new, results_new = run_single_benchmark(
        "Nova Base (SGeoBR)",
        sgeodb_path=NEW_SGEODB,
        usearch_dir=NEW_USEARCH,
        records=records,
        addresses=addresses,
        batch_size=args.batch_size,
    )

    # 3. Relatório Comparativo Final
    print_comparison_table(stats_orig, stats_new)

    # 4. Auditoria Detalhada dos Casos Divergentes de Cobertura
    orig_only = []
    new_only = []

    def _is_valid(r):
        return r is not None and not (r.lat == 0.0 and r.long == 0.0)

    for i in range(len(records)):
        o = results_orig[i]
        n = results_new[i]
        rec = records[i]
        place = rec.get("place") or {}
        raw_lat = rec.get("latitude")
        raw_lon = rec.get("longitude")
        try:
            g_lat = float(raw_lat) if raw_lat is not None else None
            g_lon = float(raw_lon) if raw_lon is not None else None
        except (ValueError, TypeError):
            g_lat = None
            g_lon = None

        is_o = _is_valid(o)
        is_n = _is_valid(n)

        if is_o and not is_n and o is not None:
            dist_o = (
                haversine(g_lat, g_lon, o.lat, o.long)
                if (g_lat is not None and g_lon is not None and o.lat and o.long)
                else None
            )
            orig_only.append((i, place, dist_o, o))
        elif is_n and not is_o and n is not None:
            dist_n = (
                haversine(g_lat, g_lon, n.lat, n.long)
                if (g_lat is not None and g_lon is not None and n.lat and n.long)
                else None
            )
            new_only.append((i, place, dist_n, n))

    print("\n" + "=" * 80)
    print(
        f"  CASOS ONDE A BASE ORIGINAL ACHOU, MAS A NOVA BASE RETORNOU NONE ({len(orig_only)} casos)"
    )
    print("=" * 80)
    for idx, place, dist, o in orig_only:
        p_str = f"{place.get('street')}, {place.get('street_number')} - {place.get('neighborhood')}, {place.get('city')}/{place.get('state')} (CEP {place.get('zip_code')})"
        d_str = f"{dist:.1f} m" if dist is not None else "N/A"
        print(f"[{idx}] Consulta: {p_str}")
        print(
            f"     Orig achou: '{o.street_name}' (Bairro: '{o.neighborhood}', CEP: '{o.zip_code}') -> Dist Google: {d_str}"
        )
        print("     Novo achou: None")
        print("-" * 80)

    print("\n" + "=" * 80)
    print(
        f"  CASOS ONDE A NOVA BASE ACHOU, MAS A ORIGINAL RETORNOU NONE ({len(new_only)} casos)"
    )
    print("=" * 80)
    for idx, place, dist, n in new_only:
        p_str = f"{place.get('street')}, {place.get('street_number')} - {place.get('neighborhood')}, {place.get('city')}/{place.get('state')} (CEP {place.get('zip_code')})"
        d_str = f"{dist:.1f} m" if dist is not None else "N/A"
        print(f"[{idx}] Consulta: {p_str}")
        print(
            f"     Novo achou: '{n.street_name}' (Bairro: '{n.neighborhood}', CEP: '{n.zip_code}') -> Dist Google: {d_str}"
        )
        print("     Orig achou: None")
        print("-" * 80)


if __name__ == "__main__":
    main()
