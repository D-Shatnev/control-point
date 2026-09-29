"""Load PPR prompt templates bundled with the package."""

from functools import cache
from importlib.resources import files

_PROMPTS_DIRECTORY = files("control_point.ppr").joinpath("resources/prompts")


@cache
def load_prompt(name: str) -> str:
    """Return one UTF-8 PPR prompt resource by filename."""
    return _PROMPTS_DIRECTORY.joinpath(name).read_text(encoding="utf-8")


def load_extraction_instructions() -> str:
    """Return instructions for the PDF-to-PPR extraction agent."""
    return load_prompt("extraction_instructions.txt")


def load_job_decomposition_prompt() -> str:
    """Return the VLM template for decomposing an unmatched calendar job."""
    return load_prompt("job_decomposition.txt")


def load_site_context_prompt() -> str:
    """Return the VLM prompt for deriving an object profile from site images."""
    return load_prompt("site_context.txt")


def load_tasks_schema() -> str:
    """Return the JSON example embedded in the job-decomposition prompt."""
    return load_prompt("tasks_schema.json")
