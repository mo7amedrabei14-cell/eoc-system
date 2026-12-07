"""Entity resolution against real values in the published snapshot.

The parser must recognise ``الجيزة`` because the branch column contains it — not
because a list of governorates was typed into a source file. Values are read
from the published snapshot only, through the same validated adapter the
analytics engine uses, with bound parameters and a hard row cap. They are never
sent anywhere.

Matching is deterministic and tiered, and it refuses to guess: two values that
score within :data:`AMBIGUITY_MARGIN` of each other produce a clarification
instead of a coin flip.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from difflib import SequenceMatcher

from intelligence.nlu.catalog import FieldSpec
from intelligence.nlu.normalize import compact, fold, lemma_key

MAX_VALUES_PER_FIELD = 400

# Letters that Arabic writes several ways but readers treat as one. Folding them
# is what lets ``طارئة`` match a stored ``طارئ`` without a per-word table.
_HAMZA_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي"})
_TRAILING_WEAK = ("ه", "ي", "و")
AMBIGUITY_MARGIN = 0.06
MIN_ACCEPT = 0.80

#: Verified English -> Arabic value dictionary.
#:
#: An English name is only used when the Arabic value it names is *actually
#: present* in the field being resolved, so this can never invent an entity that
#: the snapshot does not contain. It exists because operators write
#: "tasks in Cairo" as often as "عدد المهام في القاهرة"; without it the correct
#: question would be refused as an unknown value.
VALUE_ALIASES: dict[str, tuple[str, ...]] = {
    "cairo": ("القاهرة",),
    "giza": ("الجيزة",),
    "alexandria": ("الإسكندرية",),
    "alex": ("الإسكندرية",),
    "dakahlia": ("الدقهلية",),
    "sharqia": ("الشرقية",),
    "qalyubia": ("القليوبية",),
    "monufia": ("المنوفية",),
    "gharbia": ("الغربية",),
    "beheira": ("البحيرة",),
    "kafr el sheikh": ("كفر الشيخ",),
    "damietta": ("دمياط",),
    "portsaid": ("بورسعيد", "بور سعيد"),
    "ismailia": ("الإسماعيلية",),
    "suez": ("السويس",),
    "north sinai": ("شمال سيناء",),
    "south sinai": ("جنوب سيناء",),
    "fayoum": ("الفيوم",),
    "beni suef": ("بني سويف",),
    "minya": ("المنيا",),
    "assiut": ("أسيوط",),
    "sohag": ("سوهاج",),
    "qena": ("قنا",),
    "luxor": ("الأقصر",),
    "aswan": ("أسوان",),
    "red sea": ("البحر الأحمر",),
    "new valley": ("الوادي الجديد",),
    "matrouh": ("مطروح",),
    "family": ("أسر",),
    "families": ("أسر",),
    "children": ("أطفال",),
    "child": ("أطفال",),
    "elderly": ("مسنون",),
    "patients": ("مرضى",),
}


@dataclass(frozen=True)
class ValueMatch:
    value: str  # the value exactly as stored in the snapshot
    score: float
    tier: str  # exact | folded | lemma | fuzzy


@dataclass
class Resolution:
    """The outcome of resolving one surface against one dimension.

    ``missing`` means "the value is not there". ``incomplete`` means "the index
    was capped, so absence is not proven". ``unavailable`` means "the source
    could not be read at all". The three are never collapsed into one another:
    the product must not tell an operator a branch does not exist because a
    query failed or a LIMIT was reached.
    """

    surface: str
    dimension: str
    match: ValueMatch | None = None
    candidates: tuple[ValueMatch, ...] = ()
    incomplete: bool = False
    unavailable: bool = False

    @property
    def ambiguous(self) -> bool:
        return self.match is None and len(self.candidates) > 1

    @property
    def missing(self) -> bool:
        return (
            self.match is None
            and not self.candidates
            and not self.incomplete
            and not self.unavailable
        )


class ValueIndex:
    """Folded index over one dimension's distinct values."""

    def __init__(
        self, values: list[str], *, truncated: bool = False, unavailable: bool = False
    ):
        self.values = [value for value in dict.fromkeys(values) if str(value).strip()]
        self.truncated = truncated
        # A failed read is not an empty field. It is kept separate so callers can
        # say "the values could not be read" instead of "no such value".
        self.unavailable = unavailable
        self._entries: list[tuple[str, str, str, str]] = []
        for value in self.values:
            self._entries.append(
                (value, fold(value), compact(value), lemma_key(value))
            )
        self._by_compact: dict[str, str] = {}
        self._by_fold: dict[str, list[str]] = {}
        self._by_lemma: dict[str, list[str]] = {}
        self._by_skeleton: dict[str, list[str]] = {}
        for value, folded, comp, lemma in self._entries:
            self._by_compact.setdefault(comp, value)
            self._by_fold.setdefault(folded, []).append(value)
            self._by_lemma.setdefault(lemma, []).append(value)
            skeleton = _skeleton(folded)
            if len(skeleton) >= 3:
                self._by_skeleton.setdefault(skeleton, []).append(value)

    def resolve(self, surface: str) -> Resolution:
        key_compact = compact(surface)
        key_fold = fold(surface)
        key_lemma = lemma_key(surface)
        result = Resolution(
            surface=surface,
            dimension="",
            incomplete=self.truncated,
            unavailable=self.unavailable,
        )
        if not key_compact:
            return result

        # Tier 0: a verified English name whose Arabic value is present here.
        # Only an existing stored value can be returned, never a fabricated one.
        for alias in value_alias_candidates(surface):
            stored = self._by_compact.get(compact(alias))
            if stored is not None:
                result.match = ValueMatch(stored, 0.98, "alias")
                return result

        # Tier 1: identical after folding and whitespace removal.
        exact = self._by_compact.get(key_compact)
        if exact is not None:
            result.match = ValueMatch(exact, 1.0, "exact")
            return result
        folded = self._by_fold.get(key_fold) or []
        if len(folded) == 1:
            result.match = ValueMatch(folded[0], 0.99, "folded")
            return result
        if len(folded) > 1:
            result.candidates = tuple(ValueMatch(v, 0.99, "folded") for v in folded)
            return result

        # Tier 2: light morphology (``الفروع`` vs ``فرع``).
        lemmas = self._by_lemma.get(key_lemma) or []
        if len(lemmas) == 1:
            result.match = ValueMatch(lemmas[0], 0.86, "lemma")
            return result
        if len(lemmas) > 1:
            result.candidates = tuple(ValueMatch(v, 0.86, "lemma") for v in lemmas)
            return result

        # Tier 3: the same word written with different hamza/ta-marbuta forms
        # (``طارئة`` vs ``طارئ``, ``القاهرة`` vs ``القاهره``).
        skeleton = _skeleton(fold(surface))
        if len(skeleton) >= 3:
            matches = self._by_skeleton.get(skeleton) or []
            if len(matches) == 1:
                result.match = ValueMatch(matches[0], 0.9, "skeleton")
                return result
            if len(matches) > 1:
                result.candidates = tuple(ValueMatch(v, 0.9, "skeleton") for v in matches)
                return result

        # Tier 4: measured similarity, bounded and reported.
        scored: list[ValueMatch] = []
        for value, folded_value, _comp, _lemma in self._entries:
            score = _similarity(key_fold, folded_value)
            if score >= MIN_ACCEPT:
                scored.append(ValueMatch(value, round(score * 0.92, 4), "fuzzy"))
        if not scored:
            return result
        scored.sort(key=lambda item: -item.score)
        if len(scored) > 1 and abs(scored[0].score - scored[1].score) <= AMBIGUITY_MARGIN:
            result.candidates = tuple(scored[:5])
            return result
        result.match = scored[0]
        return result

    def __contains__(self, value: str) -> bool:
        return compact(value) in self._by_compact


