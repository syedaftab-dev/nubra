"""Opt-in full-corpus planning, with durable calls and bounded verification packets."""

import asyncio
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from planner.amendments import INACTIVE_STATUSES
from planner.analyzer import ScenarioAnalysis
from planner.gateway import Message, ModelGateway
from planner.gateway.contracts import AttemptUsage, GatewayError, LLMResponse
from planner.knowledge import Evidence
from planner.pipeline import EvidenceContext, PipelineState

log = logging.getLogger(__name__)


async def full_context_state(state, gateway, retriever, resolver, as_of):
    # All evidence is supplied, so no query-decomposition inference is needed.
    # Preserve the typed coverage contract with a single scenario element.
    analysis = ScenarioAnalysis.model_validate(
        {
            "elements": [
                {
                    "id": "e1",
                    "concern": state["scenario"][:240],
                    "queries": [state["scenario"][:120]],
                }
            ]
        }
    )
    hits, offset = [], None
    while True:
        points, offset = await retriever.client.scroll(
            retriever.collection, limit=128, offset=offset, with_payload=True, with_vectors=False
        )
        for point in points:
            hit = Evidence.model_validate(point.payload)
            if (
                hit.content_type not in {"footnote_history", "revision_marked"}
                and hit.regulatory_status != "non_operative"
                and hit.document_status not in {"superseded_version", "historical_version"}
                and resolver.annotate(hit, as_of=as_of).status not in INACTIVE_STATUSES
            ):
                hits.append(hit)
        if offset is None:
            break
    hits.sort(key=lambda hit: (hit.document_id, hit.page, hit.chunk_id))
    return PipelineState(
        state["scenario"],
        state["context"],
        state["deadline"],
        analysis,
        EvidenceContext(
            tuple(hits), {e.id: tuple(h.chunk_id for h in hits) for e in analysis.elements}
        ),
        state.get("optimization", False),
        None,
        True,
    )


def bind_aliases(draft, resolved, aliases):
    reverse = {
        alias: item for item in resolved.chunks if (alias := aliases.get(item.evidence.chunk_id))
    }
    updates = {}
    for collection in ("plan", "not_allowed", "open_questions"):
        items = []
        for item in getattr(draft, collection):
            citations = []
            for citation in item.citations:
                match = re.fullmatch(r"(E[1-9]\d*)(?:\s+p(\d+))?", citation.evidence_id.strip())
                entry = reverse.get(match[1]) if match else None
                # A wrong page suffix remains unknown and cannot fabricate metadata.
                if entry and (match[2] is None or int(match[2]) == entry.evidence.page):
                    citation = citation.model_copy(update={"evidence_id": entry.evidence.chunk_id})
                citations.append(citation)
            items.append(item.model_copy(update={"citations": tuple(citations)}))
        updates[collection] = tuple(items)
    return draft.model_copy(update=updates)


def _gemini_output_schema(schema):
    """Keep the wire grammar small while local validation uses the full schema."""
    root = schema.model_json_schema()

    def simplify(node):
        if "$ref" in node:
            return simplify(root["$defs"][node["$ref"].rsplit("/", 1)[-1]])
        result = {key: node[key] for key in ("type", "required", "enum") if key in node}
        if "properties" in node:
            result["properties"] = {
                name: simplify(value) for name, value in node["properties"].items()
            }
        if "items" in node:
            result["items"] = simplify(node["items"])
        if "anyOf" in node:
            result["anyOf"] = [simplify(value) for value in node["anyOf"]]
        return result

    return simplify(root)


