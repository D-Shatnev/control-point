"""Factory for the existing PPR extraction agent and its VLM provider."""

from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from control_point.ppr.extractor.dependencies import PPRDeps
from control_point.ppr.extractor.tools import describe_pages, get_pages_content
from control_point.ppr.models import PPR
from control_point.ppr.prompts import load_extraction_instructions
from control_point.vlm.config import VLMSettings, get_vlm_settings


def get_agent(settings: VLMSettings | None = None) -> Agent:
    """Create the existing PPR extraction agent from validated VLM settings."""
    settings = settings or get_vlm_settings()
    base_url = settings.base_url.rstrip("/")
    if base_url.endswith("/chat/completions"):
        base_url = base_url[: -len("/chat/completions")]
    provider = OpenAIProvider(
        base_url=base_url,
        api_key=settings.api_key,
    )

    model = OpenAIChatModel(
        settings.model,
        provider=provider,
    )

    agent = Agent(
        model=model,
        deps_type=PPRDeps,
        instructions=load_extraction_instructions(),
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
