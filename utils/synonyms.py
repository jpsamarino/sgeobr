"""Toponymic Concept Registry and Equivalence Classes for SGeoBR.

Provides an in-memory, O(1) declarative data structure for toponymic synonyms,
abbreviations, and canonical equivalence classes across categories (logradouro types,
titles, positions, suffixes). Replaces costly nested regexes in SQL with indexed
concept IDs compatible with DuckDB and PyArrow.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Self

import pyarrow as pa

from utils.text import normalize_text

DEFAULT_SYNONYMS_JSON = Path(__file__).parent / "toponymic_synonyms.json"


class ToponymicConceptRegistry:
    """In-memory Equivalence Class Registry for Toponymic Synonyms and Variants.

    Each equivalence class is identified by an integer concept_id (Canonical Cluster Index).
    All synonyms, abbreviations, and the canonical term within a category map to the same
    concept_id, providing O(1) synonym verification and canonicalization.

    Memory Layout:
        _term_to_concept: (category, normalized_term) -> concept_id
        _concept_to_canonical: concept_id -> official_canonical_term
        _concept_to_variants: concept_id -> set of normalized variant terms
        _concept_to_category: concept_id -> normalized_category
    """

    def __init__(self, json_path: str | Path | None = None) -> None:
        """Initialize an empty registry or load from a JSON file if provided.

        Args:
            json_path: Optional path to a JSON file containing equivalence clusters.
        """
        self._term_to_concept: dict[tuple[str, str], int] = {}
        self._concept_to_canonical: dict[int, str] = {}
        self._concept_to_variants: dict[int, set[str]] = {}
        self._concept_to_category: dict[int, str] = {}
        self._next_concept_id: int = 1
        self.blocked_ambiguous_terms: dict[str, Any] = {}
        self.conditional_1to1_terms: dict[str, Any] = {}

        if json_path is not None:
            self.load_from_json(json_path)

    @classmethod
    def from_default(cls) -> Self:
        """Instantiate and load registry from the default toponymic_synonyms.json."""
        if not DEFAULT_SYNONYMS_JSON.exists():
            raise FileNotFoundError(
                f"Default synonyms file not found at: {DEFAULT_SYNONYMS_JSON}"
            )
        return cls.from_json(DEFAULT_SYNONYMS_JSON)

    @classmethod
    def from_json(cls, path: str | Path) -> Self:
        """Instantiate and load registry from the specified JSON file."""
        registry = cls()
        registry.load_from_json(path)
        return registry

    @staticmethod
    def _normalize_category(category: str | None) -> str:
        """Normalize category name to lowercase stripped string."""
        if not category:
            return ""
        return category.strip().lower()

    @staticmethod
    def _normalize_term(term: str | None) -> str:
        """Normalize term string using SGeoBR text normalization standard."""
        if not term:
            return ""
        return normalize_text(term)

    @property
    def num_concepts(self) -> int:
        """Total number of unique equivalence classes (concepts)."""
        return len(self._concept_to_canonical)

    @property
    def num_terms(self) -> int:
        """Total number of registered (category, term) pairs."""
        return len(self._term_to_concept)

    @property
    def categories(self) -> list[str]:
        """List of all distinct categories currently registered."""
        return sorted(set(self._concept_to_category.values()))

    def __len__(self) -> int:
        """Return total number of registered (category, term) mappings."""
        return len(self._term_to_concept)

    def __contains__(self, item: tuple[str, str]) -> bool:
        """Check if (category, term) pair is registered."""
        if not isinstance(item, tuple) or len(item) != 2:
            return False
        cat, term = item
        norm_cat = self._normalize_category(cat)
        norm_term = self._normalize_term(term)
        return (norm_cat, norm_term) in self._term_to_concept

    def __repr__(self) -> str:
        return (
            f"<ToponymicConceptRegistry concepts={self.num_concepts} "
            f"terms={self.num_terms} categories={self.categories}>"
        )

    def register_cluster(
        self,
        canonical_term: str,
        variants: Iterable[str] | None = None,
        category: str = "tipo",
        override_canonical: bool = False,
    ) -> int:
        """Register a cluster of equivalent terms under a canonical term and category.

        Supports transitive equivalence: if any term in the cluster is already
        registered in this category, existing clusters are merged automatically
        into a unified concept_id.

        Args:
            canonical_term: The official, canonical form of the term (e.g. 'RUA', 'DOUTOR').
            variants: Iterable of alternative variants, abbreviations, or synonyms.
            category: Namespace category (e.g. 'tipo', 'titulo', 'posicao').
            override_canonical: If True, overwrite existing canonical term with canonical_term.

        Returns:
            int: The assigned or unified concept_id.

        Raises:
            ValueError: If canonical_term or category is empty after normalization.
        """
        norm_cat = self._normalize_category(category)
        if not norm_cat:
            raise ValueError("Category cannot be empty.")

        norm_canonical = self._normalize_term(canonical_term)
        if not norm_canonical:
            raise ValueError("Canonical term cannot be empty after normalization.")

        norm_variants: set[str] = set()
        if variants is not None:
            for v in variants:
                nv = self._normalize_term(v)
                if nv:
                    norm_variants.add(nv)

        all_cluster_terms = {norm_canonical} | norm_variants

        # Identify any existing concept IDs across all terms in this category
        existing_cids = {
            self._term_to_concept[(norm_cat, t)]
            for t in all_cluster_terms
            if (norm_cat, t) in self._term_to_concept
        }

        if not existing_cids:
            # Brand new concept class
            concept_id = self._next_concept_id
            self._next_concept_id += 1
            self._concept_to_canonical[concept_id] = norm_canonical
            self._concept_to_category[concept_id] = norm_cat
            self._concept_to_variants[concept_id] = set()
        elif len(existing_cids) == 1:
            # Exactly one existing concept: reuse and expand
            concept_id = next(iter(existing_cids))
            if override_canonical:
                old_canonical = self._concept_to_canonical[concept_id]
                if old_canonical != norm_canonical:
                    self._concept_to_variants[concept_id].add(old_canonical)
                    self._concept_to_canonical[concept_id] = norm_canonical
        else:
            # Transitive equivalence merge: multiple existing concepts merged into the lowest ID
            concept_id = min(existing_cids)
            for other_cid in sorted(existing_cids):
                if other_cid == concept_id:
                    continue
                # Merge variants and old canonical from other_cid into target concept
                other_vars = self._concept_to_variants.pop(other_cid, set())
                other_canon = self._concept_to_canonical.pop(other_cid, "")
                self._concept_to_category.pop(other_cid, None)

                if (
                    other_canon
                    and other_canon != self._concept_to_canonical[concept_id]
                ):
                    self._concept_to_variants[concept_id].add(other_canon)
                self._concept_to_variants[concept_id].update(other_vars)

                # Re-point all terms of other_cid to concept_id
                terms_to_repoint = other_vars | (
                    {other_canon} if other_canon else set()
                )
                for t in terms_to_repoint:
                    self._term_to_concept[(norm_cat, t)] = concept_id

            if override_canonical:
                self._concept_to_canonical[concept_id] = norm_canonical

        # Bind all cluster terms to the unified concept_id
        canonical_in_concept = self._concept_to_canonical[concept_id]
        for t in all_cluster_terms:
            self._term_to_concept[(norm_cat, t)] = concept_id
            if t != canonical_in_concept:
                self._concept_to_variants[concept_id].add(t)

        return concept_id

    def get_terms_for_category(self, category: str) -> dict[str, str]:
        """Return a mapping of {normalized_term: canonical_term} for all terms in category.

        Args:
            category: Namespace category (e.g. 'tipo', 'titulo', 'posicao').

        Returns:
            dict[str, str]: Map of variant/canonical terms to their official canonical term.
        """
        norm_cat = self._normalize_category(category)
        res: dict[str, str] = {}
        for (c, term), cid in self._term_to_concept.items():
            if c == norm_cat:
                res[term] = self._concept_to_canonical.get(cid, term)
        return res

    def get_variants_for_category(self, category: str) -> dict[str, str]:
        """Alias for get_terms_for_category."""
        return self.get_terms_for_category(category)

    def get_concept_id(self, term: str | None, category: str) -> int | None:
        """Return the concept_id for the given term in category in O(1).

        Args:
            term: Term to look up (will be normalized).
            category: Category namespace.

        Returns:
            int concept_id if found, None otherwise.
        """
        if not term or not category:
            return None
        norm_cat = self._normalize_category(category)
        norm_term = self._normalize_term(term)
        if not norm_term:
            return None
        return self._term_to_concept.get((norm_cat, norm_term))

    def get_concept_id_fast(
        self, normalized_term: str, normalized_category: str
    ) -> int | None:
        """Direct dictionary lookup without normalization overhead for high-throughput loops.

        Both arguments must already be normalized (e.g. uppercase ASCII for term,
        lowercase for category).
        """
        return self._term_to_concept.get((normalized_category, normalized_term))

    def get_canonical(self, term: str | None, category: str) -> str | None:
        """Resolve a term to its official canonical term in O(1).

        Args:
            term: Term to look up (will be normalized).
            category: Category namespace.

        Returns:
            Official canonical term string if found, None otherwise.
        """
        if not term or not category:
            return None
        cid = self.get_concept_id(term, category)
        if cid is None:
            return None
        return self._concept_to_canonical.get(cid)

    def are_synonyms(
        self,
        term_a: str | None,
        term_b: str | None,
        category: str,
        allow_unregistered_exact: bool = False,
    ) -> bool:
        """Check if term_a and term_b belong to the same equivalence class in category in O(1).

        Args:
            term_a: First term.
            term_b: Second term.
            category: Category namespace.
            allow_unregistered_exact: If True, returns True when both terms normalize
                identically even if unregistered in the registry.

        Returns:
            bool: True if they map to the same concept_id (or match identically if allowed).
        """
        if not term_a or not term_b or not category:
            return False

        cid_a = self.get_concept_id(term_a, category)
        cid_b = self.get_concept_id(term_b, category)

        if cid_a is not None and cid_b is not None:
            return cid_a == cid_b

        if allow_unregistered_exact:
            norm_a = self._normalize_term(term_a)
            norm_b = self._normalize_term(term_b)
            return bool(norm_a and norm_a == norm_b)

        return False

    def get_variants(
        self, term_or_concept: str | int, category: str | None = None
    ) -> set[str]:
        """Return the set of known normalized variants for a concept or term.

        Args:
            term_or_concept: Integer concept_id or string term.
            category: Category namespace (required if term_or_concept is a string).

        Returns:
            set[str]: Set of variant terms (excluding canonical).
        """
        if isinstance(term_or_concept, int):
            cid = term_or_concept
        else:
            if category is None:
                raise ValueError(
                    "category is required when looking up variants by term string."
                )
            cid_opt = self.get_concept_id(term_or_concept, category)
            if cid_opt is None:
                return set()
            cid = cid_opt

        return set(self._concept_to_variants.get(cid, set()))

    def get_concept_info(self, concept_id: int) -> dict[str, Any] | None:
        """Return full metadata for a given concept_id, or None if not found."""
        if concept_id not in self._concept_to_canonical:
            return None
        return {
            "concept_id": concept_id,
            "canonical": self._concept_to_canonical[concept_id],
            "category": self._concept_to_category[concept_id],
            "variants": sorted(self._concept_to_variants.get(concept_id, set())),
        }

    def to_arrow_table(self, category: str | None = None) -> pa.Table:
        """Export equivalence classes directly to a PyArrow Table.

        Can be registered directly in DuckDB via `conn.register("synonym_concepts", arrow_tbl)`.

        Table Schema:
            term: string (normalized term)
            concept_id: int64 (concept equivalence class ID)
            category: string (category namespace)
            is_canonical: bool (True for official canonical term, False for variants)

        Args:
            category: Optional category filter. If None, exports all registered categories.

        Returns:
            pyarrow.Table
        """
        filter_cat = self._normalize_category(category) if category else None

        terms: list[str] = []
        concept_ids: list[int] = []
        categories: list[str] = []
        is_canonicals: list[bool] = []

        # Iterate deterministically over concepts
        for cid in sorted(self._concept_to_canonical.keys()):
            cat = self._concept_to_category[cid]
            if filter_cat is not None and cat != filter_cat:
                continue

            canonical = self._concept_to_canonical[cid]
            terms.append(canonical)
            concept_ids.append(cid)
            categories.append(cat)
            is_canonicals.append(True)

            for variant in sorted(self._concept_to_variants.get(cid, set())):
                terms.append(variant)
                concept_ids.append(cid)
                categories.append(cat)
                is_canonicals.append(False)

        schema = pa.schema(
            [
                pa.field("term", pa.string(), nullable=False),
                pa.field("concept_id", pa.int64(), nullable=False),
                pa.field("category", pa.string(), nullable=False),
                pa.field("is_canonical", pa.bool_(), nullable=False),
            ]
        )

        return pa.Table.from_arrays(
            [
                pa.array(terms, type=pa.string()),
                pa.array(concept_ids, type=pa.int64()),
                pa.array(categories, type=pa.string()),
                pa.array(is_canonicals, type=pa.bool_()),
            ],
            schema=schema,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize the registry to a structured dictionary."""
        categories_dict: dict[str, list[dict[str, Any]]] = {}

        for cid in sorted(self._concept_to_canonical.keys()):
            cat = self._concept_to_category[cid]
            canonical = self._concept_to_canonical[cid]
            variants = sorted(self._concept_to_variants.get(cid, set()))

            if cat not in categories_dict:
                categories_dict[cat] = []

            categories_dict[cat].append(
                {
                    "concept_id": cid,
                    "canonical": canonical,
                    "variants": variants,
                }
            )

        return {
            "_metadata": {
                "description": "Classes de Equivalência Toponímica do SGeoBR",
                "total_concepts": self.num_concepts,
                "total_terms": self.num_terms,
                "categories": self.categories,
            },
            "categories": categories_dict,
        }

    def save_to_json(self, path: str | Path, indent: int = 2) -> None:
        """Save the registry to a human-readable JSON file."""
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=indent, ensure_ascii=False)

    def is_blocked_ambiguous(self, term: str | None) -> bool:
        """Check if term is flagged as a dangerous ambiguous token."""
        if not term:
            return False
        norm = self._normalize_term(term)
        return norm in self.blocked_ambiguous_terms

    def get_blocked_term_info(self, term: str | None) -> dict[str, Any] | None:
        """Get the risk explanation and potential targets for a blocked ambiguous term."""
        if not term:
            return None
        norm = self._normalize_term(term)
        return self.blocked_ambiguous_terms.get(norm)

    def is_conditional_1to1(self, term: str | None) -> bool:
        """Check if term has contextual 1:1 disambiguation rules registered."""
        if not term:
            return False
        norm = self._normalize_term(term)
        return norm in self.conditional_1to1_terms

    def get_conditional_1to1_info(self, term: str | None) -> dict[str, Any] | None:
        """Return the contextual disambiguation rule for a conditional term."""
        if not term:
            return None
        norm = self._normalize_term(term)
        return self.conditional_1to1_terms.get(norm)

    def resolve_conditional_1to1(
        self,
        term: str | None,
        uf: str | None = None,
        is_unique_in_locality: bool = False,
    ) -> str | None:
        """Safely resolve an ambiguous term when 1:1 local uniqueness is verified.

        Args:
            term: The ambiguous token (e.g. 'ST', 'EST', 'MOD', 'COL', 'VL', 'PE').
            uf: Two-letter state code (e.g. 'DF', 'GO', 'MG').
            is_unique_in_locality: True if and only if exactly 1 plausible candidate exists
                within the neighborhood or municipality (zero local competition).

        Returns:
            The resolved canonical term if eligible under guardrails, or None if ambiguous/unsafe.
        """
        if not term or not is_unique_in_locality:
            return None
        norm_term = self._normalize_term(term)
        rule = self.conditional_1to1_terms.get(norm_term)
        if not rule:
            return None

        # Check state preference if defined
        norm_uf = (uf or "").strip().upper()
        pref_uf = rule.get("preferencia_uf", {})
        if norm_uf and norm_uf in pref_uf:
            return pref_uf[norm_uf]
        if "PADRAO" in pref_uf:
            return pref_uf["PADRAO"]

        # Check type preference if defined
        if "preferencia_tipo" in rule:
            return rule["preferencia_tipo"]

        # Default to first potential target if unambiguous
        potenciais = rule.get("potenciais", [])
        if len(potenciais) == 1:
            return potenciais[0]

        return None

    def are_synonyms_with_context(
        self,
        term_a: str | None,
        term_b: str | None,
        category: str,
        uf: str | None = None,
        is_unique_in_locality: bool = False,
    ) -> bool:
        """Evaluate synonym equivalence taking into account contextual 1:1 guardrails.

        First evaluates standard cluster equivalence. If not equivalent and either term
        is an ambiguous token subject to 1:1 rules (e.g. 'ST' vs 'SETOR' in GO), resolves
        under local uniqueness.
        """
        if self.are_synonyms(term_a, term_b, category):
            return True

        if not is_unique_in_locality:
            return False

        norm_a = self._normalize_term(term_a)
        norm_b = self._normalize_term(term_b)

        # Try resolving term_a
        resolved_a = self.resolve_conditional_1to1(
            norm_a, uf=uf, is_unique_in_locality=True
        )
        if resolved_a and self.are_synonyms(resolved_a, norm_b, category):
            return True

        # Try resolving term_b
        resolved_b = self.resolve_conditional_1to1(
            norm_b, uf=uf, is_unique_in_locality=True
        )
        if resolved_b and self.are_synonyms(norm_a, resolved_b, category):
            return True

        return False

    def load_from_json(self, path: str | Path) -> None:
        """Load and merge equivalence clusters from a JSON file.

        Supports standard structured format, dictionary format, or list of cluster dicts.
        """
        source_path = Path(path)
        if not source_path.exists():
            raise FileNotFoundError(f"JSON file not found: {source_path}")

        with open(source_path, encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            self.blocked_ambiguous_terms = data.get("termos_ambiguos_bloqueados", {})
            self.conditional_1to1_terms = data.get("termos_condicionais_1_para_1", {})
            if "categories" in data and isinstance(data["categories"], dict):
                # Standard format: {"categories": {"tipo": [{"canonical": "...", "variants": [...]}]}}
                for cat, clusters in data["categories"].items():
                    if isinstance(clusters, list):
                        for cluster in clusters:
                            if isinstance(cluster, dict) and "canonical" in cluster:
                                self.register_cluster(
                                    canonical_term=cluster["canonical"],
                                    variants=cluster.get("variants", []),
                                    category=cat,
                                )
                    elif isinstance(clusters, dict):
                        for canonical, variants in clusters.items():
                            self.register_cluster(
                                canonical_term=canonical,
                                variants=variants if isinstance(variants, list) else [],
                                category=cat,
                            )
            else:
                # Direct category mapping: {"tipo": {"RUA": ["R", "R."]}} or {"tipo": [...]}
                for cat, items in data.items():
                    if (
                        cat.startswith("_")
                        or cat == "termos_ambiguos_bloqueados"
                        or cat == "termos_condicionais_1_para_1"
                    ):
                        continue
                    if isinstance(items, dict):
                        for canonical, variants in items.items():
                            self.register_cluster(
                                canonical_term=canonical,
                                variants=variants if isinstance(variants, list) else [],
                                category=cat,
                            )
                    elif isinstance(items, list):
                        for cluster in items:
                            if isinstance(cluster, dict) and "canonical" in cluster:
                                self.register_cluster(
                                    canonical_term=cluster["canonical"],
                                    variants=cluster.get("variants", []),
                                    category=cat,
                                )
        elif isinstance(data, list):
            # List of cluster dicts: [{"canonical": "...", "variants": [...], "category": "..."}]
            for cluster in data:
                if (
                    isinstance(cluster, dict)
                    and "canonical" in cluster
                    and "category" in cluster
                ):
                    self.register_cluster(
                        canonical_term=cluster["canonical"],
                        variants=cluster.get("variants", []),
                        category=cluster["category"],
                    )


_DEFAULT_REGISTRY: ToponymicConceptRegistry | None = None


def get_default_registry() -> ToponymicConceptRegistry:
    """Return the global default singleton ToponymicConceptRegistry instance.

    Thread-safe lazy initialization from utils/toponymic_synonyms.json.
    """
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = ToponymicConceptRegistry.from_default()
    return _DEFAULT_REGISTRY
