import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from demo_analyzer_retrieval import mock_gateway, mock_reply
from test_amendment_planner import AS_OF, QUOTE, chunk, resolver

from planner.citations import bind_citation
from planner.completion import VerifiedPlan, VerifiedStep
from planner.config import Settings
from planner.evaluation import (
    JUDGE_PROMPT,
    Judgment,
    Scenario,
    aggregate,
    answer_items,
    evaluate_case,
    load_cases,
    score,
)
from planner.gateway.contracts import GatewayError
from planner.planning import DraftCitation, UnverifiedPlanDraft


def case(*, citations=True) -> Scenario:
    return Scenario.model_validate(
        {
            "id": "S01",
            "category": "general",
            "scenario": "Synthetic scenario",
            "key_points": [
                {
                    "id": "S01.k01",
                    "type": "plan",
                    "text": "A synthetic rubric point.",
                    "weight": 1,
                    "acceptable_citations": [["doc_01", 1]] if citations else [],
                }
            ],
            "expect": {
                "not_allowed": False,
                "open_questions": False,
                "must_rely_on": [],
                "must_not_cite_as_current": [],
            },
            "as_of_date": AS_OF,
            "review_notes": "",
            "human_review_status": "pending_human",
        }
    )


def evidence():
    from test_amendment_planner import source

    hit = chunk("live", "doc_01", 1)
    return {"live": resolver(sources=[source("doc_01")]).annotate(hit, as_of=AS_OF)}


def draft(quote: str) -> UnverifiedPlanDraft:
    return UnverifiedPlanDraft.model_validate(
        {
            "plan": [
                {
                    "element_ids": ["e1"],
                    "step": "Review the synthetic requirement",
                    "why": "Conditions apply",
                    "citations": [{"evidence_id": "live", "quote": quote}],
                }
            ],
            "not_allowed": [],
            "open_questions": [],
        }
    )


def test_loads_frozen_split_and_rejects_non_optimization_paths(tmp_path):
    assert len(load_cases(Path("eval/scenarios.jsonl"))) == 22
    with pytest.raises(ValueError, match="optimization"):
        load_cases(tmp_path / "holdout.jsonl")


@pytest.mark.parametrize(
    ("judged", "quote", "good"),
    [
        ("supported", QUOTE, True),
        ("unsupported", QUOTE, False),
        ("supported", "A fabricated sentence cannot match trusted text.", False),
    ],
)
def test_scores_only_correct_items_with_verified_citations(judged, quote, good):
    final = answer_items("final", draft(quote), evidence())
    judgment = Judgment(
        key_points={"S01.k01": final[0].id},
        claims={final[0].id: judged},
        scenario_correct=good,
    )
    metrics = score(case(), [], final, judgment)
    assert metrics["kp"] == metrics["gc"] == int(good)
    assert metrics["final_unsupported"] == int(not good)
    assert metrics["quality"] == pytest.approx(1 if good else 0.2 * (2 / 3))


def test_missing_citations_and_incomplete_answer():
    supported_draft = draft(QUOTE)
    row = supported_draft.plan[0].model_copy(update={"citations": ()})
    final = answer_items("final", supported_draft.model_copy(update={"plan": (row,)}), evidence())
    metrics = score(
        case(),
        [],
        final,
        Judgment(
            key_points={"S01.k01": None},
            claims={final[0].id: "supported"},
            scenario_correct=False,
        ),
    )
    assert metrics["final_unsupported"] == metrics["invalid_final_items"] == 1
    assert metrics["kp"] == metrics["gc"] == 0
    no_grounding = score(
        case(citations=False),
        [],
        [],
        Judgment(
            key_points={"S01.k01": None},
            claims={},
            scenario_correct=False,
        ),
    )
    assert no_grounding["gc"] is None
    assert no_grounding["quality"] == pytest.approx(1 / 6)
    with pytest.raises(GatewayError, match="schema"):
        score(case(), [], [], Judgment(key_points={}, claims={}, scenario_correct=False))


