from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from src.ppr.models import PPR
from src.ppr.extractor.tools import describe_pages, get_pages_content
from src.prompts.agent import INSTRUCTIONS
from src.constants import VLM_API_KEY, VLM_BASE_URL


@dataclass
class PPRDeps:
    pdf_path: Path
    tables_map: dict[int, bool]

def get_agent():
    provider = OpenAIProvider(
        base_url=VLM_BASE_URL,
        api_key=VLM_API_KEY,
    )

    model = OpenAIChatModel(
        "deepseek/deepseek-v4-flash-vision-exp",
        provider=provider,
    )

    agent = Agent(
        model=model,
        deps_type=PPRDeps,
        instructions=INSTRUCTIONS,
        tools=[describe_pages, get_pages_content],
        output_type=PPR,
        # capabilities=[ProcessEventStream(debug_handler)]
    )
    return agent