"""Title Normalizer for SGeoBR.

Comprehensive toponymic title normalizer and matching engine.
Operates on a Strict Whitelist Model: only explicit, unambiguous equivalences
(abbreviations, gender variants, and authorized compound components) are accepted.
Redundant blacklists (forbidden pairs) are eliminated in favor of clean whitelisting.
"""

import json
import re
from pathlib import Path
from typing import NamedTuple, Self

from utils.prefixes import STREET_PREFIXES
from utils.text import normalize_text

DEFAULT_TITLES_JSON = Path(__file__).parent / "comprehensive_titles.json"


class TitleMatchResult(NamedTuple):
    is_match: bool
    match_type: str
    confidence: float
    cnefe_title: str
    corr_title: str
    normalized_cnefe_rad: str
    normalized_corr_rad: str


class TitleNormalizer:
    """Toponymic title normalizer using strict exclusive whitelisting."""

    _instance: Self | None = None

    def __init__(self, config_path: str | Path | None = None) -> None:
        path = Path(config_path) if config_path else DEFAULT_TITLES_JSON
        if not path.exists():
            raise FileNotFoundError(f"Configuration file not found: {path}")

        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        self.description = data.get("_descricao", "")
        self.safe_abbreviations: dict[str, str] = data.get("abreviacoes_seguras", {})
        self.gender_pairs: dict[str, str] = data.get("pares_genero", {})
        self.compound_titles_data: dict = data.get("titulos_compostos", {})
        self.ambiguous_tokens: set[str] = set(
            data.get("tokens_ambiguos_bloqueados", {}).keys()
        )
        self.all_known_titles: set[str] = set(data.get("todos_titulos_canonicos", []))

        # Build bidirectional gender lookup in memory
        self.gender_map: dict[str, str] = {}
        for masc, fem in self.gender_pairs.items():
            self.gender_map[masc] = fem
            self.gender_map[fem] = masc

        # Build alias -> canonical mapping and compound valid subcomponents
        self.compound_alias_map: dict[str, str] = {}
        self.compound_components: dict[str, list[str]] = {}
        for canon, details in self.compound_titles_data.items():
            norm_canon = normalize_text(canon)
            self.compound_alias_map[norm_canon] = norm_canon
            if isinstance(details, dict):
                aliases = details.get("aliases", [])
                components = [
                    normalize_text(c) for c in details.get("componentes_validos", [])
                ]
            elif isinstance(details, list):
                aliases = details
                components = []
            else:
                aliases = []
                components = []
            self.compound_components[norm_canon] = components
            for alias in aliases:
                norm_alias = normalize_text(alias)
                self.compound_alias_map[norm_alias] = norm_canon

        # Precompile multi-word titles sorted by descending length (longest first)
        # Multi-word titles are strictly legitimate compound titles and their aliases
        all_multi = sorted(
            [t for t in self.compound_alias_map.keys() if " " in t],
            key=len,
            reverse=True,
        )
        self.multi_word_titles = all_multi

    @classmethod
    def get_instance(cls, force_reload: bool = False) -> Self:
        """Singleton accessor for fast repeated use in pipelines."""
        if cls._instance is None or force_reload:
            cls._instance = cls()
        return cls._instance

    def expand_abbreviations(self, text: str | None) -> str:
        """Safely expand title abbreviations at the start of a title or street radical.

        Strictly honors negative guardrails: does NOT expand ambiguous tokens (PE, PR, DEL, etc.).
        """
        if not text:
            return ""
        norm = normalize_text(text)
        if not norm:
            return ""

        tokens = norm.split()
        if not tokens:
            return ""

        # Multi-word compound alias or abbreviation check (e.g. 'TEN CEL', 'NSA SRA')
        if len(tokens) >= 2:
            two_words = f"{tokens[0]} {tokens[1]}"
            if two_words in self.compound_alias_map:
                expansion = self.compound_alias_map[two_words]
                rest = " ".join(tokens[2:])
                return f"{expansion} {rest}".strip()
            if two_words in self.safe_abbreviations:
                expansion = self.safe_abbreviations[two_words]
                rest = " ".join(tokens[2:])
                return f"{expansion} {rest}".strip()

        # Single-word abbreviation check
        first_tok = tokens[0]
        if first_tok in self.ambiguous_tokens:
            # Ambiguous token blocked from blind global expansion
            return norm

        if first_tok in self.safe_abbreviations:
            expansion = self.safe_abbreviations[first_tok]
            rest = " ".join(tokens[1:])
            return f"{expansion} {rest}".strip()

        return norm

    def get_canonical_title(self, title: str | None) -> str:
        """Return the canonical representation of a title, expanding abbreviations and compound aliases."""
        if not title:
            return ""
        norm = normalize_text(title)
        if not norm:
            return ""

        # 1. Compound alias mapping (e.g. 'TEN CEL' -> 'TENENTE CORONEL')
        if norm in self.compound_alias_map:
            return self.compound_alias_map[norm]

        # 2. Direct abbreviation expansion (e.g. 'DR' -> 'DOUTOR')
        expanded = self.expand_abbreviations(norm)
        if expanded in self.compound_alias_map:
            return self.compound_alias_map[expanded]

        return expanded

    def extract_title(self, street_name: str | None) -> tuple[str, str, str]:
        """Split a street into (prefix, title, radical).

        Recognizes all canonical titles from CNEFE and Correios, checking multi-word
        titles first, expanding safe abbreviations, and preserving guardrails.
        """
        norm = normalize_text(street_name)
        if not norm:
            return "", "", ""

        tokens = norm.split()
        prefix = ""
        start_idx = 0

        # 1. Extract street prefix (e.g. 'RUA', 'AVENIDA', '1A TRAVESSA')
        if (
            len(tokens) > 1
            and re.match(r"^(\d+)(?:A|O|RA|RO|ª|º)$", tokens[0])
            and tokens[1] in STREET_PREFIXES
        ):
            prefix = f"{tokens[0]} {tokens[1]}"
            start_idx = 2
        elif tokens and tokens[0] in STREET_PREFIXES:
            prefix = tokens[0]
            start_idx = 1

        if start_idx >= len(tokens):
            return prefix, "", ""

        # 2. Extract multi-word title (only from strictly authorized compounds)
        remainder = " ".join(tokens[start_idx:])
        for m_title in self.multi_word_titles:
            if remainder == m_title or remainder.startswith(m_title + " "):
                canon = self.get_canonical_title(m_title)
                m_len = len(m_title.split())
                radical = " ".join(tokens[start_idx + m_len :])
                return prefix, canon, radical

        # 3. Extract single-word title (or expanded abbreviation)
        first_word = tokens[start_idx]
        if first_word in self.ambiguous_tokens:
            # Guardrail: ambiguous token (PE, PR, DEL, CB, MAR, etc.) is NOT extracted as a title
            radical = " ".join(tokens[start_idx:])
            return prefix, "", radical

        # Expand abbreviation if present
        canon_word = self.safe_abbreviations.get(first_word, first_word)
        if canon_word in self.all_known_titles or first_word in self.all_known_titles:
            title = canon_word
            radical = " ".join(tokens[start_idx + 1 :])
            return prefix, title, radical

        return prefix, "", remainder

    def are_titles_equivalent(
        self,
        title_a: str | None,
        title_b: str | None,
        allow_gender: bool = True,
        allow_compound_subset: bool = True,
    ) -> bool:
        """Check whether two titles are equivalent using strict positive whitelisting.

        Only matches if:
        1. Both are empty.
        2. Exact match after canonical abbreviation expansion (e.g. DR == DOUTOR).
        3. Authorized gender pair (e.g. PROFESSOR == PROFESSORA).
        4. Compound title authorized component match (e.g. PROFESSOR DOUTOR == DOUTOR).
        All other combinations evaluate strictly to False (no blacklists needed).
        """
        t_a = self.get_canonical_title(title_a)
        t_b = self.get_canonical_title(title_b)

        # Both empty
        if not t_a and not t_b:
            return True
        # One empty, other not
        if not t_a or not t_b:
            return False

        # Exact match after canonicalization (covers abbreviations and aliases)
        if t_a == t_b:
            return True

        # Gender variation (strict positive pair)
        if allow_gender:
            if self.gender_map.get(t_a) == t_b:
                return True

        # Compound title subset matching (strict positive whitelist of authorized components)
        if allow_compound_subset:
            if t_b in self.compound_components.get(t_a, []):
                return True
            if t_a in self.compound_components.get(t_b, []):
                return True

        return False

    def match_street_names(
        self,
        street_cnefe: str | None,
        street_correios: str | None,
        allow_omission: bool = False,
        min_radical_len: int = 4,
    ) -> TitleMatchResult:
        """Match two street names by decomposing and normalizing toponymic prefixes and titles.

        Returns TitleMatchResult with exact match_type and confidence.
        """
        if not street_cnefe or not street_correios:
            return TitleMatchResult(False, "EMPTY_INPUT", 0.0, "", "", "", "")

        p_c, t_c, r_c = self.extract_title(street_cnefe)
        p_k, t_k, r_k = self.extract_title(street_correios)

        # Normalize radicals
        r_c_clean = self.expand_abbreviations(r_c)
        r_k_clean = self.expand_abbreviations(r_k)

        # Radicals must match
        if r_c_clean != r_k_clean:
            return TitleMatchResult(
                False, "RADICAL_MISMATCH", 0.0, t_c, t_k, r_c_clean, r_k_clean
            )

        # If radicals are identical, evaluate title equivalence
        if t_c == t_k:
            return TitleMatchResult(
                True, "EXACT_TITLE_AND_RADICAL", 1.0, t_c, t_k, r_c_clean, r_k_clean
            )

        # Check canonical equivalence (e.g. DR vs DOUTOR)
        if self.get_canonical_title(t_c) == self.get_canonical_title(t_k):
            return TitleMatchResult(
                True, "TITLE_ABBREVIATION_MATCH", 0.98, t_c, t_k, r_c_clean, r_k_clean
            )

        # Check gender variation (e.g. PROFESSOR vs PROFESSORA)
        if self.gender_map.get(t_c) == t_k:
            return TitleMatchResult(
                True, "TITLE_GENDER_MATCH", 0.95, t_c, t_k, r_c_clean, r_k_clean
            )

        # Check compound subset (e.g. PROFESSOR DOUTOR vs DOUTOR)
        if self.are_titles_equivalent(t_c, t_k, allow_compound_subset=True):
            return TitleMatchResult(
                True,
                "TITLE_COMPOUND_SUBSET_MATCH",
                0.95,
                t_c,
                t_k,
                r_c_clean,
                r_k_clean,
            )

        # Check title omission (one has title, other has empty title)
        if allow_omission and (not t_c or not t_k) and (t_c or t_k):
            if len(r_c_clean) >= min_radical_len:
                return TitleMatchResult(
                    True, "TITLE_OMISSION_MATCH", 0.90, t_c, t_k, r_c_clean, r_k_clean
                )

        return TitleMatchResult(
            False, "INCOMPATIBLE_TITLES", 0.0, t_c, t_k, r_c_clean, r_k_clean
        )