@pytest.mark.asyncio
async def test_fixed_batched_judge_keeps_rubric_out_of_workflow_and_reports_errors():
    supplied = evidence()
    bound = bind_citation(
        DraftCitation(evidence_id="live", quote=QUOTE), supplied, current_rule=True
    )
    result = VerifiedPlan(
        (VerifiedStep(("e1",), "Review synthetic requirement", "Conditions apply", (bound,)),),
        (),
        (),
        (),
        (),
        supplied,
    )
    graph = SimpleNamespace(
        ainvoke=AsyncMock(
            return_value={
                "draft": draft(QUOTE),
                "resolved": SimpleNamespace(chunks=tuple(supplied.values())),
                "result": result,
            }
        )
    )
    calls = []
    checkpoints = []

    def respond(request):
        assert [stage for stage, _ in checkpoints] == ["answer"]
        messages = json.loads(request.content)["messages"]
        payload = json.loads(messages[-1]["content"])
        calls.append(payload)
        assert {key for key in ("raw", "final", "evidence", "rubric") if key in payload} == {
            "raw",
            "final",
            "evidence",
            "rubric",
        }
        return mock_reply(
            {
                "key_points": {"S01.k01": payload["final"][0]["id"]},
                "claims": {
                    payload["raw"][0]["id"]: "unsupported",
                    payload["final"][0]["id"]: "supported",
                },
                "scenario_correct": True,
            }
        )

    async with mock_gateway(respond, context_window=32768) as gateway:
        row = await evaluate_case(
            SimpleNamespace(graph=graph, gateway=gateway),
            Settings(),
            case(),
            checkpoint=lambda stage, value: checkpoints.append((stage, value)),
        )
    assert "error" not in row, row.get("error")
    assert [stage for stage, _ in checkpoints] == ["answer", "judge"]
    assert checkpoints[0][1]["answer"]["plan"]
    assert calls[0]["evidence"][0]["text"] == QUOTE
    assert calls[0]["evidence"][0]["status"] == "candidate"
    assert len(calls) == 1 and [attempt["stage"] for attempt in row["attempts"]] == ["judge"]
    runner_input = graph.ainvoke.await_args.args[0]
    assert runner_input["optimization"] is True and "rubric" not in runner_input
    report = aggregate([row])
    assert report["passed"] and report["raw_hallucination_rate"] == 1
    failed = aggregate([{**row, "error": "deadline_exceeded", "schema_valid": False}])
    assert failed["failed_scenarios"] == ["S01"] and not failed["passed"]


@pytest.mark.asyncio
async def test_full_context_splits_judge_populations_when_packet_exceeds_tpm():
    supplied = evidence()
    result = VerifiedPlan(
        (
            VerifiedStep(
                ("e1",),
                "Review the synthetic requirement",
                "Conditions apply",
                (
                    bind_citation(
                        DraftCitation(evidence_id="live", quote=QUOTE), supplied, current_rule=True
                    ),
                ),
            ),
        ),
        (),
        (),
        (),
        (),
        supplied,
    )
    pipeline = SimpleNamespace(full_context=True, full_context_dropped=[])
    graph = SimpleNamespace(
        ainvoke=AsyncMock(
            return_value={
                "draft": draft(QUOTE),
                "resolved": SimpleNamespace(chunks=tuple(supplied.values())),
                "result": result,
                "pipeline": pipeline,
            }
        )
    )
    calls = []

    def respond(request):
        messages = json.loads(request.content)["messages"]
        assert any(message["content"] == JUDGE_PROMPT for message in messages)
        data = json.loads(messages[-1]["content"])
        calls.append(data)
        items = [item for item in data["raw"] or data["final"] if item["kind"] != "open_question"]
        return mock_reply(
            {
                "key_points": {
                    point["id"]: (data["final"][0]["id"] if data["final"] else None)
                    for point in data["rubric"]
                },
                "claims": {item["id"]: "supported" for item in items},
                "scenario_correct": bool(data["final"]),
            }
        )

    async with mock_gateway(respond, context_window=32768) as gateway:
        gateway._fits = lambda request, schema: (
            not (
                "raw" in json.loads(request.messages[-1].content)
                and "final" in json.loads(request.messages[-1].content)
                and json.loads(request.messages[-1].content)["raw"]
                and json.loads(request.messages[-1].content)["final"]
            )
        )
        row = await evaluate_case(SimpleNamespace(graph=graph, gateway=gateway), Settings(), case())
    assert "error" not in row, row.get("error")
    assert len(calls) == 2
    assert calls[0]["raw"] == [] and calls[0]["final"][0]["id"].startswith("raw:")
    assert calls[0]["rubric"] == []
    assert calls[1]["raw"] == [] and calls[1]["final"][0]["id"].startswith("final:")
    assert [attempt["stage"] for attempt in row["attempts"]] == ["judge", "judge"]
