"""Core versioning for the intelligence engine.

``CORE_API_VERSION`` is bumped only on breaking contract changes. Persisted
records store it so an installation can detect a core/schema mismatch instead of
silently mis-reading old data.
"""

__version__ = "1.0.0"

CORE_API_VERSION = 1

# Persisted alongside every snapshot and query audit entry.
# 2: rate_limits / sync_locks / oauth_states + single-published-snapshot index.
# 3: owner-approved, installation-scoped business glossary and revisions.
# 4: owner-governed semantic metadata on discovered source fields (labels,
#    role, aggregation, aliases, reviewer) that survives snapshot refreshes.
SCHEMA_VERSION = 4
