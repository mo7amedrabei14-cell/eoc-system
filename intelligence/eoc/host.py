"""EOC host adapter.

Maps the roles that already exist in EOC onto the engine's capability
vocabulary. No new roles are introduced and no existing authorization behaviour
changes: this module only decides what the intelligence module allows.
"""

from __future__ import annotations

from typing import Any

from intelligence.contracts import (
    ALL_CAPABILITIES,
    CAP_ANALYZE,
    CAP_AUDIT,
    CAP_CONFIGURE,
    CAP_SYNC,
    Principal,
)

OWNER_ROLES = {"OWNER", "المالك", "ADMIN", "GLOBAL_ADMIN", "ROOT"}
# Spec: Manager and Supervisor see the same dashboard and bot as the Owner, but
# never the configuration or refresh controls.
ANALYST_ROLES = {"MANAGER", "SUPERVISOR", "مشرف", "JOKER", "جوكر"}
YOUTH_ROLES = {"YOUTH", "YOUTH_EOC", "YVEOC", "شباب"}


class EOCHostAdapter:
    key = "eoc"

    def resolve_principal(self, host_context: dict[str, Any]) -> Principal:
        role = str(host_context.get("role_name") or "").strip()
        role_upper = role.upper()
        is_global_admin = bool(host_context.get("is_global_admin"))

        if is_global_admin or role in OWNER_ROLES or role_upper in OWNER_ROLES:
            capabilities = frozenset(ALL_CAPABILITIES)
        elif role in ANALYST_ROLES or role_upper in ANALYST_ROLES:
            capabilities = frozenset({CAP_ANALYZE})
        elif role in YOUTH_ROLES or role_upper in YOUTH_ROLES:
            capabilities = frozenset()
        else:
            capabilities = frozenset()

        # Owner auditing is a separate capability, but the Owner must hold it by
        # definition; analysts never do.
        if CAP_CONFIGURE in capabilities:
            capabilities = frozenset(set(capabilities) | {CAP_SYNC, CAP_AUDIT})

        return Principal(
            subject=str(host_context.get("user_id") or ""),
            display_name=str(host_context.get("full_name") or ""),
            tenant=str(host_context.get("tenant") or "eoc"),
            capabilities=capabilities,
            host_role=role,
        )

    def tenant_for(self, host_context: dict[str, Any]) -> str:
        return str(host_context.get("tenant") or "eoc")

    def branding(self) -> dict:
        return {
            "product_ar": "مركز الذكاء التحليلي",
            "product_en": "Intelligence Center",
            "host_ar": "مركز عمليات الطوارئ",
            "host_en": "Emergency Operations Center",
        }
