from pathlib import Path
from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded

from control_point.constants import TABLES_DETECTION_MODEL_PATH
from control_point.ppr.extractor.agent import PPR, PPRDeps, get_agent
from control_point.ppr.extractor.tables_detector import detect_tables_in_pdf


class PPRExtractor:
    @staticmethod
    async def parse_ppr(pdf_path: Path|str) -> PPR | None:
        """Запускает агента на PDF и возвращает PPR (или None при превышении лимита)."""
        pdf_path = Path(pdf_path)
        agent = get_agent()

        tables_map = detect_tables_in_pdf(
            model_path=TABLES_DETECTION_MODEL_PATH,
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
        except UsageLimitExceeded as e:
            return None

        return result.output
