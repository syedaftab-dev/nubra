import json
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from demo_analyzer_retrieval import mock_gateway, mock_reply
from test_amendment_planner import AS_OF, QUOTE, chunk, edge, resolver, source, state
from test_analyzer_retrieval import concern

from planner.analyzer import ScenarioAnalysis
from planner.citations import validate_citations
from planner.completion import complete_plan, verify_and_repair
from planner.gateway.contracts import BudgetExceeded, GatewayError
from planner.pipeline import EvidenceContext
from planner.planning import PlanItem, UnverifiedPlanDraft
from planner.retrieval import Retriever


def step(key="live", quote=QUOTE, *, element="e1", text="Check the documented mock requirement."):
    return {
        "step": text,
        "why": "The cited passage describes this condition.",
        "element_ids": [element],
        "citations": [{"evidence_id": key, "quote": quote}],
    }


def draft(*steps, questions=(), prohibitions=()) -> UnverifiedPlanDraft:
    return UnverifiedPlanDraft.model_validate(
        {"plan": steps, "open_questions": questions, "not_allowed": prohibitions}
    )


def response(data, verdict="supported", *, gaps=None):
    return mock_reply(
        {
            "claims": [
                {"id": row["id"], "verdict": verdict, "reason": "Deterministic mock verdict"}
                for row in data["claims"]
            ],
            "gaps": gaps
            if gaps is not None
            else [{"id": row["id"], "verdict": "insufficient_evidence"} for row in data["gaps"]],
        }
    )


def payload(request):
    wire = json.loads(request.content)["messages"]
    return json.loads(next(row["content"] for row in wire if row["role"] == "user"))


def test_citations_preserve_ocr_negatives_and_numeric_boundaries():
    quote = "Small orders wouldn’t require this filing below 10."
    review = resolver(sources=[source("doc_03")])
    hit = chunk("live", "doc_03", 3, trusted_text=quote, text_source="rendered_page_ocr")
    supplied = {"live": review.annotate(hit, as_of=AS_OF)}
    result = validate_citations(
        draft(
            step(quote="Small orders wouldn't\nrequire this filing below 10."),
            step(quote="Small orders would require this filing below 10."),
            step(quote="Small orders wouldn’t require this filing below 1."),
            step(key="made-up-id"),
            step(element="e8", quote=quote),
        ),
        supplied,
        ("e1", "e2"),
    )
    assert [item.id for item in result.items] == ["p1"]
    assert result.items[0].citations[0].page == 3
    assert [issue.code for issue in result.issues] == [
        "quote_mismatch",
        "quote_mismatch",
        "unknown_evidence",
        "invalid_element_ids",
        "missing_element_coverage",
    ]
    hidden = hit.model_copy(update={"text_source": "pdf_text_layer", "trusted_text": QUOTE})
    assert (
        validate_citations(
            draft(step()),
            {"live": review.annotate(hidden, as_of=AS_OF)},
            ("e1",),
        )
        .issues[0]
        .code
        == "inactive_evidence"
    )


def test_mandatory_citations_and_superseded_or_nonoperative_passages():
    review = resolver(edge())
    supplied = {
        key: review.annotate(hit, as_of=AS_OF)
        for key, hit in (
            ("superseded", chunk("superseded", "old", 4)),
            ("historical", chunk("historical", "new", 2, content_type="footnote_history")),
            ("revision", chunk("revision", "new", 3, content_type="revision_marked")),
        )
    }
    initial = draft(*(step(key=key) for key in supplied))
    empty = PlanItem.model_construct(step="Step", why="Why", element_ids=("e1",), citations=())
    initial = initial.model_copy(update={"plan": (*initial.plan, empty)})
    checked = validate_citations(initial, supplied, ("e1",))
    assert not checked.items
    assert [issue.code for issue in checked.issues] == [
        "inactive_evidence",
        "inactive_evidence",
        "inactive_evidence",
        "missing_citations",
        "missing_element_coverage",
    ]


@pytest.mark.asyncio
async def test_gap_discovery_is_in_first_batch_and_repairs_are_rechecked():
    review = resolver(
        edge(review_status="pending_human"),
        sources=[source("old"), source("new", effective_date="2026-12-10")],
    )
    live = chunk("live", "old", 1)
    found = chunk("found", "new", 1)
    request = state(live)
    resolved = await review.resolve(
        request, AsyncMock(spec=Retriever), as_of=AS_OF, max_extra_chunks=0
    )
    retriever = AsyncMock(spec=Retriever)
    retriever.search.return_value = [found]
    initial = draft(
        step(),
        questions=[
            {
                "element_ids": ["e1"],
                "question": "Does the mock exception apply?",
                "why_unclear": "More context is needed.",
            }
        ],
    )
    calls = []

    def provider(wire):
        data = payload(wire)
        calls.append(data)
        if len(calls) == 1:
            assert len(data["claims"]) == 1 and len(data["gaps"]) == 1
            assert data["gaps"][0]["evidence_ids"] == ["found"]
            extra = next(record for record in data["evidence"] if record["id"] == "found")
            assert extra["page"] == 1 and extra["effective"] == "2026-12-10"
            assert extra["relationships"][0]["state"] == "advisory"
            return response(
                data,
                gaps=[
                    {
                        "id": "q1",
                        "verdict": "answered",
                        "answer": "Mock answer",
                        "citations": [{"evidence_id": "found", "quote": QUOTE}],
                    }
                ],
            )
        if len(calls) == 2:
            return mock_reply({"proposals": [{"target_id": "q1", "claim": step(key="found")}]})
        assert len(data["claims"]) == 1 and not data["gaps"]
        assert data["claims"][0]["must_answer"] == "Does the mock exception apply?"
        return response(data)

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await verify_and_repair(request, resolved, initial, gateway, review, retriever)
    assert [attempt.stage for attempt in result.attempts] == ["verifier", "repair", "verifier"]
    assert len(result.plan) == 2 and not result.open_questions
    retriever.search.assert_awaited_once()


