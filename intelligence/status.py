"""Answer statuses.

Every engine answer carries exactly one of these. The UI renders them with
distinct treatment, and the engine never trades a failed calculation for a
plausible-looking number.
"""

from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    SUCCESS = "SUCCESS"
    NO_DATA = "NO_DATA"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    STALE_DATA = "STALE_DATA"
    AMBIGUOUS_REQUEST = "AMBIGUOUS_REQUEST"
    DATA_CONFLICT = "DATA_CONFLICT"
    UNSUPPORTED_METRIC = "UNSUPPORTED_METRIC"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"


# Statuses that carry usable numbers. Everything else must be presented as a
# limitation, never as an answer.
NUMERIC_STATUSES = frozenset({Status.SUCCESS, Status.STALE_DATA, Status.DATA_CONFLICT})

# Arabic + English presentation copy kept next to the status so no caller has to
# invent wording (and so the UI cannot accidentally present a stale answer as
# fresh).
STATUS_COPY = {
    Status.SUCCESS: {
        "ar": "تم الحساب من أحدث نسخة معتمدة من البيانات.",
        "en": "Computed from the latest published snapshot.",
        "tone": "ok",
    },
    Status.NO_DATA: {
        "ar": "لا توجد بيانات مطابقة للطلب في النسخة الحالية.",
        "en": "No matching data in the current snapshot.",
        "tone": "warn",
    },
    Status.INSUFFICIENT_DATA: {
        "ar": "البيانات المتاحة لا تكفي لحساب هذه النتيجة بثقة.",
        "en": "Available data is not sufficient to compute this reliably.",
        "tone": "warn",
    },
    Status.STALE_DATA: {
        "ar": "البيانات معروضة من آخر نسخة ناجحة، وليست محدَّثة الآن.",
        "en": "Showing the last successful snapshot; it is not current.",
        "tone": "warn",
    },
    Status.AMBIGUOUS_REQUEST: {
        "ar": "الطلب يحتمل أكثر من معنى، أحتاج توضيحًا قبل الحساب.",
        "en": "The request is ambiguous; clarification is required.",
        "tone": "info",
    },
    Status.DATA_CONFLICT: {
        "ar": "توجد تعارضات في البيانات المصدر، والأرقام تعكس القيم كما وردت.",
        "en": "Source data contains conflicts; figures reflect values as recorded.",
        "tone": "warn",
    },
    Status.UNSUPPORTED_METRIC: {
        "ar": "هذا المقياس غير معتمد، ولا يمكن حسابه من البيانات المتاحة.",
        "en": "This metric is not approved and cannot be computed from available data.",
        "tone": "danger",
    },
    Status.SOURCE_UNAVAILABLE: {
        "ar": "مصدر البيانات غير متاح حاليًا، ولا يمكن حساب أي رقم.",
        "en": "The data source is unavailable; no figure can be computed.",
        "tone": "danger",
    },
    Status.PROVIDER_UNAVAILABLE: {
        "ar": "خدمة التخطيط غير متاحة الآن؛ احتُفظ بطلبك كما هو ويمكنك إعادة المحاولة.",
        "en": "The planning service is unavailable; your request was preserved and can be retried.",
        "tone": "warn",
    },
}


def copy_for(status: Status, lang: str = "ar") -> str:
    """Presentation copy for a status (defaults to Arabic for the host)."""
    entry = STATUS_COPY.get(status)
    if not entry:
        return ""
    return entry.get(lang) or entry.get("en") or ""


def carries_numbers(status: Status) -> bool:
    """True only when the accompanying figures are usable as an answer."""
    return status in NUMERIC_STATUSES
