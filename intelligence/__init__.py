"""Universal Intelligence Engine — a reusable, database-integrated analytics core.

The package is deliberately independent of any host application. Host-specific
code lives in ``intelligence.eoc`` (or another host package) and only talks to
the core through the contracts in :mod:`intelligence.contracts`.
"""

from intelligence.version import __version__, CORE_API_VERSION

__all__ = ["__version__", "CORE_API_VERSION"]
