"""Semantic catalog: everything the parser is allowed to know.

The catalog is *derived*, never hand-written in the parser. It is built from:

* the approved :class:`~intelligence.registry.MetadataRegistry` (mapping metrics
  and dimensions plus Owner overrides),
* fields discovered by the sync pipeline (``source_fields``), including their
  approval state, and
* the approved business glossary, which can pin a phrase to one value.

A new spreadsheet column therefore becomes visible to the parser as soon as the
registry exposes it — with no code change. What it *cannot* become is a
measurable quantity on its own: a numeric column is stored with role
``unreviewed_numeric`` and never offered as a metric until an Owner approves it,
because summing an unknown number is a claim about its meaning.

Alias resolution uses a bucketed n-gram index keyed on the first token, so a
question costs a few dictionary lookups instead of a scan over every field.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from intelligence.eoc.registry_factory import field_usage
from intelligence.nlu.normalize import compact, fold, lemma_key

# ── roles ────────────────────────────────────────────────────────────────
ROLE_METRIC = "metric"
ROLE_DIMENSION = "dimension"
ROLE_DATE = "date"
ROLE_IDENTIFIER = "identifier"
ROLE_FREE_TEXT = "free_text"
ROLE_UNREVIEWED_NUMERIC = "unreviewed_numeric"

# ── approval ─────────────────────────────────────────────────────────────
APPROVED = "approved"
PENDING = "pending"
REJECTED = "rejected"

# Aggregations the engine can actually compute for a field, per role.
_KIND_AGGREGATIONS = {
    "metric": ("SUM", "AVG", "MIN", "MAX", "COUNT", "COUNT_DISTINCT"),
    "date": (),
    "dimension": (),
    "identifier": (),
    "free_text": (),
    "unreviewed_numeric": (),
}

_MAX_ALIAS_TOKENS = 4

# Words that appear inside many English labels and therefore identify nothing.
_EN_LABEL_STOPWORDS = frozenset(
    {
        "total", "average", "mean", "median", "count", "counts", "number",
        "recorded", "per", "the", "and", "of", "for", "distinct", "share",
        "cumulative", "growth", "outlier", "groups", "values", "value",
    }
)


@dataclass(frozen=True)
class FieldSpec:
    """One recognised field: a metric, a dimension, a date or a blocked column."""

    id: str
    label_ar: str
    label_en: str
    role: str
    dataset: str
    data_type: str
    aliases: tuple[str, ...] = ()
    description: str = ""
    group: str = ""
    allowed_operations: tuple[str, ...] = ()
    aggregation: str = ""
    sensitivity: str = "normal"
    approval: str = APPROVED
    groupable: bool = False
    json_key: str = ""
    origin: str = "mapping"
    unit: str = ""
    operation: str = ""
    # Physical column the field reads, when the host declares one. Resolution
    # and filtering must read the same column the analytics engine groups by.
    column: str = ""

    @property
    def queryable(self) -> bool:
        """Only an approved field may appear in a plan."""
        return self.approval == APPROVED and self.role in (
            ROLE_METRIC,
            ROLE_DIMENSION,
            ROLE_DATE,
        )

    @property
    def is_metric(self) -> bool:
        return self.role == ROLE_METRIC and self.queryable

    @property
    def is_dimension(self) -> bool:
        return self.role == ROLE_DIMENSION and self.queryable

    @property
    def is_date(self) -> bool:
        return self.role == ROLE_DATE and self.queryable

    def label(self, language: str = "ar") -> str:
        return self.label_en if language == "en" and self.label_en else self.label_ar or self.id

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label_ar": self.label_ar,
            "label_en": self.label_en,
            "role": self.role,
            "dataset": self.dataset,
            "data_type": self.data_type,
            "aliases": list(self.aliases),
            "description": self.description,
            "group": self.group,
            "allowed_operations": list(self.allowed_operations),
            "aggregation": self.aggregation,
            "sensitivity": self.sensitivity,
            "approval": self.approval,
            "groupable": self.groupable,
            "origin": self.origin,
            "unit": self.unit,
            "operation": self.operation,
        }


@dataclass(frozen=True)
class AliasHit:
    """One alias occurrence in a question."""

    field_id: str
    alias: str
    start: int
    end: int
    token_start: int
    token_end: int
    tier: str  # exact | lemma
    confidence: float


@dataclass
class CatalogStats:
    fields: int = 0
    metrics: int = 0
    dimensions: int = 0
    identifiers: int = 0
    unreviewed: int = 0
    aliases: int = 0
    version: str = ""


class SemanticCatalog:
    """Immutable, indexed view of approved metadata for one registry version."""

    def __init__(
        self,
        *,
        fields: Sequence[FieldSpec],
        version: str = "",
        terminology: dict[str, str] | None = None,
    ):
        self.version = version
        self.terminology = dict(terminology or {})
        self.fields: dict[str, FieldSpec] = {spec.id: spec for spec in fields}
        self._by_role: dict[str, list[FieldSpec]] = {}
        for spec in self.fields.values():
            self._by_role.setdefault(spec.role, []).append(spec)
        self._alias_index: dict[str, list[tuple[int, str, str]]] = {}
        self._lemma_index: dict[str, list[tuple[int, str, str]]] = {}
        self._loose_index: dict[str, list[tuple[int, str, str]]] = {}
        self._label_phrases: dict[tuple[str, ...], list[str]] = {}
        self._build_indexes()

    # ── construction ──
    def _build_indexes(self) -> None:
        """Bucket every alias by its first token, longest first."""
        alias_keys = 0
        for spec in self.fields.values():
            if not spec.queryable:
                continue
            seen: set[str] = set()
            candidates: list[str] = [
                spec.id.replace("_", " "),
                spec.label_ar,
                spec.label_en,
                *spec.aliases,
            ]
            for candidate in candidates:
                words = _alias_words(candidate)
                if not words:
                    continue
                if len(words) > _MAX_ALIAS_TOKENS:
                    words = words[:_MAX_ALIAS_TOKENS]
                joined = " ".join(words)
                if joined in seen:
                    continue
                seen.add(joined)
                alias_keys += 1
                head = words[0]
                self._alias_index.setdefault(head, []).append(
                    (len(words), joined, spec.id)
                )
                # Index the lemma even when it equals the head: that entry is
                # what lets "branches" reach the "Branch" alias.
                lemma_head = lemma_key(words[0])
                if lemma_head:
                    bucket = self._lemma_index.setdefault(lemma_head, [])
                    if not any(item[2] == spec.id and item[1] == joined for item in bucket):
                        bucket.append((len(words), joined, spec.id))
        # English labels are noun phrases ("Service category", "Average
        # participants per task"). A user typing one content word should hit
        # them, so each distinctive word of a Latin label is indexed at a lower
        # tier. Arabic labels are not split this way: a single Arabic word is
        # usually shared by several levels of the activity hierarchy.
        for spec in self.fields.values():
            if not spec.queryable or not spec.label_en:
                continue
            for word in spec.label_en.split():
                key = compact(word)
                if len(key) < 4 or key in _EN_LABEL_STOPWORDS:
                    continue
                for variant in {key, lemma_key(key)}:
                    if not variant or len(variant) < 4:
                        continue
                    bucket = self._loose_index.setdefault(variant, [])
                    if not any(item[2] == spec.id for item in bucket):
                        bucket.append((1, variant, spec.id))
            # Consecutive label words, so a two- or three-word slice of a label
            # can be matched as a phrase.
            words = [compact(word) for word in spec.label_en.split() if compact(word)]
            for size in (2, 3):
                for index in range(len(words) - size + 1):
                    key = tuple(words[index : index + size])
                    bucket = self._label_phrases.setdefault(key, [])
                    if spec.id not in bucket:
                        bucket.append(spec.id)
        self._vocabulary = _build_vocabulary(self.fields.values())
        self._alias_count = alias_keys

    def is_vocabulary(self, word: str) -> bool:
        """True when the word belongs to a catalog label or alias.

        A word that describes a field (``classification`` in "activity
        classification") is not a data value. Refusing it as a filter value keeps
        the parser from turning a half-matched label into an invented filter.
        """
        key = compact(word)
        return bool(key) and (key in self._vocabulary or lemma_key(key) in self._vocabulary)

    def stats(self) -> CatalogStats:
        return CatalogStats(
            fields=len(self.fields),
            metrics=len(self._by_role.get(ROLE_METRIC, ())),
            dimensions=len(self._by_role.get(ROLE_DIMENSION, ())),
            identifiers=len(self._by_role.get(ROLE_IDENTIFIER, ()))
            + len(self._by_role.get(ROLE_FREE_TEXT, ())),
            unreviewed=len(self._by_role.get(ROLE_UNREVIEWED_NUMERIC, ())),
            aliases=self._alias_count,
            version=self.version,
        )

    # ── lookups ──
    def field(self, field_id: str) -> FieldSpec | None:
        return self.fields.get(field_id)

    def metrics(self) -> list[FieldSpec]:
        return list(self._by_role.get(ROLE_METRIC, ()))

    def dimensions(self) -> list[FieldSpec]:
        """Money shape: only approved, groupable qualities."""
        return [spec for spec in self._by_role.get(ROLE_DIMENSION, ()) if spec.queryable]

    def dates(self) -> list[FieldSpec]:
        return list(self._by_role.get(ROLE_DATE, ()))

    def metrics_for(self, dataset: str) -> list[FieldSpec]:
        return [spec for spec in self.metrics() if spec.dataset == dataset]

    def datasets(self) -> list[str]:
        return sorted({spec.dataset for spec in self.fields.values()})

    def default_date_field(self) -> FieldSpec | None:
        """The dataset's canonical date dimension (``kind == "date"``)."""
        for spec in self.dates():
            if spec.data_type == "date":
                return spec
        return None

    def default_month_field(self) -> FieldSpec | None:
        for spec in self._by_role.get(ROLE_DIMENSION, ()):
            if spec.data_type == "month" and spec.queryable:
                return spec
        return None

    # ── alias scanning ──
    def match_at(self, tokens: Sequence, position: int) -> AliasHit | None:
        """Longest alias matching *starting exactly at* ``position``.

        The parser walks the token stream once and asks this at each position,
        so a question costs one dictionary probe per token rather than a scan
        over the whole catalog.
        """
        if position >= len(tokens):
            return None
        token = tokens[position]
        if not token.is_word:
            return None
        buckets = [self._alias_index.get(token.text)]
        lemma = lemma_key(token.text)
        if lemma and lemma != token.text:
            buckets.append(self._lemma_index.get(lemma))
        for index, bucket in enumerate(buckets):
            if not bucket:
                continue
            tier = "exact" if index == 0 else "lemma"
            confidence = 1.0 if index == 0 else 0.72
            for size, alias, field_id in bucket:
                if position + size > len(tokens):
                    continue
                span = tokens[position : position + size]
                if not all(item.is_word for item in span):
                    continue
                if " ".join(item.text for item in span) != alias:
                    continue
                return AliasHit(
                    field_id=field_id,
                    alias=alias,
                    start=tokens[position].start,
                    end=tokens[position + size - 1].end,
                    token_start=position,
                    token_end=position + size,
                    tier=tier,
                    confidence=confidence,
                )
        return None

    def candidates_at(self, tokens: Sequence, position: int) -> list[AliasHit]:
        """Every field whose alias matches ``position`` at the longest size.

        ``count of branches`` and ``branches`` can both name a field; the caller
        decides using the surrounding grammar, which is why an aggregation cue
        selects the metric and a bare mention selects the dimension.
        """
        if position >= len(tokens) or not tokens[position].is_word:
            return []
        token = tokens[position]
        buckets: list[tuple[str, float, list]] = [
            ("exact", 1.0, self._alias_index.get(token.text) or [])
        ]
        lemma = lemma_key(token.text)
        if lemma:
            buckets.append(("lemma", 0.72, self._lemma_index.get(lemma) or []))

        hits: list[AliasHit] = []
        seen: set[str] = set()
        for tier, confidence, bucket in buckets:
            if not bucket:
                continue
            best_size = 0
            matched: list[tuple[int, str, str]] = []
            for size, alias, field_id in bucket:
                if field_id in seen:
                    continue
                if position + size > len(tokens):
                    continue
                span = tokens[position : position + size]
                if not all(item.is_word or item.is_number for item in span):
                    continue
                # The lemma tier compares stems on both sides, which is what
                # lets "branches" reach the "branch" alias and "الفروع" reach
                # "فرع". Multi-word aliases fall back to the exact comparison.
                if tier == "lemma":
                    matched_text = " ".join(lemma_key(item.text) for item in span)
                else:
                    matched_text = " ".join(item.text for item in span)
                if matched_text != alias:
                    continue
                if size > best_size:
                    best_size = size
                    matched = [(size, alias, field_id)]
                elif size == best_size:
                    matched.append((size, alias, field_id))
            for size, alias, field_id in matched:
                seen.add(field_id)
                hits.append(
                    AliasHit(
                        field_id=field_id,
                        alias=alias,
                        start=tokens[position].start,
                        end=tokens[position + size - 1].end,
                        token_start=position,
                        token_end=position + size,
                        tier=tier,
                        confidence=confidence,
                    )
                )

        if not hits:
            hits = self._phrase_hits(tokens, position) or self._loose_hits(tokens, position)
        return hits

    def _phrase_hits(self, tokens: Sequence, position: int) -> list[AliasHit]:
        """A run of label words, matched as a phrase ("service counts").

        English labels are phrases; matching them word by word loses the phrase.
        Consecutive label bigrams and trigrams are indexed once, so this is a
        dictionary probe per window rather than a scan of the catalog.
        """
        for size in (3, 2):
            if position + size > len(tokens):
                continue
            span = tokens[position : position + size]
            if not all(item.is_word for item in span):
                continue
            key = tuple(compact(item.text) for item in span)
            field_ids = self._label_phrases.get(key)
            if not field_ids:
                continue
            return [
                AliasHit(
                    field_id=field_id,
                    alias=" ".join(key),
                    start=span[0].start,
                    end=span[-1].end,
                    token_start=position,
                    token_end=position + size,
                    tier="phrase",
                    confidence=0.85,
                )
                for field_id in field_ids
            ]
        return []

    def _loose_hits(self, tokens: Sequence, position: int) -> list[AliasHit]:
        """English label words, ranked by how much of the label the question uses.

        A lone word such as ``category`` appears in several labels. The label
        whose *other* words also occur in the question is the one meant, which is
        what makes ``service counts by category`` resolve to the service fields
        rather than to the activity ones.
        """
        token = tokens[position]
        keys = [token.text, lemma_key(token.text)]
        candidate_ids: list[str] = []
        for key in keys:
            for _size, _alias, field_id in self._loose_index.get(key) or []:
                if field_id not in candidate_ids:
                    candidate_ids.append(field_id)
        if not candidate_ids:
            return []
        question_words = {item.text for item in tokens if item.is_word}
        question_words.update(lemma_key(item.text) for item in tokens if item.is_word)

        def overlap(field_id: str) -> tuple[int, int]:
            spec = self.fields.get(field_id)
            label_words = [
                compact(word)
                for word in (spec.label_en if spec else "").split()
                if compact(word)
            ]
            score = sum(
                1
                for word in label_words
                if word in question_words or lemma_key(word) in question_words
            )
            # Most of the label present wins; a shorter label is more specific
            # than a longer one that merely contains the same word.
            return (-score, len(label_words))

        # Every plausible field is returned: the grammar decides which role the
        # sentence is asking for (a measure, or the grouping field). The sort is
        # stable, so equal scores keep the registry's own declaration order.
        ranked = sorted(candidate_ids, key=overlap)[:4]
        return [
            AliasHit(
                field_id=field_id,
                alias=token.text,
                start=token.start,
                end=token.end,
                token_start=position,
                token_end=position + 1,
                tier="loose",
                confidence=0.6,
            )
            for field_id in ranked
        ]

    def scan(
        self,
        tokens: Sequence,
    ) -> list[AliasHit]:
        """Longest-match scan of the token stream against the alias index.

        Matches never overlap: the scan consumes the tokens it matched, so
        ``غير المتطوعين`` cannot also report ``المتطوعين``.
        """
        hits: list[AliasHit] = []
        position = 0
        count = len(tokens)
        while position < count:
            token = tokens[position]
            if not token.is_word:
                position += 1
                continue
            matched = None
            for tier, index, confidence in (
                ("exact", self._alias_index, 1.0),
                ("lemma", self._lemma_index, 0.72),
            ):
                bucket = index.get(token.text) or index.get(lemma_key(token.text))
                if tier == "lemma":
                    bucket = self._lemma_index.get(lemma_key(token.text))
                else:
                    bucket = self._alias_index.get(token.text)
                if not bucket:
                    continue
                for size, alias, field_id in bucket:
                    if position + size > count:
                        continue
                    span = tokens[position : position + size]
                    if not all(item.is_word for item in span):
                        continue
                    if " ".join(item.text for item in span) != alias:
                        continue
                    matched = (field_id, alias, size, tier, confidence)
                    break
                if matched:
                    break
            if not matched:
                position += 1
                continue
            field_id, alias, size, tier, confidence = matched
            hits.append(
                AliasHit(
                    field_id=field_id,
                    alias=alias,
                    start=tokens[position].start,
                    end=tokens[position + size - 1].end,
                    token_start=position,
                    token_end=position + size,
                    tier=tier,
                    confidence=confidence,
                )
            )
            position += size
        return hits


def _build_vocabulary(specs) -> set[str]:
    words: set[str] = set()
    for spec in specs:
        for text in (spec.label_ar, spec.label_en, *spec.aliases):
            for word in str(text or "").replace("_", " ").split():
                key = compact(word)
                if len(key) >= 3:
                    words.add(key)
                    lemma = lemma_key(key)
                    if lemma:
                        words.add(lemma)
    return words


def _alias_words(candidate: str) -> list[str]:
    """Tokenize an alias the same way questions are tokenized."""
    cleaned = compact(candidate)
    if not cleaned:
        return []
    # ``compact`` removed the spaces; re-split using the title/label form.
    words = [word for word in fold(candidate).replace("_", " ").split(" ") if word]
    if words:
        return [compact(word) for word in words if compact(word)]
    return [cleaned]


# ─────────────────────────── builder ───────────────────────────
def _metric_data_type(agg: str) -> str:
    return "numeric" if agg.upper() in ("SUM", "AVG") else "count"


def build_catalog(
    registry,
    *,
    repository=None,
    glossary: Sequence[dict] | None = None,
    language: str = "ar",
) -> SemanticCatalog:
    """Derive the catalog from the live registry, discovered fields and glossary.

    Nothing here is specific to a host: the only inputs are the registry, the
    optional repository (for discovered fields) and the approved glossary.
    """
    specs: list[FieldSpec] = []
    version = getattr(registry, "catalog_version", "")

    # 1. mapping metrics
    for metric in getattr(registry, "metrics", {}).values():
        hints = tuple(registry.hints.get(metric.id, ())) if hasattr(registry, "hints") else ()
        aggregation = (metric.agg or "COUNT").upper()
        specs.append(
            FieldSpec(
                id=metric.id,
                label_ar=metric.label_ar,
                label_en=metric.label_en,
                role=ROLE_METRIC,
                dataset=metric.dataset,
                data_type=_metric_data_type(aggregation),
                aliases=hints,
                description=metric.description,
                allowed_operations=_KIND_AGGREGATIONS[ROLE_METRIC],
                aggregation=aggregation,
                groupable=False,
                json_key=getattr(metric, "json_key", ""),
                origin="mapping",
                unit=metric.unit,
                operation=getattr(metric, "operation", ""),
                column=getattr(metric, "column", "") or getattr(metric, "physical", ""),
            )
        )

    # 2. mapping dimensions
    for dimension in getattr(registry, "dimensions", {}).values():
        hints = (
            tuple(registry.dimension_hints.get(dimension.id, ()))
            if hasattr(registry, "dimension_hints")
            else ()
        )
        role = ROLE_DATE if dimension.kind in ("date", "month") else ROLE_DIMENSION
        specs.append(
            FieldSpec(
                id=dimension.id,
                label_ar=dimension.label_ar,
                label_en=dimension.label_en,
                role=role,
                dataset=dimension.dataset,
                data_type=dimension.kind,
                aliases=hints,
                description=dimension.description,
                group=dimension.group,
                allowed_operations=(("between",) if role == ROLE_DATE else ("in", "not_in")),
                sensitivity="identifier" if _looks_like_identifier(dimension.id) else "normal",
                groupable=role == ROLE_DIMENSION,
                json_key=getattr(dimension, "json_key", ""),
                origin=getattr(dimension, "origin", "mapping"),
                column=getattr(dimension, "column", "") or getattr(dimension, "physical", ""),
            )
        )

    # 3. discovered source fields that are *not* already mapped
    known = {spec.id for spec in specs}
    if repository is not None:
        try:
            discovered = repository.source_fields()
        except Exception:  # noqa: BLE001 - a missing catalog means no extras
            discovered = []
        for item in discovered:
            field_id = str(item.get("field_id") or "")
            header = str(item.get("header") or "").strip()
            if not field_id or not header or field_id in known:
                continue
            status = str(item.get("status") or "").lower()
            kind = str(item.get("kind") or "").lower()
            approval = APPROVED if status == APPROVED else (
                REJECTED if status == REJECTED else PENDING
            )
            # The same rule the registry uses decides whether this field is
            # analysable at all. A field the registry skips is described to the
            # parser as something it must not match.
            usage = field_usage(item)
            if usage is None:
                role = (
                    ROLE_UNREVIEWED_NUMERIC
                    if kind == "numeric"
                    else ROLE_IDENTIFIER
                    if kind == "identifier"
                    else ROLE_FREE_TEXT
                )
                aggregation = ""
            else:
                role, aggregation = usage
            # The Owner's labels and aliases are what may be matched; the raw
            # header is only a fallback for a field approved without relabelling.
            label_ar = str(item.get("label_ar") or "").strip() or header
            label_en = str(item.get("label_en") or "").strip() or header
            aliases = tuple(
                dict.fromkeys(
                    [
                        *(
                            str(alias).strip()
                            for alias in (item.get("aliases") or [])
                            if str(alias).strip()
                        ),
                        label_ar,
                        label_en,
                        header,
                    ]
                )
            )
            specs.append(
                FieldSpec(
                    id=field_id,
                    label_ar=label_ar,
                    label_en=label_en,
                    role=role,
                    dataset="tasks",
                    data_type=kind or "text",
                    aliases=aliases,
                    description=str(item.get("reason") or ""),
                    group="حقول المصدر" if language != "en" else "Source fields",
                    allowed_operations=_KIND_AGGREGATIONS.get(role, ()),
                    aggregation=aggregation,
                    sensitivity="identifier" if role == ROLE_IDENTIFIER else "normal",
                    approval=approval,
                    groupable=role == ROLE_DIMENSION,
                    json_key=field_id,
                    origin="source_schema",
                )
            )

    # 4. approved glossary phrases become high-priority aliases of their value's
    #    dimension, so a defined business term resolves without guessing.
    if glossary:
        by_dimension: dict[str, list[str]] = {}
        for item in glossary:
            dimension = str(item.get("canonical_dimension") or "")
            phrase = str(item.get("canonical_phrase") or "").strip()
            aliases = [str(alias).strip() for alias in (item.get("aliases") or []) if str(alias).strip()]
            if dimension and phrase:
                by_dimension.setdefault(dimension, []).extend([phrase, *aliases])
        specs = [
            spec
            if spec.id not in by_dimension
            else _with_aliases(spec, tuple(dict.fromkeys([*spec.aliases, *by_dimension[spec.id]])))
            for spec in specs
        ]

    return SemanticCatalog(
        fields=specs,
        version=version,
        terminology=getattr(registry, "terminology", {}) or {},
    )


def _with_aliases(spec: FieldSpec, aliases: tuple[str, ...]) -> FieldSpec:
    from dataclasses import replace

    return replace(spec, aliases=aliases)


def _looks_like_identifier(field_id: str) -> bool:
    lowered = field_id.lower()
    return lowered.endswith("_code") or lowered.endswith("_id") or lowered.endswith("_row_id")


# ─────────────────────────── cache ───────────────────────────
_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple, SemanticCatalog] = {}
_CACHE_LIMIT = 8


