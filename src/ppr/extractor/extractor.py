from pathlib import Path
from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded
from src.ppr.extractor.utils import detect_tables_in_pdf
from src.constants import TABLES_DETECTION_MODEL_PATH

from src.ppr.extractor.agent import PPR, PPRDeps, get_agent

class PPRExtractor:
    @staticmethod
    async def parse_ppr(self, pdf_path: Path) -> PPR | None:
        """Запускает агента на PDF и возвращает PPR (или None при превышении лимита)."""
        agent = get_agent()

        tables_map = detect_tables_in_pdf(
            model_path=TABLES_DETECTION_MODEL_PATH,
            pdf_path=pdf_path,
        )

        deps = PPRDeps(pdf_path=pdf_path, tables_map=tables_map)
        limits = UsageLimits(tool_calls_limit=20)

        try:
            result = await agent.run(
                "Разбери PDF и верни структуру PPR.",
                deps=deps,
                usage_limits=limits,
            )
        except UsageLimitExceeded as e:
            return None
        
        return result.output