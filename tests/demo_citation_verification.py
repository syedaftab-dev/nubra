"""Show deterministic and mock semantic checks using OCR evidence from local Qdrant."""

import argparse
import asyncio
import json
import re
from contextlib import AsyncExitStack
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import monotonic

import httpx
from demo_analyzer_retrieval import EXAMPLES, mock_gateway, mock_reply
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.analyzer import ScenarioAnalysis
from planner.citations import validate_citations
from planner.completion import verify_and_repair
from planner.embeddings import LocalEmbeddings
from planner.gateway import RequestContext
from planner.gateway.accounting import RequestBudget
from planner.knowledge import KNOWLEDGE_COLLECTION, published_manifest
from planner.pipeline import EvidenceContext, PipelineState
from planner.planning import UnverifiedPlanDraft
from planner.retrieval import Retriever

SCENARIO = "Broker enables retail Python strategies."
NEGATIVE = re.compile(r"wouldn[’' ]?t\s+require", re.IGNORECASE)


async def demo(qdrant_url: str, cache: Path) -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        data = json.loads(json.loads(request.content)["messages"][-1]["content"])
        assert len(data["gaps"]) == 1
        assert len(data["claims"]) == 2
        return mock_reply(
            {
                "claims": [
                    {
                        "id": "p1:step_and_rationale",
                        "verdict": "supported",
                        "reason": "Mock: matches the negative wording on the OCR page.",
                    },
                    {
                        "id": "p2:step_and_rationale",
                        "verdict": "unsupported",
                        "reason": "Mock: reverses the negative wording in the OCR passage.",
                    },
                ],
                "gaps": [{"id": "g-e1", "verdict": "insufficient_evidence"}],
            }
        )

    async with AsyncExitStack() as stack:
        client = AsyncQdrantClient(url=qdrant_url)
        stack.push_async_callback(client.close)
        gateway = await stack.enter_async_context(mock_gateway(reply, context_window=131072))
        manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
        assert manifest is not None
        retriever = Retriever(client, LocalEmbeddings(cache))
        hit = next(
            hit
            for hit in await retriever.at_page("doc_03", 3)
            if hit.text_source == "rendered_page_ocr" and NEGATIVE.search(hit.trusted_text)
        )
        text = hit.trusted_text
        match = NEGATIVE.search(text)
        assert match is not None
        before = list(re.finditer(r"\S+", text[: match.start()]))
        after = list(re.finditer(r"\S+", text[match.end() :]))
        quote = text[
            before[-min(5, len(before))].start() if before else match.start() : match.end()
            + after[min(4, len(after) - 1)].end()
            if after
            else match.end()
        ]
        analysis = ScenarioAnalysis.model_validate({"elements": EXAMPLES[SCENARIO][:1]})
        state = PipelineState(
            SCENARIO,
            RequestContext(RequestBudget(Decimal(0))),
            monotonic() + 60,
            analysis,
            EvidenceContext((hit,), {"e1": (hit.chunk_id,)}),
        )
        resolver = AmendmentResolver.load()
        resolved = await resolver.resolve(
            state, retriever, as_of=date(2026, 12, 10), max_extra_chunks=0
        )
        citation = {"evidence_id": hit.chunk_id, "quote": quote}
        valid = {
            "element_ids": ["e1"],
            "step": "Retain the negative wording when reviewing page 3.",
            "why": "The rendered passage says registration would not be required in the stated case.",
            "citations": [citation],
        }
        fabricated = {
            **valid,
            "step": "Treat page 3 as imposing registration in the same stated case.",
            "why": "The page says registration would be required in that case.",
        }
        draft = UnverifiedPlanDraft.model_validate(
            {"plan": [valid, fabricated], "not_allowed": [], "open_questions": []}
        )
        forged = {
            **fabricated,
            "citations": [{**citation, "quote": NEGATIVE.sub("would require", quote, count=1)}],
        }
        forged_draft = UnverifiedPlanDraft.model_validate(
            {"plan": [forged], "not_allowed": [], "open_questions": []}
        )
        lookup = {hit.chunk_id: resolved.chunks[0]}
        checked = validate_citations(draft, lookup, ("e1",))
        assert len(checked.items) == 2 and not checked.issues
        forged_check = validate_citations(forged_draft, lookup, ("e1",))
        assert forged_check.issues[0].code == "quote_mismatch"
        result = await verify_and_repair(state, resolved, draft, gateway, resolver, retriever)
        assert len(result.plan) == 1 and result.plan[0].step == valid["step"]
        assert [attempt.stage for attempt in result.attempts] == ["verifier"]
        print(
            f"Local Qdrant index: {manifest.point_count} points. OCR source: {hit.document_name}, p. {hit.page}."
        )
        print("Valid claim: quotation matched; MOCK supported; retained.")
        print(
            "Fabricated reversal using a genuine quote: quotation matched; MOCK unsupported; removed."
        )
        print("Forged quote with the OCR negative removed: deterministic quote_mismatch.")
        print("Recorded gateway calls: one verifier batch including gap evidence.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdrant-url", default="http://localhost:6333")
    parser.add_argument("--cache", type=Path, default=Path("data/processed/models"))
    args = parser.parse_args()
    asyncio.run(demo(args.qdrant_url, args.cache))
