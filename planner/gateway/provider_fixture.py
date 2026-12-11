"""Fixed, non-regulatory analyzer fixture for direct zero-price provider checks."""

import re

from planner.gateway.contracts import Message

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
GROQ_BASE = "https://api.groq.com/openai/v1"
CLOUDFLARE_BASE = re.compile(r"https://api\.cloudflare\.com/client/v4/accounts/[0-9a-f]{32}/ai/v1")
FREE_GEMMA_IDS = frozenset({"gemma-4-26b-a4b-it", "gemma-4-31b-it"})
MINIMAL_GEMMA_THINKING = {
    "extra_body": {
        "google": {"thinking_config": {"thinking_level": "minimal", "include_thoughts": False}}
    }
}
PROBE_OUTPUT_CAP = 900
PROBE_SCENARIO = (
    "At a fictional aquarium workshop, the facilities team wants to lend water-testing kits "
    "to visitors, let volunteer guides photograph their completed models for a bulletin board, "
    "and let teams book two shared microscopes. Some kits may be returned in an unlabeled box. "
    "The workshop has not decided who checks kit contents, whether visitors can decline photos, "
    "or how overlapping reservations will be handled. Identify distinct operational concerns "
    "for kit accountability, photo choice, and microscope scheduling. All people and practices "
    "in this scenario are fictional. The workshop has no published rules in this exercise."
)


def direct_fixture_provider(base_url: str) -> str | None:
    if base_url == GROQ_BASE:
        return "groq"
    if CLOUDFLARE_BASE.fullmatch(base_url):
        return "cloudflare"
    return None


def fixture_messages() -> tuple[Message, Message]:
    import json

    from planner.analyzer import ANALYZER_PROMPT

    return (
        Message(role="system", content=ANALYZER_PROMPT),
        Message(role="user", content=json.dumps({"scenario": PROBE_SCENARIO})),
    )


def fixture_response_format() -> dict:
    from planner.analyzer import ScenarioAnalysis

    def required(schema: dict) -> dict:
        data = {
            key: required(value) if isinstance(value, dict) else value
            for key, value in schema.items()
            if key != "default"
        }
        if "properties" in data:
            data["required"] = list(data["properties"])
        return data

    return {
        "type": "json_schema",
        "json_schema": {
            "name": "scenario_analysis",
            "strict": True,
            "schema": required(ScenarioAnalysis.model_json_schema()),
        },
    }
