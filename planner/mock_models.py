"""Deterministic local HTTP transport for the assignment demonstration."""

import json
import re
from collections.abc import Callable

import httpx

DEMO_CASES = {
    "broker enables retail python strategies": (
        (
            "Client strategy registration",
            "retail investor self developed algo registration",
            "What order rate and registration category apply to this strategy?",
        ),
        (
            "Broker API controls",
            "retail algo broker API static IP algo order tagging",
            "How will the broker identify orders and control API access?",
        ),
    ),
    "research analyst offers black-box strategies through multiple brokers": (
        (
            "Research analyst obligations",
            "black box algo provider research analyst registration",
            "What registration and research documentation apply to the proposed strategies?",
        ),
        (
            "Distribution through multiple brokers",
            "algo provider multiple broker exchange empanelment",
            "What arrangements will each proposed broker use?",
        ),
    ),
    "fintech attempts to use one shared api key": (
        (
            "API key sharing",
            "retail algo open API unique vendor client specific API key",
            "How will the platform identify each client under the proposed shared key?",
        ),
        (
            "Authentication controls",
            "retail broker API static IP authentication API client",
            "What authentication and IP controls apply to this proposed integration?",
        ),
    ),
}

DEMO_MODEL = "nubra-mock"


def _case(scenario: str) -> tuple:
    return DEMO_CASES.get(scenario.rstrip(".").casefold(), ())


def _plan(data: dict) -> dict:
    cases = _case(data["scenario"])
    evidence = {item["evidence_id"]: item for item in data["evidence"]}
    steps: list[dict] = []
    questions: list[dict] = []
    for index, element in enumerate(data["analysis"]["elements"]):
        key = element["id"]
        concern = element["concern"]
        if index == 0 and cases:
            for chunk_id in data["evidence_by_element"][key]:
                hit = evidence[chunk_id]
                if hit["status"] != "candidate":
                    continue
                text = hit["text"]
                words = list(re.finditer(r"\S+", text))
                if len(words) < 6:
                    continue
                steps.append(
                    {
                        "element_ids": [key],
                        "step": f"Review the cited passage for {concern.lower()} before proceeding.",
                        "why": "The passage is a starting point for checking how the scenario is configured.",
                        "citations": [
                            {
                                "evidence_id": chunk_id,
                                "quote": text[: words[min(11, len(words) - 1)].end()].strip(),
                            }
                        ],
                    }
                )
                break
        questions.append(
            {
                "element_ids": [key],
                "question": cases[index][2]
                if index < len(cases)
                else "What regulatory requirements apply to this scenario?",
                "why_unclear": "The demonstration leaves this question open.",
            }
        )
    return {"plan": steps, "not_allowed": [], "open_questions": questions}


def mock_completion(request: httpx.Request) -> httpx.Response:
    messages = json.loads(request.content)["messages"]
    schema = json.loads(messages[0]["content"].split("\n", 1)[1])["title"]
    data = json.loads(next(message["content"] for message in messages if message["role"] == "user"))
    if schema == "ScenarioAnalysis":
        cases = _case(data["scenario"])
        elements = [
            {"id": f"e{index}", "concern": concern, "queries": [query]}
            for index, (concern, query, _) in enumerate(cases, start=1)
        ]
        result = {
            "elements": elements
            or [
                {
                    "id": "e1",
                    "concern": "Scenario applicability",
                    "queries": [" ".join(data["scenario"].split())[:110]],
                }
            ]
        }
    elif schema == "UnverifiedPlanDraft":
        result = _plan(data)
    elif schema == "VerificationBatch":
        result = {
            "claims": [
                {
                    "id": row["id"],
                    "verdict": "supported"
                    if row["text"].startswith("Review the cited passage for ")
                    else "unsupported",
                    "reason": "Deterministic demonstration verdict.",
                }
                for row in data["claims"]
            ],
            "gaps": [{"id": row["id"], "verdict": "insufficient_evidence"} for row in data["gaps"]],
        }
    elif schema == "RepairDraft":
        result = {"proposals": []}
    else:
        return httpx.Response(400, json={"error": {"message": "Unknown mock schema"}})
    return httpx.Response(
        200,
        json={
            "model": DEMO_MODEL,
            "choices": [{"message": {"content": json.dumps(result)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 120},
        },
    )


def mock_wire(
    request: httpx.Request, handler: Callable[[httpx.Request], httpx.Response]
) -> httpx.Response:
    """Use the same deterministic fixture through either provider adapter."""
    payload = json.loads(request.content)
    anthropic = request.url.path.endswith("/messages")
    if anthropic:
        messages = payload["messages"]
        if system := payload.get("system"):
            schema, separator, instructions = system.partition("\n\n")
            messages.insert(0, {"role": "system", "content": schema})
            if separator:
                messages.insert(1, {"role": "system", "content": instructions})
        request = httpx.Request(request.method, request.url, json=payload)
    response = handler(request)
    if response.is_error:
        return response
    body = response.json()
    body["model"] = payload["model"]
    if anthropic:
        body = {
            "model": body["model"],
            "content": [{"type": "text", "text": body["choices"][0]["message"]["content"]}],
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": body["usage"]["prompt_tokens"],
                "output_tokens": body["usage"]["completion_tokens"],
            },
        }
    return httpx.Response(response.status_code, json=body)
