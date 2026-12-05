"""Public ids of the persisted plan contract.

The stored plan (``schema_version 1.0``) has always spoken its own, stable ids
(``task_count``, ``task_date``, ``category``…), while the registry speaks the
ids of the approved metadata (``tasks_count``, ``date``, ``service_category``…).
The two vocabularies must stay reconcilable, so this module owns the mapping and
every other module derives its direction from here instead of re-declaring it.
"""

from __future__ import annotations

METRIC_TO_REGISTRY = {
    "task_count": "tasks_count",
    "participant_count": "participants_total",
    "volunteer_count": "volunteers_total",
    "non_volunteer_count": "non_volunteers_total",
    "service_totals": "service_counts_total",
}

DIMENSION_TO_REGISTRY = {
    "branch": "branch",
    "activity_classification": "activity_category",
    "activity_type": "activity_type",
    "activity_details": "activity_detail",
    "category": "service_category",
    "event_type": "event_type",
    "task_date": "date",
}

METRIC_TO_CONTRACT = {value: key for key, value in METRIC_TO_REGISTRY.items()}
DIMENSION_TO_CONTRACT = {value: key for key, value in DIMENSION_TO_REGISTRY.items()}

# The contract carries the task date under its own id, whatever the registry
# calls the date column.
DATE_CONTRACT_ID = "task_date"


def to_contract_metric(registry_id: str) -> str:
    """Registry metric id → public contract id (unknown ids pass through)."""
    return METRIC_TO_CONTRACT.get(registry_id, registry_id)


def to_contract_dimension(registry_id: str, *, is_date: bool = False) -> str:
    """Registry dimension id → public contract id (unknown ids pass through)."""
    if is_date:
        return DATE_CONTRACT_ID
    return DIMENSION_TO_CONTRACT.get(registry_id, registry_id)


def to_registry_metric(contract_id: str) -> str:
    return METRIC_TO_REGISTRY.get(contract_id, contract_id)


def to_registry_dimension(contract_id: str) -> str:
    return DIMENSION_TO_REGISTRY.get(contract_id, contract_id)
