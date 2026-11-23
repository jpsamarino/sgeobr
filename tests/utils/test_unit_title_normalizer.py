"""Testes unitários para utils/title_normalizer.py."""

import pytest

from utils.title_normalizer import TitleNormalizer


@pytest.fixture
def normalizer():
    TitleNormalizer._instance = None
    return TitleNormalizer.get_instance(force_reload=True)


# -----------------------------------------------------------------------------
# 1. Unambiguous Abbreviations Expansion
# -----------------------------------------------------------------------------
def test_expand_abbreviations_basic(normalizer):
    # Single-word safe abbreviations
    assert normalizer.expand_abbreviations("DR ROBERTO") == "DOUTOR ROBERTO"
    assert normalizer.expand_abbreviations("PROF ALBERTO") == "PROFESSOR ALBERTO"
    assert normalizer.expand_abbreviations("CEL TITO") == "CORONEL TITO"
    assert normalizer.expand_abbreviations("MAL DEODORO") == "MARECHAL DEODORO"
    assert normalizer.expand_abbreviations("ALMTE TAMANDARE") == "ALMIRANTE TAMANDARE"
    assert normalizer.expand_abbreviations("BEL PRADO") == "BACHAREL PRADO"
    assert normalizer.expand_abbreviations("PRES VARGAS") == "PRESIDENTE VARGAS"
    assert normalizer.expand_abbreviations("ENG REBOUCAS") == "ENGENHEIRO REBOUCAS"
    assert normalizer.expand_abbreviations("STA LUZIA") == "SANTA LUZIA"
    assert normalizer.expand_abbreviations("STO ANTONIO") == "SANTO ANTONIO"

    # Multi-word compound abbreviations and military ranks
    assert normalizer.expand_abbreviations("TEN CEL SILVA") == "TENENTE CORONEL SILVA"
    assert (
        normalizer.expand_abbreviations("NSA SRA DA CONCEICAO")
        == "NOSSA SENHORA DA CONCEICAO"
    )
    assert (
        normalizer.expand_abbreviations("SD PM SILVA")
        == "SOLDADO POLICIA MILITAR SILVA"
    )
    assert (
        normalizer.expand_abbreviations("CEL PM SOUZA")
        == "CORONEL POLICIA MILITAR SOUZA"
    )
    assert (
        normalizer.expand_abbreviations("1º TENENTE SILVA") == "PRIMEIRO TENENTE SILVA"
    )
    assert normalizer.expand_abbreviations("1 TEN SILVA") == "PRIMEIRO TENENTE SILVA"


# -----------------------------------------------------------------------------
# 2. Strict Negative Guardrails: Ambiguous Tokens Must Not Expand
# -----------------------------------------------------------------------------
def test_guardrails_ambiguous_tokens_preserved(normalizer):
    # Standalone PM must not expand to POLICIA MILITAR (Lot/allotment codes)
    assert normalizer.expand_abbreviations("PM 01") == "PM 01"
    assert normalizer.expand_abbreviations("PM 26") == "PM 26"

    # PE must not expand to PADRE (Pé da serra / Rodovia estadual)
    assert normalizer.expand_abbreviations("PE DA SERRA") == "PE DA SERRA"
    assert normalizer.expand_abbreviations("PE 090") == "PE 090"

    # PR must not expand to PASTOR (Rodovia do Paraná)
    assert normalizer.expand_abbreviations("PR 151") == "PR 151"

    # MAR must not expand to MARECHAL (Mar)
    assert normalizer.expand_abbreviations("MAR AZUL") == "MAR AZUL"
    assert normalizer.expand_abbreviations("MAR VERMELHO") == "MAR VERMELHO"

    # SEN must not expand to SENADOR (Typo for SEM)
    assert normalizer.expand_abbreviations("SEN DENOMINACAO") == "SEN DENOMINACAO"

    # D must not expand to DOM/DONA (Block/Lot letter)
    assert normalizer.expand_abbreviations("D 1") == "D 1"

    # DEL must not expand to DELEGADO (Preposition del)
    assert normalizer.expand_abbreviations("DEL BOSQUE") == "DEL BOSQUE"

    # CB must not expand to CABO (Cadastral code)
    assert normalizer.expand_abbreviations("CB 1") == "CB 1"

    # CAP must not expand to CAPITAO (Municipal highway / toponym)
    assert normalizer.expand_abbreviations("CAP 106") == "CAP 106"

    # MIN must not expand to MINISTRO (Mina)
    assert normalizer.expand_abbreviations("MIN DO PAREDAO") == "MIN DO PAREDAO"


