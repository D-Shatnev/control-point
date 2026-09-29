"""Orchestrate one bounded PPR extraction run from a PDF document."""

from collections.abc import Callable
from pathlib import Path

from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded

from control_point.constants import get_tables_detection_model_path
from control_point.ppr.extractor.agent import get_agent
from control_point.ppr.extractor.dependencies import PPRDeps
from control_point.ppr.extractor.tables_detector import detect_tables_in_pdf
from control_point.ppr.models import PPR


class PPRExtractor:
    """Parse PDFs through the existing table detection and agent workflow."""

    def __init__(
        self,
        agent_factory: Callable[[], object] = get_agent,
        table_detector: Callable[[str | Path, str | Path], dict[int, bool]] = detect_tables_in_pdf,
    ) -> None:
        """Inject external services while retaining production defaults."""
        self._agent_factory = agent_factory
        self._table_detector = table_detector

    async def parse_ppr(self, pdf_path: Path | str) -> PPR | None:
        """Run the extraction agent and return a PPR or ``None`` when its limit is exceeded."""
        pdf_path = Path(pdf_path)
        agent = self._agent_factory()

        tables_map = self._table_detector(
            model_path=get_tables_detection_model_path(),
            pdf_path=pdf_path,
        )

        deps = PPRDeps(pdf_path=pdf_path, tables_map=tables_map)
        limits = UsageLimits(tool_calls_limit=15)

        try:
            result = await agent.run(
                "Разбери PDF и верни структуру PPR.",
                deps=deps,
                usage_limits=limits,
            )
        except UsageLimitExceeded:
            return None

        return result.output
