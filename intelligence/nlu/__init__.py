"""Deterministic natural-language understanding for EOC Intelligence.

The package has no model, no embeddings and no network code. Its pipeline is:

``normalize`` → ``tokens`` → ``catalog`` (+ ``lexicon``) → ``temporal`` /
``entities`` → ``grammar`` → ``plan`` → ``context`` → ``validator`` (in grammar)
→ ``interpreter``.

Every stage is independently testable, and the only vocabulary the parser owns
is *grammar* vocabulary; all business meaning is read from the semantic catalog
at runtime.
"""

from intelligence.nlu.catalog import (
    APPROVED,
    PENDING,
    REJECTED,
    ROLE_DATE,
    ROLE_DIMENSION,
    ROLE_FREE_TEXT,
    ROLE_IDENTIFIER,
    ROLE_METRIC,
    ROLE_UNREVIEWED_NUMERIC,
    CatalogStats,
    FieldSpec,
    SemanticCatalog,
    build_catalog,
    catalog_for,
    clear_cache,
)
from intelligence.nlu.context import (
    resolve_followup_plan,
    sanitize_history,
    apply_context,
    context_from_plan_dict,
    exclusion_target,
    is_followup,
)
from intelligence.nlu.entities import DistinctValueProvider, ValueIndex, values_of
from intelligence.nlu.grammar import parse
from intelligence.nlu.interpreter import INTERPRETER_KEY, DeterministicInterpreter
from intelligence.nlu.normalize import fold, lemma_key, normalize
from intelligence.nlu.plan import (
    OUTCOME_TO_STATUS,
    CanonicalPlan,
    ClarificationRequest,
    Intent,
    PlanFilter,
    PlanOutcome,
    UnsupportedItem,
)
from intelligence.nlu.temporal import parse_temporal, shift_window, system_today
from intelligence.nlu.tokens import Token, TokenKind, tokenize

__all__ = [
    "APPROVED",
    "OUTCOME_TO_STATUS",
    "PENDING",
    "REJECTED",
    "ROLE_DATE",
    "ROLE_DIMENSION",
    "ROLE_FREE_TEXT",
    "ROLE_IDENTIFIER",
    "ROLE_METRIC",
    "ROLE_UNREVIEWED_NUMERIC",
    "INTERPRETER_KEY",
    "CanonicalPlan",
    "CatalogStats",
    "ClarificationRequest",
    "DeterministicInterpreter",
    "DistinctValueProvider",
    "FieldSpec",
    "Intent",
    "PlanFilter",
    "PlanOutcome",
    "SemanticCatalog",
    "Token",
    "TokenKind",
    "UnsupportedItem",
    "ValueIndex",
    "apply_context",
    "build_catalog",
    "catalog_for",
    "clear_cache",
    "context_from_plan_dict",
    "exclusion_target",
    "fold",
    "is_followup",
    "lemma_key",
    "normalize",
    "parse",
    "parse_temporal",
    "shift_window",
    "system_today",
    "tokenize",
    "values_of",
]
