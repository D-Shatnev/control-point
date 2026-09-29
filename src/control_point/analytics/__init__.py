"""Public contracts for on-the-fly project analytics."""

from control_point.analytics.allocation import ResourceAllocation
from control_point.analytics.calendar import WorkingCalendarCalculation
from control_point.analytics.data_quality import DataQualityCalculation
from control_point.analytics.insights import InsightCalculation
from control_point.analytics.models import (
    ActiveStagesPatch,
    AllocationPatch,
    AnalyticsInput,
    AnalyticsResult,
    AnalyticsTimeline,
    BaselineStage,
    BlindSpot,
    DataQualityPatch,
    EquipmentFact,
    InsightPatch,
    ProgressPatch,
    ResourceRequirement,
    RiskPatch,
    StageProgress,
    StageRisk,
    StageStatus,
    StageStatusInfo,
    StageStatusReason,
    StatusPatch,
    TimelineHour,
    UnplannedResource,
    UnplannedResourceReason,
    WorkingCalendarPatch,
    WorkingSchedule,
)
from control_point.analytics.pipeline import AnalyticsPipeline
from control_point.analytics.presentation import AnalyticsDashboard, AnalyticsPresenter
from control_point.analytics.progress import ProgressCalculation
from control_point.analytics.risk import RiskCalculation
from control_point.analytics.stage_activity import ActiveStageResolution
from control_point.analytics.status import StatusCalculation
from control_point.equipment import EquipmentClass

__all__ = [
    "ActiveStageResolution",
    "ActiveStagesPatch",
    "AllocationPatch",
    "AnalyticsDashboard",
    "AnalyticsInput",
    "AnalyticsPipeline",
    "AnalyticsPresenter",
    "AnalyticsResult",
    "AnalyticsTimeline",
    "BaselineStage",
    "BlindSpot",
    "DataQualityCalculation",
    "DataQualityPatch",
    "EquipmentClass",
    "EquipmentFact",
    "InsightCalculation",
    "InsightPatch",
    "ProgressCalculation",
    "ProgressPatch",
    "ResourceAllocation",
    "ResourceRequirement",
    "RiskCalculation",
    "RiskPatch",
    "StageProgress",
    "StageRisk",
    "StageStatus",
    "StageStatusInfo",
    "StageStatusReason",
    "StatusCalculation",
    "StatusPatch",
    "TimelineHour",
    "UnplannedResource",
    "UnplannedResourceReason",
    "WorkingCalendarCalculation",
    "WorkingCalendarPatch",
    "WorkingSchedule",
]
