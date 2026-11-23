"""Pipeline 08: Agrupamento Espacial e Unificação de street_id.

Migrado e adaptado de 3-migrate_street_id.ipynb para rodar diretamente sobre o DuckDB.
Aplica Union-Find com distância geodésica (Haversine) e limiares por tipo de via
para unificar vias homônimas próximas e desambiguar trechos distantes, atualizando
street_id tanto em address quanto em geo_locations sem bibliotecas externas pesadas.
"""

import time
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

import duckdb

from utils.config import STAGING_DB_PATH
from utils.db import duckdb_session
from utils.geo import haversine_distance_meters

# -----------------------------------------------------------------------------
# 1. Estruturas de Dados Tipadas (NamedTuples)
# -----------------------------------------------------------------------------


class GeoPoint(NamedTuple):
    lat: float
    lon: float


class AddressInfo(NamedTuple):
    street: str
    city: int
    lat: float | None
    lon: float | None
    is_original: bool


class StreetCityKey(NamedTuple):
    city: int
    street: str


class ClusterMeta(NamedTuple):
    street: str
    city: int


class AddressRowInput(NamedTuple):
    id: int
    street_normalized: str
    city_code: int
    ref_latitude: float | None
    ref_longitude: float | None
    source_type: str


class GeoRowInput(NamedTuple):
    address_id: int
    latitude: float
    longitude: float


class ClusterRemap(NamedTuple):
    id: int
    street_id: int


@dataclass
class ClusterState:
    address_info: dict[int, AddressInfo] = field(default_factory=dict)
    address_points: dict[int, list[GeoPoint]] = field(
        default_factory=lambda: defaultdict(list)
    )
    groups: dict[StreetCityKey | tuple[int, str], list[int]] = field(
        default_factory=lambda: defaultdict(list)
    )
    clusters: dict[int, int] = field(default_factory=dict)


# -----------------------------------------------------------------------------
# 2. Algoritmo Union-Find e Distância Geodésica
# -----------------------------------------------------------------------------


def make_union_find(ids: list[int]) -> tuple[dict[int, int], dict[int, int]]:
    parent = {i: i for i in ids}
    rank = {i: 0 for i in ids}
    return parent, rank


def find(parent: dict[int, int], x: int) -> int:
    if parent[x] != x:
        parent[x] = find(parent, parent[x])
    return parent[x]


def union(parent: dict[int, int], rank: dict[int, int], x: int, y: int) -> None:
    rx, ry = find(parent, x), find(parent, y)
    if rx == ry:
        return
    if rank[rx] < rank[ry]:
        parent[rx] = ry
    else:
        parent[ry] = rx
        if rank[rx] == rank[ry]:
            rank[rx] += 1


def are_close(
    points1: Sequence[GeoPoint | tuple[float, float]],
    points2: Sequence[GeoPoint | tuple[float, float]],
    threshold: float = 50,
) -> bool:
    # Filtro rápido de caixa delimitadora (bounding box)
    deg_thresh = (threshold / 111000.0) * 1.5
    for lat1, lon1 in points1:
        for lat2, lon2 in points2:
            if abs(lat1 - lat2) > deg_thresh or abs(lon1 - lon2) > deg_thresh:
                continue
            if haversine_distance_meters(lat1, lon1, lat2, lon2) < threshold:
                return True
    return False


# -----------------------------------------------------------------------------
# 3. Limiares por Tipo de Logradouro e Resolução de Prefixos
# -----------------------------------------------------------------------------

STREET_TYPE_THRESHOLD: dict[str, float] = {
    "AVENIDA": 1500,
    "AV ": 1500,
    "RODOVIA": 5000,
    "ROD ": 5000,
    "BR": 5000,
    "MG": 5000,
    "SP ": 5000,
    "ESTRADA": 3000,
    "EST ": 3000,
    "VIA ": 3000,
    "VIADUTO": 500,
    "RUA": 600,
    "ACESSO": 100,
    "TRAVESSA": 100,
    "PRACA": 100,
    "VILA": 200,
    "SETOR": 500,
    "LINHA": 3000,
    "RAMAL": 1000,
    "CONTORNO": 2000,
    "ANEL": 3000,
    "PERIMETRAL": 2000,
    "MARGINAL": 2000,
}

DEFAULT_THRESHOLD = 600


