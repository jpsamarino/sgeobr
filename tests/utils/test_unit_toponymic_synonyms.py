"""Comprehensive validation suite for utils/toponymic_synonyms.json."""

import json
from pathlib import Path

import pytest

from utils.synonyms import ToponymicConceptRegistry

SYNONYMS_JSON_PATH = (
    Path(__file__).resolve().parents[2] / "utils" / "toponymic_synonyms.json"
)


@pytest.fixture(scope="module")
def synonyms_data() -> dict:
    assert SYNONYMS_JSON_PATH.exists(), f"File not found: {SYNONYMS_JSON_PATH}"
    with open(SYNONYMS_JSON_PATH, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def registry() -> ToponymicConceptRegistry:
    return ToponymicConceptRegistry.from_json(SYNONYMS_JSON_PATH)


class TestToponymicSynonymsStructure:
    """Validate structure and top-level sections of the declarative catalog."""

    def test_json_structure_and_metadata(self, synonyms_data: dict) -> None:
        assert isinstance(synonyms_data, dict)
        assert "_metadata" in synonyms_data
        assert "tipo" in synonyms_data
        assert "sigla_df" in synonyms_data
        assert "termos_ambiguos_bloqueados" in synonyms_data

    def test_ascii_uppercase_and_no_accents(self, synonyms_data: dict) -> None:
        """Every canonical term and variant must be strictly uppercase ASCII without accents."""
        for cat in ["tipo", "sigla_df", "titulo", "posicao"]:
            if cat not in synonyms_data:
                continue
            for canonical, variants in synonyms_data[cat].items():
                assert canonical.isascii(), (
                    f"Canonical term {canonical} has non-ASCII characters"
                )
                assert canonical == canonical.upper(), (
                    f"Canonical term {canonical} is not uppercase"
                )
                for v in variants:
                    clean_v = v.replace(".", "").replace(" ", "")
                    assert clean_v.isascii(), (
                        f"Variant {v} in {canonical} has non-ASCII characters"
                    )
                    assert clean_v == clean_v.upper(), (
                        f"Variant {v} in {canonical} is not uppercase"
                    )


class TestCategoryTipo:
    """Validate all required logradouro types and their standard abbreviations."""

    @pytest.mark.parametrize(
        ("canonical", "required_variants"),
        [
            ("RUA", ["R", "R.", "RUA", "RUAS"]),
            ("AVENIDA", ["AV", "AV.", "AVENIDA", "AVENIDAS"]),
            ("TRAVESSA", ["TR", "TR.", "TV", "TV.", "TRAVESSA", "TRAVESSAS"]),
            ("ALAMEDA", ["AL", "AL.", "ALAMEDA", "ALAMEDAS"]),
            ("RODOVIA", ["ROD", "ROD.", "RODOVIA", "RODOVIAS"]),
            ("ESTRADA", ["ESTR", "ESTR.", "ESTRADA", "ESTRADAS"]),
            ("QUADRA", ["QD", "QD.", "QUADRA", "QUADRAS"]),
            ("CONJUNTO", ["CJ", "CJ.", "CONJ", "CONJ.", "CONJUNTO", "CONJUNTOS"]),
            ("BLOCO", ["BL", "BL.", "BLOCO", "BLOCOS"]),
            ("AREA ESPECIAL", ["AE", "AE.", "AREA ESPECIAL"]),
            ("PRACA", ["PC", "PC.", "PRACA", "PRACAS"]),
            ("VIADUTO", ["VD", "VD.", "VIADUTO"]),
            ("PASSARELA", ["PAS", "PASSARELA"]),
            ("BECO", ["BC", "BC.", "BECO"]),
            ("LOTEAMENTO", ["LOT", "LOTEAMENTO"]),
            ("CONDOMINIO", ["COND", "COND.", "CONDOMINIO", "CONDOMINIOS"]),
        ],
    )
    def test_required_tipo_clusters(
        self, synonyms_data: dict, canonical: str, required_variants: list[str]
    ) -> None:
        tipo_dict = synonyms_data["tipo"]
        assert canonical in tipo_dict, f"Missing required canonical type: {canonical}"
        registered_variants = set(tipo_dict[canonical])
        for req in required_variants:
            assert req in registered_variants, f"Missing variant {req} in {canonical}"


class TestCategorySiglaDF:
    """Validate all required Brasília / DF planned acronyms and expansions."""

    @pytest.mark.parametrize(
        ("canonical", "required_variants"),
        [
            ("QR", ["QUADRA RESIDENCIAL", "QR", "QD RESIDENCIAL", "Q RESIDENCIAL"]),
            ("QC", ["QUADRA COMERCIAL", "QC", "QD COMERCIAL", "Q COMERCIAL"]),
            ("CL", ["COMERCIO LOCAL", "CL", "QUADRA COMERCIO LOCAL"]),
            ("SQS", ["SUPERQUADRA SUL", "SQS"]),
            ("SQN", ["SUPERQUADRA NORTE", "SQN"]),
            ("CLS", ["COMERCIO LOCAL SUL", "CLS"]),
            ("CLN", ["COMERCIO LOCAL NORTE", "CLN"]),
            ("SHIS", ["SETOR DE HABITACOES INDIVIDUAIS SUL", "SHIS"]),
            ("SHIN", ["SETOR DE HABITACOES INDIVIDUAIS NORTE", "SHIN"]),
            ("SMHN", ["SETOR MEDICO HOSPITALAR NORTE", "SMHN"]),
            ("SMHS", ["SETOR MEDICO HOSPITALAR SUL", "SMHS"]),
            ("SRTVS", ["SETOR DE RADIO E TELEVISAO SUL", "SRTVS"]),
            ("SRTVN", ["SETOR DE RADIO E TELEVISAO NORTE", "SRTVN"]),
            ("SAUS", ["SETOR DE AUTARQUIAS SUL", "SAUS"]),
            ("SAUN", ["SETOR DE AUTARQUIAS NORTE", "SAUN"]),
        ],
    )
    def test_required_df_clusters(
        self, synonyms_data: dict, canonical: str, required_variants: list[str]
    ) -> None:
        df_dict = synonyms_data["sigla_df"]
        assert canonical in df_dict, (
            f"Missing required canonical DF acronym: {canonical}"
        )
        registered_variants = set(df_dict[canonical])
        for req in required_variants:
            assert req in registered_variants, f"Missing variant {req} in {canonical}"


class TestBlockedAmbiguousTerms:
    """Verify negative guardrails: ambiguous tokens must be explicitly blocked."""

    @pytest.mark.parametrize(
        "token",
        [
            "ST",
            "P",
            "EST",
            "PQ",
            "PE",
            "MAR",
            "SEN",
            "D",
            "MAL",
            "COL",
            "VL",
            "RES",
            "JD",
            "CH",
            "MOD",
            "TR",
        ],
    )
    def test_ambiguous_tokens_cataloged(self, synonyms_data: dict, token: str) -> None:
        blocked = synonyms_data["termos_ambiguos_bloqueados"]
        assert token in blocked, (
            f"Ambiguous token '{token}' not found in termos_ambiguos_bloqueados"
        )
        entry = blocked[token]
        assert "potenciais" in entry
        assert "motivo_tecnico" in entry
        assert len(entry["potenciais"]) >= 2
        assert len(entry["motivo_tecnico"]) >= 20

    def test_negative_guardrail_no_blind_equivalences(
        self, synonyms_data: dict
    ) -> None:
        """Ambiguous tokens MUST NOT be registered as blind variants in 'tipo'."""
        tipo_dict = synonyms_data["tipo"]

        # 'EST' is ambiguous (ESTRADA vs ESTACAO vs ESTADUAL) -> forbidden under ESTRADA
        assert "EST" not in tipo_dict.get("ESTRADA", [])
        assert "EST." not in tipo_dict.get("ESTRADA", [])

        # 'ST' is ambiguous (SANTO vs SETOR) -> forbidden as a logradouro type variant
        for canon, variants in tipo_dict.items():
            assert "ST" not in variants, f"'ST' illegally registered under {canon}"
            assert "ST." not in variants, f"'ST.' illegally registered under {canon}"

        # 'PQ' is ambiguous (PARQUE vs PEQUENO) -> forbidden under PARQUE
        assert "PQ" not in tipo_dict.get("PARQUE", [])
        assert "PQ." not in tipo_dict.get("PARQUE", [])

        # 'P' is ambiguous (PADRE vs PRACA vs PARQUE) -> forbidden under PRACA
        assert "P" not in tipo_dict.get("PRACA", [])
        assert "P." not in tipo_dict.get("PRACA", [])


class TestConceptRegistryIntegration:
    """Verify that ToponymicConceptRegistry correctly parses and indexes the catalog."""

    def test_registry_properties(self, registry: ToponymicConceptRegistry) -> None:
        assert registry.num_concepts >= 100
        assert registry.num_terms >= 250
        assert "tipo" in registry.categories
        assert "sigla_df" in registry.categories

    def test_registry_synonym_resolution(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        # tipo synonyms
        assert registry.are_synonyms("R", "RUA", "tipo") is True
        assert registry.are_synonyms("AV", "AVENIDA", "tipo") is True
        assert registry.are_synonyms("TR", "TRAVESSA", "tipo") is True
        assert registry.are_synonyms("ROD", "RODOVIA", "tipo") is True
        assert registry.are_synonyms("ESTR", "ESTRADA", "tipo") is True
        assert registry.are_synonyms("QD", "QUADRA", "tipo") is True
        assert registry.are_synonyms("CJ", "CONJUNTO", "tipo") is True
        assert registry.are_synonyms("AE", "AREA ESPECIAL", "tipo") is True
        assert registry.are_synonyms("PC", "PRACA", "tipo") is True
        assert registry.are_synonyms("VD", "VIADUTO", "tipo") is True
        assert registry.are_synonyms("PAS", "PASSARELA", "tipo") is True
        assert registry.are_synonyms("BC", "BECO", "tipo") is True
        assert registry.are_synonyms("LOT", "LOTEAMENTO", "tipo") is True
        assert registry.are_synonyms("COND", "CONDOMINIO", "tipo") is True

        # sigla_df synonyms
        assert registry.are_synonyms("QR", "QUADRA RESIDENCIAL", "sigla_df") is True
        assert registry.are_synonyms("QC", "QUADRA COMERCIAL", "sigla_df") is True
        assert registry.are_synonyms("CL", "COMERCIO LOCAL", "sigla_df") is True
        assert registry.are_synonyms("SQS", "SUPERQUADRA SUL", "sigla_df") is True
        assert registry.are_synonyms("SQN", "SUPERQUADRA NORTE", "sigla_df") is True
        assert registry.are_synonyms("CLS", "COMERCIO LOCAL SUL", "sigla_df") is True
        assert registry.are_synonyms("CLN", "COMERCIO LOCAL NORTE", "sigla_df") is True
        assert (
            registry.are_synonyms(
                "SHIS", "SETOR DE HABITACOES INDIVIDUAIS SUL", "sigla_df"
            )
            is True
        )
        assert (
            registry.are_synonyms(
                "SHIN", "SETOR DE HABITACOES INDIVIDUAIS NORTE", "sigla_df"
            )
            is True
        )

    def test_registry_blocked_terms_detection(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        assert registry.is_blocked_ambiguous("ST") is True
        assert registry.is_blocked_ambiguous("P") is True
        assert registry.is_blocked_ambiguous("EST") is True
        assert registry.is_blocked_ambiguous("PQ") is True
        assert registry.is_blocked_ambiguous("RUA") is False

        info_st = registry.get_blocked_term_info("ST")
        assert info_st is not None
        assert "SANTO" in info_st["potenciais"]
        assert "SETOR" in info_st["potenciais"]

    def test_rural_and_regional_types(self, registry: ToponymicConceptRegistry) -> None:
        """Validate newly cataloged rural, colonization and regional road types."""
        # Rural & regional road types
        assert registry.are_synonyms("LNH", "LINHA", "tipo") is True
        assert registry.are_synonyms("LINHAS", "LINHA", "tipo") is True
        assert registry.are_synonyms("RML", "RAMAL", "tipo") is True
        assert registry.are_synonyms("RAMAIS", "RAMAL", "tipo") is True
        assert registry.are_synonyms("TVS", "TRAVESSAO", "tipo") is True
        assert registry.are_synonyms("TRAVESSOES", "TRAVESSAO", "tipo") is True
        assert registry.are_synonyms("VIC", "VICINAL", "tipo") is True
        assert registry.are_synonyms("ESTRADA VICINAL", "VICINAL", "tipo") is True
        assert registry.are_synonyms("AGV", "AGROVILA", "tipo") is True
        assert registry.are_synonyms("POV", "POVOADO", "tipo") is True
        assert registry.are_synonyms("EM", "ESTRADA MUNICIPAL", "tipo") is True

        # Vernacular corruptions & plurals
        assert registry.are_synonyms("ESCADAO", "ESCADARIA", "tipo") is True
        assert registry.are_synonyms("BULEVAR", "BOULEVARD", "tipo") is True
        assert registry.are_synonyms("ROTULA", "ROTATORIA", "tipo") is True
        assert registry.are_synonyms("ENTRONCAMENTO", "ENTROCAMENTO", "tipo") is True
        assert registry.are_synonyms("RUAS", "RUA", "tipo") is True
        assert registry.are_synonyms("AVENIDAS", "AVENIDA", "tipo") is True

    def test_category_siglas_regionais(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        """Validate planned city acronyms in Palmas, Marabá and regions."""
        assert "siglas_regionais" in registry.categories
        assert (
            registry.are_synonyms(
                "ARNO", "AREA RESIDENCIAL NOROESTE", "siglas_regionais"
            )
            is True
        )
        assert (
            registry.are_synonyms(
                "ARSE", "AREA RESIDENCIAL SUDESTE", "siglas_regionais"
            )
            is True
        )
        assert registry.are_synonyms("LO", "LESTE OESTE", "siglas_regionais") is True
        assert registry.are_synonyms("NS", "NORTE SUL", "siglas_regionais") is True
        assert registry.are_synonyms("FL", "FOLHA", "siglas_regionais") is True
        assert registry.are_synonyms("ZN", "ZONA", "siglas_regionais") is True

    def test_conditional_1to1_disambiguation(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        """Verify 1:1 local context guardrail: ambiguous tokens only resolve under uniqueness."""
        # Unconditional lookup must remain strictly false
        assert registry.are_synonyms("ST", "SETOR", "tipo") is False
        assert registry.are_synonyms("ST", "SANTO", "titulo") is False

        # In context: when NOT unique in locality -> False
        assert (
            registry.are_synonyms_with_context(
                "ST", "SETOR", "tipo", uf="GO", is_unique_in_locality=False
            )
            is False
        )

        # In context: when 1:1 unique in locality:
        # DF / GO / TO -> resolves ST to SETOR
        assert (
            registry.are_synonyms_with_context(
                "ST", "SETOR", "tipo", uf="GO", is_unique_in_locality=True
            )
            is True
        )
        assert (
            registry.are_synonyms_with_context(
                "ST", "SETOR", "tipo", uf="DF", is_unique_in_locality=True
            )
            is True
        )
        # MG / SP / BA -> resolves ST to SANTO
        assert (
            registry.are_synonyms_with_context(
                "ST", "SANTO", "titulo", uf="MG", is_unique_in_locality=True
            )
            is True
        )
        assert (
            registry.are_synonyms_with_context(
                "ST", "SANTO", "titulo", uf="SP", is_unique_in_locality=True
            )
            is True
        )

        # Direct resolution helper
        assert (
            registry.resolve_conditional_1to1("ST", uf="GO", is_unique_in_locality=True)
            == "SETOR"
        )
        assert (
            registry.resolve_conditional_1to1("ST", uf="MG", is_unique_in_locality=True)
            == "SANTO"
        )
        assert (
            registry.resolve_conditional_1to1(
                "EST", uf="SP", is_unique_in_locality=True
            )
            == "ESTRADA"
        )
        assert (
            registry.resolve_conditional_1to1(
                "ST", uf="GO", is_unique_in_locality=False
            )
            is None
        )

    def test_correios_urban_and_habitational_types(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        """Validate road types and habitational acronyms discovered in Correios vocabulary."""
        # Unclassified Correios types
        assert registry.are_synonyms("SUBIDA", "SUBIDA", "tipo") is True
        assert registry.are_synonyms("SUB", "SUBIDA", "tipo") is True
        assert registry.are_synonyms("RAMPA", "RAMPA", "tipo") is True
        assert registry.are_synonyms("RMP", "RAMPA", "tipo") is True
        assert registry.are_synonyms("PATIO", "PATIO", "tipo") is True
        assert registry.are_synonyms("PTO", "PATIO", "tipo") is True
        assert registry.are_synonyms("DISTRITO", "DISTRITO", "tipo") is True
        assert registry.are_synonyms("DIST", "DISTRITO", "tipo") is True
        assert registry.are_synonyms("EIXO", "EIXO", "tipo") is True
        assert registry.are_synonyms("MARGINAL", "MARGINAL", "tipo") is True
        assert registry.are_synonyms("MGN", "MARGINAL", "tipo") is True

        # Habitational types
        assert registry.are_synonyms("CJ HAB", "CONJUNTO HABITACIONAL", "tipo") is True
        assert registry.are_synonyms("CJ RES", "CONJUNTO RESIDENCIAL", "tipo") is True
        assert registry.are_synonyms("NUC HAB", "NUCLEO HABITACIONAL", "tipo") is True

        # Habitational acronyms in regional
        assert registry.are_synonyms("COHAB", "COHAB", "siglas_regionais") is True
        assert registry.are_synonyms("URBIS", "URBIS", "siglas_regionais") is True
        assert registry.are_synonyms("CDHU", "CDHU", "siglas_regionais") is True

    def test_correios_titles_and_ranks(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        """Validate titles, ranks, and ecclesiastical honors identified in Correios."""
        # Religious / Ecclesiastical
        assert registry.are_synonyms("PADRE", "PADRE", "titulo") is True
        assert registry.are_synonyms("PAD", "PADRE", "titulo") is True
        assert registry.are_synonyms("NOSSA SENHORA", "NOSSA SENHORA", "titulo") is True
        assert registry.are_synonyms("NSA", "NOSSA SENHORA", "titulo") is True
        assert registry.are_synonyms("N SRA", "NOSSA SENHORA", "titulo") is True
        assert registry.are_synonyms("DOM", "DOM", "titulo") is True
        assert registry.are_synonyms("DONA", "DONA", "titulo") is True
        assert registry.are_synonyms("DNA", "DONA", "titulo") is True
        assert registry.are_synonyms("FREI", "FREI", "titulo") is True
        assert registry.are_synonyms("PASTOR", "PASTOR", "titulo") is True
        assert registry.are_synonyms("PST", "PASTOR", "titulo") is True
        assert registry.are_synonyms("MADRE", "MADRE", "titulo") is True
        assert registry.are_synonyms("MDR", "MADRE", "titulo") is True
        assert registry.are_synonyms("CONEGO", "CONEGO", "titulo") is True

        # Nobiliary
        assert registry.are_synonyms("BARAO", "BARAO", "titulo") is True
        assert registry.are_synonyms("BAR", "BARAO", "titulo") is True
        assert registry.are_synonyms("VISCONDE", "VISCONDE", "titulo") is True
        assert registry.are_synonyms("VISC", "VISCONDE", "titulo") is True
        assert registry.are_synonyms("DUQUE", "DUQUE", "titulo") is True
        assert registry.are_synonyms("MARQUES", "MARQUES", "titulo") is True
        assert registry.are_synonyms("CONDE", "CONDE", "titulo") is True
        assert registry.are_synonyms("PRINCESA", "PRINCESA", "titulo") is True

        # Civil & Honors
        assert registry.are_synonyms("PREFEITO", "PREFEITO", "titulo") is True
        assert registry.are_synonyms("PREF", "PREFEITO", "titulo") is True
        assert registry.are_synonyms("SENADOR", "SENADOR", "titulo") is True
        assert registry.are_synonyms("MINISTRO", "MINISTRO", "titulo") is True
        assert registry.are_synonyms("COMENDADOR", "COMENDADOR", "titulo") is True
        assert registry.are_synonyms("MAESTRO", "MAESTRO", "titulo") is True
        assert registry.are_synonyms("MAEST", "MAESTRO", "titulo") is True
        assert registry.are_synonyms("ARQUITETO", "ARQUITETO", "titulo") is True
        assert registry.are_synonyms("ARQ", "ARQUITETO", "titulo") is True

        # Military
        assert registry.are_synonyms("MARECHAL", "MARECHAL", "titulo") is True
        assert registry.are_synonyms("CAPITAO", "CAPITAO", "titulo") is True
        assert registry.are_synonyms("CAP", "CAPITAO", "titulo") is True
        assert registry.are_synonyms("SOLDADO", "SOLDADO", "titulo") is True
        assert registry.are_synonyms("CABO", "CABO", "titulo") is True
        assert registry.are_synonyms("SUBTENENTE", "SUBTENENTE", "titulo") is True

    def test_correios_guardrails_false_positive_prevention(
        self, registry: ToponymicConceptRegistry
    ) -> None:
        """Verify strict guardrails preventing blind expansion of high-risk Correios tokens."""
        # DEL is blocked globally (collides with João Del Rei, Menotti Del Picchia, Mar Del Plata)
        assert registry.is_blocked_ambiguous("DEL") is True
        assert registry.are_synonyms("DEL", "DELEGADO", "titulo") is False
        assert registry.are_synonyms("DELEG", "DELEGADO", "titulo") is True
        assert registry.are_synonyms("DLG", "DELEGADO", "titulo") is True

        # COM is blocked globally (collides with preposition 'com')
        assert registry.is_blocked_ambiguous("COM") is True
        assert registry.are_synonyms("COM", "COMENDADOR", "titulo") is False
        assert registry.are_synonyms("COM", "COMUNIDADE", "tipo") is False
        assert registry.are_synonyms("COMEND", "COMENDADOR", "titulo") is True
        assert registry.are_synonyms("COMUN", "COMUNIDADE", "tipo") is True

        # PR is blocked globally (collides with Paraná / Rodovia PR 281)
        assert registry.is_blocked_ambiguous("PR") is True
        assert registry.are_synonyms("PR", "PASTOR", "titulo") is False
        assert registry.are_synonyms("PST", "PASTOR", "titulo") is True

        # SD is blocked globally (collides with Residencial Sonho Dourado / Rua SD 1)
        assert registry.is_blocked_ambiguous("SD") is True
        assert registry.are_synonyms("SD", "SOLDADO", "titulo") is False
        assert registry.are_synonyms("SOLD", "SOLDADO", "titulo") is True

        # CB is blocked globally (collides with Quadra CB / Rua CB 1)
        assert registry.is_blocked_ambiguous("CB") is True
        assert registry.are_synonyms("CB", "CABO", "titulo") is False