@pytest.mark.asyncio
async def test_reversed_meaning_and_partial_alternative_are_removed_after_one_repair():
    live = chunk("live", "old", 1)
    request = state(live)
    review = resolver()
    resolved = await review.resolve(request, AsyncMock(spec=Retriever), as_of=AS_OF)
    retriever = AsyncMock(spec=Retriever)
    retriever.search.return_value = [live]
    initial = draft(
        step(text="This clause says no words are required."),
        prohibitions=[
            {
                "what": "Mock prohibition",
                "alternative": "Invented alternative",
                "element_ids": ["e1"],
                "citations": [{"evidence_id": "live", "quote": QUOTE}],
            }
        ],
    )
    calls = 0

    def provider(wire):
        nonlocal calls
        calls += 1
        data = payload(wire)
        if calls == 1:
            assert {row["id"] for row in data["claims"]} == {
                "p1:step_and_rationale",
                "n1:prohibition",
                "n1:alternative",
            }
            response_payload = {
                "claims": [
                    {"id": "p1:step_and_rationale", "verdict": "unsupported", "reason": "Reversal"},
                    {"id": "n1:prohibition", "verdict": "supported", "reason": "Mock support"},
                    {"id": "n1:alternative", "verdict": "partial", "reason": "Incomplete"},
                ],
                "gaps": [{"id": "g-e1", "verdict": "insufficient_evidence"}],
            }
            return mock_reply(response_payload)
        if calls == 2:
            assert len(data["failed_verdicts"]) == 2
            return mock_reply(
                {
                    "proposals": [
                        {
                            "target_id": "g-e1",
                            "claim": step(text="New but still unsupported requirement."),
                        }
                    ]
                }
            )
        assert calls == 3
        return response(data, "unsupported")

    async with mock_gateway(provider, context_window=32768) as gateway:
        gateway.pipeline = gateway.pipeline.model_copy(update={"planner_prompt_version": "v1"})
        result = await verify_and_repair(request, resolved, initial, gateway, review, retriever)
    assert calls == 3
    assert not result.plan and not result.not_allowed
    assert result.open_questions[0].kind == "insufficient_evidence"
    assert result.open_questions[0].element_ids == ("e1",)


@pytest.mark.asyncio
async def test_v2_retains_supported_prohibition_and_specific_open_question():
    live = chunk("live", "old", 1)
    request = state(live)
    review = resolver()
    resolved = await review.resolve(request, AsyncMock(spec=Retriever), as_of=AS_OF)
    retriever = AsyncMock(spec=Retriever)
    retriever.search.return_value = []
    initial = draft(
        prohibitions=[
            {
                "what": "Submit the restricted fixture order.",
                "alternative": "Use the proposed fixture exemption.",
                "element_ids": ["e1"],
                "citations": [{"evidence_id": "live", "quote": QUOTE}],
            }
        ],
        questions=[
            {
                "question": "Does the exemption apply to orders placed before approval?",
                "why_unclear": "The passages omit the effective date of this exemption.",
                "element_ids": ["e1"],
            }
        ],
    )

    def provider(wire):
        return mock_reply(
            {
                "claims": [
                    {"id": "n1:prohibition", "verdict": "supported", "reason": "Anchored."},
                    {"id": "n1:alternative", "verdict": "unsupported", "reason": "No exemption."},
                ],
                "gaps": [{"id": "q1", "verdict": "insufficient_evidence"}],
            }
        )

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await verify_and_repair(request, resolved, initial, gateway, review, retriever)
    assert result.not_allowed[0].what == initial.not_allowed[0].what
    assert result.not_allowed[0].citations[0].quote == QUOTE
    assert "No compliant alternative" in result.not_allowed[0].alternative
    assert result.open_questions[0].why_unclear == initial.open_questions[0].why_unclear
    assert "compliant alternative" in result.open_questions[1].question
    assert all(
        not row.question.startswith("What requirements apply") for row in result.open_questions
    )


