"""Public PPR services exposed without eager generator initialization."""

# Lazy imports below intentionally prevent a PPR ↔ RAG import cycle.
# pylint: disable=import-outside-toplevel

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from control_point.ppr.generator.generator import PPRGenerator
    from control_point.ppr.manager.ppr_manager import PPRManager

__all__ = ["PPRGenerator", "PPRManager"]


def __getattr__(name: str) -> Any:
    """Load public PPR services only when a caller explicitly requests one."""
    if name == "PPRGenerator":
        from control_point.ppr.generator.generator import PPRGenerator

        return PPRGenerator
    if name == "PPRManager":
        from control_point.ppr.manager.ppr_manager import PPRManager

        return PPRManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