def value_alias_candidates(surface: str) -> tuple[str, ...]:
    """Arabic values named by an English surface, if it is a verified alias."""
    key = " ".join(str(surface or "").strip().lower().replace("_", " ").split())
    if not key:
        return ()
    return VALUE_ALIASES.get(key, ())


def _skeleton(folded: str) -> str:
    """A spelling-insensitive key: no hamza forms, no weak final letter."""
    value = folded.translate(_HAMZA_FOLD).replace("ء", "")
    value = "".join(ch for ch in value if not ch.isspace())
    # The definite article is not part of the word a reader recognises.
    if value.startswith("ال") and len(value) > 4:
        value = value[2:]
    while len(value) > 3 and value[-1] in _TRAILING_WEAK:
        value = value[:-1]
    return value


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    # A value that *contains* the surface as whole tokens is a strong signal
    # ("شبين القناطر" for "شبين"). A substring inside a longer word is not.
    if f" {left} " in f" {right} " or right.startswith(f"{left} ") or right.endswith(f" {left}"):
        return 0.93
    return SequenceMatcher(None, left, right).ratio()


class DistinctValueProvider:
    """Reads distinct values for one approved categorical field.

    Only the published snapshot is queried. A field without a published
    snapshot yields no values, so resolution degrades to "unknown value" rather
    than to a stale or unpublished read.
    """

    def __init__(self, *, adapter, registry, repository=None, namespace: str = "intelligence"):
        self.adapter = adapter
        self.registry = registry
        self.repository = repository
        self.namespace = namespace
        self._cache: dict[tuple, ValueIndex] = {}
        self._lock = threading.Lock()

    def _published_snapshot(self) -> int | None:
        if self.repository is None:
            return None
        try:
            record = self.repository.latest_published()
        except Exception:  # noqa: BLE001
            return None
        return getattr(record, "snapshot_id", None) if record is not None else None

    def _cache_key(self, field: FieldSpec, snapshot_id: int | None) -> tuple:
        """Cache identity: the field, the snapshot *and* the catalog version.

        A cached index is only valid for the metadata that produced it. If the
        Owner re-labels or re-points a field, or a new snapshot is published,
        the key changes and the stale index can never answer a question.
        """
        return (
            field.id,
            field.dataset,
            field.column,
            field.json_key,
            snapshot_id,
            str(getattr(self.registry, "catalog_version", "")),
        )

    def index(self, field: FieldSpec) -> ValueIndex:
        snapshot_id = self._published_snapshot()
        key = self._cache_key(field, snapshot_id)
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached

        dataset = self.registry.dataset(field.dataset) if field.dataset else None
        if dataset is None or (snapshot_id is None and not dataset.is_live):
            # No readable source. This is reported as unavailable and is *not*
            # cached: the source can become available again.
            return ValueIndex([], unavailable=True)

        try:
            values, truncated = self._query(field, dataset, snapshot_id)
        except Exception:  # noqa: BLE001 - resolution must not break a question
            # A failed read is not an empty field: surface it and do not cache it.
            return ValueIndex([], unavailable=True)

        index = ValueIndex(values, truncated=truncated)
        with self._lock:
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[key] = index
        return index

    def _query(self, field: FieldSpec, dataset, snapshot_id: int | None):
        quote = self.adapter.quote
        physical = field.column or (dataset.physical(field.id) if field.origin == "mapping" else "")
        # A dimension read from the JSON ``extras`` column goes through the
        # adapter's JSON accessor; a mapped dimension reads its own column.
        if field.json_key:
            root = dataset.physical("extras") if "extras" in dataset.columns else "extras"
            expression = self.adapter.json_text(f"t.{quote(root)}", field.json_key)
        else:
            expression = f"t.{quote(physical or field.id)}"

        where = ["1 = 1"]
        params: list = []
        if snapshot_id is not None and not dataset.is_live:
            where.append(f"t.{quote(dataset.snapshot_column)} = %s")
            params.append(snapshot_id)
        # The logical ``schema.object`` name is the adapter's to resolve: it
        # knows the dialect and where the installation's tables actually live.
        table_ref = (
            self.adapter.table_ref(dataset.table)
            if hasattr(self.adapter, "table_ref")
            else dataset.table
        )
        sql = (
            f"SELECT DISTINCT {expression} AS value FROM {table_ref} t "
            f"WHERE {' AND '.join(where)} AND {expression} IS NOT NULL "
            f"LIMIT {MAX_VALUES_PER_FIELD + 1}"
        )
        rows = self.adapter.query(sql, params, timeout_ms=4000)
        values = [str(row[0]) for row in rows if row and row[0] is not None]
        truncated = len(values) > MAX_VALUES_PER_FIELD
        return values[:MAX_VALUES_PER_FIELD], truncated

    def resolve(self, surface: str, field: FieldSpec) -> Resolution:
        resolution = self.index(field).resolve(surface)
        resolution.dimension = field.id
        return resolution

    def suggest(self, prefix: str, field: FieldSpec, limit: int = 6) -> list[str]:
        key = compact(prefix)
        if not key:
            return []
        return [
            value
            for value in self.index(field).values
            if key in compact(value)
        ][:limit]


def values_of(adapter, registry, field: FieldSpec, *, repository=None) -> list[str]:
    """Convenience wrapper used by tests and the owner UI."""
    return DistinctValueProvider(
        adapter=adapter, registry=registry, repository=repository
    ).index(field).values


__all__ = [
    "AMBIGUITY_MARGIN",
    "DistinctValueProvider",
    "Resolution",
    "VALUE_ALIASES",
    "ValueIndex",
    "ValueMatch",
    "value_alias_candidates",
    "values_of",
]
