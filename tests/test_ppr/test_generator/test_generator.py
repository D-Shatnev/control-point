"""Offline contract tests for the CSV-to-PPR generator workflow."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from control_point.ppr.generator.generator import PPRGenerator
from control_point.ppr.models import Job, Task, Units


class FakeVLMClient:
    """Return configured JSON payloads and capture generation requests."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.prompts: list[str] = []

    def ask_json(self, prompt: str, **_: Any) -> dict[str, Any]:
        """Return the configured structured response without making network calls."""
        self.prompts.append(prompt)
        return self.payload


class FakeSearcher:
    """Return one configured normative job for every hierarchy query."""

    def __init__(self, job: Job | None) -> None:
        self.job = job
        self.calls: list[Sequence[tuple[str, str]]] = []

    def find_job(self, catalog_path: Sequence[tuple[str, str]]) -> Job | None:
        """Record the query and return the configured RAG result."""
        self.calls.append(catalog_path)
        return self.job


def write_calendar(tmp_path: Path, name: str = "Calendar work") -> Path:
    """Create the calendar CSV shape consumed by the existing generator."""
    csv_path = tmp_path / "calendar.csv"
    csv_path.write_text(f"name,start,stop\n{name},2026-01-01,2026-01-11\n", encoding="utf-8")
    return csv_path


def test_generate_skips_rag_for_an_unmapped_calendar_work_and_uses_vlm(tmp_path: Path) -> None:
    """An unmapped work must use the existing VLM fallback instead of indexing hierarchy[-1]."""
    client = FakeVLMClient(
        {
            "tasks": [
                {
                    "name": "Generated task one",
                    "unit": "м²",
                    "allocations": [
                        {
                            "resource_name": "Bulldozer",
                            "resource_kind": "machinery",
                            "unit": "маш.-час",
                            "quantity": 16,
                        }
                    ],
                },
                {
                    "name": "Generated task two",
                    "unit": "м²",
                    "allocations": [
                        {
                            "resource_name": "Loader",
                            "resource_kind": "machinery",
                            "unit": "маш.-час",
                            "quantity": 24,
                        }
                    ],
                }
            ]
        }
    )
    searcher = FakeSearcher(None)
    generator = PPRGenerator(
        client,
        searcher_factory=lambda: searcher,
        hierarchy_resolver=lambda _: [],
    )

    ppr = generator.generate(write_calendar(tmp_path))

    assert ppr.jobs[0].matched_catalog_code is None
    assert ppr.jobs[0].tasks[0].name == "Generated task one"
    assert ppr.jobs[0].tasks[0].start_datetime == ppr.jobs[0].start_datetime
    assert ppr.jobs[0].tasks[0].stop_datetime == ppr.jobs[0].start_datetime.replace(day=6)
    assert ppr.jobs[0].tasks[0].allocations[0].start_datetime == ppr.jobs[0].tasks[0].start_datetime
    assert ppr.jobs[0].tasks[0].allocations[0].stop_datetime == ppr.jobs[0].tasks[0].stop_datetime
    assert ppr.jobs[0].tasks[1].start_datetime == ppr.jobs[0].tasks[0].stop_datetime
    assert ppr.jobs[0].tasks[1].stop_datetime == ppr.jobs[0].stop_datetime
    assert ppr.jobs[0].tasks[1].allocations[0].start_datetime == ppr.jobs[0].tasks[1].start_datetime
    assert ppr.jobs[0].tasks[1].allocations[0].stop_datetime == ppr.jobs[0].tasks[1].stop_datetime
    assert not searcher.calls
    assert len(client.prompts) == 1


def test_generate_preserves_rag_first_workflow_and_allocates_task_time(tmp_path: Path) -> None:
    """A catalog match keeps the existing RAG-first path and avoids VLM decomposition."""
    client = FakeVLMClient({"tasks": []})
    searcher = FakeSearcher(Job(name="Norm", tasks=[Task(name="Устройство гидроизоляции", unit=Units.M2)]))
    hierarchy = [("10", "Preparation"), ("10.1", "Calendar work")]
    generator = PPRGenerator(
        client,
        searcher_factory=lambda: searcher,
        hierarchy_resolver=lambda _: hierarchy,
    )

    ppr = generator.generate(write_calendar(tmp_path))

    job = ppr.jobs[0]
    assert job.matched_catalog_code == "10.1"
    assert searcher.calls == [hierarchy]
    assert not client.prompts
    assert job.tasks[0].start_datetime == job.start_datetime
    assert job.tasks[0].stop_datetime == job.stop_datetime
