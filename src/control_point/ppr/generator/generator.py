"""Generate a draft PPR from a calendar schedule, RAG, and optional VLM fallback."""

import csv
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.generator.jobs_catalog import get_job_hierarchy
from control_point.ppr.generator.stages import collapse_tasks
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.models import PPR, Job, PPRType, Task
from control_point.ppr.prompts import (
    load_job_decomposition_prompt,
    load_site_context_prompt,
    load_tasks_schema,
)
from control_point.rag import get_searcher
from control_point.vlm import VLMClient


class JobSearcher(Protocol):
    """RAG dependency used by the PPR generation workflow."""

    def find_job(self, catalog_path: Sequence[tuple[str, str]]) -> Job | None:
        """Return a normative job for the supplied calendar-work hierarchy."""


class PPRGenerator:
    """Generate a draft PPR from a calendar CSV and optional site images."""

    def __init__(
        self,
        client: VLMClient,
        searcher_factory: Callable[[], JobSearcher] = get_searcher,
        hierarchy_resolver: Callable[[str], list[tuple[str, str]]] = get_job_hierarchy,
    ) -> None:
        """Create a generator with production defaults or injectable offline dependencies."""
        self.client = client
        self._searcher_factory = searcher_factory
        self._hierarchy_resolver = hierarchy_resolver

    def get_jobs_from_csv(self, csv_file: str | Path) -> list[Job]:
        """Parse calendar CSV rows into jobs with their planned time windows."""
        with open(csv_file, encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)  # header

            return [
                Job(
                    start_datetime=datetime.strptime(start, "%Y-%m-%d"),
                    stop_datetime=datetime.strptime(stop, "%Y-%m-%d"),
                    name=name,
                    matched_catalog_code=None,
                )
                for name, start, stop in reader
            ]

    def analyze_site(self, images: list[str | Path]) -> ObjectProfile:
        """Analyze site images, using profile defaults for unknown measurements."""
        data = self.client.ask_json(load_site_context_prompt(), images=images)
        if isinstance(data, dict):
            profile_fields = ObjectProfile().model_dump()
            data = {
                key: value
                for key, value in data.items()
                if value is not None and key in profile_fields
            }
        return ObjectProfile.model_validate(data)

    def _format_site_context(self, site_context: ObjectProfile | None) -> str:
        """Serialize site context for the existing decomposition prompt."""
        if not site_context:
            return "информация отсутствует"
        return site_context.model_dump_json(ensure_ascii=False)

    def _allocate_job_time(self, job: Job) -> None:
        """Distribute a job time window evenly across its tasks and allocations."""
        if job.start_datetime is None or job.stop_datetime is None:
            return

        tasks = job.tasks or []
        n = len(tasks)
        if n == 0:
            return

        total = job.stop_datetime - job.start_datetime
        if total.total_seconds() <= 0:
            return

        step = total / n

        for i, task in enumerate(tasks):
            task_start = job.start_datetime + step * i
            task_stop = job.start_datetime + step * (i + 1)

            task.start_datetime = task_start
            task.stop_datetime = task_stop

            for alloc in task.allocations:
                alloc.start_datetime = task_start
                alloc.stop_datetime = task_stop

    def generate_tasks_for_job(
        self,
        job: Job,
        site_context: ObjectProfile | None = None,
    ) -> list[Task]:
        """Decompose one unmatched calendar job through the existing VLM prompt."""
        prompt = load_job_decomposition_prompt().format(
            job_name=job.name,
            start=job.start_datetime.isoformat() if job.start_datetime else "?",
            stop=job.stop_datetime.isoformat() if job.stop_datetime else "?",
            site_context=self._format_site_context(site_context),
            json_schema=load_tasks_schema(),
        )

        data = self.client.ask_json(prompt)
        return [PPRManager.dict_to_task(task) for task in data["tasks"]]

    def generate(self, csv_path: str | Path, site_context: ObjectProfile | None = None) -> PPR:
        """Generate a partial PPR using RAG first and VLM only for unmatched work."""
        jobs = self.get_jobs_from_csv(csv_path)
        base_searcher = self._searcher_factory()
        for job in jobs:
            hierarchy = self._hierarchy_resolver(job.name)
            job.matched_catalog_code = hierarchy[-1][0] if hierarchy else None
            real_job = base_searcher.find_job(hierarchy) if hierarchy else None
            if real_job:
                job.tasks = recalculate_job(
                    Job(
                        name=job.name,
                        matched_catalog_code=real_job.matched_catalog_code,
                        start_datetime=job.start_datetime,
                        stop_datetime=job.stop_datetime,
                        tasks=real_job.tasks,
                    ),
                    site_context or ObjectProfile(),
                ).tasks
                job.tasks = collapse_tasks(job.tasks)
                self._allocate_job_time(job)

            else:
                job.tasks = self.generate_tasks_for_job(job, site_context)
                self._allocate_job_time(job)

        ppr = PPR(
            document_type=PPRType.PARTIAL,
            name="Модель ППР на основе CSV" + (" и кадров стройплощадки." if site_context else "."),
            object_name=None,
            object_type=None,
            start_datetime=None,
            stop_datetime=None,
            jobs=jobs,
        )
        return ppr
