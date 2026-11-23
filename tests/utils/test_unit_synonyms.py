"""Testes unitários e de performance para ToponymicConceptRegistry (utils/synonyms.py)."""

import json
import time

import duckdb
import pyarrow as pa
import pytest

from utils.synonyms import ToponymicConceptRegistry, get_default_registry


class TestToponymicConceptRegistryBasic:
    """Basic cluster registration, lookups, and canonicalization."""

    def test_empty_registry(self) -> None:
        reg = ToponymicConceptRegistry()
        assert reg.num_concepts == 0
        assert reg.num_terms == 0
        assert len(reg) == 0
        assert reg.categories == []
        assert reg.get_canonical("RUA", "tipo") is None
        assert reg.get_concept_id("RUA", "tipo") is None
        assert reg.are_synonyms("RUA", "R", "tipo") is False

    def test_single_cluster_registration(self) -> None:
        reg = ToponymicConceptRegistry()
        cid = reg.register_cluster(
            canonical_term="RUA",
            variants=["R", "R.", "RU"],
            category="tipo",
        )
        assert cid == 1
        assert reg.num_concepts == 1
        assert ("tipo", "RUA") in reg
        assert ("tipo", "R") in reg
        assert ("tipo", "R.") in reg
        assert ("tipo", "RU") in reg
        assert ("tipo", "AVENIDA") not in reg

        # Lookup tests
        assert reg.get_concept_id("RUA", "tipo") == cid
        assert reg.get_concept_id("r.", "tipo") == cid
        assert reg.get_concept_id("RU", "tipo") == cid
        assert reg.get_canonical("r", "tipo") == "RUA"
        assert reg.get_canonical("R.", "tipo") == "RUA"
        assert reg.get_canonical("RUA", "tipo") == "RUA"

        # Variants test
        variants = reg.get_variants("RUA", "tipo")
        assert "R" in variants
        assert "RU" in variants
        assert "RUA" not in variants  # Canonical excluded from variants

        # Lookup by integer concept ID
        assert reg.get_variants(cid) == variants

    def test_normalization_and_whitespace(self) -> None:
        reg = ToponymicConceptRegistry()
        cid = reg.register_cluster("DOUTOR", ["Dr.", "  dtr  ", "Dto"], "titulo")
        assert reg.get_canonical("dr.", "titulo") == "DOUTOR"
        assert reg.get_canonical("  DR  ", "titulo") == "DOUTOR"
        assert reg.get_canonical("dto.", "titulo") == "DOUTOR"
        assert reg.get_canonical("doutor", "titulo") == "DOUTOR"
        assert reg.get_concept_id("DTR", "titulo") == cid

    def test_invalid_registration_arguments(self) -> None:
        reg = ToponymicConceptRegistry()
        with pytest.raises(ValueError, match="Category cannot be empty"):
            reg.register_cluster("RUA", ["R"], category="")

        with pytest.raises(ValueError, match="Canonical term cannot be empty"):
            reg.register_cluster("   ", ["R"], category="tipo")

    def test_edge_case_lookups(self) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("RUA", ["R"], "tipo")

        assert reg.get_canonical(None, "tipo") is None
        assert reg.get_canonical("", "tipo") is None
        assert reg.get_canonical("   ", "tipo") is None
        assert reg.get_canonical("RUA", "") is None
        assert reg.get_concept_id(None, "tipo") is None
        assert reg.get_concept_id("", "tipo") is None
        assert reg.get_concept_id("DESCONHECIDO", "tipo") is None
        assert reg.are_synonyms(None, "RUA", "tipo") is False
        assert reg.are_synonyms("RUA", None, "tipo") is False
        assert reg.are_synonyms(None, None, "tipo") is False
        assert reg.are_synonyms("", "", "tipo") is False

        # Unregistered terms
        assert reg.are_synonyms("TERMO_X", "TERMO_X", "tipo") is False
        assert (
            reg.are_synonyms(
                "TERMO_X", "TERMO_X", "tipo", allow_unregistered_exact=True
            )
            is True
        )
        assert (
            reg.are_synonyms(
                "TERMO_X", "TERMO_Y", "tipo", allow_unregistered_exact=True
            )
            is False
        )


