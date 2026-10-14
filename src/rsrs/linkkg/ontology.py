"""Load ontology CSV files and map categories to processing modes.

Reads entity and relationship files from the repo ontology directory.
Returns structured rows, fingerprints, and helpers for Stage A prompts.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from rsrs.linkkg.provenance import file_fingerprint
from rsrs.platform.runtime import find_repo_root, ontology_dir

ProcessingMode = Literal[
    "identity",
    "controlled",
    "hybrid",
    "property",
    "excluded",
]

ENTITIES_FILENAME = "20260926_parse_entities_v2.csv"
RELATIONSHIPS_FILENAME = "20260926_parse_relationships.csv"

# Predicates skipped in the first extraction pass.
# The ontology CSV may still list them. They add noise or duplicate edges.
EXCLUDED_PREDICATES_FIRST_PASS: frozenset[str] = frozenset(
    {
        "serves",
        "covers_period",
        "aims_to",
        "requires",
        "categorized_as",
        "classified_by",
        "varies_by",
        "has_component",
        "has_classroom",
        "stores_data_on",
        "liaises_with",
        "provides_technical_support_to",
        "supports_financially",
        "sets_policy_for",
    }
)

# First-pass predicate allowlist. It covers most ontology predicates.
# It excludes EXCLUDED_PREDICATES_FIRST_PASS. Profiles may narrow it further.
INITIAL_PREDICATE_ALLOWLIST: frozenset[str] = frozenset(
    {
        # Governance and hierarchy
        "responsible_for",
        "part_of",
        "reports_to",
        "has_focal_point",
        "governs",
        "regulates",
        # Coordination and collaboration
        "collaborates_with",
        "participates_in",
        "coordinates",
        "supports",
        # Planning and program
        "developed_by",
        "approved_by",
        "prepared_by",
        "based_on",
        "builds_on",
        "prioritizes",
        "covers",
        "addresses",
        # Finance
        "finances",
        "funded_by",
        "receives_resources_from",
        "transfers_resources_to",
        "allocates_budget_to",
        # Construction / lifecycle
        "plans",
        "selects_site_for",
        "procures",
        "designs",
        "constructs",
        "oversees_construction_of",
        "supervises",
        "maintains",
        "rehabilitates",
        "operates",
        "uses_standard_plan",
        # Infrastructure composition
        "has_facility",
        "has_building",
        "has_system",
        "located_in",
        # Data and information
        "collects_data_for",
        "compiles_data_for",
        "cleans_data_for",
        "reports_on",
        "supports_data_collection_for",
        "underwent_peer_review_by",
        "evaluated_against",
        # Risk / exposure / conditions
        "exposed_to",
        "vulnerable_to",
        "affected_by",
        "damaged_by",
        "closed_due_to",
        "delayed_by",
        "impacts",
    }
)

# Subject-to-object patterns from relationship ontology examples.
# validate_triple uses this when require_direction is True.
PREDICATE_DIRECTION: dict[str, str] = {
    "responsible_for": "actor → function_process_or_asset",
    "part_of": "child_or_unit → parent_actor_or_system",
    "reports_to": "actor_or_unit → actor_or_unit",
    "has_focal_point": "system_or_actor → actor",
    "governs": "law_ministry_or_policy → sector_or_process",
    "regulates": "actor_law_or_standard → process_or_asset",
    "collaborates_with": "actor → actor",
    "participates_in": "actor → coordination_body_program_or_activity",
    "coordinates": "actor → program_response_or_process",
    "supports": "actor → actor_program_or_process",
    "developed_by": "plan_strategy_or_standard → actor",
    "approved_by": "plan_strategy_or_standard → actor",
    "prepared_by": "report_plan_or_dataset → actor",
    "based_on": "plan_strategy_or_report → prior_document_or_diagnostic",
    "builds_on": "plan_or_strategy → prior_plan_or_strategy",
    "prioritizes": "plan_or_program → objectives_or_priorities",
    "covers": "plan_program_or_law → sector_level_or_geography",
    "addresses": "plan_program_or_recommendation → challenge_or_risk",
    "finances": "actor_or_fund → project_program_or_infrastructure",
    "funded_by": "project_program_or_system → actor_or_fund",
    "receives_resources_from": "actor → actor_or_fund",
    "transfers_resources_to": "actor → actor",
    "allocates_budget_to": "actor_or_fund → program_project_or_sector",
    "plans": "actor → infrastructure_or_project",
    "selects_site_for": "actor_or_committee → facility_or_construction_project",
    "procures": "actor → contract_contractor_or_project",
    "designs": "actor → contract_contractor_or_project",
    "constructs": "contractor_or_actor → building_or_facility",
    "oversees_construction_of": "actor → building_or_construction_project",
    "supervises": "actor → construction_contractor_or_project",
    "maintains": "actor → facility_building_or_wash",
    "rehabilitates": "actor_or_project → facility_or_building",
    "operates": "actor → school_facility_or_program",
    "uses_standard_plan": "building_or_project → design_type_or_standard_plan",
    "has_facility": "school → school_facility",
    "has_building": "school_facility → building",
    "has_system": "facility_or_building → system",
    "located_in": "facility_or_actor → geography",
    "collects_data_for": "actor_or_system → dataset_indicator_or_process",
    "compiles_data_for": "actor → dataset_or_report",
    "cleans_data_for": "actor → dataset_or_report",
    "reports_on": "dataset_report_or_actor → indicator_asset_or_condition",
    "supports_data_collection_for": "actor_or_system → dataset_or_program",
    "underwent_peer_review_by": "data_system_or_institution → actor",
    "evaluated_against": "system_or_practice → standard_or_norm",
    "exposed_to": "facility_or_building → hazard_or_risk",
    "vulnerable_to": "building_or_system → hazard_or_condition",
    "affected_by": "school_region_or_program → event_or_shock",
    "damaged_by": "building_or_facility → event_or_hazard",
    "closed_due_to": "school → event_or_condition",
    "delayed_by": "project_or_opening → condition_or_event",
    "impacts": "event_or_condition → school_infrastructure_or_access",
}

# Stage A prompt ids keyed by leading category number.
# Categories 10 and 12 have no Stage A prompt.
STAGE_A_PROMPT_BY_CATEGORY_NUMBER: dict[str, str] = {
    "1": "linkkg.stage_a.actors",
    "2": "linkkg.stage_a.instruments",
    "3": "linkkg.stage_a.programs",
    "4": "linkkg.stage_a.locations",
    "5": "linkkg.stage_a.facilities",
    "6": "linkkg.stage_a.concepts",
    "7": "linkkg.stage_a.information",
    "8": "linkkg.stage_a.finance",
    "9": "linkkg.stage_a.concepts",
    "11": "linkkg.stage_a.risk",
}

# Stage B prompt ids keyed by leading category number.
# Categories 10 and 12 have no Stage B entity prompt.
STAGE_B_PROMPT_BY_CATEGORY_NUMBER: dict[str, str] = {
    "1": "linkkg.stage_b.actors",
    "2": "linkkg.stage_b.instruments",
    "3": "linkkg.stage_b.programs",
    "4": "linkkg.stage_b.locations",
    "5": "linkkg.stage_b.facilities",
    "6": "linkkg.stage_b.concepts",
    "7": "linkkg.stage_b.information_instances",
    "8": "linkkg.stage_b.finance_instances",
    "9": "linkkg.stage_b.concepts",
    "11": "linkkg.stage_b.risk_instances",
}

_IDENTITY_PREFIXES = (
    "1.",
    "2.",
    "3.",
    "4.",
    "5.",
)
_CONTROLLED_PREFIXES = (
    "6.",
    "9.",
)
_HYBRID_PREFIXES = (
    "7.",
    "8.",
    "11.",
)
_PROPERTY_PREFIXES = ("10.",)
_EXCLUDED_PREFIXES = ("12.",)

# Full labels and the same labels without the "N. " prefix.
# The model sometimes omits the number.
_KNOWN_CATEGORY_MODES: dict[str, ProcessingMode] = {
    "1. Institutional Actor": "identity",
    "Institutional Actor": "identity",
    "2. Governing Instrument": "identity",
    "Governing Instrument": "identity",
    "3. Program / Project": "identity",
    "Program / Project": "identity",
    "4. Location": "identity",
    "Location": "identity",
    "5. Facility / Asset": "identity",
    "Facility / Asset": "identity",
    "6. Responsibility Concept": "controlled",
    "Responsibility Concept": "controlled",
    "7. Information Resource / System": "hybrid",
    "Information Resource / System": "hybrid",
    "8. Financial Resource / Mechanism": "hybrid",
    "Financial Resource / Mechanism": "hybrid",
    "9. Process / Transaction Concept": "controlled",
    "Process / Transaction Concept": "controlled",
    "10. Infrastructure Attribute / Condition": "property",
    "Infrastructure Attribute / Condition": "property",
    "11. Risk / Event / Context": "hybrid",
    "Risk / Event / Context": "hybrid",
    "12. Stakeholder / Beneficiary": "excluded",
    "Stakeholder / Beneficiary": "excluded",
}


@dataclass(frozen=True)
class OntologyRow:
    """One entity row parsed from the ontology CSV file."""

    entity_category: str
    entity_sub_category: str
    entity: str
    optional_labels: str
    optional_definition: str
    processing_mode: ProcessingMode


@dataclass(frozen=True)
class Ontology:
    """Loaded entity ontology with a content fingerprint.

    Holds parsed rows, a fingerprint of the CSV content, and the source path.
    """

    rows: tuple[OntologyRow, ...]
    fingerprint: str
    path: Path

    def categories(self) -> tuple[str, ...]:
        """Return unique entity categories in file order."""
        seen: list[str] = []
        for row in self.rows:
            if row.entity_category not in seen:
                seen.append(row.entity_category)
        return tuple(seen)

    def rows_for_category(self, entity_category: str) -> tuple[OntologyRow, ...]:
        """Return all rows whose entity_category matches the given label."""
        return tuple(
            r for r in self.rows if r.entity_category == entity_category
        )

    def has_pair(self, entity_category: str, entity_sub_category: str) -> bool:
        """Return True when a category and sub-category pair exists."""
        return any(
            r.entity_category == entity_category
            and r.entity_sub_category == entity_sub_category
            for r in self.rows
        )


@dataclass(frozen=True)
class PredicateRow:
    """One relationship row from the relationships ontology CSV.

    Whitespace is stripped from the relationship name field.
    """

    relationship_category: str
    relationship: str
    relationship_example: str
    relationship_definition: str


@dataclass(frozen=True)
class PredicateSet:
    """Loaded predicate vocabulary with a content fingerprint."""

    rows: tuple[PredicateRow, ...]
    fingerprint: str
    path: Path

    def names(self) -> frozenset[str]:
        """Return all relationship predicate names as a frozenset."""
        return frozenset(r.relationship for r in self.rows)

    def get(self, name: str) -> Optional[PredicateRow]:
        """Return the row for a predicate name, or None if it is missing."""
        key = name.strip()
        for row in self.rows:
            if row.relationship == key:
                return row
        return None


def category_number(category: str) -> str:
    """Return the leading integer prefix of a category label.

    Takes a category string like ``'1. Institutional Actor'``.
    Returns the digit prefix like ``'1'``, or an empty string if none exists.
    """
    text = (category or "").strip()
    if not text:
        return ""
    head = text.split(".", 1)[0].strip()
    return head if head.isdigit() else ""


def category_mode(category: str) -> ProcessingMode:
    """Map an ontology category string to its processing mode.

    Takes a category label with a leading ``N.`` prefix.
    A known label without the number still maps.
    Returns one of identity, controlled, hybrid, property, or excluded.
    Raises ValueError when the category is unknown.
    """
    text = (category or "").strip()
    known = _KNOWN_CATEGORY_MODES.get(text)
    if known is not None:
        return known
    for prefix in _IDENTITY_PREFIXES:
        if text.startswith(prefix):
            return "identity"
    for prefix in _CONTROLLED_PREFIXES:
        if text.startswith(prefix):
            return "controlled"
    for prefix in _HYBRID_PREFIXES:
        if text.startswith(prefix):
            return "hybrid"
    for prefix in _PROPERTY_PREFIXES:
        if text.startswith(prefix):
            return "property"
    for prefix in _EXCLUDED_PREFIXES:
        if text.startswith(prefix):
            return "excluded"
    raise ValueError(f"Unknown ontology category: {category!r}")


def stage_a_prompt_id(entity_category: str) -> str:
    """Return the Stage A prompt id for an entity category.

    Takes an entity_category label from the ontology.
    Returns a logical prompt id such as ``'linkkg.stage_a.actors'``.
    Raises ValueError for categories 10 and 12, which have no Stage A prompt.
    """
    mode = category_mode(entity_category)
    if mode in ("property", "excluded"):
        raise ValueError(
            f"Category {entity_category!r} has no Stage A entity prompt "
            f"(mode={mode})"
        )
    number = category_number(entity_category)
    prompt_id = STAGE_A_PROMPT_BY_CATEGORY_NUMBER.get(number)
    if not prompt_id:
        raise ValueError(
            f"No Stage A prompt mapping for category {entity_category!r}"
        )
    return prompt_id


def stage_b_prompt_id(entity_category: str) -> str:
    """Return the Stage B prompt id for an entity category.

    Takes an entity_category label from the ontology.
    Returns a logical prompt id such as ``'linkkg.stage_b.actors'``.
    Raises ValueError for categories 10 and 12.
    """
    mode = category_mode(entity_category)
    if mode in ("property", "excluded"):
        raise ValueError(
            f"Category {entity_category!r} has no Stage B entity prompt "
            f"(mode={mode})"
        )
    number = category_number(entity_category)
    prompt_id = STAGE_B_PROMPT_BY_CATEGORY_NUMBER.get(number)
    if not prompt_id:
        raise ValueError(
            f"No Stage B prompt mapping for category {entity_category!r}"
        )
    return prompt_id


def categories_for_numbers(
    ontology: Ontology, numbers: list[str] | tuple[str, ...]
) -> list[str]:
    """Return ontology category labels whose leading number is in *numbers*.

    Takes a loaded Ontology and category number strings such as ``['1','6']``.
    Returns matching category labels in ontology file order.
    """
    wanted = {str(n).strip() for n in numbers if str(n).strip()}
    out: list[str] = []
    for cat in ontology.categories():
        if category_number(cat) in wanted and cat not in out:
            out.append(cat)
    return out


def _entities_path(repo_root: Path | None) -> Path:
    return ontology_dir(repo_root) / ENTITIES_FILENAME


def _relationships_path(repo_root: Path | None) -> Path:
    return ontology_dir(repo_root) / RELATIONSHIPS_FILENAME


def load_ontology(repo_root: Path | str | None = None) -> Ontology:
    """Load entity rows from the ontology CSV file.

    Takes an optional repo_root path. When omitted, finds the repo root.
    Returns an Ontology with parsed rows, a fingerprint, and the file path.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    path = _entities_path(root)
    raw = path.read_text(encoding="utf-8")
    reader = csv.DictReader(raw.splitlines())
    rows: list[OntologyRow] = []
    for rec in reader:
        category = (rec.get("entity_category") or "").strip()
        if not category:
            continue
        rows.append(
            OntologyRow(
                entity_category=category,
                entity_sub_category=(rec.get("entity_sub_category") or "").strip(),
                entity=(rec.get("entity") or "").strip(),
                optional_labels=(rec.get("optional_labels") or "").strip(),
                optional_definition=(rec.get("optional_definition") or "").strip(),
                processing_mode=category_mode(category),
            )
        )
    return Ontology(
        rows=tuple(rows),
        fingerprint=file_fingerprint(raw),
        path=path,
    )


