import importlib

from utils.db import duckdb_session, get_row_count, table_exists

p02 = importlib.import_module("pipelines.02_ingest_raw_to_duckdb")
ingest_cnefe_csv = p02.ingest_cnefe_csv
ingest_auxiliary_tables = p02.ingest_auxiliary_tables


def test_ingest_cnefe_csv_coordinate_conversion(tmp_path):
    test_db = tmp_path / "staging.duckdb"

    csv_file = tmp_path / "test_cnefe.csv"
    csv_file.write_text(
        "cod_unico_endereco;cod_uf;cod_municipio;cod_distrito;cod_subdistrito;cod_setor;num_quadra;num_face;cep;dsc_localidade;nom_tipo_seglogr;nom_titulo_seglogr;nom_seglogr;num_endereco;dsc_modificador;nom_comp_elem1;val_comp_elem1;nom_comp_elem2;val_comp_elem2;nom_comp_elem3;val_comp_elem3;nom_comp_elem4;val_comp_elem4;nom_comp_elem5;val_comp_elem5;latitude;longitude;nv_geo_coord;cod_especie;dsc_estabelecimento;cod_indicador_estab_endereco;cod_indicador_const_endereco;cod_indicador_finalidade_const;cod_tipo_especi\n"
        "1;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;100;;;;;;;;;;;;-11,925822;-61,990175;1;1;;;;;\n"
        "2;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;102;;;;;;;;;;;;-11,925822;-61,990175;2;1;;;;;\n"
        "3;11;1100015;1;1;1;1;1;76954000;CENTRO;RUA;;BRASIL;104;;;;;;;;;;;;-11,925822;-61,990175;5;1;;;;;\n",
        encoding="utf-8",
    )

    with duckdb_session(test_db) as conn:
        ingest_cnefe_csv(conn, [csv_file])
        assert table_exists(conn, "cnefe_raw")
        assert get_row_count(conn, "cnefe_raw") == 3
        row = conn.execute(
            "SELECT latitude, longitude FROM cnefe_raw LIMIT 1"
        ).fetchone()
        assert row[0] < -11.0
        assert row[1] < -61.0


def test_ingest_cnefe_csv_empty(tmp_path):
    test_db = tmp_path / "staging.duckdb"
    with duckdb_session(test_db) as conn:
        ingest_cnefe_csv(conn, [])
        assert not table_exists(conn, "cnefe_raw")


def test_ingest_auxiliary_tables(tmp_path):
    test_db = tmp_path / "staging.duckdb"
    ext_dir = tmp_path / "ext"
    ext_dir.mkdir()

    cities_csv = ext_dir / "cities_complete.csv"
    cities_csv.write_text(
        "city_code;state_code;city_name;city_normalized;ddd;is_variant\n"
        "1100015;RO;Alta Floresta D'Oeste;ALTA FLORESTA D'OESTE;69;0\n"
        "2400208;RN;Assú;ASSU;84;1\n",
        encoding="utf-8",
    )

    with duckdb_session(test_db) as conn:
        ingest_auxiliary_tables(conn, ext_dir)
        assert table_exists(conn, "cities_raw")
        assert get_row_count(conn, "cities_raw") == 2
        row = conn.execute(
            "SELECT city_code, is_variant FROM cities_raw WHERE city_code = 2400208"
        ).fetchone()
        assert row[1] == 1


def test_ingest_auxiliary_tables_fallback_and_correios(tmp_path):
    test_db = tmp_path / "staging.duckdb"
    ext_dir = tmp_path / "ext"
    ext_dir.mkdir()

    cities_csv = ext_dir / "cities_and_ddd.csv"
    cities_csv.write_text(
        "CO_MUNICIPIO;SG_UF;NO_MUNICIPIO;CO_CODIGO_NACIONAL\n"
        "1100015;RO;Alta Floresta D'Oeste;69\n",
        encoding="utf-8",
    )

    states_csv = ext_dir / "states.csv"
    states_csv.write_text("1,Rondônia,RO\n", encoding="utf-8")

    cep_dir = ext_dir / "cep_aberto"
    cep_dir.mkdir()
    cepaberto_cities = cep_dir / "cities.csv"
    cepaberto_cities.write_text("1100015,Alta Floresta D'Oeste,1\n", encoding="utf-8")
    cep_csv = cep_dir / "ro.csv"
    cep_csv.write_text(
        "76954-000,Avenida Brasil,,Centro,1100015,1\n",
        encoding="utf-8",
    )

    with duckdb_session(test_db) as conn:
        ingest_auxiliary_tables(conn, ext_dir)
        assert table_exists(conn, "cities_raw")
        assert get_row_count(conn, "cities_raw") == 1
        city_row = conn.execute(
            "SELECT city_code, is_variant FROM cities_raw"
        ).fetchone()
        assert city_row[0] == 1100015
        assert city_row[1] == 0

        assert table_exists(conn, "correios_raw")
        assert get_row_count(conn, "correios_raw") == 1
        cep_row = conn.execute(
            "SELECT cep, logradouro, municipio FROM correios_raw"
        ).fetchone()
        assert cep_row[0] == "76954000"
        assert cep_row[1] == "Avenida Brasil"
        assert cep_row[2] == "Alta Floresta D'Oeste"
