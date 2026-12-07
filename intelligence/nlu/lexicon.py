"""Structural lexicon.

This module knows *grammar words* — ``حسب``, ``بدون``, ``أعلى``, ``compare`` — not
business vocabulary. Business vocabulary (metric names, branch names, column
labels) always comes from the semantic catalog at runtime, which is what keeps
the parser extensible without editing a word list.

The output is a flat stream of :class:`Chunk` values in token order. The grammar
in :mod:`intelligence.nlu.grammar` consumes that stream; it never looks at raw
characters, so a new phrasing is understood by combining known markers, not by
adding a sentence template.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

from intelligence.nlu.catalog import (
    ROLE_DATE,
    ROLE_DIMENSION,
    ROLE_FREE_TEXT,
    ROLE_IDENTIFIER,
    ROLE_METRIC,
    ROLE_UNREVIEWED_NUMERIC,
    SemanticCatalog,
)
from intelligence.nlu.normalize import fold, is_negation, lemma_key
from intelligence.nlu.tokens import Token


class ChunkKind(str, Enum):
    METRIC = "metric"
    DIMENSION = "dimension"
    DATE_FIELD = "date_field"
    UNREVIEWED = "unreviewed"
    BLOCKED = "blocked"
    TIME = "time"
    NUMBER = "number"
    AGG = "agg"
    GROUP = "group"
    FILTER = "filter"
    NEGATION = "negation"
    TOP = "top"
    BOTTOM = "bottom"
    RANK_BY = "rank_by"
    ORDER = "order"
    ORDER_ASC = "order_asc"
    ORDER_DESC = "order_desc"
    COMPARE = "compare"
    TREND = "trend"
    QUALITY = "quality"
    RECORDS = "records"
    UNSUPPORTED_OP = "unsupported_op"
    CONJ = "conj"
    STOP = "stop"
    WORD = "word"


@dataclass(frozen=True)
class Chunk:
    kind: ChunkKind
    text: str
    start: int
    end: int
    token_start: int
    token_end: int
    payload: str = ""
    confidence: float = 1.0

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Chunk({self.kind.value}:{self.text!r})"


# ── marker tables ────────────────────────────────────────────────────────
# Longest phrase wins, so multi-word markers are listed before their heads.
_MARKERS: dict[ChunkKind, tuple[str, ...]] = {
    ChunkKind.GROUP: (
        "على مستوى", "مقسمة على", "مقسم على", "موزعة على", "موزع على",
        "مقسما على", "لكل من", "لكل", "حسب", "بواسطة", "بواسطه", "تقسيم",
        "grouped by", "group by", "broken down by", "breakdown by", "by each",
        "per", "by",
    ),
    # Filter markers must never swallow a dimension: "في فرع القاهرة" is
    # FILTER + DIMENSION + VALUE, not one opaque phrase.
    # Range and inclusion words are grammar, not data: "tasks from X to Y"
    # must not leave "from" sitting in the sentence as an unknown concept.
    ChunkKind.FILTER: (
        "within", "for", "inside", "في", "بـ", "ب",
        "from", "between", "to", "since", "until", "after", "before",
        "من", "إلى", "الى", "حتى", "حتي", "بين",
    ),
    ChunkKind.TIME: (
        "نفس الفترة من العام الماضي", "same period last year",
        "الشهر اللي فات", "الشهر اللي قبله", "الشهر الماضي", "الشهر السابق",
        "last month", "previous month",
        "هذا الشهر", "الشهر الحالي", "this month", "current month",
        "الاسبوع اللي فات", "الاسبوع الماضي", "last week",
        "هذا الاسبوع", "الاسبوع الحالي", "this week",
        "العام اللي فات", "السنة اللي فاتت", "السنه اللي فاتت", "العام الماضي",
        "السنة الماضية", "السنة السابقة", "last year", "previous year",
        "هذا العام", "هذه السنة", "السنة الحالية", "this year", "current year",
        "اول امس", "day before yesterday", "امس", "yesterday", "اليوم", "today",
        "النهاردة", "النهارده", "امبارح", "امبارحه", "الاسبوع ده", "الشهر ده", "السنة دي",
        "الربع الاول", "الربع الأول", "الربع الثاني", "الربع الثالث", "الربع الرابع",
        "january", "february", "march", "april", "may", "june", "july", "august",
        "september", "october", "november", "december",
        "first quarter", "second quarter", "third quarter", "fourth quarter",
        "last 7 days", "last 30 days", "آخر 30 يوم", "آخر 7 أيام",
        "خلال الشهر", "خلال العام", "during the month", "during the year",
        "يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيو", "يونيه",
        "يوليو", "يوليه", "اغسطس", "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر",
    ),
    ChunkKind.NEGATION: (
        "ما عدا", "باستثناء", "استبعاد", "استبعد", "من غير", "بدون",
        # Egyptian negation of a request: "مش عايز القاهرة" excludes Cairo.
        "مش عايز", "مش عايزه", "مش عاوز", "مش عاوزه", "مش عايزين",
        "غير", "احذف", "امنع", "شيل", "excluding", "exclude", "except", "without", "remove",
    ),
    ChunkKind.RANK_BY: (
        "من حيث", "في ما يتعلق", "مرتبة حسب", "مرتب حسب",
        "in terms of", "ranked by", "sorted by", "ordered by",
    ),
    ChunkKind.ORDER: (
        "رتبهم", "رتبها", "رتّبهم", "رتب", "رتّب", "أعد الترتيب", "اعد الترتيب",
        "مرتبة", "مرتبه", "مرتّبة", "مرتب", "ترتيبها", "ترتيب",
        "sort them", "sort it", "sort", "sorted", "order them", "reorder",
        "arrange", "arranged",
    ),
    ChunkKind.TOP: (
        "الأعلى", "الاعلى", "أعلى", "اعلي", "أكبر", "اكبر", "أفضل", "افضل",
        "الأكثر", "الاكثر", "أكثر", "اكثر",
        "highest", "largest", "biggest", "best", "most", "top",
    ),
    ChunkKind.BOTTOM: (
        "الأقل", "الاقل", "أقل", "اقل", "أصغر", "اصغر", "أدنى", "ادنى",
        "lowest", "smallest", "least", "bottom", "worst", "fewest",
    ),
    ChunkKind.ORDER_DESC: (
        "من الأكبر للأصغر", "من الاكبر للاصغر", "من الأكبر إلى الأصغر",
        "الأكبر أولًا", "الاكبر اولا", "تنازليًا", "تنازليا", "تنازلي",
        "descending", "desc", "largest first", "highest first",
    ),
    ChunkKind.ORDER_ASC: (
        "من الأصغر للأكبر", "من الاصغر للاكبر", "من الأصغر إلى الأكبر",
        "الأصغر أولًا", "الاصغر اولا", "تصاعديًا", "تصاعديا", "تصاعدي",
        "ascending", "asc", "smallest first", "lowest first",
    ),
    ChunkKind.COMPARE: (
        "الفرق بين", "مقارنة بين", "مقارنه بين", "قارن بين",
        "compare with", "compared to", "difference between",
        "قارن", "مقارنة", "مقارنه", "مقابل", "compare", "comparison", "versus", "vs",
    ),
    ChunkKind.TREND: (
        "عبر الزمن", "على مدار الوقت", "التطور الزمني", "اتجاه زمني",
        "over time", "time series", "across time", "trend", "trends",
        "تطور", "التطور", "اتجاه", "الاتجاه", "شهري", "شهرية", "شهرياً",
        "يومي", "يومية", "أسبوعي", "اسبوعي", "monthly", "daily", "weekly", "timeline",
    ),
    ChunkKind.QUALITY: (
        "جودة البيانات", "جوده البيانات", "مشاكل البيانات", "أخطاء البيانات",
        "data quality", "quality issues", "data issues", "duplicates",
    ),
    ChunkKind.RECORDS: (
        "اعرض السجلات", "أظهر السجلات", "عرض السجلات", "show rows", "show records",
        "list rows", "list records", "سجلات", "السجلات", "records", "rows", "raw data",
    ),
    ChunkKind.UNSUPPORTED_OP: (
        "ماذا لو", "what if", "تنبؤ", "توقع", "التنبؤ", "التوقع",
        "forecast", "predict", "prediction", "extrapolate", "simulate",
        "simulation", "محاكاة", "محاكاه", "لماذا", "why did", "explain why",
        "reason about", "recommend", "توصية", "توصيه", "اكتب تقرير", "write a report",
        # Actions the Intelligence Center cannot perform. Saying "unsupported"
        # is honest; answering with a clarification would imply it might.
        "أرسل", "ارسل", "أرسلها", "ارسلها", "إيميل", "ايميل", "بالبريد",
        "send", "email", "e-mail", "mail it", "forward",
    ),
    ChunkKind.CONJ: ("بالإضافة", "بالاضافة", "كذلك", "كمان", "ثم", "also", "then", "plus", "and"),
    ChunkKind.AGG: (
        "عدد فريد", "قيم مختلفة", "unique count", "distinct count",
        "متوسط", "وسيط", "إجمالي", "اجمالي", "مجموع", "نسبة", "حصة",
        "average", "mean", "median", "total", "sum", "share", "percentage",
        "عدد", "كم", "count", "number of", "how many", "distinct", "unique",
    ),

}

# Aggregation marker -> the aggregation it implies.
AGG_HINTS: dict[str, str] = {
    "عدد": "COUNT",
    "كم": "COUNT",
    "count": "COUNT",
    "number of": "COUNT",
    "how many": "COUNT",
    "عدد فريد": "COUNT_DISTINCT",
    "قيم مختلفة": "COUNT_DISTINCT",
    "unique count": "COUNT_DISTINCT",
    "distinct count": "COUNT_DISTINCT",
    "distinct": "COUNT_DISTINCT",
    "unique": "COUNT_DISTINCT",
    "إجمالي": "SUM",
    "اجمالي": "SUM",
    "مجموع": "SUM",
    "total": "SUM",
    "sum": "SUM",
    "متوسط": "AVG",
    "average": "AVG",
    "mean": "AVG",
    "وسيط": "MEDIAN",
    "median": "MEDIAN",
    "نسبة": "SHARE",
    "حصة": "SHARE",
    "share": "SHARE",
    "percentage": "SHARE",
}

# Ordinary words that carry no analytical meaning in a question.
_STOPWORDS = frozenset(
    {
        "من", "في", "على", "عن", "مع", "الى", "إلى", "عند", "خلال", "بين",
        "هو", "هي", "هم", "التي", "الذي", "هذا", "هذه", "ذلك", "تلك",
        "لو", "سمحت", "يا", "ممكن", "أريد", "اريد", "أرجو", "ارجو",
        "أظهر", "اظهر", "اعرض", "عرض", "أعطني", "اعطني", "لي", "لنا",
        "the", "a", "an", "of", "for", "in", "on", "at", "to", "me", "us",
        "please", "show", "give", "list", "want", "need", "what", "which",
        "is", "are", "was", "were", "do", "does", "did", "have", "has",
        "و", "أو", "او", "or", "whether", "كل", "جميع", "all", "any", "some",
        "أي", "اي", "الخاصة", "الخاص", "بشكل", "عام", "جدًا", "جدا",
        # Continuations and discourse particles: they carry no field meaning.
        "طيب", "طب", "خلاص", "تمام", "أوكي", "اوكي", "ok", "okay", "نفس",
        "نفسه", "نفسها", "التحليل", "تحليل", "analysis", "same", "بدل", "بدلا",
        "بدلاً", "instead", "replace", "خليها", "خلي", "حولها", "غيرها",
        "over", "past", "during", "last", "previous", "خلال", "مدار",
        # Normalized spellings and light verbs: "كم مهمة تم تنفيذها" asks for a
        # count, the verb carries no field meaning.
        "علي", "الى", "التي", "تم", "تنفيذ", "تنفيذها", "نفذت", "شارك", "شاركو",
        "المقدمه", "المقدمة", "كام", "قد", "ايه", "إيه",
        "was", "were", "done", "performed", "executed", "carried",
        "took", "take", "taken", "part", "delivered", "provided", "given",
        "recorded", "reported",
        # Attributive modifiers and quantifiers. "المهام المنفذة" and "المهام كلها"
        # modify the measure they follow; they are not branch/category values and
        # must never trigger an entity lookup.
        "المنفذة", "المنفذه", "المنفذ", "المنفذون", "المنفذين", "منفذة", "منفذه",
        "العاملة", "العامله", "العاملين", "موزعين", "موزعون", "موزعة", "موزعه",
        "موزع", "توزيعها", "كلها", "كله", "جميعها", "على حدة", "حده", "حدها",
        "بالتفصيل", "تفصيل", "عندنا", "لدينا", "المختلفة", "المختلفه", "مختلف",
        "المسجلة", "المسجله", "الفعلية", "الفعلية", "الإجمالية", "الاجمالية",
        "الخاصة بنا", "المتاحة", "المتاحه", "الحالية", "الحاليه",
        "عايز", "عايزة", "عايزه", "عاوز", "عاوزه", "عايزين", "مش",
    }
)

_MARKER_INDEX: list[tuple[tuple[str, ...], ChunkKind, str]] = []


def _build_marker_index() -> None:
    entries: list[tuple[tuple[str, ...], ChunkKind, str]] = []
    for kind, phrases in _MARKERS.items():
        for phrase in phrases:
            words = tuple(part for part in fold(phrase).split(" ") if part)
            if words:
                entries.append((words, kind, phrase))
    # Longest phrase first at any position.
    entries.sort(key=lambda item: -len(item[0]))
    _MARKER_INDEX.extend(entries)


_build_marker_index()


def match_marker(tokens: list[Token], position: int) -> tuple[ChunkKind, str, int] | None:
    """The longest structural marker starting at ``position``, or ``None``."""
    for words, kind, canonical in _MARKER_INDEX:
        size = len(words)
        if position + size > len(tokens):
            continue
        window = tokens[position : position + size]
        # Numeric segments are part of a marker ("last 30 days"), so a token only
        # has to be a word *or* a number here.
        if not all(token.is_word or token.is_number for token in window):
            continue
        if tuple(token.text for token in window) != words:
            continue
        return (kind, canonical, size)
    return None


def classify(normalized, tokens: list[Token], catalog: SemanticCatalog) -> list[Chunk]:
    """Walk the token stream once, producing ordered semantic chunks."""
    chunks: list[Chunk] = []
    position = 0
    total = len(tokens)
    while position < total:
        token = tokens[position]

        # 1. A catalog alias (metric/dimension/date) wins over a marker, because
        #    a data label is more specific than a grammar word. When the same
        #    phrase names both a metric and a dimension, the preceding
        #    aggregation word decides.
        hits = catalog.candidates_at(tokens, position)
        hit = _pick_candidate(hits, chunks, catalog)
        if hit is not None:
            spec = catalog.field(hit.field_id)
            if spec is not None:
                kind = _chunk_kind_for(spec)
                chunks.append(
                    Chunk(
                        kind=kind,
                        text=normalized.original_slice(hit.start, hit.end),
                        start=hit.start,
                        end=hit.end,
                        token_start=hit.token_start,
                        token_end=hit.token_end,
                        payload=hit.field_id,
                        confidence=hit.confidence,
                    )
                )
                position = hit.token_end
                continue

        # 2. Negation is checked before generic markers so ``غير المتطوعين``
        #    cannot lose its negation.
        if token.is_word and is_negation(token.text):
            chunks.append(_chunk(ChunkKind.NEGATION, normalized, token, token.text))
            position += 1
            continue

        # 3. Structural marker phrases.
        marker = match_marker(tokens, position)
        if marker is not None:
            kind, canonical, size = marker
            window = tokens[position : position + size]
            chunks.append(
                Chunk(
                    kind=kind,
                    text=normalized.original_slice(window[0].start, window[-1].end),
                    start=window[0].start,
                    end=window[-1].end,
                    token_start=position,
                    token_end=position + size,
                    payload=canonical,
                )
            )
            position += size
            continue

        # 3b. Arabic writes the conjunction glued to the next word
        #     ("ولكل تصنيف نشاط"). Retrying without it is what makes the marker
        #     and alias tables reach the word inside a coordinated clause,
        #     instead of inventing one rule per conjunction.
        if token.is_word and token.text.startswith("و") and len(token.text) > 2:
            stripped = _with_word(tokens, position, token.text[1:])
            hit = _pick_candidate(
                catalog.candidates_at(stripped, position), chunks, catalog
            )
            if hit is not None:
                spec = catalog.field(hit.field_id)
                if spec is not None:
                    chunks.append(
                        Chunk(
                            kind=_chunk_kind_for(spec),
                            text=normalized.original_slice(hit.start, hit.end),
                            start=hit.start,
                            end=hit.end,
                            token_start=hit.token_start,
                            token_end=hit.token_end,
                            payload=hit.field_id,
                            confidence=hit.confidence,
                        )
                    )
                    position = hit.token_end
                    continue
            marker = match_marker(stripped, position)
            if marker is not None:
                kind, canonical, size = marker
                window = stripped[position : position + size]
                chunks.append(
                    Chunk(
                        kind=kind,
                        text=normalized.original_slice(window[0].start, window[-1].end),
                        start=window[0].start,
                        end=window[-1].end,
                        token_start=position,
                        token_end=position + size,
                    )
                )
                position += size
                continue

        # 4. Numbers, used for Top-N and for values.
        if token.is_number:
            chunks.append(_chunk(ChunkKind.NUMBER, normalized, token, token.text))
            position += 1
            continue

        # 5. Dates recognised by shape.
        if token.kind.value == "date":
            chunks.append(_chunk(ChunkKind.TIME, normalized, token, token.text))
            position += 1
            continue

        # 6. Plain words: stopwords are skipped, everything else is a candidate
        #    value or an unknown concept.
        if token.is_word:
            if token.text not in _STOPWORDS:
                chunks.append(_chunk(ChunkKind.WORD, normalized, token, token.text))
            position += 1
            continue

        position += 1
    return chunks


def _with_word(tokens: list[Token], position: int, text: str) -> list[Token]:
    """The token stream with one word rewritten, positions preserved."""
    rewritten = list(tokens)
    rewritten[position] = replace(tokens[position], text=text)
    return rewritten


def _pick_candidate(hits, emitted: list, catalog: SemanticCatalog):
    """Choose between candidates that share one surface phrase.

    ``عدد الفروع`` counts distinct branches (metric); ``الفروع`` on its own names
    the grouping field (dimension); ``أعلى 5 فروع`` names the grouping too, even
    though the aggregation-shaped label "Branches" is what matched first. The
    preceding grammar words therefore decide, which keeps the rule compositional
    for any colliding pair rather than for these two ids.
    """
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    lookback = {chunk.kind for chunk in emitted[-3:]}
    prefers_metric = ChunkKind.AGG in lookback
    prefers_dimension = bool(
        lookback
        & {
            ChunkKind.GROUP,
            ChunkKind.TOP,
            ChunkKind.BOTTOM,
            ChunkKind.RANK_BY,
            ChunkKind.COMPARE,
            ChunkKind.ORDER,
        }
    )

    def rank(hit):
        spec = catalog.field(hit.field_id)
        role = spec.role if spec is not None else ""
        if prefers_dimension and not prefers_metric:
            return (0 if role != "metric" else 1, -hit.confidence)
        # Default: a bare noun names the measure being asked about. Grouping is
        # opted into by a grouping or ranking marker, never assumed.
        return (0 if role == "metric" else 1, -hit.confidence)

    # ``sorted`` is stable, so the relevance order the catalog produced is kept
    # among candidates the grammar cannot separate.
    return sorted(hits, key=rank)[0]


def _chunk(kind: ChunkKind, normalized, token: Token, payload: str) -> Chunk:
    return Chunk(
        kind=kind,
        text=normalized.text[token.start : token.end],
        start=token.start,
        end=token.end,
        token_start=token.index,
        token_end=token.index + 1,
        payload=payload,
    )


def _chunk_kind_for(spec) -> ChunkKind:
    if spec.role == ROLE_METRIC:
        return ChunkKind.METRIC
    if spec.role == ROLE_DATE:
        return ChunkKind.DATE_FIELD
    if spec.role == ROLE_UNREVIEWED_NUMERIC:
        return ChunkKind.UNREVIEWED
    if spec.role in (ROLE_IDENTIFIER, ROLE_FREE_TEXT):
        return ChunkKind.BLOCKED
    if spec.role == ROLE_DIMENSION:
        return ChunkKind.DIMENSION
    return ChunkKind.BLOCKED


RECORDS_TERMS = (
    "قاعدة البيانات",
    "قاعده البيانات",
    "السجلات الخام",
    "سجلات خام",
    "كل السجلات",
    "raw rows",
    "raw records",
    "the whole database",
)


def asks_for_records(text: str) -> bool:
    """True when the sentence asks to see stored rows, not an aggregate."""
    folded = fold(text)
    return any(fold(term) in folded for term in RECORDS_TERMS)


def aggregation_hint(text: str) -> str | None:
    return AGG_HINTS.get(fold(text))


def is_stopword(word: str) -> bool:
    return fold(word) in _STOPWORDS or lemma_key(word) in _STOPWORDS


__all__ = [
    "AGG_HINTS",
    "Chunk",
    "ChunkKind",
    "aggregation_hint",
    "classify",
    "is_stopword",
    "asks_for_records",
    "match_marker",
]
