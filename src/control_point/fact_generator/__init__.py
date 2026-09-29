"""Public contracts and pipeline for generating equipment-detection facts."""

from control_point.fact_generator.fact_generator import Detector, generate_facts
from control_point.fact_generator.pipeline import run_pipeline
from control_point.fact_generator.pipeline_types import DetectedPhoto, TimedPhoto, WorkingHours
from control_point.fact_generator.working_hours_filter import filter_photos_by_working_hours

__all__ = [
    "DetectedPhoto",
    "Detector",
    "TimedPhoto",
    "WorkingHours",
    "filter_photos_by_working_hours",
    "generate_facts",
    "run_pipeline",
]