def get_threshold(street: str) -> float:
    tokens = set(street.replace(".", " ").upper().split())
    matches = [
        val
        for k, val in STREET_TYPE_THRESHOLD.items()
        if k in tokens or k.strip() in tokens
    ]
    return max(matches) if matches else DEFAULT_THRESHOLD


STREET_PREFIXES = {"RUA", "AVENIDA", "RODOVIA", "ESTRADA"}


def strip_prefix(street: str) -> str:
    tokens = street.split()
    if tokens and tokens[0].upper() in STREET_PREFIXES:
        return " ".join(tokens[1:])
    return street


def merge_prefix_conflicts(
    state: ClusterState, clusters: dict[int, int], threshold: float = 200
) -> dict[int, int]:
    cluster_size: dict[int, int] = defaultdict(int)
    for cluster_id in clusters.values():
        cluster_size[cluster_id] += 1

    cluster_meta: dict[int, ClusterMeta] = {}
    for id_, cluster_id in clusters.items():
        if cluster_id not in cluster_meta:
            info = state.address_info[id_]
            cluster_meta[cluster_id] = ClusterMeta(
                street=info.street,
                city=info.city,
            )

    cluster_points: dict[int, list[GeoPoint]] = defaultdict(list)
    for id_, cluster_id in clusters.items():
        cluster_points[cluster_id].extend(state.address_points[id_])

    groups_no_prefix: dict[StreetCityKey, list[int]] = defaultdict(list)
    for cluster_id, meta in cluster_meta.items():
        key = StreetCityKey(meta.city, strip_prefix(meta.street))
        groups_no_prefix[key].append(cluster_id)

    remap: dict[int, int] = {}
    for key, cluster_ids in groups_no_prefix.items():
        if len(cluster_ids) == 1:
            continue

        for i in range(len(cluster_ids)):
            for j in range(i + 1, len(cluster_ids)):
                c1, c2 = cluster_ids[i], cluster_ids[j]
                prefix1 = cluster_meta[c1].street.split()[0]
                prefix2 = cluster_meta[c2].street.split()[0]
                if prefix1 == prefix2:
                    continue

                if are_close(cluster_points[c1], cluster_points[c2], threshold):
                    smaller = c1 if cluster_size[c1] <= cluster_size[c2] else c2
                    bigger = c2 if smaller == c1 else c1
                    remap[smaller] = bigger

    new_clusters = {}
    for id_, cluster_id in clusters.items():
        new_clusters[id_] = remap.get(cluster_id, cluster_id)

    return new_clusters


def build_clusters(state: ClusterState) -> dict[int, int]:
    clusters: dict[int, int] = {}
    for (city, street), ids in state.groups.items():
        parent, rank = make_union_find(ids)
        distance_threshold = get_threshold(street)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                id1, id2 = ids[i], ids[j]
                if are_close(
                    state.address_points[id1],
                    state.address_points[id2],
                    distance_threshold,
                ):
                    union(parent, rank, id1, id2)

        for id_ in ids:
            clusters[id_] = find(parent, id_)

    return clusters


# -----------------------------------------------------------------------------
# 4. Carregamento dos Dados por Município
# -----------------------------------------------------------------------------


def load_data(cur: duckdb.DuckDBPyConnection, city_code: int) -> ClusterState:
    state = ClusterState()

    addr_rows = cur.execute(
        """
    SELECT DISTINCT id, street_normalized, city_code, ref_latitude, ref_longitude, source_type
    FROM address
    WHERE city_code = ?
      AND street_normalized IN (
          SELECT street_normalized
          FROM address
          WHERE city_code = ?
          GROUP BY street_normalized
          HAVING COUNT(*) > 1 AND COUNT(DISTINCT id) > 1
      )
    ORDER BY street_normalized, ref_latitude
    """,
        [city_code, city_code],
    ).fetchall()

    for r in [AddressRowInput(*row) for row in addr_rows]:
        if r.id in state.address_info and state.address_info[r.id].is_original:
            continue
        state.address_info[r.id] = AddressInfo(
            street=r.street_normalized,
            city=r.city_code,
            lat=r.ref_latitude,
            lon=r.ref_longitude,
            is_original=(r.source_type != "A"),
        )

    if not state.address_info:
        return state

    geo_rows = cur.execute(
        """
    SELECT address_id, latitude, longitude
    FROM geo_locations
    WHERE address_id IN (
        SELECT id FROM address
        WHERE city_code = ?
          AND street_normalized IN (
              SELECT street_normalized
              FROM address
              WHERE city_code = ?
              GROUP BY street_normalized
              HAVING COUNT(*) > 1 AND COUNT(DISTINCT id) > 1
          )
    )
    ORDER BY address_id
    """,
        [city_code, city_code],
    ).fetchall()

    for g in [GeoRowInput(*row) for row in geo_rows]:
        if g.latitude is not None and g.longitude is not None:
            state.address_points[g.address_id].append(GeoPoint(g.latitude, g.longitude))

    for id_, info in state.address_info.items():
        if (
            id_ not in state.address_points
            and info.lat is not None
            and info.lon is not None
        ):
            state.address_points[id_] = [GeoPoint(info.lat, info.lon)]

    for id_, info in state.address_info.items():
        state.groups[StreetCityKey(info.city, info.street)].append(id_)

    return state


