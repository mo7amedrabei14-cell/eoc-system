"""Tokenizer.

Words, numbers, dates and punctuation become :class:`Token` values that keep
their span in the *normalized* text (and therefore, through
:meth:`NormalizedText.span`, in the original). The parser works on tokens; only
structured extractors such as the temporal parser look at raw character spans.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from intelligence.nlu.normalize import NormalizedText


class TokenKind(str, Enum):
    WORD = "word"
    NUMBER = "number"
    DATE = "date"
    PUNCT = "punct"


# A token is a run of letters/digits (Arabic or Latin) or a single punctuation
# character. Arabic-Indic digits were already folded to ASCII by the normalizer.
_WORD_RE = re.compile(r"[0-9a-z\u0600-\u06FF_]+")
_DATE_SHAPE_RE = re.compile(
    r"^(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{1,2}|\d{4})$"
)
_PUNCT = frozenset(",;:.!?()[]{}\"'%/+-*&@#|\\")


@dataclass(frozen=True)
class Token:
    text: str
    kind: TokenKind
    start: int
    end: int
    index: int

    @property
    def is_word(self) -> bool:
        return self.kind is TokenKind.WORD

    @property
    def is_number(self) -> bool:
        return self.kind is TokenKind.NUMBER

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Token({self.text!r}, {self.kind.value}, {self.start}:{self.end})"


def tokenize(normalized: NormalizedText) -> list[Token]:
    """Split the normalized text into tokens, preserving spans."""
    text = normalized.text
    tokens: list[Token] = []
    position = 0
    ordinal = 0
    length = len(text)
    while position < length:
        char = text[position]
        if char == " ":
            position += 1
            continue
        match = _WORD_RE.match(text, position)
        if match:
            value = match.group(0)
            end = match.end()
            # A pure-integer run followed by a dash-group stays one token when
            # it is shaped like a date ("2026-10-05", "2026-10").
            if value.isdigit() and end < length and text[end] == "-":
                extended = re.match(r"\d{4}-\d{1,2}(?:-\d{1,2})?", text[position:])
                if extended:
                    value = extended.group(0)
                    end = position + len(value)
            if _DATE_SHAPE_RE.match(value):
                kind = TokenKind.DATE
            elif value.isdigit():
                kind = TokenKind.NUMBER
            else:
                kind = TokenKind.WORD
            tokens.append(Token(value, kind, position, end, ordinal))
            ordinal += 1
            position = end
            continue
        if char in _PUNCT:
            tokens.append(Token(char, TokenKind.PUNCT, position, position + 1, ordinal))
            ordinal += 1
            position += 1
            continue
        # Unknown characters are skipped rather than misclassified.
        position += 1
    return tokens


def token_text(tokens: list[Token]) -> str:
    return " ".join(token.text for token in tokens)


__all__ = ["Token", "TokenKind", "token_text", "tokenize"]
