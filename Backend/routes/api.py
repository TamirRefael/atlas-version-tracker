from __future__ import annotations

# Importing the route modules registers their handlers on the shared
# blueprint (each module decorates api_bp at import time). The blueprint is
# this module's only intentional export — handlers are not re-exported, so
# the list here can never drift out of sync with the real routes.
from Backend.routes import (  # noqa: F401
    admin,
    checks,
    comparisons,
    history,
    processes,
    systems,
)
from Backend.routes.blueprint import api_bp

__all__ = ["api_bp"]