def migrate_street_id(conn: duckdb.DuckDBPyConnection) -> int:
    """Executa o agrupamento de logradouros homônimos e atualiza street_id em address e geo_locations."""
    print("=" * 70)
    print("  PIPELINE 08: AGRUPAMENTO ESPACIAL E UNIFICAÇÃO DE street_id")
    print("  Algoritmo: Union-Find + Haversine (100% nativo DuckDB sem PyArrow)")
    print("=" * 70)
    t0 = time.time()

    # Garante índices locais no DuckDB para consultas instantâneas
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_address_city_code ON address(city_code);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_geo_address_id ON geo_locations(address_id);"
    )

    cur = conn.cursor()
    city_codes = [
        r[0]
        for r in cur.execute(
            "SELECT DISTINCT city_code FROM address ORDER BY city_code"
        ).fetchall()
    ]
    print(f"Total de municípios a analisar: {len(city_codes):,}")

    all_remaps: list[ClusterRemap] = []
    cities_clustered = 0

    for i, city_code in enumerate(city_codes, 1):
        state = load_data(cur, city_code)
        if not state.address_info:
            continue

        clusters = build_clusters(state)
        clusters = merge_prefix_conflicts(state, clusters)

        for id_, cluster_id in clusters.items():
            if id_ != cluster_id:
                all_remaps.append(ClusterRemap(id_, cluster_id))

        cities_clustered += 1
        if i % 500 == 0 or i == len(city_codes):
            pct = (i / len(city_codes)) * 100
            print(
                f"Progresso: {i:,}/{len(city_codes):,} municípios ({pct:.1f}%)"
                f" - {len(all_remaps):,} vias remapeadas até agora..."
            )

    print(
        f"\nAgrupamento concluído em {time.time() - t0:.1f}s! Municípios com"
        f" conflitos: {cities_clustered:,}"
    )
    print(f"Total de remapeamentos necessários: {len(all_remaps):,}")

    if all_remaps:
        print(
            "Gravando atualização em address e geo_locations via tabela"
            " temporária DuckDB..."
        )
        t_up = time.time()
        conn.execute("DROP TABLE IF EXISTS _cluster_remap;")
        conn.execute("CREATE TEMP TABLE _cluster_remap(id BIGINT, street_id BIGINT);")

        app = conn.appender("_cluster_remap")
        app.append_rows(all_remaps)
        app.flush()

        conn.execute("""
        UPDATE address
        SET street_id = r.street_id
        FROM _cluster_remap r
        WHERE address.id = r.id;
        """)

        conn.execute("""
        UPDATE geo_locations
        SET street_id = r.street_id
        FROM _cluster_remap r
        WHERE geo_locations.address_id = r.id;
        """)

        conn.execute("DROP TABLE _cluster_remap;")
        print(f"Atualização gravada com sucesso em {time.time() - t_up:.2f}s!")

    elapsed = time.time() - t0
    print(f"\n[OK] Pipeline 08 concluído com sucesso em {elapsed:.1f}s!")
    return len(all_remaps)


def main() -> None:
    print(f"Conectando ao DuckDB: {STAGING_DB_PATH}")
    with duckdb_session(STAGING_DB_PATH) as conn:
        migrate_street_id(conn)


if __name__ == "__main__":
    main()
