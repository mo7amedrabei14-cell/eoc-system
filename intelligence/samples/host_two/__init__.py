"""Second host integration: a live-only deployment of the same core engine.

Nothing in ``intelligence/*.py`` (core) imports this package. It exists to prove
that the engine answers questions over a completely different schema, vocabulary
and storage — and, for this host, that direct read-only access to approved
operational tables and views (Strategy A) works on a real PostgreSQL server.

Differences from the EOC host on purpose:

===============  =========================  ==============================
                 EOC                        Second host (ops portal)
===============  =========================  ==============================
Data path        Google Sheets → snapshot   live operational tables/views
Storage          ``intelligence`` schema    ``ops_intel`` schema
Domain words     مهام / خدمات              أنشطة / مساهمات / شركاء
Role names       OWNER / MANAGER / …        DIRECTOR / COORDINATOR / ANALYST
Snapshot column  required                   none (no snapshot at all)
===============  =========================  ==============================
"""

from intelligence.samples.host_two.service import HostTwoService

__all__ = ["HostTwoService"]
