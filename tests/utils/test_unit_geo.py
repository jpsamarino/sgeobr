"""Testes unitários para utils/geo.py."""

import duckdb

from utils.geo import find_spatial_outliers, haversine_km


def test_haversine_same_point():
    lat = -23.5505
    lon = -46.6333
    dist = haversine_km(lat, lon, lat, lon)
    assert dist == 0.0


def test_haversine_distance_meters():
    from utils.geo import haversine_distance_meters

    # Same point
    assert haversine_distance_meters(-23.5505, -46.6333, -23.5505, -46.6333) == 0.0
    # Two points ~111 meters apart (0.001 deg lat)
    d = haversine_distance_meters(-23.550, -46.633, -23.551, -46.633)
    assert 110.0 <= d <= 112.0


def test_haversine_known_distance():
    # São Paulo to Rio de Janeiro (~357 km)
    dist = haversine_km(-23.5505, -46.6333, -22.9068, -43.1729)
    assert dist is not None
    assert 350.0 <= dist <= 365.0


def test_haversine_none_handling():
    assert haversine_km(None, -46.0, -23.0, -43.0) is None
    assert haversine_km(-23.0, None, -23.0, -43.0) is None
    assert haversine_km(-23.0, -46.0, None, -43.0) is None
    assert haversine_km(-23.0, -46.0, -23.0, None) is None


def test_haversine_out_of_bounds():
    assert haversine_km(50.0, 10.0, -23.0, -46.0) is None
    assert haversine_km(-23.0, -46.0, -90.0, 0.0) is None


def test_find_spatial_outliers_mock_db():
    conn = duckdb.connect(":memory:")
    conn.execute("""
        CREATE TABLE mock_logr (
            id BIGINT,
            match_method VARCHAR,
            cep_ajuste VARCHAR,
            ref_latitude DOUBLE,
            ref_longitude DOUBLE
        );
    """)

    # Baseline CEP centroid: São Paulo (-23.5505, -46.6333)
    conn.execute("""
        INSERT INTO mock_logr VALUES 
        (1, 'EXACT_CEP_AND_RADICAL', '01001000', -23.5505, -46.6333),
        (2, 'EXACT_RADICAL_AND_NEIGHBORHOOD', '01001000', -23.5510, -46.6330);
    """)

    # Candidate matches under EXACT_UNIQUE_RADICAL_CITY:
    # Row 3: 2 km away (valid urban street) -> NOT outlier
    # Row 4: 150 km away (remote district) -> OUTLIER
    conn.execute("""
        INSERT INTO mock_logr VALUES 
        (3, 'EXACT_UNIQUE_RADICAL_CITY', '01001000', -23.5600, -46.6400),
        (4, 'EXACT_UNIQUE_RADICAL_CITY', '01001000', -22.5000, -46.6333);
    """)

    outliers = find_spatial_outliers(
        conn,
        table_name="mock_logr",
        match_method="EXACT_UNIQUE_RADICAL_CITY",
        max_distance_km=35.0,
    )
    assert outliers == [4], f"Expected only row 4 as outlier, got {outliers}"

    # Test multi-rule support with 5 km threshold
    # Row 5: EXACT_CEP_NUMERIC at 12 km -> OUTLIER
    # Row 6: EXACT_CEP_NUMERIC at 1 km -> NOT OUTLIER
    conn.execute("""
        INSERT INTO mock_logr VALUES 
        (5, 'EXACT_CEP_NUMERIC', '01001000', -23.6800, -46.6333),
        (6, 'EXACT_CEP_NUMERIC', '01001000', -23.5550, -46.6333);
    """)

    multi_outliers = find_spatial_outliers(
        conn,
        table_name="mock_logr",
        method_distance_rules=[
            ("EXACT_UNIQUE_RADICAL_CITY", 5.0),
            ("EXACT_CEP_NUMERIC", 5.0),
        ],
    )
    assert set(multi_outliers) == {4, 5}, (
        f"Expected rows 4 and 5 as outliers, got {multi_outliers}"
    )
    conn.close()
