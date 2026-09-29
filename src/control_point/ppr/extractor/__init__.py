"""Public entry points for extracting a PPR domain model from PDF."""

from control_point.ppr.extractor.dependencies import PPRDeps
from control_point.ppr.extractor.extractor import PPRExtractor

__all__ = ["PPRDeps", "PPRExtractor"]
