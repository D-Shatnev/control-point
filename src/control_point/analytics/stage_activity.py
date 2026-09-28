"""Resolution of baseline stages active during timeline windows."""

from __future__ import annotations

from datetime import datetime, timedelta

from control_point.analytics.models import ActiveStagesPatch, AnalyticsTimeline


class ActiveStageResolution:
    """Determine which baseline stages overlap each hourly timeline window."""

    def calculate(self, timeline: AnalyticsTimeline) -> ActiveStagesPatch:
        """Return active stage identifiers for every hour, including empty windows."""
        return ActiveStagesPatch(
            active_stage_ids_by_hour={
                hour.starts_at: tuple(
                    stage.id
                    for stage in timeline.baseline_stages
                    if self._overlaps_window(
                        stage.starts_at,
                        stage.deadline_at,
                        hour.starts_at,
                        hour.starts_at + timedelta(hours=1),
                    )
                )
                for hour in timeline.hours
            }
        )

    @staticmethod
    def _overlaps_window(
        stage_starts_at: datetime,
        stage_deadline_at: datetime,
        window_starts_at: datetime,
        window_ends_at: datetime,
    ) -> bool:
        """Return whether [stage start, deadline) overlaps [window start, end)."""
        return stage_starts_at < window_ends_at and window_starts_at < stage_deadline_at