def catalog_for(registry, *, repository=None, glossary=None) -> SemanticCatalog:
    """Return the catalog for a registry version, building it at most once.

    Rebuilding the semantic index on every question would add milliseconds to
    each request for no reason: the catalog is a pure function of the registry
    version, the discovered-field approval state and the glossary.
    """
    version = getattr(registry, "catalog_version", "")
    approval_state = ""
    if repository is not None:
        try:
            approval_state = "|".join(
                f"{item.get('field_id')}:{item.get('status')}"
                for item in sorted(repository.source_fields(), key=lambda row: str(row.get("field_id")))
            )
        except Exception:  # noqa: BLE001
            approval_state = ""
    glossary_state = ""
    if glossary:
        glossary_state = "|".join(
            sorted(str(item.get("canonical_phrase") or "") for item in glossary)
        )
    key = (id(registry), version, hash(approval_state), hash(glossary_state))
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
    if cached is not None:
        return cached
    catalog = build_catalog(registry, repository=repository, glossary=glossary)
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = catalog
    return catalog


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


__all__ = [
    "APPROVED",
    "AliasHit",
    "CatalogStats",
    "FieldSpec",
    "PENDING",
    "REJECTED",
    "ROLE_DATE",
    "ROLE_DIMENSION",
    "ROLE_FREE_TEXT",
    "ROLE_IDENTIFIER",
    "ROLE_METRIC",
    "ROLE_UNREVIEWED_NUMERIC",
    "SemanticCatalog",
    "build_catalog",
    "catalog_for",
    "clear_cache",
]
