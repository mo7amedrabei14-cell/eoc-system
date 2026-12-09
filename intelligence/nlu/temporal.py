"""Temporal understanding.

Every period is resolved against one clock: the workspace time zone declared in
``EngineSettings.timezone``. The server's local time and the browser's clock are
never consulted, so two users and two workers always agree on "today".

An expression the parser cannot resolve to an *unambiguous* window does not
produce a guess. It returns ``None`` and the caller asks a question. Relative
phrases such as ``آخر 30 يومًا`` look back from today, which is deterministic but
depends on the calendar day, so the resolved window is always reported back to
the user in provenance.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from intelligence.nlu.normalize import fold

# ── vocabulary ───────────────────────────────────────────────────────────
MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "اغسطس": 8, "سبتمبر": 9, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}
# Egyptian dialect spellings that fold differently in speech.
MONTHS.update({"يونيه": 6, "يوليه": 7, "فبراير": 2, "اغسطس": 8, "اكتوبر": 10})

WEEKDAYS = {
    "السبت": 5, "الاحد": 6, "الاثنين": 0, "الثلاثاء": 1, "الاربعاء": 2,
    "الخميس": 3, "الجمعة": 4,
    "saturday": 5, "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2,
    "thursday": 3, "friday": 4,
}

# Ordered so that a longer phrase is tested before a shorter one it contains.
_PHRASES: tuple[tuple[str, str], ...] = (
    ("اول امس", "day_before_yesterday"),
    ("day before yesterday", "day_before_yesterday"),
    ("بعد بكرة", "tomorrow"),
    ("اول الشهر", "month_start"),
    ("بداية الشهر", "month_start"),
    ("start of this month", "month_start"),
    ("نفس الفترة من العام الماضي", "same_period_last_year"),
    ("same period last year", "same_period_last_year"),
    ("الشهر اللي فات", "last_month"),
    ("الشهر اللي قبله", "last_month"),
    ("الشهر الماضي", "last_month"),
    ("الشهر السابق", "last_month"),
    ("last month", "last_month"),
    ("previous month", "last_month"),
    ("هذا الشهر", "this_month"),
    ("الشهر الحالي", "this_month"),
    ("this month", "this_month"),
    ("current month", "this_month"),
    ("الاسبوع اللي فات", "last_week"),
    ("الاسبوع الماضي", "last_week"),
    ("last week", "last_week"),
    ("هذا الاسبوع", "this_week"),
    ("الاسبوع الحالي", "this_week"),
    ("this week", "this_week"),
    ("العام اللي فات", "last_year"),
    ("السنة اللي فاتت", "last_year"),
    ("السنه اللي فاتت", "last_year"),
    ("العام الماضي", "last_year"),
    ("السنة الماضية", "last_year"),
    ("السنة السابقة", "last_year"),
    ("last year", "last_year"),
    ("previous year", "last_year"),
    ("هذا العام", "this_year"),
    ("هذه السنة", "this_year"),
    ("السنة الحالية", "this_year"),
    ("this year", "this_year"),
    ("current year", "this_year"),
    ("الاسبوع", "this_week"),
    ("الشهر", "this_month"),
    ("السنة", "this_year"),
    ("العام", "this_year"),
    ("اليوم", "today"),
    ("today", "today"),
    ("امس", "yesterday"),
    ("yesterday", "yesterday"),
    # Egyptian colloquial forms of the same three anchors.
    ("النهاردة", "today"),
    ("النهارده", "today"),
    ("النهاردا", "today"),
    ("امبارح", "yesterday"),
    ("امبارحه", "yesterday"),
    ("الاسبوع ده", "this_week"),
    ("الاسبوع دا", "this_week"),
    ("الشهر ده", "this_month"),
    ("الشهر دا", "this_month"),
    ("السنة دي", "this_year"),
    ("السنه دي", "this_year"),
    ("العام ده", "this_year"),
    ("الربع الاول", "quarter_1"),
    ("الربع الأول", "quarter_1"),
    ("الربع الثاني", "quarter_2"),
    ("الربع التاني", "quarter_2"),
    ("الربع الثالث", "quarter_3"),
    ("الربع الرابع", "quarter_4"),
    ("الربع الاخير", "quarter_4"),
    ("first quarter", "quarter_1"),
    ("second quarter", "quarter_2"),
    ("third quarter", "quarter_3"),
    ("fourth quarter", "quarter_4"),
    ("q1", "quarter_1"),
    ("q2", "quarter_2"),
    ("q3", "quarter_3"),
    ("q4", "quarter_4"),
)

_RELATIVE_RE = re.compile(
    r"(?:اخر|اخيرة|اخرين|last|past|previous|خلال|في|within)\s+(\d{1,3}|[a-z]+)\s*"
    r"(يوم|ايام|يومان|اسبوع|اسابيع|شهر|شهور|اشهر|سنة|سنوات|عام|day|days|week|weeks|month|months|year|years)",
    re.IGNORECASE,
)
_UNIT_WORDS = {
    "يوم": "day", "ايام": "day", "يومان": "day", "day": "day", "days": "day",
    "اسبوع": "week", "اسابيع": "week", "week": "week", "weeks": "week",
    "شهر": "month", "شهور": "month", "اشهر": "month", "month": "month", "months": "month",
    "سنة": "year", "سنوات": "year", "عام": "year", "year": "year", "years": "year",
}
_NUMBER_WORDS = {
    "يوم": 1, "يومين": 2, "اسبوعين": 2, "شهرين": 2, "سنتين": 2,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "fourteen": 14, "twenty": 20, "thirty": 30,
    "سبعة": 7, "ثلاثين": 30, "ثلاثة": 3, "عشرة": 10, "خمسة": 5, "عشرين": 20,
}
_QUARTERS = {"quarter_1": 1, "quarter_2": 2, "quarter_3": 3, "quarter_4": 4}

_ENGLISH_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_COMPARE_MARKERS = {
    "previous_year": (
        "نفس الفترة من العام الماضي", "العام الماضي", "السنة الماضية", "السنة السابقة",
        "same period last year", "previous year", "last year", "year over year", "yoy",
        "نفس الفترة من العام السابق", "بنفس الفترة من العام السابق",
        "نفس الفتره من العام السابق", "نفس الفترة من العام اللي فات",
    ),
    "previous_period": (
        "الفترة السابقة", "الفترة اللي فاتت", "الفتره السابقه", "الفترة الماضية",
        "بالفترة السابقة", "بالفتره السابقه", "للفترة السابقة",
        "الشهر الماضي", "previous period", "previous month", "last month", "period over period",
    ),
}
_COMPARE_VERBS = ("قارن", "مقارنة", "مقارنه", "مقابل", "compare", "comparison", "versus", "vs")
_CHANGE_RE = re.compile(
    r"(?:بدل|بدلا|بدلاً|instead|replace|خليها|خلي|حولها|غيرها)", re.IGNORECASE
)


@dataclass(frozen=True)
class TemporalSpan:
    """An inclusive, resolved window plus how it was described."""

    start: str
    end: str
    preset: str = ""
    raw: str = ""
    granularity: str = ""  # day | week | month | year | range
    confidence: float = 1.0

    def to_dict(self) -> dict:
        return {
            "start": self.start,
            "end": self.end,
            "preset": self.preset,
            "raw": self.raw,
        }


@dataclass(frozen=True)
class TemporalResult:
    span: TemporalSpan | None = None
    comparison: str | None = None
    ambiguous: tuple[str, ...] = ()
    matched: tuple[str, ...] = ()
    # A month the question named without a year: resolvable only by inventing
    # one, so the plan asks instead of answering a different period.
    unspecified_year: bool = False

    @property
    def has_span(self) -> bool:
        return self.span is not None


def system_today(timezone_name: str = "Africa/Cairo") -> date:
    """Today in the workspace time zone, never the host's local clock."""
    try:
        zone = ZoneInfo(timezone_name or "Africa/Cairo")
    except (ZoneInfoNotFoundError, ValueError):  # pragma: no cover - tz data present
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