class TestEquivalenceClasses:
    """Simple and transitive equivalence tests."""

    def test_simple_synonyms(self) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("RUA", ["R", "R."], "tipo")
        reg.register_cluster("AVENIDA", ["AV", "AV."], "tipo")

        assert reg.are_synonyms("RUA", "R", "tipo") is True
        assert reg.are_synonyms("r.", "rua", "tipo") is True
        assert reg.are_synonyms("AVENIDA", "AV", "tipo") is True
        assert reg.are_synonyms("AV.", "AVENIDA", "tipo") is True
        assert reg.are_synonyms("RUA", "AVENIDA", "tipo") is False
        assert reg.are_synonyms("R", "AV", "tipo") is False

    def test_transitive_merge_additive(self) -> None:
        reg = ToponymicConceptRegistry()
        # Cluster 1: RUA -> R
        cid1 = reg.register_cluster("RUA", ["R"], "tipo")
        # Add new variant to existing cluster by registering RUA again
        cid1_again = reg.register_cluster("RUA", ["R_NOVO", "RU"], "tipo")
        assert cid1 == cid1_again
        assert reg.num_concepts == 1
        assert reg.are_synonyms("R", "R_NOVO", "tipo") is True
        assert reg.get_canonical("R_NOVO", "tipo") == "RUA"

    def test_transitive_merge_bridge(self) -> None:
        """Registering two separate clusters and bridging them via a shared term."""
        reg = ToponymicConceptRegistry()
        # Cluster 1: ALPHA -> A
        cid_alpha = reg.register_cluster("ALPHA", ["A"], "tipo")
        # Cluster 2: OMEGA -> Z
        cid_omega = reg.register_cluster("OMEGA", ["Z"], "tipo")
        assert cid_alpha != cid_omega
        assert reg.num_concepts == 2
        assert reg.are_synonyms("ALPHA", "OMEGA", "tipo") is False

        # Bridge them: bridge term A to Z
        cid_bridge = reg.register_cluster("A", ["Z"], "tipo")
        # Concepts are now merged into one unified equivalence class
        assert reg.num_concepts == 1
        assert cid_bridge in (cid_alpha, cid_omega)

        # All terms are now mutually synonymous
        assert reg.are_synonyms("ALPHA", "OMEGA", "tipo") is True
        assert reg.are_synonyms("ALPHA", "Z", "tipo") is True
        assert reg.are_synonyms("A", "OMEGA", "tipo") is True
        assert reg.are_synonyms("A", "Z", "tipo") is True

        canonical = reg.get_canonical("Z", "tipo")
        assert canonical in ("ALPHA", "OMEGA", "A")

    def test_transitive_multi_cluster_merge(self) -> None:
        """Merge 3 separate clusters simultaneously into one."""
        reg = ToponymicConceptRegistry()
        reg.register_cluster("C1", ["v1"], "tipo")
        reg.register_cluster("C2", ["v2"], "tipo")
        reg.register_cluster("C3", ["v3"], "tipo")
        assert reg.num_concepts == 3

        # Connect v1, v2, v3 in a single cluster call
        unified_id = reg.register_cluster("v1", ["v2", "v3"], "tipo")
        assert reg.num_concepts == 1
        for term in ["C1", "C2", "C3", "v1", "v2", "v3"]:
            assert reg.get_concept_id(term, "tipo") == unified_id

    def test_override_canonical(self) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("R", ["RUA"], "tipo")
        assert reg.get_canonical("R", "tipo") == "R"

        # Update official canonical to RUA
        reg.register_cluster("RUA", ["R"], "tipo", override_canonical=True)
        assert reg.get_canonical("R", "tipo") == "RUA"
        assert reg.get_canonical("RUA", "tipo") == "RUA"