# -----------------------------------------------------------------------------
# 3. Whitelist Exclusivity: Non-equivalent titles must NOT match
# -----------------------------------------------------------------------------
def test_whitelist_exclusivity(normalizer):
    # Santa != Princesa
    assert not normalizer.are_titles_equivalent("SANTA", "PRINCESA")
    assert not normalizer.are_titles_equivalent("PRINCESA", "SANTA")

    # Sao != Dom
    assert not normalizer.are_titles_equivalent("SAO", "DOM")
    assert not normalizer.are_titles_equivalent("DOM", "SAO")

    # Sao != Padre
    assert not normalizer.are_titles_equivalent("SAO", "PADRE")
    assert not normalizer.are_titles_equivalent("PADRE", "SAO")

    # Ex-Combatente != Expedicionario
    assert not normalizer.are_titles_equivalent("EX COMBATENTE", "EXPEDICIONARIO")
    assert not normalizer.are_titles_equivalent("EXPEDICIONARIO", "EX COMBATENTE")

    # Coronel != General
    assert not normalizer.are_titles_equivalent("CORONEL", "GENERAL")

    # Capitão != Desembargador
    assert not normalizer.are_titles_equivalent("CAPITAO", "DESEMBARGADOR")


# -----------------------------------------------------------------------------
# 4. Gender Variations (Strict 1:1 Pairs)
# -----------------------------------------------------------------------------
def test_gender_variations(normalizer):
    assert normalizer.are_titles_equivalent("PROFESSOR", "PROFESSORA")
    assert normalizer.are_titles_equivalent("PROFESSORA", "PROFESSOR")
    assert normalizer.are_titles_equivalent("VEREADOR", "VEREADORA")
    assert normalizer.are_titles_equivalent("DOUTOR", "DOUTORA")
    assert normalizer.are_titles_equivalent("DEPUTADO", "DEPUTADA")
    assert normalizer.are_titles_equivalent("BARAO", "BARONESA")
    assert normalizer.are_titles_equivalent("CONDE", "CONDESSA")
    assert normalizer.are_titles_equivalent("VISCONDE", "VISCONDESSA")
    assert normalizer.are_titles_equivalent("PRESIDENTE", "PRESIDENTA")
    assert normalizer.are_titles_equivalent("JUIZ", "JUIZA")
    assert normalizer.are_titles_equivalent("EMBAIXADOR", "EMBAIXATRIZ")
    assert normalizer.are_titles_equivalent("MAESTRO", "MAESTRINA")
    assert normalizer.are_titles_equivalent("CZAR", "CZARINA")
    assert normalizer.are_titles_equivalent("TABELIAO", "TABELIA")
    assert normalizer.are_titles_equivalent("ESCRIVAO", "ESCRIVA")

    # Non-titles must NOT be treated as gender equivalents
    assert not normalizer.are_titles_equivalent("NOSSO", "NOSSA")
    assert not normalizer.are_titles_equivalent("VELHO", "VELHA")
    assert not normalizer.are_titles_equivalent("PRIMO", "PRIMA")


# -----------------------------------------------------------------------------
# 5. Compound Titles & Authorized Subcomponents
# -----------------------------------------------------------------------------
def test_compound_titles_and_components(normalizer):
    # Canonical resolution of aliases
    assert normalizer.get_canonical_title("TEN CEL") == "TENENTE CORONEL"
    assert normalizer.get_canonical_title("PROF DR") == "PROFESSOR DOUTOR"
    assert normalizer.get_canonical_title("NSA SRA") == "NOSSA SENHORA"
    assert normalizer.get_canonical_title("EX-COMBATENTE") == "EX COMBATENTE"
    assert normalizer.get_canonical_title("1º TEN") == "PRIMEIRO TENENTE"
    assert normalizer.get_canonical_title("CEL PM") == "CORONEL POLICIA MILITAR"

    # Authorized compound subcomponent equivalence
    assert normalizer.are_titles_equivalent("PROFESSOR DOUTOR", "DOUTOR")
    assert normalizer.are_titles_equivalent("PROFESSOR DOUTOR", "PROFESSOR")
    assert normalizer.are_titles_equivalent("TENENTE CORONEL", "CORONEL")
    assert normalizer.are_titles_equivalent("MAJOR BRIGADEIRO", "BRIGADEIRO")
    assert normalizer.are_titles_equivalent("PRIMEIRO TENENTE", "TENENTE")
    assert normalizer.are_titles_equivalent("CABO POLICIA MILITAR", "CABO")

    # Unauthorized subcomponents strictly rejected
    assert not normalizer.are_titles_equivalent("PRIMEIRO TENENTE", "PRIMEIRO")
    assert not normalizer.are_titles_equivalent("NOSSA SENHORA", "NOSSA")
    assert not normalizer.are_titles_equivalent("NOSSA SENHORA", "SENHORA")
    assert not normalizer.are_titles_equivalent("EX COMBATENTE", "EX")
    assert not normalizer.are_titles_equivalent("EX COMBATENTE", "COMBATENTE")


