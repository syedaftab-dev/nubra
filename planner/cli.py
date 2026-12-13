"""Local document ingestion, retrieval and evaluation commands."""

import argparse
import asyncio
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError
from qdrant_client import AsyncQdrantClient

from planner.bootstrap import DEFAULT_ARTIFACT, bootstrap, export_index
from planner.documents import InputError
from planner.embeddings import LocalEmbeddings
from planner.gateway.contracts import GatewayError
from planner.indexer import ChunkConfig, CorpusPaths, ingest, write_json
from planner.knowledge import DEVELOPMENT_COLLECTION, KNOWLEDGE_COLLECTION, published_manifest
from planner.retrieval import EvidenceFilter, Retriever
from planner.retrieval_eval import OPTIMIZATION_DATA, evaluate, read_scenarios


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdrant-url", default=os.environ.get("QDRANT_URL", "http://qdrant:6333"))
    parser.add_argument(
        "--model-cache",
        type=Path,
        default=Path(os.environ.get("NUBRA_EMBEDDING_CACHE", "data/processed/models")),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("ingest")
    start_index = commands.add_parser("bootstrap")
    for command in (load, start_index):
        command.add_argument("--ocr", choices=["review", "all", "none"], default="review")
        command.add_argument("--chunk-tokens", type=int, default=320)
        command.add_argument("--overlap-tokens", type=int, default=60)
        command.add_argument("--batch-size", type=int, default=24)
    start_index.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    export = commands.add_parser("export-index")
    export.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    export.add_argument("--source-manifest", type=Path)
    commands.add_parser("prepare-models")
    commands.add_parser("status")
    model_commands = commands.add_parser("models").add_subparsers(
        dest="models_command", required=True
    )
    check = model_commands.add_parser("check")
    check.add_argument("--registry", type=Path, default=Path("config/models.yaml"))
    check.add_argument("--pipeline", type=Path, default=Path("config/pipeline.yaml"))
    check.add_argument("--selected", type=Path, default=Path("config/selected.yaml"))
    check.add_argument("--live", action="store_true")
    check.add_argument("--model", action="append", dest="model_ids")
    check.add_argument("--output-tokens", type=int, default=128)
    query = commands.add_parser("query")
    query.add_argument("text")
    query.add_argument("--mode", choices=["dense", "sparse", "hybrid"], default="hybrid")
    query.add_argument("--limit", type=int, default=8)
    query.add_argument("--output", type=Path)
    query.add_argument("--document-id")
    query.add_argument("--page", type=int)
    query.add_argument("--content-type")
    query.add_argument("--regulatory-status")
    benchmark = commands.add_parser("evaluate")
    benchmark.add_argument(
        "--output", type=Path, default=Path("data/processed/retrieval-evaluation.json")
    )
    optimize = commands.add_parser("optimize")
    optimize.add_argument("--eval", type=Path, default=OPTIMIZATION_DATA)
    optimize.add_argument("--config", type=Path)
    optimize.add_argument("--registry", type=Path)
    optimize.add_argument("--pipeline", type=Path)
    optimize.add_argument("--selected", type=Path)
    optimize.add_argument("--min-quality", type=float, default=0.80)
    optimize.add_argument("--budget-usd", type=Decimal, required=True)
    optimize.add_argument(
        "--run-id", default="local", help="Reuse the ID to retain the Redis budget"
    )
    optimize.add_argument(
        "--demo", action="store_true", help="Saved RAG comparison at a disclosed demo bar"
    )
    optimize.add_argument("--output", type=Path, default=Path("reports"))
    optimization_mode = optimize.add_mutually_exclusive_group()
    optimization_mode.add_argument("--mock", action="store_true", default=False)
    optimization_mode.add_argument(
        "--live", action="store_true", help="Run a new optimizer sweep using the configured models"
    )
    optimization_mode.add_argument(
        "--saved-rag",
        action="store_true",
        help="Compare already judged retrieval runs with no provider calls",
    )
    for command in (query, benchmark):
        command.add_argument("--development", action="store_true")
        command.add_argument("--candidates", type=int, default=32)
    return parser.parse_args()


async def run(args: argparse.Namespace) -> dict | list:
    if args.command == "optimize":
        if getattr(args, "demo", False) and not getattr(args, "saved_rag", False):
            raise ValueError("--demo requires --saved-rag")
        from planner.saved_optimization import run_saved_optimization

        if getattr(args, "saved_rag", False):
            return run_saved_optimization(args)
        from planner.optimizer import run_optimizer

        if not args.live and os.environ.get("PLAN_MODE") == "mock":
            args.mock = True
        if args.config is None:
            args.config = Path("config/optimizer-live.yaml")
        if not args.mock:
            args.registry = args.registry or Path(
                os.environ.get("MODEL_REGISTRY_PATH", "config/models.yaml")
            )
            args.pipeline = args.pipeline or Path(
                os.environ.get("MODEL_PIPELINE_PATH", "config/pipeline.yaml")
            )
        return await run_optimizer(args)
    if args.command == "models":
        from planner.gateway.probe import check_models

        return await check_models(
            args.registry,
            args.pipeline,
            args.selected,
            live=args.live,
            model_ids=args.model_ids,
            output_tokens=args.output_tokens,
        )
    embeddings = LocalEmbeddings(
        args.model_cache, download=args.command in {"prepare-models", "bootstrap"}
    )
    if args.command == "prepare-models":
        await asyncio.to_thread(embeddings.passage_batch, ["Local embedding cache verification"])
        return embeddings.identity()
    client = AsyncQdrantClient(url=args.qdrant_url, timeout=30, check_compatibility=False)
    try:
        if args.command == "export-index":
            return await export_index(
                client,
                CorpusPaths(),
                args.artifact,
                source_manifest=args.source_manifest,
            )
        if args.command == "bootstrap":
            return await bootstrap(
                client,
                embeddings,
                CorpusPaths(),
                ChunkConfig(args.chunk_tokens, args.overlap_tokens),
                args.artifact,
                ocr_mode=args.ocr,
                batch_size=args.batch_size,
            )
        if args.command == "ingest":
            return await ingest(
                client,
                embeddings,
                CorpusPaths(),
                ChunkConfig(args.chunk_tokens, args.overlap_tokens),
                ocr_mode=args.ocr,
                batch_size=args.batch_size,
            )
        if args.command == "status":
            return {
                alias: manifest.model_dump() if manifest else None
                for alias in (KNOWLEDGE_COLLECTION, DEVELOPMENT_COLLECTION)
                if (manifest := await published_manifest(client, alias)) is not None
            }
        alias = DEVELOPMENT_COLLECTION if args.development else KNOWLEDGE_COLLECTION
        manifest = await published_manifest(client, alias)
        if manifest is None:
            raise InputError(f"No valid index is published under {alias}")
        # Pin one validated generation so a concurrent publication cannot mix retrieval results.
        retriever = Retriever(
            client, embeddings, collection=manifest.collection, candidates=args.candidates
        )
        if args.command == "evaluate":
            result = await evaluate(retriever, read_scenarios(OPTIMIZATION_DATA))
            result.update(
                index_fingerprint=manifest.fingerprint,
                index_alias=alias,
                candidate_limit=args.candidates,
            )
            write_json(args.output, result)
            return {
                mode: {k: v for k, v in metrics.items() if k != "scenarios"}
                for mode, metrics in result["modes"].items()
            }
        filters = EvidenceFilter(
            document_id=args.document_id,
            page=args.page,
            content_type=args.content_type,
            regulatory_status=args.regulatory_status,
        )
        evidence = await retriever.search(
            args.text, mode=args.mode, limit=args.limit, filters=filters
        )
        if args.output:
            write_json(
                args.output,
                [
                    {**hit.model_dump(exclude={"trusted_text"}), "preview": hit.trusted_text[:180]}
                    for hit in evidence
                ],
            )
        return [hit.model_dump(exclude={"trusted_text"}) for hit in evidence]
    finally:
        await client.close()


def optimizer_error_message(error: ValueError | GatewayError) -> str:
    if isinstance(error, ValidationError):
        message = "; ".join(
            f"{'.'.join(map(str, entry['loc']))}: {entry['msg']}"
            for entry in error.errors(include_input=False, include_context=False, include_url=False)
        )
    elif isinstance(error, GatewayError):
        message = str(error.as_api_error()["error"]["message"])
    else:
        message = str(error)

    # Registry credential variables can have operator-defined names.
    secrets = {
        value
        for name, value in os.environ.items()
        if value
        and (len(value) >= 8 or re.search(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", name, re.I))
    }
    for value in sorted(secrets, key=len, reverse=True):
        message = message.replace(value, "[redacted]")
    message = re.sub(r"(://)[^\s/@]+@", r"\1[redacted]@", message)
    message = re.sub(
        r"""(?i)(\bbearer\s+|(?:[\w-]*(?:api[_-]?key|token|secret|password|credential))\s*[=:]\s*)(?:"[^"]*"|'[^']*'|[^\s,&;]+)""",
        r"\1[redacted]",
        message,
    )
    return " ".join(message.split()) or f"Local command failed ({type(error).__name__})."


def main() -> int:
    args = parse_args()
    try:
        result = asyncio.run(run(args))
    except InputError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        message = (
            optimizer_error_message(exc)
            if args.command == "optimize" and isinstance(exc, (ValueError, GatewayError))
            else f"Local command failed ({type(exc).__name__})."
        )
        print(message, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.command == "optimize":
        return {
            "selected": 0,
            "fallback_selected": 2,
            "infeasible": 2,
            "quota_deferred": 2,
            "interrupted": 130,
        }.get(result["status"], 1)
    return 0


def optimize_main() -> int:
    sys.argv.insert(1, "optimize")
    return main()


if __name__ == "__main__":
    raise SystemExit(main())
