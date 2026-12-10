"""Demonstrate an unverified mock planner draft against the existing Qdrant index."""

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
from planner.embeddings import LocalEmbeddings
from planner.gateway import RequestContext
from planner.gateway.accounting import RequestBudget
from planner.knowledge import KNOWLEDGE_COLLECTION, published_manifest
from planner.pipeline import analyze_and_retrieve
from planner.planning import plan_scenario
from planner.retrieval import Retriever

SCENARIO = "Broker enables retail Python strategies."


def reply(request: httpx.Request) -> httpx.Response:
    data = json.loads(json.loads(request.content)["messages"][-1]["content"])
    assert data["scenario"] == SCENARIO
    if "evidence" not in data:
        return mock_reply({"elements": EXAMPLES[SCENARIO]})

    passages = {item["evidence_id"]: item for item in data["evidence"]}

    def citation(key: str) -> dict[str, str]:
        passage = passages[key]["text"]
        words = list(re.finditer(r"\S+", passage))
        assert len(words) >= 6
        return {
            "evidence_id": key,
            "quote": passage[: words[min(11, len(words) - 1)].end()].strip(),
        }

    conflict = next((item for item in data["unresolved_conflicts"] if item["id"] == "c01"), None)
    return mock_reply(
        {
            "plan": [
                {
                    "element_ids": ["e2"],
                    "step": "Review broker API controls and order identification before launch.",
                    "why": "Confirm how the retrieved API requirements apply to this rollout.",
                    "citations": [citation(data["evidence_by_element"]["e2"][0])],
                }
            ],
            "not_allowed": [],
            "open_questions": [
                {
                    "element_ids": ["e1"],
                    "question": "What registration steps apply to the client's own strategy?",
                    "why_unclear": "Order frequency and development details are unspecified, "
                    "and the retrieved registration wording needs reconciliation.",
                    "citations": [citation(key) for key in conflict["evidence_ids"][:4]]
                    if conflict
                    else [],
                }
            ],
        }
    )


async def demo(qdrant_url: str, cache: Path, as_of: date) -> None:
    async with AsyncExitStack() as stack:
        client = AsyncQdrantClient(url=qdrant_url)
        stack.push_async_callback(client.close)
        gateway = await stack.enter_async_context(mock_gateway(reply, context_window=131072))
        manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
        assert manifest is not None
        retriever = Retriever(client, LocalEmbeddings(cache))
        state = await analyze_and_retrieve(
            SCENARIO,
            gateway,
            retriever,
            RequestContext(RequestBudget(Decimal(0))),
            deadline=monotonic() + 60,
        )
        resolved = await AmendmentResolver.load().resolve(state, retriever, as_of=as_of)
        draft = await plan_scenario(state, resolved, gateway)
        evidence = {item.evidence.chunk_id: item.evidence for item in resolved.chunks}
        print(f"MOCK analyzer and planner, UNVERIFIED draft: {SCENARIO}")
        print(
            f"Existing index: {manifest.point_count} points, {len(state.evidence.chunks)} seed "
            f"chunks, {len(evidence)} chunks after anchor expansion."
        )
        for conflict in resolved.conflicts:
            anchors = dict.fromkeys(
                (evidence[key].document_name, evidence[key].page) for key in conflict.chunk_ids
            )
            print(f"Unresolved {conflict.conflict.id}: {list(anchors)}")
        for item in (*draft.plan, *draft.open_questions):
            wording = item.step if hasattr(item, "step") else item.question
            print(f"MOCK {', '.join(item.element_ids)}: {wording}")
            for cite in item.citations:
                hit = evidence[cite.evidence_id]
                print(f"  {hit.document_name}, p. {hit.page}")
        print(f"MOCK prohibited items: {len(draft.not_allowed)}")


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--qdrant-url", default="http://localhost:6333")
    arguments.add_argument("--cache", type=Path, default=Path("data/processed/models"))
    arguments.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 10))
    args = arguments.parse_args()
    asyncio.run(demo(args.qdrant_url, args.cache, args.as_of))