def load_predicates(repo_root: Path | str | None = None) -> PredicateSet:
    """Load relationship predicate rows from the relationships CSV.

    Takes an optional repo_root path. When omitted, finds the repo root.
    Returns a PredicateSet with stripped names, a fingerprint, and the path.
    """
    root = Path(repo_root) if repo_root is not None else find_repo_root()
    path = _relationships_path(root)
    raw = path.read_text(encoding="utf-8")
    reader = csv.DictReader(raw.splitlines())
    rows: list[PredicateRow] = []
    for rec in reader:
        name = (rec.get("relationship") or "").strip()
        if not name:
            continue
        rows.append(
            PredicateRow(
                relationship_category=(
                    rec.get("relationship_category") or ""
                ).strip(),
                relationship=name,
                relationship_example=(
                    rec.get("relationship_example") or ""
                ).strip(),
                relationship_definition=(
                    rec.get("relationship_definition") or ""
                ).strip(),
            )
        )
    return PredicateSet(
        rows=tuple(rows),
        fingerprint=file_fingerprint(raw),
        path=path,
    )


def ontology_fingerprint(repo_root: Path | str | None = None) -> str:
    """Return a short SHA-256 fingerprint of the entity ontology CSV.

    Takes an optional repo_root path.
    Returns a hex string fingerprint of the file content.
    """
    return load_ontology(repo_root).fingerprint


def predicate_fingerprint(repo_root: Path | str | None = None) -> str:
    """Return a short SHA-256 fingerprint of the relationships CSV.

    Takes an optional repo_root path.
    Returns a hex string fingerprint of the file content.
    """
    return load_predicates(repo_root).fingerprint


def is_canonical_entity_category(category: str) -> bool:
    """Return True when a category can produce gold_kg_entities nodes.

    Takes a category label string.
    Returns True for identity, controlled, and hybrid modes.
    """
    return category_mode(category) in ("identity", "controlled", "hybrid")
