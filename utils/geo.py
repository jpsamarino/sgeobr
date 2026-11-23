"""Geographic and spatial calculation utilities for SGeoBR.

Provides high-level, vectorized and pure-python geodetic functions (Haversine distance,
coordinate validation and spatial outlier detection) for consensus address matching.
"""

import math

import duckdb

# WGS84 Geodetic Constants
EARTH_RADIUS_KM = 6371.0088

# Plausible Geographic Bounding Box for Brazil (with generous offshore and border margins)
BRAZIL_LAT_MIN = -36.0
BRAZIL_LAT_MAX = 6.0
BRAZIL_LON_MIN = -75.0
BRAZIL_LON_MAX = -33.0


def is_valid_brazil_coordinate(lat: float | None, lon: float | None) -> bool:
    """Check if coordinates are non-null and within the plausible bounding box for Brazil."""
    if lat is None or lon is None:
        return False
    return (BRAZIL_LAT_MIN <= lat <= BRAZIL_LAT_MAX) and (
        BRAZIL_LON_MIN <= lon <= BRAZIL_LON_MAX
    )


def haversine_km(
    lat1: float | None,
    lon1: float | None,
    lat2: float | None,
    lon2: float | None,
) -> float | None:
    """Calculate the Great Circle distance between two WGS84 points in kilometers.

    Returns None if any coordinate is missing, invalid, or outside plausible bounds.
    """
    if not (
        is_valid_brazil_coordinate(lat1, lon1)
        and is_valid_brazil_coordinate(lat2, lon2)
    ):
        return None

    phi1 = math.radians(lat1)  # type: ignore[arg-type]
    phi2 = math.radians(lat2)  # type: ignore[arg-type]
    delta_phi = math.radians(lat2 - lat1)  # type: ignore[operator]
    delta_lambda = math.radians(lon2 - lon1)  # type: ignore[operator]

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(EARTH_RADIUS_KM * c, 3)


def haversine_distance_meters(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calculate the Great Circle distance between two WGS84 coordinates in meters."""
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    return 2.0 * R * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def find_spatial_outliers(
    conn: duckdb.DuckDBPyConnection,
    table_name: str = "ibge_logr",
    match_method: str | None = None,
    max_distance_km: float = 5.0,
    method_distance_rules: list[tuple[str, float]] | None = None,
) -> list[int]:
    """Identify street match IDs whose CNEFE location exceeds max_distance_km from the assigned CEP centroid.

    Prevents district collapse and cross-neighborhood homonym collisions (e.g. Beco da Alegria
    at 16 km, or Castelo de Sonhos at 655 km from Altamira sede).
    """
    rules = _resolve_distance_rules(
        match_method, max_distance_km, method_distance_rules
    )

    try:
        _create_cep_centroids_temp_table(conn, table_name)
        outlier_ids: list[int] = []

        for method, max_dist in rules:
            outlier_ids.extend(
                _find_method_outliers(conn, table_name, method, max_dist)
            )

        return list(set(outlier_ids))
    finally:
        conn.execute("DROP TABLE IF EXISTS _cep_geo_centroids;")


def _resolve_distance_rules(
    match_method: str | None,
    max_distance_km: float,
    method_distance_rules: list[tuple[str, float]] | None,
) -> list[tuple[str, float]]:
    """Determine the list of (match_method, max_distance_km) rules to evaluate."""
    if method_distance_rules is not None:
        return method_distance_rules
    if match_method is not None:
        return [(match_method, max_distance_km)]
    return [
        ("EXACT_UNIQUE_RADICAL_CITY", max_distance_km),
        ("EXACT_CEP_NUMERIC", max_distance_km),
    ]


def _create_cep_centroids_temp_table(
    conn: duckdb.DuckDBPyConnection, table_name: str
) -> None:
    """Build centroid lookup for high-confidence assigned CEPs."""
    conn.execute(f"""
        CREATE TEMP TABLE IF NOT EXISTS _cep_geo_centroids AS
        SELECT 
            cep_ajuste AS cep,
            AVG(ref_latitude) AS cep_lat,
            AVG(ref_longitude) AS cep_lon
        FROM {table_name}
        WHERE match_method IN ('EXACT_CEP_AND_RADICAL', 'EXACT_RADICAL_AND_NEIGHBORHOOD')
          AND ref_latitude IS NOT NULL
          AND ref_longitude IS NOT NULL
          AND ref_latitude BETWEEN -35 AND 6
          AND ref_longitude BETWEEN -75 AND -33
        GROUP BY cep_ajuste;
    """)


def _find_method_outliers(
    conn: duckdb.DuckDBPyConnection,
    table_name: str,
    method: str,
    max_distance_km: float,
) -> list[int]:
    """Query and filter candidate rows exceeding the distance threshold for a given match method."""
    rows = conn.execute(
        f"""
        SELECT 
            i.id,
            i.ref_latitude,
            i.ref_longitude,
            c.cep_lat,
            c.cep_lon
        FROM {table_name} i
        JOIN _cep_geo_centroids c ON i.cep_ajuste = c.cep
        WHERE i.match_method = ?
          AND i.ref_latitude IS NOT NULL
          AND c.cep_lat IS NOT NULL;
        """,
        [method],
    ).fetchall()

    outliers: list[int] = []
    for row_id, lat1, lon1, lat2, lon2 in rows:
        dist = haversine_km(lat1, lon1, lat2, lon2)
        if dist is not None and dist > max_distance_km:
            outliers.append(row_id)
    return outliers