def _iso(value: date) -> str:
    return value.isoformat()


def _month_window(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def resolve_preset(
    preset: str, today: date, *, quarter_year: int | None = None
) -> TemporalSpan | None:
    """Resolve one named preset. ``None`` when the preset is unknown.

    ``quarter_year`` names the calendar year of a quarter the question stated
    explicitly ("الربع الثاني من 2026", "Q1 2026"); without it a quarter means
    the quarter of today.
    """
    year, month = today.year, today.month
    if preset == "today":
        return TemporalSpan(_iso(today), _iso(today), "today", granularity="day")
    if preset == "yesterday":
        value = today - timedelta(days=1)
        return TemporalSpan(_iso(value), _iso(value), "yesterday", granularity="day")
    if preset == "day_before_yesterday":
        value = today - timedelta(days=2)
        return TemporalSpan(_iso(value), _iso(value), "day_before_yesterday", granularity="day")
    if preset == "tomorrow":
        value = today + timedelta(days=1)
        return TemporalSpan(_iso(value), _iso(value), "tomorrow", granularity="day")
    if preset == "this_week":
        start = today - timedelta(days=today.weekday())
        return TemporalSpan(_iso(start), _iso(today), "this_week", granularity="week")
    if preset == "last_week":
        end = today - timedelta(days=today.weekday() + 1)
        start = end - timedelta(days=6)
        return TemporalSpan(_iso(start), _iso(end), "last_week", granularity="week")
    if preset == "this_month":
        start, _ = _month_window(year, month)
        return TemporalSpan(_iso(start), _iso(today), "this_month", granularity="month")
    if preset == "month_start":
        start, _ = _month_window(year, month)
        return TemporalSpan(_iso(start), _iso(today), "month_start", granularity="month")
    if preset == "last_month":
        first_this, _ = _month_window(year, month)
        previous = first_this - timedelta(days=1)
        start, end = _month_window(previous.year, previous.month)
        return TemporalSpan(_iso(start), _iso(end), "last_month", granularity="month")
    if preset == "this_year":
        return TemporalSpan(_iso(date(year, 1, 1)), _iso(today), "this_year", granularity="year")
    if preset == "last_year":
        return TemporalSpan(
            _iso(date(year - 1, 1, 1)), _iso(date(year - 1, 12, 31)), "last_year", granularity="year"
        )
    if preset in _QUARTERS:
        quarter = _QUARTERS[preset]
        window_year = quarter_year or year
        first = date(window_year, (quarter - 1) * 3 + 1, 1)
        last_month = (quarter - 1) * 3 + 3
        _, end = _month_window(window_year, last_month)
        return TemporalSpan(_iso(first), _iso(end), preset, granularity="range")
    if preset == "last_7_days":
        return TemporalSpan(
            _iso(today - timedelta(days=6)), _iso(today), "last_7_days", granularity="day"
        )
    if preset == "last_30_days":
        return TemporalSpan(
            _iso(today - timedelta(days=29)), _iso(today), "last_30_days", granularity="day"
        )
    return None


def _relative_span(text: str, today: date) -> TemporalSpan | None:
    match = _RELATIVE_RE.search(text)
    if not match:
        return None
    raw_count, unit_word = match.group(1), match.group(2)
    unit = _UNIT_WORDS.get(unit_word)
    if unit is None:
        return None
    if raw_count.isdigit():
        count = int(raw_count)
    else:
        count = _NUMBER_WORDS.get(raw_count)
    if not count or count <= 0 or count > 1000:
        return None
    if unit == "day":
        start = today - timedelta(days=count - 1)
        preset = f"last_{count}_days"
    elif unit == "week":
        start = today - timedelta(days=count * 7 - 1)
        preset = f"last_{count}_weeks"
    elif unit == "month":
        month_index = today.year * 12 + (today.month - 1) - count + 1
        year, month = divmod(month_index, 12)
        start = date(year, month + 1, 1)
        preset = f"last_{count}_months"
    else:
        start = date(today.year - count, 1, 1)
        preset = f"last_{count}_years"
    return TemporalSpan(_iso(min(start, today)), _iso(today), preset, granularity=unit)


def _explicit_span(text: str) -> TemporalSpan | None:
    """Explicit calendar windows: ``2026``, ``2026-10``, ``2026-10-05``, ``من X إلى Y``."""
    # An explicit range wins over any single date it contains.
    range_match = re.search(
        r"(?:من|from|between|بين)\s*([\w\u0600-\u06FF/\-]+)\s*"
        r"(?:الى|إلى|to|و|and|until)\s*([\w\u0600-\u06FF/\-]+)",
        text,
    )
    if range_match:
        left = _single_date(range_match.group(1), text, end=False)
        right = _single_date(range_match.group(2), text, end=True)
        if left and right and left <= right:
            return TemporalSpan(
                _iso(left), _iso(right), "", range_match.group(0), granularity="range"
            )
        return None

    # ISO-ish shapes are unambiguous on their own.
    iso_match = re.search(r"\d{4}-\d{1,2}-\d{1,2}", text)
    if iso_match:
        try:
            value = datetime.strptime(iso_match.group(0), "%Y-%m-%d").date()
        except ValueError:
            return None
        return TemporalSpan(_iso(value), _iso(value), "", iso_match.group(0), granularity="day")

    month_match = re.search(r"\b(20\d{2})-(0?[1-9]|1[0-2])\b", text)
    if month_match:
        start, end = _month_window(int(month_match.group(1)), int(month_match.group(2)))
        return TemporalSpan(_iso(start), _iso(end), "", month_match.group(0), granularity="month")

    # "أكتوبر 2026" / "October 2026" / "5 أكتوبر 2026"
    day_month_year = re.search(
        r"\b(\d{1,2})\s+([\w\u0600-\u06FF]+)\s+(20\d{2})\b", text
    )
    if day_month_year and fold(day_month_year.group(2)) in MONTHS:
        month = MONTHS[fold(day_month_year.group(2))]
        try:
            value = date(int(day_month_year.group(3)), month, int(day_month_year.group(1)))
        except ValueError:
            return None
        return TemporalSpan(_iso(value), _iso(value), "", day_month_year.group(0), granularity="day")

    month_year = re.search(r"\b([\w\u0600-\u06FF]+)\s+(20\d{2})\b", text)
    if month_year and fold(month_year.group(1)) in MONTHS:
        month = MONTHS[fold(month_year.group(1))]
        start, end = _month_window(int(month_year.group(2)), month)
        return TemporalSpan(_iso(start), _iso(end), "", month_year.group(0), granularity="month")

    # A bare month name means the current year — stated in provenance. When the
    # sentence replaces one period with another ("خليها أكتوبر بدل نوفمبر") the
    # month *before* the change word is the new one.
    month_hits: list[tuple[int, str, int]] = []
    for name, month in MONTHS.items():
        match = re.search(rf"\b{re.escape(name)}\b", text)
        if match:
            month_hits.append((match.start(), name, month))
    if month_hits:
        month_hits.sort()
        change = _CHANGE_RE.search(text)
        if change is not None:
            before = [item for item in month_hits if item[0] < change.start()]
            chosen = before[-1] if before else month_hits[0]
        else:
            chosen = month_hits[0]
        _position, name, month = chosen
        year_match = re.search(r"\b(20\d{2})\b", text)
        if year_match:
            start, end = _month_window(int(year_match.group(1)), month)
            return TemporalSpan(_iso(start), _iso(end), "", name, granularity="month")
        return None  # a month with no year is genuinely ambiguous

    year_match = re.search(r"\b(19\d{2}|20\d{2})\b", text)
    if year_match:
        year = int(year_match.group(1))
        return TemporalSpan(
            _iso(date(year, 1, 1)), _iso(date(year, 12, 31)), "", year_match.group(0),
            granularity="year",
        )
    return None


def _english_month_span(text: str, today: date) -> TemporalSpan | None:
    """``november 2026`` / ``in january`` as a calendar month window."""
    for word, month in _ENGLISH_MONTHS.items():
        match = re.search(rf"(?<![a-z]){word}(?![a-z])\s*(\d{4})?", text)
        if not match:
            continue
        year = int(match.group(1)) if match.group(1) else today.year
        start, end = _month_window(year, month)
        return TemporalSpan(
            _iso(start), _iso(end), f"month_{month}", match.group(0).strip(), "month"
        )
    return None


def _single_date(token: str, text: str, *, end: bool) -> date | None:
    token = fold(token)
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", token):
        try:
            return datetime.strptime(token, "%Y-%m-%d").date()
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}-\d{1,2}", token):
        year, month = (int(part) for part in token.split("-"))
        start, finish = _month_window(year, month)
        return finish if end else start
    if re.fullmatch(r"\d{4}", token):
        year = int(token)
        return date(year, 12, 31) if end else date(year, 1, 1)
    if token in MONTHS:
        year_match = re.search(r"\b(20\d{2})\b", text)
        if not year_match:
            return None
        start, finish = _month_window(int(year_match.group(1)), MONTHS[token])
        return finish if end else start
    return None