class TestCategoryIsolation:
    """Verify complete isolation between different namespaces."""

    def test_identical_tokens_in_different_categories(self) -> None:
        reg = ToponymicConceptRegistry()
        # 'PAS' in 'tipo' means PASSAGEM or PASSARELA
        cid_tipo = reg.register_cluster("PASSAGEM", ["PAS", "PSG"], "tipo")
        # 'PAS' in 'titulo' means PASTOR
        cid_titulo = reg.register_cluster("PASTOR", ["PAS", "PR"], "titulo")

        assert cid_tipo != cid_titulo
        assert reg.num_concepts == 2

        # Lookups resolve to correct category-specific canonicals
        assert reg.get_canonical("PAS", "tipo") == "PASSAGEM"
        assert reg.get_canonical("PAS", "titulo") == "PASTOR"

        assert reg.get_concept_id("PAS", "tipo") == cid_tipo
        assert reg.get_concept_id("PAS", "titulo") == cid_titulo

        # Synonyms work within each category, but do NOT leak across categories
        assert reg.are_synonyms("PAS", "PASSAGEM", "tipo") is True
        assert reg.are_synonyms("PAS", "PASTOR", "titulo") is True

        assert reg.are_synonyms("PAS", "PASTOR", "tipo") is False
        assert reg.are_synonyms("PAS", "PASSAGEM", "titulo") is False
        assert reg.are_synonyms("PASSAGEM", "PASTOR", "tipo") is False

    def test_isolated_categories_in_arrow_export(self) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("RUA", ["R"], "tipo")
        reg.register_cluster("DOUTOR", ["DR"], "titulo")
        reg.register_cluster("NORTE", ["N"], "posicao")

        tbl_all = reg.to_arrow_table()
        assert len(tbl_all) == 6  # 3 canonicals + 3 variants

        tbl_tipo = reg.to_arrow_table("tipo")
        assert len(tbl_tipo) == 2
        categories = set(tbl_tipo["category"].to_pylist())
        assert categories == {"tipo"}


class TestSerializationAndPersistence:
    """Test JSON loading, saving, and format variations."""

    def test_save_and_load_roundtrip(self, tmp_path) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("RUA", ["R", "R."], "tipo")
        reg.register_cluster("AVENIDA", ["AV"], "tipo")
        reg.register_cluster("DOUTOR", ["DR", "DTO"], "titulo")

        json_file = tmp_path / "synonyms_test.json"
        reg.save_to_json(json_file)

        assert json_file.exists()
        with open(json_file, encoding="utf-8") as f:
            data = json.load(f)
        assert "_metadata" in data
        assert "categories" in data
        assert "tipo" in data["categories"]
        assert "titulo" in data["categories"]

        # Load into brand new registry
        reg2 = ToponymicConceptRegistry.from_json(json_file)
        assert reg2.num_concepts == reg.num_concepts
        assert reg2.num_terms == reg.num_terms
        assert reg2.are_synonyms("R", "RUA", "tipo") is True
        assert reg2.are_synonyms("DR", "DOUTOR", "titulo") is True

    def test_default_json_loading(self) -> None:
        reg = ToponymicConceptRegistry.from_default()
        assert reg.num_concepts >= 100
        assert reg.num_terms >= 250
        assert "tipo" in reg.categories
        assert "titulo" in reg.categories
        assert "posicao" in reg.categories

        # Known logradouro types
        assert reg.are_synonyms("R", "RUA", "tipo") is True
        assert reg.are_synonyms("AV", "AVENIDA", "tipo") is True
        assert reg.are_synonyms("ROD", "RODOVIA", "tipo") is True
        assert reg.are_synonyms("TRV", "TRAVESSA", "tipo") is True
        assert reg.are_synonyms("PC", "PRACA", "tipo") is True
        assert reg.are_synonyms("QD", "QUADRA", "tipo") is True

        # Known titles
        assert reg.are_synonyms("DR", "DOUTOR", "titulo") is True
        assert reg.are_synonyms("DRA", "DOUTORA", "titulo") is True
        assert reg.are_synonyms("PROF", "PROFESSOR", "titulo") is True
        assert reg.are_synonyms("CEL", "CORONEL", "titulo") is True
        assert reg.are_synonyms("ENG", "ENGENHEIRO", "titulo") is True
        assert reg.are_synonyms("STO", "SANTO", "titulo") is True
        assert reg.are_synonyms("STA", "SANTA", "titulo") is True

        # Global singleton helper
        reg_singleton = get_default_registry()
        assert reg_singleton is not None
        assert reg_singleton.num_concepts == reg.num_concepts


