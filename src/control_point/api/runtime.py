"""Process-wide HTTP runtime controls for expensive project workflows."""

from __future__ import annotations

from functools import lru_cache

from anyio import CapacityLimiter

from control_point.constants import get_max_concurrent_operations


@lru_cache(maxsize=1)
def get_operation_limiter() -> CapacityLimiter:
    """Return the shared limiter for PPR generation and visual analysis requests."""
    return CapacityLimiter(get_max_concurrent_operations())