def is_temporal_token(token: str) -> bool:
    """True when one token names a period rather than a value to filter on.

    The value resolver reads "in <word>" as a dimension value. A period word in
    the same position ("in Q4 2026", "في يناير 2026") is time: treating it as a
    value asked a pointless question and dropped the grouping.
    """
    text = fold(token)
    if not text:
        return False
    if re.fullmatch(r"(19|20)\d{2}", text):
        return True
    if text in MONTHS or text in _ENGLISH_MONTHS or text in WEEKDAYS:
        return True
    if re.fullmatch(r"q[1-4]", text):
        return True
    return text in _QUARTERS or text in {preset for _phrase, preset in _PHRASES}


def _bare_month(text: str) -> str | None:
    """A month name the question mentions without any calendar year."""
    for name in MONTHS:
        if re.search(rf"\b{re.escape(name)}\b", text):
            return name
    return None


def _looks_explicit(raw: str) -> bool:
    """True when the phrase names a calendar value rather than a relative one."""
    return bool(re.search(r"\d{4}", str(raw or "")))


def _phrase_in(phrase: str, text: str) -> bool:
    """True when ``phrase`` occurs in ``text`` as whole tokens."""
    if not phrase:
        return False
    if " " in phrase:
        return phrase in text
    return re.search(rf"(?<![\w\u0600-\u06FF]){re.escape(phrase)}(?![\w\u0600-\u06FF])", text) is not None


