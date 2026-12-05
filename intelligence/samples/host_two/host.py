"""Second host's role vocabulary mapped onto the core capability set."""

from __future__ import annotations

from intelligence.contracts import ALL_CAPABILITIES, CAP_ANALYZE, Principal

# This host's own roles — deliberately not EOC's.
ROLE_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "DIRECTOR": ALL_CAPABILITIES,
    "COORDINATOR": (CAP_ANALYZE,),
    "ANALYST": (CAP_ANALYZE,),
}


class OpsHostAdapter:
    key = "ops_portal"

    def resolve_principal(self, host_context) -> Principal:
        context = host_context or {}
        role = str(context.get("role_name") or "").strip().upper()
        return Principal(
            subject=str(context.get("user_id") or ""),
            display_name=str(context.get("full_name") or ""),
            tenant="host2",
            capabilities=frozenset(ROLE_CAPABILITIES.get(role, ())),
            host_role=role,
        )

    def tenant_for(self, host_context) -> str:
        return "host2"

    def branding(self) -> dict:
        return {
            "product": "Ops Intelligence",
            "product_ar": "ذكاء العمليات",
            "accent": "#0f766e",
        }
