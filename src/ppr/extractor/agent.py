from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from src.ppr.models import PPR
from src.ppr.extractor.tools import describe_pages, get_pages_content
from src.prompts.agent import INSTRUCTIONS
from src.constants import VLLM_API_KEY, VLLM_BASE_URL, VLLM_MODEL_CLIENT_NAME


@dataclass
class PPRDeps:
    pdf_path: Path
    tables_map: dict[int, bool]


def get_agent():
    provider = OpenAIProvider(
        base_url=VLLM_BASE_URL,
        api_key=VLLM_API_KEY,
    )

    model = OpenAIChatModel(
        VLLM_MODEL_CLIENT_NAME,
        provider=provider,
    )

    agent = Agent(
        model=model,
        deps_type=PPRDeps,
        instructions=INSTRUCTIONS,
        tools=[describe_pages, get_pages_content],
        output_type=PPR,
        retries={"output": 3},
        model_settings={
        "extra_body": {
            "enable_thinking": False,
        }
    },
        # capabilities=[ProcessEventStream(debug_handler)]
    )
    return agent
