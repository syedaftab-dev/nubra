"""Run the three assignment prompts with a mock gateway and a local Qdrant index."""

import argparse
import asyncio
import json
from collections.abc import Callable
from contextlib import AsyncExitStack
from decimal import Decimal
from pathlib import Path
from time import monotonic

import httpx
from qdrant_client import AsyncQdrantClient

from planner.config import ModelRegistry
from planner.embeddings import LocalEmbeddings
from planner.gateway import ModelGateway, RequestContext
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter, RequestBudget
from planner.gateway.routing import PipelineConfig, resolve_registry
from planner.knowledge import KNOWLEDGE_COLLECTION
from planner.pipeline import analyze_and_retrieve
from planner.retrieval import Retriever


def mock_gateway(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    context_window: int = 8192,
    price: int = 0,
) -> ModelGateway:
    registry = ModelRegistry.model_validate(
        {
            "models": [
                {
                    "id": "mock",
                    "api": "openai",
                    "base_url": "https://mock.invalid/v1",
                    "api_key_env": "MOCK_KEY",
                    "model": "deterministic-mock",
                    "context_window": context_window,
                    "price_per_million_tokens": {"input": price, "output": price},
                    "limits": {"requests_per_minute": 100, "tokens_per_minute": 100000},
                }
            ]
        }
    )
    pipeline = PipelineConfig.model_validate(
        {
            "stages": dict.fromkeys(
                ("analyzer", "planner", "verifier", "judge"),
                {"model": "mock", "max_output_tokens": 900},
            )
        }
    )
    return ModelGateway(
        resolve_registry(registry, {"MOCK_KEY": "synthetic"}),
        InMemoryBudgetStore(Decimal("1") if price else Decimal(0)),
        InMemoryRateLimiter(),
        pipeline=pipeline,
        transport=httpx.MockTransport(handler),
    )


def mock_reply(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(payload)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 200, "completion_tokens": 180},
        },
    )


def element(id_: str, concern: str, actor: str, practice: str, *queries: str) -> dict:
    return {
        "id": id_,
        "concern": concern,
        "actors": [actor],
        "practices": [practice],
        "queries": queries,
    }


# Handwritten mock decompositions from assignment wording alone.
EXAMPLES = {
    "Broker enables retail Python strategies.": [
        element(
            "e1",
            "Client development and registration",
            "broker",
            "retail Python strategies",
            "retail investor self developed algos Python registration orders per second threshold",
            "tech savvy client own algo API empanelment registration",
        ),
        element(
            "e2",
            "Broker API controls and order identification",
            "broker",
            "enables strategies",
            "retail broker API static IP authentication algo ID tagging orders",
            "stock broker responsibilities API access client developed algos",
        ),
    ],
    "Research analyst offers black-box strategies through multiple brokers.": [
        element(
            "e1",
            "Research analyst obligations for black-box strategies",
            "research analyst",
            "offers black-box strategies",
            "black box algorithm provider research analyst registration research report",
            "SEBI research analyst black box algo research report requirements",
        ),
        element(
            "e2",
            "Distribution through multiple brokers",
            "research analyst",
            "offers strategies through multiple brokers",
            "empanelled algo provider multiple stock brokers algo registration exchange",
            "black box algo provider broker empanelment multiple brokers agreements",
        ),
    ],
    "Fintech attempts to use one shared API key.": [
        element(
            "e1",
            "API key sharing and client identification",
            "fintech",
            "one shared API key",
            "shared API key open API unique client specific API key retail algo trading",
            "unique API key client vendor specific identification API access",
        ),
        element(
            "e2",
            "Authentication and access controls",
            "fintech",
            "shared API key",
            "retail algo API static IP whitelisting client authentication OAuth two factor",
            "broker vendor API credentials static IP mapping API access controls",
        ),
    ],
}


async def demo(qdrant_url: str, cache: Path) -> None:
    def reply(request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        scenario = json.loads(messages[-1]["content"])["scenario"]
        return mock_reply({"elements": EXAMPLES[scenario]})

    async with AsyncExitStack() as stack:
        client = AsyncQdrantClient(url=qdrant_url)
        stack.push_async_callback(client.close)
        gateway = await stack.enter_async_context(mock_gateway(reply))
        retriever = Retriever(client, LocalEmbeddings(cache))
        count = await client.count(KNOWLEDGE_COLLECTION, exact=True)
        print(f"Existing Qdrant index: {count.count} points")
        for scenario in EXAMPLES:
            state = await analyze_and_retrieve(
                scenario,
                gateway,
                retriever,
                RequestContext(RequestBudget(Decimal(0))),
                deadline=monotonic() + 60,
            )
            evidence = {hit.chunk_id: hit for hit in state.evidence.chunks}
            assert len(evidence) == len(state.evidence.chunks) <= 8
            print(f"MOCK analyzer: {scenario} ({len(evidence)} real retrieved chunks)")
            for item in state.analysis.elements:
                hits = [evidence[key] for key in state.evidence.by_element[item.id]]
                assert hits and all(hit.document_name and hit.source_hash for hit in hits)
                assert all(hit.regulatory_status != "non_operative" for hit in hits)
                anchors = list(dict.fromkeys((hit.document_name, hit.page) for hit in hits))
                print(
                    f"  {item.id} {item.concern} ({len(item.queries)} queries, {len(hits)} chunks)"
                )
                for name, page in anchors:
                    print(f"    {name}, p. {page}")


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--qdrant-url", default="http://localhost:6333")
    arguments.add_argument("--cache", type=Path, default=Path("data/processed/models"))
    args = arguments.parse_args()
    asyncio.run(demo(args.qdrant_url, args.cache))
