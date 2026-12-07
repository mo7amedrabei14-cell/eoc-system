"""Language normalization for operational Arabic, Egyptian dialect and English.

The normalizer never edits the user's text. It produces a *second* string that
is easier to match against, plus a map from every produced character back to the
character it came from in the original. That map is what lets the parser point
at the exact span that caused an ambiguity instead of quoting the whole
question.

Two rules are load bearing:

* Negation is never removed. ``بدون`` / ``باستثناء`` / ``ليس`` / ``not`` survive
  normalization because a plan that silently drops a negation answers a
  different question than the one asked.
* Normalization preserves information: it folds presentation variants (hamza
  forms, tatweel, diacritics, Arabic-Indic digits) and case, but it never folds
  two *different* words into one. Plural/singular folding happens in
  :func:`lemma_key`, which is used only as a lower-confidence matching tier.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ── character classes ────────────────────────────────────────────────────
# Arabic diacritics (harakat) and Qur'anic marks are presentation only.
_DIACRITICS = frozenset(
    [chr(code) for code in range(0x064B, 0x0660)]
    + ["\u0670"]
    + [chr(code) for code in range(0x06D6, 0x06EE)]
    + ["\u08E4", "\u08E5", "\u08E6", "\u08E7", "\u08E8", "\u08E9"]
)
_TATWEEL = "\u0640"

# Letter folding. Each entry maps many presentations onto one comparison form.
# The original spelling is always kept in ``NormalizedText.original``.
_LETTER_FOLD = {
    "\u0623": "\u0627",  # أ -> ا
    "\u0625": "\u0627",  # إ -> ا
    "\u0622": "\u0627",  # آ -> ا
    "\u0671": "\u0627",  # ٱ -> ا
    "\u0672": "\u0627",
    "\u0673": "\u0627",
    "\u0629": "\u0647",  # ة -> ه
    "\u0649": "\u064A",  # ى -> ي
    "\u0624": "\u0648",  # ؤ -> و
    "\u0626": "\u064A",  # ئ -> ي
    "\u06CC": "\u064A",  # Persian yeh
    "\u06A9": "\u0643",  # Persian kaf
    "\u06BE": "\u0647",
}

# Arabic-Indic and Eastern Arabic-Indic digits.
_DIGITS = {}
for _index in range(10):
    _DIGITS[chr(0x0660 + _index)] = str(_index)
    _DIGITS[chr(0x06F0 + _index)] = str(_index)

# Punctuation that Arabic keyboards produce and English logic expects.
_PUNCT_FOLD = {
    "\u060C": ",",  # ،
    "\u061B": ";",  # ؛
    "\u061F": "?",  # ؟
    "\u066B": ".",
    "\u066C": ",",
    "\u00AB": '"',
    "\u00BB": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u201C": '"',
    "\u201D": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
}

_WHITESPACE = re.compile(r"\s+")

# Words that negate or exclude. Exposed so callers can assert they were kept.
NEGATION_TOKENS = frozenset(
    {
        "بدون",
        "باستثناء",
        "استثناء",
        "ماعدا",
        "ما",
        "عدا",
        "غير",
        "ليس",
        "لا",
        "استبعد",
        "استبعاد",
        "احذف",
        "شيل",
        "امنع",
        "exclude",
        "excluding",
        "except",
        "without",
        "not",
        "no",
        "remove",
    }
)


@dataclass(frozen=True)
class NormalizedText:
    """A comparison form of the user's text plus a position map.

    ``source_index[i]`` is the index in :attr:`original` of the character that
    produced ``text[i]``. ``spans`` therefore always point into the original
    question, which is what clarification highlights and provenance need.
    """

    original: str
    text: str
    source_index: tuple[int, ...]
    language: str = "ar"

    def span(self, start: int, end: int) -> tuple[int, int]:
        """Map a half-open span in the normalized text onto the original text.

        ``end`` is exclusive, so the last emitted character is ``end - 1``.
        """
        if not self.source_index:
            return (0, 0)
        start = max(0, min(start, len(self.source_index) - 1))
        last = max(start, min(end - 1, len(self.source_index) - 1))
        return (self.source_index[start], self.source_index[last] + 1)

    def original_slice(self, start: int, end: int) -> str:
        left, right = self.span(start, end)
        return self.original[left:right]


def detect_language(text: str) -> str:
    """``ar``, ``en`` or ``mixed`` — used for reply language, never for routing."""
    arabic = len(re.findall(r"[\u0600-\u06FF]", text or ""))
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    if arabic and latin:
        # A single English word inside an Arabic sentence is still `ar`.
        return "mixed" if latin > max(4, arabic // 3) else "ar"
    if arabic:
        return "ar"
    if latin:
        return "en"
    return "ar"


def normalize(text: str) -> NormalizedText:
    """Produce the comparison form of ``text`` with an offset map."""
    original = str(text or "")
    produced: list[str] = []
    source: list[int] = []
    pending_space = False
    last_was_space = True  # suppress leading whitespace

    for position, raw_char in enumerate(original):
        char = raw_char
        # 1. presentation-only characters disappear
        if char in _DIACRITICS or char == _TATWEEL:
            continue
        # 2. fold letters and digits
        char = _LETTER_FOLD.get(char, char)
        char = _DIGITS.get(char, char)
        # A hyphen between two letters is a word separator ("non-volunteers" is
        # "non volunteers", an approved metric phrase). A hyphen inside a number
        # or date is part of the value and is preserved.
        if (
            char in ("-", "\u2010", "\u2011")
            and produced
            and produced[-1].isalpha()
            and position + 1 < len(original)
            and original[position + 1].isalpha()
        ):
            char = " "
        char = _PUNCT_FOLD.get(char, char)
        # 3. whitespace collapses to one space
        if _WHITESPACE.match(char):
            if not last_was_space:
                pending_space = True
                last_was_space = True
            continue
        if pending_space:
            produced.append(" ")
            source.append(position)
            pending_space = False
        # 4. Latin case folds; Arabic has no case
        char = char.lower()
        produced.append(char)
        source.append(position)
        last_was_space = False

    normalized = "".join(produced).strip()
    if len(normalized) != len(source):
        # Defensive: keep the map aligned even if a fold emitted nothing.
        normalized = normalized[: len(source)]
    return NormalizedText(
        original=original,
        text=normalized,
        source_index=tuple(source),
        language=detect_language(original),
    )


def fold(value: str) -> str:
    """Normalized key for matching a *value* (a branch name, a column label).

    Values come from the data source, so they get the same folding as the
    question: that is what makes ``الإسكندرية`` and ``الاسكندرية`` compare equal
    without a hand-written alias.
    """
    text = normalize(value).text
    return re.sub(r"\s+", " ", text).strip()


def compact(value: str) -> str:
    """Fold plus whitespace/punctuation removal, for short alias comparison."""
    return re.sub(r"[\s\-_.,;:!?'\"()\[\]]+", "", fold(value))


# ── light morphology (matching tier only) ────────────────────────────────
# Prefixes/suffixes that never change whether a word names a metric or a
# dimension. Applied only when the exact alias misses, and only to words long
# enough that stripping cannot destroy them.
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ب", "ل", "ك", "ف")
_AR_SUFFIXES = ("اتها", "اتهم", "ونها", "يتها", "ينها", "ها", "هم", "هن", "ات", "ون", "ين", "ية", "ه", "ي")
_EN_SUFFIXES = ("es", "s", "'s")


def lemma_key(word: str) -> str:
    """A conservative stem used as a fallback matching tier.

    This is *not* a morphological analyser and it is never used to rewrite a
    question. It only widens exact-alias lookup so that ``الفروع`` also finds
    the alias ``فرع`` and ``branches`` finds ``branch``.
    """
    token = compact(word)
    if not token:
        return ""
    # Endings are stripped first: a one-letter prefix must not eat the first
    # letter of a word that only carries an inflection (``فرعين`` is the dual of
    # ``فرع``, not ``رعين`` after a stray ``ف``).
    for suffix in _AR_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[: -len(suffix)]
            break
    for prefix in _AR_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 3:
            token = token[len(prefix) :]
            break
    for suffix in _AR_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[: -len(suffix)]
            break
    for suffix in _EN_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[: -len(suffix)]
            break
    return token


def is_negation(word: str) -> bool:
    return fold(word) in NEGATION_TOKENS or lemma_key(word) in NEGATION_TOKENS


@dataclass
class NormalizationTrace:
    """What the normalizer did, for diagnostics and tests."""

    language: str
    removed_diacritics: int = 0
    folded_letters: int = 0
    notes: list[str] = field(default_factory=list)


def trace(text: str) -> NormalizationTrace:
    original = str(text or "")
    result = NormalizationTrace(language=detect_language(original))
    for char in original:
        if char in _DIACRITICS or char == _TATWEEL:
            result.removed_diacritics += 1
        elif char in _LETTER_FOLD or char in _DIGITS:
            result.folded_letters += 1
    return result


def strip_variation_selectors(text: str) -> str:
    """Remove invisible selectors an emoji-capable IME can inject."""
    return unicodedata.normalize("NFC", text).replace("\ufe0f", "").replace("\u200f", "").replace("\u200e", "")


__all__ = [
    "NEGATION_TOKENS",
    "NormalizationTrace",
    "NormalizedText",
    "compact",
    "detect_language",
    "fold",
    "is_negation",
    "lemma_key",
    "normalize",
    "strip_variation_selectors",
    "trace",
]