@pytest.mark.asyncio
async def test_unsettled_requires_two_anchored_quotations_and_covers_missing_elements():
    live = chunk("live", "old", 1)
    opposing_quote = "A mock clause must contain fewer than six words."
    other = chunk("other", "new", 2, trusted_text=opposing_quote)
    request = replace(
        state(live),
        analysis=ScenarioAnalysis.model_validate(
            {"elements": [concern(), concern("e2", ("other",))]}
        ),
        evidence=EvidenceContext((live,), {"e1": ("live",), "e2": ()}),
    )
    review = resolver()
    resolved = await review.resolve(request, AsyncMock(spec=Retriever), as_of=AS_OF)
    retriever = AsyncMock(spec=Retriever)
    retriever.search.side_effect = [[live, other], []]
    initial = draft(
        questions=[
            {
                "element_ids": ["e1"],
                "question": "Which mock version governs?",
                "why_unclear": "Mock texts conflict.",
            }
        ]
    )

    def provider(wire):
        data = payload(wire)
        return response(
            data,
            gaps=[
                {
                    "id": "q1",
                    "verdict": "unsettled",
                    "citations": [
                        {"evidence_id": "live", "quote": QUOTE},
                        {"evidence_id": "other", "quote": opposing_quote},
                    ],
                },
                {
                    "id": "g-e2",
                    "verdict": "unsettled",
                    "citations": [{"evidence_id": "live", "quote": QUOTE}],
                },
            ],
        )

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await verify_and_repair(request, resolved, initial, gateway, review, retriever)
    assert [item.kind for item in result.open_questions] == ["unsettled", "insufficient_evidence"]
    assert result.open_questions[1].element_ids == ("e2",)


@pytest.mark.asyncio
async def test_malformed_repair_does_not_trigger_gateway_schema_reask():
    live = chunk("live", "old", 1)
    request = state(live)
    review = resolver()
    resolved = await review.resolve(request, AsyncMock(spec=Retriever), as_of=AS_OF)
    retriever = AsyncMock(spec=Retriever)
    retriever.search.return_value = [live]

    def provider(wire):
        data = payload(wire)
        return (
            mock_reply({"wrong": "schema"}) if "targets" in data else response(data, "unsupported")
        )

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await verify_and_repair(
            request, resolved, draft(step()), gateway, review, retriever
        )
    assert [attempt.stage for attempt in result.attempts] == ["verifier", "repair"]
    assert result.attempts[-1].outcome == "invalid_output"
    assert result.repair_skipped
    assert not result.plan
    assert result.open_questions


@pytest.mark.asyncio
async def test_unchanged_unsupported_claim_cannot_get_a_second_verdict():
    live = chunk("live", "old", 1)
    request = state(live)
    review = resolver()
    retriever = AsyncMock(spec=Retriever)
    resolved = await review.resolve(request, retriever, as_of=AS_OF)
    retriever.search.return_value = [live]

    def provider(wire):
        data = payload(wire)
        if "targets" in data:
            return mock_reply({"proposals": [{"target_id": "g-e1", "claim": step()}]})
        assert data["gaps"], "An unchanged claim must not be rechecked"
        return response(data, "unsupported")

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await verify_and_repair(
            request, resolved, draft(step()), gateway, review, retriever
        )
    assert [attempt.stage for attempt in result.attempts] == ["verifier", "repair"]
    assert not result.plan and result.open_questions


@pytest.mark.asyncio
async def test_complete_plan_routes_missing_planner_coverage_to_the_verifier():
    request = state()
    review = resolver()
    retriever = AsyncMock(spec=Retriever)
    resolved = await review.resolve(request, retriever, as_of=AS_OF)
    retriever.search.return_value = []

    def provider(wire):
        data = payload(wire)
        if "analysis" in data:
            return mock_reply({"plan": [], "not_allowed": [], "open_questions": []})
        assert [gap["id"] for gap in data["gaps"]] == ["g-e1"]
        return response(data)

    async with mock_gateway(provider, context_window=32768) as gateway:
        result = await complete_plan(request, resolved, gateway, review, retriever)
    assert [attempt.stage for attempt in result.attempts] == ["planner", "verifier"]
    assert result.validation_issues[0].code == "missing_element_coverage"
    assert result.open_questions[0].element_ids == ("e1",)


@pytest.mark.parametrize("exception", [BudgetExceeded(), GatewayError("deadline_exceeded")])
@pytest.mark.asyncio
async def test_budget_and_deadline_errors_propagate(exception):
    live = chunk("live", "old", 1)
    review = resolver()
    request = state(live)
    resolved = await review.resolve(request, AsyncMock(spec=Retriever), as_of=AS_OF)
    retriever = AsyncMock(spec=Retriever)
    retriever.search.return_value = [live]
    async with mock_gateway(lambda _: pytest.fail("Gateway used HTTP after error")) as gateway:
        gateway.generate_json = AsyncMock(side_effect=exception)
        with pytest.raises(type(exception)) as error:
            await verify_and_repair(request, resolved, draft(step()), gateway, review, retriever)
    assert error.value is exception