def parse_temporal(text: str, *, today: date | None = None) -> TemporalResult:
    """Resolve every temporal expression in ``text``.

    Ambiguity is explicit: two *different* windows in one question produce an
    empty ``span`` plus the phrases that conflicted, so the planner asks instead
    of picking one.
    """
    normalized = fold(text)
    today = today or system_today()
    comparison = None
    matched: list[str] = []

    # Comparison intent is detected from a verb plus a reference period.
    has_compare_verb = any(fold(verb) in normalized for verb in _COMPARE_VERBS)
    for mode, phrases in _COMPARE_MARKERS.items():
        for phrase in phrases:
            if _phrase_in(fold(phrase), normalized):
                matched.append(phrase)
                if has_compare_verb or mode == "previous_year":
                    comparison = comparison or mode
                break

    # A quarter the question pins to a calendar year is one window. Without
    # this, "الربع الثاني من 2026" produced the quarter of the current year plus
    # a bare year, which looked like two conflicting periods.
    stated_year_match = re.search(r"\b(19\d{2}|20\d{2})\b", normalized)
    stated_year = int(stated_year_match.group(1)) if stated_year_match else None
    quarter_preset = None
    for phrase, preset in _PHRASES:
        if preset in _QUARTERS and _phrase_in(fold(phrase), normalized):
            quarter_preset = preset
            break
    quarter_year = stated_year if quarter_preset and stated_year else None

    candidates: list[TemporalSpan] = []
    for phrase, preset in _PHRASES:
        # Whole-phrase match: without the boundary guard "الشهر" would match
        # inside "الشهري" and invent a period the user never asked for.
        if _phrase_in(fold(phrase), normalized):
            span = resolve_preset(
                preset,
                today,
                quarter_year=quarter_year if preset == quarter_preset else None,
            )
            if span is not None:
                candidates.append(
                    TemporalSpan(
                        span.start, span.end, span.preset, phrase, span.granularity
                    )
                )
                matched.append(phrase)
                break
    relative = _relative_span(normalized, today)
    if relative is not None:
        candidates.append(
            TemporalSpan(relative.start, relative.end, relative.preset, relative.preset, relative.granularity)
        )
        matched.append(relative.preset)
    month_span = _english_month_span(normalized, today)
    if month_span is not None:
        candidates.append(month_span)
        matched.append(month_span.raw or month_span.granularity)
    explicit = _explicit_span(normalized)
    if explicit is not None and month_span is not None:
        # "november 2026" is one month, not a month *and* a year: a bare year
        # that the named month belongs to is the same window the user named.
        if explicit.granularity == "year" and explicit.start[:4] == month_span.start[:4]:
            explicit = None
    if (
        explicit is not None
        and quarter_year
        and explicit.granularity == "year"
        and explicit.start[:4] == str(quarter_year)
    ):
        # The year belongs to the quarter already resolved above.
        explicit = None
    if explicit is not None:
        candidates.append(explicit)
        matched.append(explicit.raw or explicit.granularity)

    # Collapse duplicates, then decide. When the sentence both names a window
    # and asks for a comparison, the reference period is the baseline, not a
    # second window: "قارن 2025 بالسنة السابقة" is one window and one comparison.
    # Two descriptions of the same calendar window are one window: "november"
    # and "november 2026" must not look like a conflict just because the user
    # wrote the year as well.
    unique: list[TemporalSpan] = []
    seen_windows: set[tuple[str, str]] = set()
    for span in candidates:
        key = (span.start, span.end)
        if key in seen_windows:
            continue
        seen_windows.add(key)
        unique.append(span)
    if comparison and len(unique) > 1:
        explicit = [span for span in unique if span.granularity == "range" or span.raw and _looks_explicit(span.raw)]
        if explicit:
            unique = [explicit[0]]
    if not unique:
        bare_month = _bare_month(normalized)
        if bare_month:
            return TemporalResult(
                span=None,
                comparison=comparison,
                ambiguous=(bare_month,),
                matched=tuple(dict.fromkeys([*matched, bare_month])),
                unspecified_year=True,
            )
        return TemporalResult(
            span=None, comparison=comparison, matched=tuple(dict.fromkeys(matched))
        )
    if len(unique) > 1:
        return TemporalResult(
            span=None,
            comparison=comparison,
            ambiguous=tuple(dict.fromkeys(matched)),
            matched=tuple(dict.fromkeys(matched)),
        )
    return TemporalResult(span=unique[0], comparison=comparison, matched=tuple(dict.fromkeys(matched)))


def shift_window(span: TemporalSpan, mode: str) -> TemporalSpan | None:
    """The window immediately before ``span`` (comparison baseline)."""
    try:
        start = datetime.strptime(span.start, "%Y-%m-%d").date()
        end = datetime.strptime(span.end, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    if mode == "previous_year":
        try:
            previous_start = start.replace(year=start.year - 1)
            previous_end = end.replace(year=end.year - 1)
        except ValueError:
            # 29 February in a non-leap year.
            previous_start = date(start.year - 1, 3, 1)
            previous_end = date(end.year - 1, 2, 28)
        return TemporalSpan(
            _iso(previous_start), _iso(previous_end), "", granularity=span.granularity
        )
    length = (end - start).days
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=max(0, length))
    return TemporalSpan(
        _iso(previous_start), _iso(previous_end), "", granularity=span.granularity
    )


__all__ = [
    "MONTHS",
    "TemporalResult",
    "TemporalSpan",
    "WEEKDAYS",
    "is_temporal_token",
    "parse_temporal",
    "resolve_preset",
    "shift_window",
    "system_today",
]