# -----------------------------------------------------------------------------
# 6. Extraction of Titles (Zero Surname/Preposition Mutilation)
# -----------------------------------------------------------------------------
def test_extract_title(normalizer):
    assert normalizer.extract_title("RUA DOUTOR ARNALDO") == (
        "RUA",
        "DOUTOR",
        "ARNALDO",
    )
    assert normalizer.extract_title("AVENIDA DR ARNALDO") == (
        "AVENIDA",
        "DOUTOR",
        "ARNALDO",
    )
    assert normalizer.extract_title("RUA PROFESSOR DOUTOR JOAO SILVA") == (
        "RUA",
        "PROFESSOR DOUTOR",
        "JOAO SILVA",
    )
    assert normalizer.extract_title("RUA TEN CEL SILVA") == (
        "RUA",
        "TENENTE CORONEL",
        "SILVA",
    )
    assert normalizer.extract_title("RUA AGRICULTOR JOAO SILVA") == (
        "RUA",
        "AGRICULTOR",
        "JOAO SILVA",
    )
    assert normalizer.extract_title("AVENIDA JORNALISTA ROBERTO MARINHO") == (
        "AVENIDA",
        "JORNALISTA",
        "ROBERTO MARINHO",
    )

    # Patronymic surnames and foreign prepositions preserved intact in radical
    assert normalizer.extract_title("RUA PROFESSOR MARQUES DA SILVA") == (
        "RUA",
        "PROFESSOR",
        "MARQUES DA SILVA",
    )
    assert normalizer.extract_title("RUA CORONEL MARQUES") == (
        "RUA",
        "CORONEL",
        "MARQUES",
    )
    assert normalizer.extract_title("RUA DOUTOR DEL NERO") == (
        "RUA",
        "DOUTOR",
        "DEL NERO",
    )
    assert normalizer.extract_title("RUA ENGENHEIRO DEL CASTILHO") == (
        "RUA",
        "ENGENHEIRO",
        "DEL CASTILHO",
    )
    assert normalizer.extract_title("RUA POETA DUQUE ESTRADA") == (
        "RUA",
        "POETA",
        "DUQUE ESTRADA",
    )

    # Kinship and non-titles not extracted as titles
    assert normalizer.extract_title("RUA PRIMO LEVI") == ("RUA", "", "PRIMO LEVI")
    assert normalizer.extract_title("RUA TIO PATINHAS") == ("RUA", "", "TIO PATINHAS")
    assert normalizer.extract_title("RUA PM 01") == ("RUA", "", "PM 01")


# -----------------------------------------------------------------------------
# 7. Full Street Matching & Rejection
# -----------------------------------------------------------------------------
def test_match_street_names(normalizer):
    # Exact abbreviation match
    res = normalizer.match_street_names(
        "RUA DR ROBERTO UDIHARA", "RUA DOUTOR ROBERTO UDIHARA"
    )
    assert res.is_match
    assert res.match_type in ("EXACT_TITLE_AND_RADICAL", "TITLE_ABBREVIATION_MATCH")
    assert res.confidence >= 0.98

    # Marechal vs Mal
    res_mal = normalizer.match_street_names("RUA MARECHAL DEODORO", "RUA MAL DEODORO")
    assert res_mal.is_match
    assert res_mal.confidence >= 0.98

    # Gender match
    res_g = normalizer.match_street_names(
        "RUA PROFESSOR CARLOS SILVA", "RUA PROFESSORA CARLOS SILVA"
    )
    assert res_g.is_match
    assert res_g.match_type == "TITLE_GENDER_MATCH"

    # Compound subset match
    res_c = normalizer.match_street_names(
        "RUA PROFESSOR DOUTOR SILVA", "RUA DOUTOR SILVA"
    )
    assert res_c.is_match
    assert res_c.match_type == "TITLE_COMPOUND_SUBSET_MATCH"

    # Incompatible titles rejection (Zero false positive)
    res_bad = normalizer.match_street_names("RUA PRINCESA ISABEL", "RUA SANTA ISABEL")
    assert not res_bad.is_match
    assert res_bad.match_type == "INCOMPATIBLE_TITLES"

    # Nobility vs Saint rejection
    res_bar = normalizer.match_street_names(
        "RUA BARAO SANTO ANGELO", "RUA SANTO ANGELO"
    )
    assert not res_bar.is_match
    assert res_bar.match_type in ("RADICAL_MISMATCH", "INCOMPATIBLE_TITLES")

    # Patronymic preservation matching
    res_marq = normalizer.match_street_names(
        "RUA PROFESSOR MARQUES", "RUA PROF MARQUES"
    )
    assert res_marq.is_match
    assert res_marq.confidence >= 0.98