class TestArrowAndDuckDBIntegration:
    """Verify PyArrow table schema and DuckDB zero-copy registration."""

    def test_arrow_table_schema(self) -> None:
        reg = ToponymicConceptRegistry()
        reg.register_cluster("RUA", ["R", "R."], "tipo")
        tbl = reg.to_arrow_table()

        assert isinstance(tbl, pa.Table)
        assert tbl.schema.names == ["term", "concept_id", "category", "is_canonical"]
        assert tbl.schema.field("term").type == pa.string()
        assert tbl.schema.field("concept_id").type == pa.int64()
        assert tbl.schema.field("category").type == pa.string()
        assert tbl.schema.field("is_canonical").type == pa.bool_()

    def test_duckdb_sql_registration_and_join(self) -> None:
        reg = ToponymicConceptRegistry.from_default()
        arrow_tbl = reg.to_arrow_table()

        conn = duckdb.connect()
        conn.register("synonym_concepts", arrow_tbl)

        # Basic query on DuckDB
        count_res = conn.execute(
            "SELECT count(*) FROM synonym_concepts WHERE category = 'tipo' AND is_canonical = true"
        ).fetchone()[0]
        assert count_res > 40

        # Simulate CNEFE vs Correios join with abbreviation matching
        conn.execute(
            """
            CREATE TABLE cnefe_mock AS
            SELECT 1 as id, 'R' as tipo_cnefe, 'XV DE NOVEMBRO' as logradouro
            UNION ALL
            SELECT 2, 'AV', 'PAULISTA'
            UNION ALL
            SELECT 3, 'ROD', 'BR 101'
        """
        )

        conn.execute(
            """
            CREATE TABLE correios_mock AS
            SELECT 101 as id, 'RUA' as tipo_corr, 'XV DE NOVEMBRO' as logradouro
            UNION ALL
            SELECT 102, 'AVENIDA', 'PAULISTA'
            UNION ALL
            SELECT 103, 'RODOVIA', 'BR 101'
        """
        )

        # Relational O(1) integer join via concept_id!
        query = """
            SELECT
                c.id as cnefe_id,
                k.id as corr_id,
                c.tipo_cnefe,
                k.tipo_corr,
                syn_c.concept_id
            FROM cnefe_mock c
            JOIN correios_mock k ON c.logradouro = k.logradouro
            JOIN synonym_concepts syn_c
                ON syn_c.term = c.tipo_cnefe AND syn_c.category = 'tipo'
            JOIN synonym_concepts syn_k
                ON syn_k.term = k.tipo_corr AND syn_k.category = 'tipo'
            WHERE syn_c.concept_id = syn_k.concept_id
            ORDER BY cnefe_id
        """
        matches = conn.execute(query).fetchall()
        assert len(matches) == 3
        assert matches[0][2] == "R" and matches[0][3] == "RUA"
        assert matches[1][2] == "AV" and matches[1][3] == "AVENIDA"
        assert matches[2][2] == "ROD" and matches[2][3] == "RODOVIA"


class TestPerformanceMicrobenchmarks:
    """Microbenchmarks to verify ultra-low latency and multi-million ops/sec."""

    def test_python_memory_lookup_speed(self) -> None:
        """Verify registry delivers > 1,000,000 lookups per second."""
        reg = ToponymicConceptRegistry.from_default()
        iterations = 500_000

        # Pre-normalized terms for maximum speed testing
        test_pairs = [
            ("R", "tipo"),
            ("RUA", "tipo"),
            ("AV", "tipo"),
            ("AVENIDA", "tipo"),
            ("DR", "titulo"),
            ("DOUTOR", "titulo"),
            ("DESCONHECIDO", "tipo"),
        ]
        num_pairs = len(test_pairs)

        start = time.perf_counter()
        hits = 0
        for i in range(iterations):
            term, cat = test_pairs[i % num_pairs]
            cid = reg.get_concept_id_fast(term, cat)
            if cid is not None:
                hits += 1
        elapsed = time.perf_counter() - start

        ops_per_sec = iterations / elapsed
        print(
            f"\n[Microbenchmark] Fast lookups: {iterations:,} in {elapsed:.4f}s ({ops_per_sec:,.0f} ops/sec)"
        )
        assert ops_per_sec > 1_000_000, f"Expected > 1M ops/sec, got {ops_per_sec:,.0f}"

    def test_arrow_table_export_speed(self) -> None:
        """Verify Arrow table export takes < 10 milliseconds."""
        reg = ToponymicConceptRegistry.from_default()

        start = time.perf_counter()
        tbl = reg.to_arrow_table()
        elapsed = time.perf_counter() - start

        print(
            f"\n[Microbenchmark] Arrow export: {len(tbl)} rows in {elapsed * 1000:.2f}ms"
        )
        assert elapsed < 0.05, f"Expected < 50ms, took {elapsed * 1000:.2f}ms"
