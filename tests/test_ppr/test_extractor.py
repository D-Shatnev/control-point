"""Contract tests for the PPR PDF extraction boundary."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic_ai import ModelRetry

from control_point.ppr.extractor.agent import PPRDeps as AgentPPRDeps
from control_point.ppr.extractor.dependencies import PPRDeps
from control_point.ppr.extractor.extractor import PPRExtractor
from control_point.ppr.extractor.tools import PPRDeps as ToolPPRDeps, _check_invalid
from control_point.ppr.models import PPR


class FakeAgent:
    """Minimal asynchronous agent that records its extraction inputs."""

    def __init__(self, output: PPR) -> None:
        self.output = output
        self.calls: list[dict[str, Any]] = []

    async def run(self, prompt: str, **kwargs: Any) -> SimpleNamespace:
        """Return the configured agent result and retain arguments for assertions."""
        self.calls.append({"prompt": prompt, **kwargs})
        return SimpleNamespace(output=self.output)


def test_agent_and_tools_use_one_shared_dependency_contract() -> None:
    """Agent declaration and tools must observe exactly the same mutable run state."""
    assert AgentPPRDeps is PPRDeps
    assert ToolPPRDeps is PPRDeps


def test_invalid_page_retry_uses_shared_mutable_run_state(tmp_path: Path) -> None:
    """A repeated invalid request is counted on the dependencies supplied to the agent."""
    deps = PPRDeps(pdf_path=tmp_path / "source.pdf")
    context = SimpleNamespace(deps=deps)

    _check_invalid(context, [5, 6], total=4)

    assert deps.invalid_attempts == 2
    with pytest.raises(ModelRetry, match="3 unavailable pages"):
        _check_invalid(context, [7], total=4)


def test_parse_ppr_runs_existing_workflow_with_injected_services(tmp_path: Path) -> None:
    """The orchestrator preserves agent prompt, tool limit, and table map behavior."""
    pdf_path = tmp_path / "source.pdf"
    pdf_path.touch()
    agent = FakeAgent(PPR(name="Extracted PPR"))
    detector_calls: list[dict[str, Any]] = []

    def table_detector(*, model_path: str | Path, pdf_path: str | Path) -> dict[int, bool]:
        """Record the delegated table-classification request."""
        detector_calls.append({"model_path": model_path, "pdf_path": pdf_path})
        return {1: False, 2: True}

    extractor = PPRExtractor(agent_factory=lambda: agent, table_detector=table_detector)
    result = asyncio.run(extractor.parse_ppr(pdf_path))

    assert result == PPR(name="Extracted PPR")
    assert detector_calls == [{"model_path": detector_calls[0]["model_path"], "pdf_path": pdf_path}]
    assert agent.calls[0]["prompt"] == "Разбери PDF и верни структуру PPR."
    assert agent.calls[0]["deps"] == PPRDeps(pdf_path=pdf_path, tables_map={1: False, 2: True})
    assert agent.calls[0]["usage_limits"].tool_calls_limit == 15
