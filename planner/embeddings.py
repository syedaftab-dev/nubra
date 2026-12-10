"""Local FastEmbed inference with bounded async query execution."""

import asyncio
import math
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from typing import Literal, Protocol

from qdrant_client import models

from planner.knowledge import DENSE_VECTOR_SIZE, fingerprint

DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"
MAX_DENSE_TOKENS = 512
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
Mode = Literal["dense", "sparse", "hybrid"]


class Embedder(Protocol):
    async def query(
        self, text: str, mode: Mode
    ) -> tuple[list[float] | None, models.SparseVector | None]: ...


def validated_dense(vector) -> list[float]:
    values = [float(value) for value in vector]
    if len(values) != DENSE_VECTOR_SIZE or not all(math.isfinite(value) for value in values):
        raise ValueError("Invalid dense embedding dimensions or values")
    return values


class LocalEmbeddings:
    def __init__(self, cache: Path, *, download: bool = False, threads: int = 2) -> None:
        self.cache = cache
        self.download = download
        self.threads = threads
        self._dense = None
        self._sparse = None
        self._tokenizer = None
        self._query_slot = asyncio.Semaphore(1)

    @property
    def dense(self):
        if self._dense is None:
            from fastembed import TextEmbedding

            self._dense = TextEmbedding(
                model_name=DENSE_MODEL,
                cache_dir=str(self.cache),
                threads=self.threads,
                local_files_only=not self.download,
            )
        return self._dense

    @property
    def sparse(self):
        if self._sparse is None:
            from fastembed import SparseTextEmbedding

            self._sparse = SparseTextEmbedding(
                model_name=SPARSE_MODEL,
                cache_dir=str(self.cache),
                threads=self.threads,
                local_files_only=not self.download,
            )
        return self._sparse

    def token_count(self, text: str) -> int:
        if self._tokenizer is None:
            from tokenizers import Tokenizer

            # Use the model's tokenizer without its inference-time truncation.
            self._tokenizer = Tokenizer.from_str(self.dense.model.tokenizer.to_str())
            self._tokenizer.no_truncation()
            self._tokenizer.no_padding()
        return len(self._tokenizer.encode(text).ids)

    def identity(self) -> dict[str, str]:
        model_dir = Path(self.dense.model._model_dir)
        with (model_dir / self.dense.model.model_description.model_file).open("rb") as asset:
            weights = file_digest(asset, "sha256").hexdigest()
        sparse_dir = Path(self.sparse.model._model_dir)
        sparse_assets = {}
        for path in sorted(sparse_dir.rglob("*")):
            if path.is_file():
                with path.open("rb") as asset:
                    sparse_assets[path.relative_to(sparse_dir).as_posix()] = file_digest(
                        asset, "sha256"
                    ).hexdigest()
        return {
            "dense": DENSE_MODEL,
            "sparse": SPARSE_MODEL,
            "fastembed": version("fastembed"),
            "dense_weights_sha256": weights,
            "tokenizer_sha256": fingerprint(self.dense.model.tokenizer.to_str()),
            "sparse_assets_sha256": fingerprint(sparse_assets),
        }

    def passage_batch(self, texts: list[str]) -> list[tuple[list[float], models.SparseVector]]:
        if any(self.token_count(text) > MAX_DENSE_TOKENS for text in texts):
            raise ValueError("Document chunk exceeds the dense model input limit")
        dense = self.dense.passage_embed(texts, batch_size=len(texts))
        sparse = self.sparse.passage_embed(texts)
        return [
            (
                validated_dense(d),
                models.SparseVector(indices=s.indices.tolist(), values=s.values.tolist()),
            )
            for d, s in zip(dense, sparse, strict=True)
        ]

    def _query(
        self, text: str, mode: Mode
    ) -> tuple[list[float] | None, models.SparseVector | None]:
        dense = None
        sparse = None
        if mode != "sparse":
            if self.token_count(QUERY_PREFIX + text) > MAX_DENSE_TOKENS:
                raise ValueError(
                    "Query exceeds the dense model input limit; split it into subqueries"
                )
            dense = validated_dense(next(self.dense.embed([QUERY_PREFIX + text])))
        if mode != "dense":
            value = next(self.sparse.query_embed(text))
            sparse = models.SparseVector(
                indices=value.indices.tolist(), values=value.values.tolist()
            )
        return dense, sparse

    async def query(
        self, text: str, mode: Mode
    ) -> tuple[list[float] | None, models.SparseVector | None]:
        # A cancelled caller must not release the slot while its native work is still running.
        await self._query_slot.acquire()
        task = asyncio.create_task(asyncio.to_thread(self._query, text, mode))

        def release(done: asyncio.Task) -> None:
            self._query_slot.release()
            if not done.cancelled():
                done.exception()

        task.add_done_callback(release)
        return await asyncio.shield(task)
