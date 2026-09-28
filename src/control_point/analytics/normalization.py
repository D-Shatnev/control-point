"""Normative conversion services for project analytics."""

from __future__ import annotations

from control_point.analytics.models import AnalyticsTimeline, KtiPatch
from control_point.analytics.settings import load_kti


class KtiNormalization:
    """Convert physical hourly equipment presence into normative machine hours."""

    def __init__(self, *, kti: float | None = None) -> None:
        """Initialize normalization with an environment-derived or explicit KTI."""
        self.kti = load_kti() if kti is None else self._validate_kti(kti)

    def calculate(self, timeline: AnalyticsTimeline) -> KtiPatch:
        """Return a patch containing normative machine hours for every timeline hour."""
        return KtiPatch(
            kti=self.kti,
            normative_machine_hours_by_hour={
                hour.starts_at: {
                    equipment_class: count / self.kti
                    for equipment_class, count in hour.physical_equipment_counts.items()
                }
                for hour in timeline.hours
            },
        )

    @staticmethod
    def _validate_kti(kti: float) -> float:
        """Validate an explicitly supplied technical utilization coefficient."""
        if isinstance(kti, bool) or not isinstance(kti, (int, float)) or not 0 < kti <= 1:
            raise ValueError("kti must be greater than 0 and at most 1")
        return float(kti)