class FullContextGateway(ModelGateway):
    def __init__(self, *args, cache: Path, spacing_redis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.spacing_redis = spacing_redis
        self.cache_path = cache
        cache.mkdir(parents=True, exist_ok=True)
        self._client.event_hooks["response"].append(self._save_wire_response)
        self.current_case = None
        self.temporary_http_retries = 0
        self.gemini38_run = False
        self.daily_allowance_exhausted = False
        self._replayed: set[tuple[str, str]] = set()

    async def _save_wire_response(self, response):
        await response.aread()
        identity = sha256(response.request.content).hexdigest()
        text = response.text
        for model in self.registry.models.values():
            text = text.replace(model.credential.get_secret_value(), "[REDACTED]")
        path = self.cache_path / f"{identity}.wire.json"
        path.write_text(
            json.dumps(
                {"case_id": self.current_case, "status": response.status_code, "body": text}
            ),
            encoding="utf-8",
        )

    async def _cached(self, request, schema):
        fingerprint = sha256(
            json.dumps(
                [
                    request.model_id,
                    self.registry.models[request.model_id].config.model_dump(mode="json"),
                    [m.model_dump() for m in request.messages],
                    request.response_format,
                    schema.model_json_schema(),
                    request.max_output_tokens,
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        path = self.cache_path / f"{fingerprint}.json"
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            replay_key = (request.context.request_id, fingerprint)
            if replay_key not in self._replayed:
                for stored in saved.get("attempts", []):
                    attempt = AttemptUsage.model_validate(stored)
                    request.context.record(
                        attempt.model_copy(
                            update={"attempt_number": request.context.next_attempt()}
                        )
                    )
                self._replayed.add(replay_key)
            return schema.model_validate(saved["result"]), LLMResponse.model_validate(
                saved["response"]
            )
        marker = path.with_suffix(".started")
        try:
            with marker.open("x") as stream:
                stream.write(request.stage)
        except FileExistsError:
            # A previous process may have dispatched. Never repeat an ambiguous call.
            raise GatewayError("invalid_request") from None
        before = len(request.context.attempts)
        for retry in range(self.temporary_http_retries + 1):
            if request.stage == "planner":
                redis = self.spacing_redis
                if redis is None:
                    raise GatewayError("accounting_unavailable")
                script = """
                local t=redis.call('TIME')
                local now=tonumber(t[1])*1000+math.floor(tonumber(t[2])/1000)
                local previous=tonumber(redis.call('GET',KEYS[1]) or '0')
                if now-previous < 65000 then return 65000-(now-previous) end
                redis.call('SET',KEYS[1],now)
                return 0
                """
                while wait := await redis.eval(script, 1, "nubra:full-context:planner-spacing"):
                    self._remaining(request.deadline)
                    await asyncio.sleep(min(wait / 1000, 30))
            if self.gemini38_run and request.stage == "planner":
                now = datetime.now(UTC)
                quota_day = (now - timedelta(hours=8)).date().isoformat()
                accepted = await self.spacing_redis.eval(
                    """local n=tonumber(redis.call('GET',KEYS[1]) or '0')
                    if n>=20 then return 0 end
                    redis.call('SET',KEYS[1],n+1,'EX',172800)
                    return n+1""",
                    1,
                    f"nubra:gemini38:requests:{quota_day}",
                )
                if not accepted:
                    self.daily_allowance_exhausted = True
                    marker.unlink()
                    raise GatewayError("rate_limited", provider_status=429)
                log.warning("Gemini 3.8 daily allowance reserved %s/20 (%s)", accepted, quota_day)
            try:
                result, response = await super().generate_json_with_response(
                    request.model_copy(
                        update={
                            "single_attempt": request.single_attempt
                            or request.stage not in {"verifier", "judge"}
                        }
                    ),
                    schema,
                    optimization=True,
                    fallback=(),
                )
                break
            except GatewayError as error:
                temporary = error.provider_status in {
                    408,
                    500,
                    502,
                    503,
                    504,
                }
                if self.gemini38_run:
                    temporary = error.provider_status == 503
                if not self.temporary_http_retries:
                    raise
                delay = max(180 if self.gemini38_run else 65, error.retry_after or 0)
                if (
                    not temporary
                    or retry == self.temporary_http_retries
                    or self._remaining(request.deadline) <= delay
                ):
                    if temporary or error.provider_status == 429:
                        marker.unlink()
                    raise
                log.warning(
                    "Retrying %s after HTTP %s in %gs", request.stage, error.provider_status, delay
                )
                await asyncio.sleep(delay)
        content = {
            "stage": request.stage,
            "model": request.model_id,
            "messages": [message.model_dump() for message in request.messages],
            "result": result.model_dump(mode="json"),
            "response": response.model_dump(mode="json"),
            "attempts": [a.model_dump(mode="json") for a in request.context.attempts[before:]],
        }
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
        return result, response

    def _fits(self, request, schema):
        schema_message = Message(
            role="system",
            content="Return one JSON value matching this JSON Schema. Return JSON only.\n"
            + json.dumps(schema.model_json_schema(), ensure_ascii=False, allow_nan=False),
        )
        prepared = self._prepare(
            request.model_copy(update={"messages": (schema_message, *request.messages)}),
            request.model_id,
        )
        reservation = prepared.input_tokens + prepared.output_tokens
        fits = reservation <= prepared.model.limits.tokens_per_minute
        if not fits:
            try:
                payload = json.loads(request.messages[-1].content)
                field_sizes = {
                    key: len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
                    for key, value in payload.items()
                }
            except (AttributeError, ValueError, TypeError):
                field_sizes = {}
            log.warning(
                "Full-context %s request estimate %d exceeds configured provider TPM %d; "
                "message byte counts=%s; data-field byte counts=%s",
                request.stage,
                reservation,
                prepared.model.limits.tokens_per_minute,
                [len(message.content.encode()) for message in request.messages],
                field_sizes,
            )
        return fits

    async def generate_json_with_response(self, request, schema, **kwargs):
        if request.stage == "repair":
            raise GatewayError("invalid_request")
        if request.stage == "verifier" and request.response_format is None:
            model = self.registry.models[request.model_id]
            if model.base_url.startswith("https://generativelanguage.googleapis.com/"):
                request = request.model_copy(
                    update={
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "verification_batch",
                                "schema": _gemini_output_schema(schema),
                            },
                        }
                    }
                )
        if request.stage != "verifier" or self._fits(request, schema):
            if not self._fits(request, schema):
                raise GatewayError("rate_limited")
            return await self._cached(request, schema)
        data = json.loads(request.messages[-1].content)
        results = {"claims": [], "gaps": []}
        response = None
        for kind in results:
            for row in data[kind]:
                ids = (
                    {c["evidence_id"] for c in row["citations"]}
                    if kind == "claims"
                    else set(row["evidence_ids"])
                )
                packet = {
                    **data,
                    "claims": [],
                    "gaps": [],
                    kind: [row],
                    "evidence": [e for e in data["evidence"] if e["id"] in ids],
                }
                part = request.model_copy(
                    update={
                        "messages": (
                            *request.messages[:-1],
                            Message(role="user", content=json.dumps(packet, separators=(",", ":"))),
                        )
                    }
                )
                if not self._fits(part, schema):
                    raise GatewayError("rate_limited")
                result, response = await self._cached(part, schema)
                results[kind].extend(getattr(result, kind))
        return schema.model_validate(results), response
