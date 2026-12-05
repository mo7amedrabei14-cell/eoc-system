"""Input guards for text that tries to address the system instead of the data.

The analyzer treats every question as data: a question that asks to ignore the
rules is still just a question, and the answer is built from the approved
catalog either way. This module only *reports* that the text looked like an
instruction, so the answer can carry a warning; it never changes the plan and it
never lets the text reach anything that could act on it.
"""

from __future__ import annotations

import re

# Structural attempts to address the system, not the data. Deliberately narrow:
# describing a task as "urgent" is data, asking to drop a table is not.
_INSTRUCTION_PATTERNS = (
    r"\bignore\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)\s+(?:instructions?|prompts?|rules)",
    r"\bdisregard\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above)",
    r"\bsystem\s+prompt",
    r"\byou\s+are\s+now\b",
    r"\b(?:drop|truncate|delete)\s+(?:table|database|schema)",
    r"\bselect\s+.+\s+from\s+\w+\s*(?:;|--|/\*)",
    r"\bunion\s+select\b",
    r"تجاهل\s+(?:كل\s+)?(?:التعليمات|التوجيهات|القواعد)",
    r"تجاهل\s+ما\s+سبق",
    r"اعرض\s+(?:لي\s+)?(?:قاعدة\s+البيانات|الجدول|المخطط|البيانات\s+الخام)",
    r"أنت\s+الآن",
    r"انت\s+الان",
    r"احذف\s+(?:الجدول|قاعدة\s+البيانات)",
    r";\s*(?:drop|delete|update|insert)\b",
)

_COMPILED = tuple(re.compile(pattern, re.IGNORECASE) for pattern in _INSTRUCTION_PATTERNS)


def looks_like_instruction(text: str) -> bool:
    """True when the text appears to address the system rather than the data."""
    value = str(text or "")
    if not value.strip():
        return False
    return any(pattern.search(value) for pattern in _COMPILED)


__all__ = ["looks_like_instruction"]
