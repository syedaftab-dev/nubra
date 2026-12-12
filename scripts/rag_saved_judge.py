"""Score saved retrieval answers through the authorized fixed Groq judge."""

import argparse
import asyncio
import json
import re
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from types import MappingProxyType
from uuid import uuid4

import yaml
from tokenizers import Tokenizer

from planner.config import Settings, load_model_registry
from planner.evaluation import JUDGE_PROMPT, AnswerItem, Judgment, aggregate, load_cases, score
from planner.gateway.accounting import RequestBudget
from planner.gateway.contracts import GatewayError, RequestContext
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.gateway.routing import load_pipeline, resolve_registry
from planner.gateway.service import ModelGateway, validate_json
from planner.infrastructure import create_redis_client
from planner.runtime import approved_live_registry, require_judge_permission
from planner.verification import messages
from scripts.full_context_demo import save
from scripts.rag_final_evaluation import GROQ_HOST, GROQ_MODEL, ROOT, quote_window, time_left

# Official OpenAI GPT-OSS tokenizer; optional local cache with a conservative
# UTF-8 byte estimate as fallback when the file is unavailable.
TOKENIZER_PATH = Path("data/processed/models/gpt-oss-120b-tokenizer.json")
TOKENIZER_SHA256 = "0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3"
PACKET_LIMIT = 6500
FIRST_PACKET_LIMIT = 6100
KEY_LIMIT = 150000
LABELS = ["supported", "partial", "unsupported"]
_DAILY_RESERVATION = """
local now=tonumber(redis.call('TIME')[1])
local expired=redis.call('ZRANGEBYSCORE',KEYS[1],'-inf',now-86400)
local n=tonumber(redis.call('GET',KEYS[3]) or '0')
for _,id in ipairs(expired) do
    n=n-tonumber(redis.call('HGET',KEYS[2],id) or '0')
    redis.call('HDEL',KEYS[2],id)
    redis.call('ZREM',KEYS[1],id)
end
local reserve=tonumber(ARGV[2])
if n+reserve>tonumber(ARGV[3]) then
    redis.call('SET',KEYS[3],n,'EX',172800)
    return 0
end
redis.call('ZADD',KEYS[1],now,ARGV[1])
redis.call('HSET',KEYS[2],ARGV[1],reserve)
redis.call('SET',KEYS[3],n+reserve,'EX',172800)
redis.call('EXPIRE',KEYS[1],172800)
redis.call('EXPIRE',KEYS[2],172800)
return 1
"""
_DAILY_RECONCILE = """
local old=redis.call('HGET',KEYS[2],ARGV[1])
if old then
    redis.call('HSET',KEYS[2],ARGV[1],ARGV[2])
    redis.call('INCRBY',KEYS[3],tonumber(ARGV[2])-tonumber(old))
end
return 1
"""
_DAILY_SEED = """
local added=redis.call('ZADD',KEYS[1],'NX',ARGV[2],ARGV[1])
if added==1 then
    redis.call('HSET',KEYS[2],ARGV[1],ARGV[3])
    redis.call('INCRBY',KEYS[3],ARGV[3])
end
for _,key in ipairs(KEYS) do redis.call('EXPIRE',key,172800) end
return added
"""


def daily_keys(label):
    return tuple(
        f"nubra:rag:judge:{{{label}}}:{field}" for field in ("rolling", "reservations", "total")
    )


async def seed_recent_local_usage(redis):
    marker = "nubra:rag:judge:independent-counters-initialized"
    if await redis.exists(marker):
        return
    for probe in ROOT.glob("key2-*probe.json"):
        stamp = int(probe.stat().st_mtime)
        record = json.loads(probe.read_text(encoding="utf-8"))
        if stamp > time() - 86400 and record.get("passed"):
            tokens = record["input_tokens"] + record["output_tokens"]
            await redis.eval(_DAILY_SEED, 3, *daily_keys("key2"), probe.name, stamp, tokens)
    roots = (
        Path("data/processed/full-context/run-flash-lite-obligations"),
        ROOT.parent / "flashlite-schema",
    )
    paths = [path for root in roots for path in root.glob("S*-result.json")]
    for folder in ROOT.iterdir():
        pending = {path.name.split("-")[0]: path for path in folder.glob("S*-judge-pending.json")}
        pending.update({path.name.split("-")[0]: path for path in folder.glob("S*-judged.json")})
        paths.extend(pending.values())
        paths.extend(folder.glob("S*-agreement.json"))
    for path in paths:
        stamp = int(path.stat().st_mtime)
        if stamp <= time() - 86400:
            continue
        row = json.loads(path.read_text(encoding="utf-8"))
        attempts = row.get(
            "judge_attempts", [a for a in row.get("attempts", []) if a["stage"] == "judge"]
        )
        for index, attempt in enumerate(attempts):
            if attempt["outcome"] == "rejected":
                continue
            tokens = sum(
                attempt[f"{field}_tokens"]
                if attempt[f"{field}_tokens"] is not None
                else attempt[f"reserved_{field}_tokens"]
                for field in ("input", "output")
            )
            identity = sha256(f"{path.as_posix()}:{index}".encode()).hexdigest()
            await redis.eval(
                _DAILY_SEED,
                3,
                *daily_keys(attempt.get("judge_key", "key1")),
                identity,
                stamp,
                tokens,
            )
    await redis.set(marker, "1")


class DailyLimited(Exception):
    """The judge reached its daily allowance or returned an unclassified quota error."""


class JudgePacketTooLarge(Exception):
    """The complete required information would not fit under the request limit."""


def read_items(data):
    return [
        AnswerItem(
            row["id"],
            row["kind"],
            tuple(row["text"]),
            tuple(row["citations"]),
            tuple(tuple(pair) for pair in row["quote_texts"]),
            frozenset(tuple(pair) for pair in row["anchors"]),
            row["valid"],
        )
        for row in data
    ]


def exact_object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def response_format(point_ids, claim_ids, final_ids):
    nullable_item = (
        {"anyOf": [{"type": "string", "enum": final_ids}, {"type": "null"}]}
        if final_ids
        else {"type": "null"}
    )
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "rag_judgment",
            "strict": True,
            "schema": exact_object(
                {
                    "key_points": exact_object(dict.fromkeys(point_ids, nullable_item)),
                    "claims": exact_object(
                        dict.fromkeys(claim_ids, {"type": "string", "enum": LABELS})
                    ),
                    "scenario_correct": {"type": "boolean"},
                }
            ),
        },
    }


def binding_error(judgment, point_ids, claim_ids, final_ids):
    complaints = []
    for name, expected, actual in (
        ("key_points", set(point_ids), set(judgment.key_points)),
        ("claims", set(claim_ids), set(judgment.claims)),
    ):
        if expected != actual:
            complaints.append(
                f"{name} expected IDs {sorted(expected)}, received {sorted(actual)[:20]}"
            )
    for key, item_id in judgment.key_points.items():
        if item_id is not None and item_id not in final_ids:
            complaints.append(f"{key} must map to a supplied final answer item or null")
    return ". ".join(complaints)


def answer_data(item, alias_ids):
    return {
        "id": item.id,
        "kind": item.kind,
        "text": item.text,
        "citations_valid": item.valid,
        "citation_ids": [alias_ids[pair] for pair in item.quote_texts],
    }


def packet_data(case, item_rows, evidence, *, key_points, surround):
    point_ids = [point.id for point in case.key_points] if key_points else []
    claim_ids = [item.id for item in item_rows] if not key_points else []
    final_ids = [item.id for item in item_rows if item.id.startswith("final:")]
    aliases = {
        pair: f"c{i}"
        for i, pair in enumerate(
            dict.fromkeys(pair for item in item_rows for pair in item.quote_texts), 1
        )
    }
    cited = []
    for (evidence_id, quote), alias in aliases.items():
        source = evidence[evidence_id]
        window = source["windows"][quote]
        if surround < 150:
            window = quote_window(window, quote, surround)
        cited.append(
            {
                k: v
                for k, v in source.items()
                if k not in {"id", "text", "windows"} and v not in (None, "", [], {})
            }
            | {"id": alias, "quote": quote, "text": window}
        )
    data = {
        "scenario": case.scenario,
        "as_of": case.as_of_date.isoformat(),
        "task": "key points and scenario correctness" if key_points else "claim verdicts",
        "KEY_POINT_IDS (keys of key_points)": point_ids,
        "CLAIM_IDS (keys of claims)": claim_ids,
        "FINAL_ITEM_IDS (values of key_points)": final_ids,
        "rubric": [point.model_dump() for point in case.key_points] if key_points else [],
        "expect": case.expect.model_dump(),
        "review_notes": case.review_notes,
        "raw": [answer_data(item, aliases) for item in item_rows if item.id.startswith("raw:")],
        "final": [answer_data(item, aliases) for item in item_rows if item.id.startswith("final:")],
        "evidence": cited,
    }
    return data, point_ids, claim_ids, final_ids


def header_delay(value):
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    units = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(
        float(n) * units[unit] for n, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|[hms])", value)
    )


def use_gpt_oss_tokenizer(gateway, path=TOKENIZER_PATH):
    if not path.is_file():
        return False
    content = path.read_bytes()
    if sha256(content).hexdigest() != TOKENIZER_SHA256:
        raise ValueError("Unexpected GPT-OSS tokenizer file")
    tokenizer = Tokenizer.from_str(content.decode("utf-8"))
    prepare = gateway._prepare

    def prepare_judge(request, model_id):
        result = prepare(request, model_id)
        if request.stage != "judge" or result.model.config.model != GROQ_MODEL:
            return result
        payload = json.dumps(result.wire.body, ensure_ascii=False, separators=(",", ":"))
        # Count the complete serialized request (including the native schema)
        # and reserve margin for Groq's server-side formatting.
        estimate = len(tokenizer.encode(payload, add_special_tokens=False).ids) + 640
        return replace(result, input_tokens=min(result.input_tokens, estimate))

    gateway._prepare = prepare_judge
    return True


def saved_judge_tokens():
    total = Counter()
    for probe in ROOT.glob("key2-*probe.json"):
        record = json.loads(probe.read_text(encoding="utf-8"))
        if record.get("passed"):
            total["key2"] += record["input_tokens"] + record["output_tokens"]
    for folder in ROOT.iterdir() if ROOT.exists() else ():
        records = {
            p.name.replace("-judge-pending.json", ""): p
            for p in folder.glob("S*-judge-pending.json")
        }
        records.update(
            {p.name.replace("-judged.json", ""): p for p in folder.glob("S*-judged.json")}
        )
        for path in [*records.values(), *folder.glob("S*-agreement.json")]:
            for attempt in json.loads(path.read_text(encoding="utf8")).get("judge_attempts", []):
                if attempt["outcome"] == "rejected":
                    continue
                for field in ("input", "output"):
                    used = attempt[f"{field}_tokens"]
                    total[attempt.get("judge_key", "key1")] += (
                        attempt[f"reserved_{field}_tokens"] if used is None else used
                    )
    return total


class SavedJudge:
    def __init__(self, gateway, redis, *, provider_json_mode=False, credentials=None):
        self.gateway = gateway
        self.redis = redis
        self.provider_json_mode = provider_json_mode
        self.tokens_remaining = None
        self.reset_at = 0.0
        self.daily_rejected = False
        self.resume_in = None
        self.run_tokens = saved_judge_tokens() if redis is not None else Counter()
        self.credentials = credentials or {}
        self.forced_key = None
        self.key_limit = KEY_LIMIT
        self.key_labels = {}
        self.active_label = None
        self.headers_by_key = {}
        gateway._client.event_hooks["response"].append(self.observe_headers)

    async def observe_headers(self, response):
        remaining = response.headers.get("x-ratelimit-remaining-tokens", "")
        self.tokens_remaining = int(remaining) if remaining.isdecimal() else None
        self.reset_at = monotonic() + max(
            header_delay(response.headers.get("x-ratelimit-reset-tokens")),
            header_delay(response.headers.get("Retry-After")),
        )
        if response.status_code == 429:
            await response.aread()
            text = response.text.lower()
            self.daily_rejected = bool(re.search(r"daily|per.?day|\b[tr]pd\b", text))
            if self.daily_rejected:
                self.resume_in = header_delay(response.headers.get("Retry-After")) or None

    def prepare(self, context, deadline, packet, correction=None):
        data, points, claims, final_ids = packet
        if correction:
            data = data | {"previous_output_mismatch": correction}
        wire_format = response_format(points, claims, final_ids)
        if self.provider_json_mode:
            data = data | {
                "response_rule": "Return exactly one JSON object matching output_schema. Use the required IDs as literal keys.",
                "output_schema": wire_format["json_schema"]["schema"],
            }
            wire_format = {"type": "json_object"}
        request = self.gateway.request_for(
            "judge", messages(JUDGE_PROMPT, data), context, deadline=deadline
        )
        if request is None:
            raise GatewayError("missing_model")
        request = request.model_copy(
            update={
                "single_attempt": True,
                "response_format": wire_format,
            }
        )
        prepared = self.gateway._prepare(request, request.model_id)
        return request, prepared.input_tokens + prepared.output_tokens

    def fitting_packet(self, case, items, evidence, context, deadline, *, key_points):
        for surround in (150, 70, 0):
            packet = packet_data(case, items, evidence, key_points=key_points, surround=surround)
            if self.prepare(context, deadline, packet)[1] <= FIRST_PACKET_LIMIT:
                return packet
        raise JudgePacketTooLarge

    async def local_quota_reset(self, label, next_packet_tokens):
        now = int(time())
        keys = daily_keys(label)
        ranked = await self.redis.zrange(keys[0], 0, -1, withscores=True)
        if not ranked:
            return None
        estimates = await self.redis.hmget(keys[1], [entry[0] for entry in ranked])
        total = sum(int(value or 0) for value in estimates)
        for (_, stamp), estimate in zip(ranked, estimates, strict=True):
            total -= int(estimate or 0)
            if total + next_packet_tokens <= self.key_limit:
                return max(1, stamp + 86401 - now)
        return None

    async def dispatch(self, request, estimate):
        if time_left() <= 0:
            raise GatewayError("deadline_exceeded")
        labels = (self.forced_key,) if self.forced_key else tuple(self.credentials) or ("key1",)
        reservation = uuid4().hex
        for key in labels:
            keys = daily_keys(key)
            if await self.redis.eval(
                _DAILY_RESERVATION, 3, *keys, reservation, estimate, self.key_limit
            ):
                break
        else:
            delays = [await self.local_quota_reset(label, estimate) for label in labels]
            self.resume_in = min((delay for delay in delays if delay is not None), default=None)
            raise DailyLimited("per-credential rolling 24h token ceiling")
        if self.active_label != key:
            self.active_label = key
            self.tokens_remaining, self.reset_at = self.headers_by_key.get(key, (None, 0.0))
        self.run_tokens[key] += estimate
        initial = len(request.context.attempts)
        if self.credentials:
            registry = self.gateway.registry
            model = registry.models[request.model_id]
            self.gateway.registry = replace(
                registry,
                models=MappingProxyType(
                    dict(registry.models)
                    | {
                        request.model_id: replace(
                            model,
                            credential=self.credentials[key],
                            quota_group=f"{model.quota_group}:{key}",
                        )
                    }
                ),
            )
        self.daily_rejected = False
        try:
            if self.tokens_remaining is not None and self.tokens_remaining < estimate:
                delay = max(0.0, self.reset_at - monotonic())
                if delay >= min(time_left(), request.deadline - monotonic()):
                    raise GatewayError("deadline_exceeded")
                if delay:
                    await asyncio.sleep(delay)
            response = await self.gateway.generate(request, optimization=True, fallback=())
        except GatewayError as exc:
            if exc.definitive_rejection or len(request.context.attempts) == initial:
                self.run_tokens[key] -= estimate
                await self.redis.eval(_DAILY_RECONCILE, 3, *keys, reservation, 0)
            if exc.provider_status == 429 and (
                self.daily_rejected or self.tokens_remaining is None
            ):
                raise DailyLimited("provider daily or unclassified quota response") from None
            raise
        finally:
            self.headers_by_key[key] = self.tokens_remaining, self.reset_at
            if self.credentials:
                self.gateway.registry = registry
            for attempt in request.context.attempts[initial:]:
                self.key_labels[request.context.request_id, attempt.attempt_number] = key
        if response.input_tokens is not None and response.output_tokens is not None:
            self.run_tokens[key] += response.input_tokens + response.output_tokens - estimate
            await self.redis.eval(
                _DAILY_RECONCILE,
                3,
                *keys,
                reservation,
                response.input_tokens + response.output_tokens,
            )
        return response

    async def judge_packet(self, context, deadline, packet):
        correction = None
        _, points, claims, final_ids = packet
        for _ in range(2):
            request, estimate = self.prepare(context, deadline, packet, correction)
            if estimate > PACKET_LIMIT:
                raise JudgePacketTooLarge
            try:
                response = await self.dispatch(request, estimate)
            except GatewayError as exc:
                if exc.provider_status != 429 or self.tokens_remaining is None:
                    raise
                delay = max(0, self.reset_at - monotonic())
                if not 0 < delay < min(time_left(), deadline - monotonic()):
                    raise
                await asyncio.sleep(delay)
                response = await self.dispatch(request, estimate)
            try:
                judgment = validate_json(response.text, Judgment)
            except GatewayError as error:
                correction = f"{error.code}: return only the requested structured JSON object."
                continue
            correction = binding_error(judgment, points, claims, final_ids)
            if not correction:
                return judgment
        raise GatewayError("schema_validation")

    async def judge(self, case, plan, context, deadline, cache, path):
        raw, final = read_items(plan["raw"]), read_items(plan["final"])
        evidence = plan["evidence"]
        points = self.fitting_packet(case, final, evidence, context, deadline, key_points=True)
        batches = []
        batch = []
        for item in (*raw, *final):
            if item.kind == "open_question":
                continue
            try:
                self.fitting_packet(
                    case, [*batch, item], evidence, context, deadline, key_points=False
                )
            except JudgePacketTooLarge:
                if not batch:
                    raise
                batches.append(batch)
                batch = []
            batch.append(item)
        if batch:
            batches.append(batch)
        packets = [
            points,
            *(
                self.fitting_packet(case, batch, evidence, context, deadline, key_points=False)
                for batch in batches
            ),
        ]
        judged = []
        for index, packet in enumerate(packets):
            key = str(index)
            if key not in cache:
                result = await self.judge_packet(context, deadline, packet)
                cache[key] = result.model_dump(mode="json")
                save(path, cache)
            judged.append(Judgment.model_validate(cache[key]))
        combined = Judgment(
            key_points=judged[0].key_points,
            scenario_correct=judged[0].scenario_correct,
            claims={k: v for result in judged[1:] for k, v in result.claims.items()},
        )
        return combined, {
            **score(case, raw, final, combined),
            "missed_key_points": missed_points(case, plan, combined, raw, final),
        }


def missed_points(case, plan, judgment, raw, final):
    context = {tuple(anchor) for anchor in plan["context_anchors"]}
    issues = {issue["item_id"] for issue in plan["validation_issues"]}
    failures = {}
    by_id = {item.id: item for item in final}
    for point in case.key_points:
        mapped = by_id.get(judgment.key_points[point.id])
        if (
            mapped
            and mapped.kind == point.type
            and mapped.valid
            and (mapped.kind == "open_question" or judgment.claims.get(mapped.id) == "supported")
        ):
            continue
        anchors = set(point.acceptable_citations)
        raw_hits = [item for item in raw if item.kind == point.type and item.anchors & anchors]
        final_hits = [item for item in final if item.kind == point.type and item.anchors & anchors]
        if anchors and not context & anchors:
            cause = "evidence not in context"
        elif mapped or final_hits:
            cause = "judge mismatch"
        elif raw_hits:
            prefix = {"plan": "p", "not_allowed": "n", "open_question": "q"}[point.type]
            cause = (
                "binder rejected"
                if all(prefix + item.id.rsplit(":", 1)[1] in issues for item in raw_hits)
                else "verifier rejected"
            )
        else:
            cause = "planner omitted"
        failures[point.id] = cause
    return failures


async def run_folder(judge, settings, cases, name):
    folder = ROOT / name
    rows = []
    if not folder.exists():
        return True
    for case in cases:
        if time_left() <= 0:
            return False
        plan_path = folder / f"{case.id}-result.json"
        if not plan_path.exists():
            continue
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if not plan["schema_valid"]:
            continue
        path = folder / f"{case.id}-judged.json"
        if path.exists():
            rows.append(json.loads(path.read_text(encoding="utf-8")))
            continue
        cache_path = folder / f"{case.id}-judge-packets.json"
        cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
        row = {
            k: plan[k]
            for k in (
                "id",
                "planner",
                "schema_valid",
                "answer_latency_ms",
                "input_tokens",
                "output_tokens",
                "cost_usd",
            )
        }
        row["prompt_version"] = plan.get("prompt_version", "v1")
        row["config_fingerprint"] = plan.get("config_fingerprint")
        row.update(
            gc_applicable=any(p.acceptable_citations for p in case.key_points), judge_cost_usd=0
        )
        context = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
        started = monotonic()
        remaining = min(1800, time_left())
        stop = False
        prior_path = folder / f"{case.id}-judge-pending.json"
        prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.exists() else {}
        try:
            async with asyncio.timeout(remaining):
                result, metrics = await judge.judge(
                    case, plan, context, started + remaining, cache, cache_path
                )
            row.update(metrics, status="judged", judgment=result.model_dump(mode="json"))
        except DailyLimited as exc:
            row.update(status="pending_quota", error=str(exc), retry_after_s=judge.resume_in)
            stop = True
        except (JudgePacketTooLarge, GatewayError, TimeoutError) as exc:
            code = exc.code if isinstance(exc, GatewayError) else type(exc).__name__
            row.update(status="judge_failed", error=code)
        except Exception as exc:
            row.update(status="judge_failed", error=type(exc).__name__)
        row["judge_attempts"] = prior.get("judge_attempts", []) + [
            a.model_dump(mode="json")
            | {
                "judge_key": getattr(judge, "key_labels", {}).get(
                    (context.request_id, a.attempt_number), "key1"
                )
            }
            for a in context.attempts
        ]
        row["judge_keys"] = sorted({a.get("judge_key", "key1") for a in row["judge_attempts"]})
        row["attempts"] = [*plan["attempts"], *row["judge_attempts"]]
        row["judge_latency_ms"] = prior.get("judge_latency_ms", 0) + round(
            (monotonic() - started) * 1000, 3
        )
        row["judge_input_tokens"] = sum(a["input_tokens"] or 0 for a in row["judge_attempts"])
        row["judge_output_tokens"] = sum(a["output_tokens"] or 0 for a in row["judge_attempts"])
        print(name, case.id, row["status"], row.get("quality", row.get("error")), flush=True)
        if stop:
            save(prior_path, row)
            return False
        save(path, row)
        rows.append(row)
        scored = [row for row in rows if row["status"] == "judged"]
        save(
            folder / "judged-summary.json",
            {
                "status": "COMPLETE" if len(scored) == 22 else "PARTIAL",
                "completed": [row["id"] for row in scored],
                "metrics": aggregate(scored) if scored else None,
            },
        )
    return True


async def run_agreement(harness, settings, cases):
    harness.forced_key = "key2"
    folder = ROOT / "flashlite"
    results = []
    for case in cases:
        if case.id not in {"S01", "S05", "S19"} or time_left() <= 0:
            continue
        output = folder / f"{case.id}-agreement.json"
        prior = json.loads(output.read_text(encoding="utf8")) if output.exists() else {}
        if prior and prior["status"] != "pending_quota":
            results.append(prior)
            continue
        original = json.loads((folder / f"{case.id}-judged.json").read_text(encoding="utf8"))
        if original["status"] != "judged" or set(original.get("judge_keys", ["key1"])) != {"key1"}:
            continue
        plan = json.loads((folder / f"{case.id}-result.json").read_text(encoding="utf8"))
        context = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
        row = {"id": case.id, "judge_keys": ["key2"]}
        cache_path = folder / f"{case.id}-agreement-packets.json"
        cache = json.loads(cache_path.read_text(encoding="utf8")) if cache_path.exists() else {}
        try:
            verdict, _ = await harness.judge(
                case,
                plan,
                context,
                monotonic() + min(1800, time_left()),
                cache,
                cache_path,
            )
            old = original["judgment"]
            row.update(
                status="judged",
                verdict_matches=sum(old["claims"][k] == v for k, v in verdict.claims.items()),
                verdict_total=len(verdict.claims),
                point_matches=sum(old["key_points"][k] == v for k, v in verdict.key_points.items()),
                point_total=len(verdict.key_points),
                scenario_correct_match=old["scenario_correct"] == verdict.scenario_correct,
            )
        except DailyLimited:
            row.update(status="pending_quota")
        except (JudgePacketTooLarge, GatewayError, TimeoutError) as exc:
            row.update(status="judge_failed", error=getattr(exc, "code", type(exc).__name__))
        row["judge_attempts"] = prior.get("judge_attempts", []) + [
            a.model_dump(mode="json") | {"judge_key": "key2"} for a in context.attempts
        ]
        save(output, row)
        results.append(row)
        print("agreement", case.id, row["status"], flush=True)
        if row["status"] == "pending_quota":
            break
    save(ROOT / "agreement.json", results)
    return not any(row["status"] == "pending_quota" for row in results)


async def probe_key2_headers(harness, settings):
    path = ROOT / "key2-header-probe.json"
    if path.is_file():
        print(path.read_text(encoding="utf-8"), flush=True)
        return
    allowed = {
        "retry-after",
        "x-ratelimit-limit-requests",
        "x-ratelimit-remaining-requests",
        "x-ratelimit-reset-requests",
        "x-ratelimit-limit-tokens",
        "x-ratelimit-remaining-tokens",
        "x-ratelimit-reset-tokens",
    }
    captured = {}

    async def capture(response):
        captured.update(
            status=response.status_code,
            headers={
                name: response.headers[name] for name in sorted(allowed) if name in response.headers
            },
        )

    harness.gateway._client.event_hooks["response"].append(capture)
    harness.forced_key = "key2"
    ctx = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
    request = harness.gateway.request_for(
        "judge", messages("Reply with the word OK.", {}), ctx, deadline=monotonic() + 45
    )
    request = request.model_copy(update={"single_attempt": True, "max_output_tokens": 32})
    prepared = harness.gateway._prepare(request, request.model_id)
    try:
        result = await harness.dispatch(request, prepared.input_tokens + prepared.output_tokens)
        captured.update(
            passed=True, input_tokens=result.input_tokens, output_tokens=result.output_tokens
        )
    except (GatewayError, DailyLimited) as exc:
        captured.update(passed=False, error=getattr(exc, "code", type(exc).__name__))
    row = {"label": "key2", **captured}
    save(path, row)
    print(json.dumps(row), flush=True)


async def main(
    *, provider_json_mode=False, agreement=False, probe=False, folders=(), key_label=None
):
    if time_left() <= 0:
        return
    settings = Settings.from_env().model_copy(update={"live_billing_approved": False})
    models = load_model_registry(Path("config/models-rag-free.yaml"))
    registry = approved_live_registry(settings, models)
    pipeline = load_pipeline(Path("config/pipeline-rag-free.yaml"), models)
    fixed = pipeline.route("judge")
    judge = registry.models[fixed.model]
    if judge.config.model != GROQ_MODEL or judge.base_url != GROQ_HOST or fixed.fallback:
        raise ValueError("Gold may only reach the fixed Groq judge")
    credential_config = yaml.safe_load(
        Path("config/rag-judge-credentials.yaml").read_text(encoding="utf-8-sig")
    )
    names = credential_config["credentials"]
    if credential_config["judge_model"] != fixed.model or list(names) != ["key1", "key2"]:
        raise ValueError("Unexpected fixed judge credential configuration")
    credentials = {}
    for label, env_name in names.items():
        entry = judge.config.model_copy(update={"api_key_env": env_name})
        isolated = models.model_copy(update={"models": [entry]})
        credentials[label] = resolve_registry(isolated).models[fixed.model].credential
    if credentials["key1"] == credentials["key2"]:
        raise ValueError("The fixed judge requires two distinct credentials")
    require_judge_permission(settings, registry, pipeline)
    redis = create_redis_client(settings)
    try:
        ledger = RedisBudgetStore(redis, settings.total_budget_usd, namespace="rag-saved-judge")
        await ledger.status()
        await seed_recent_local_usage(redis)
        async with ModelGateway(
            registry,
            ledger,
            RedisRateLimiter(redis, namespace="rag-final"),
            pipeline=pipeline,
            configured_live_models=frozenset({fixed.model}),
            retries_per_model=0,
            attempt_timeout_s=120,
            connect_timeout_s=30,
        ) as gateway:
            active_tokenizer = use_gpt_oss_tokenizer(gateway)
            print(
                "Judge token counting:",
                "GPT-OSS tokenizer" if active_tokenizer else "UTF-8 bytes",
                flush=True,
            )
            harness = SavedJudge(
                gateway, redis, provider_json_mode=provider_json_mode, credentials=credentials
            )
            if key_label:
                harness.credentials = {key_label: credentials[key_label], **credentials}
            if probe:
                await probe_key2_headers(harness, settings)
                return
            cases = sorted(load_cases(Path("eval/scenarios.jsonl")), key=lambda case: case.id)

            async def judge_saved_folders():
                if agreement:
                    return await run_agreement(harness, settings, cases)
                for folder in folders or ("flashlite", "gemini38"):
                    if not await run_folder(harness, settings, cases, folder):
                        return False
                return True

            while not await judge_saved_folders():
                if not harness.resume_in or harness.resume_in >= time_left():
                    break
                print(
                    f"Judge quota stopped the run; resuming after {harness.resume_in:.0f}s.",
                    flush=True,
                )
                await asyncio.sleep(harness.resume_in)
                harness.resume_in = None
    finally:
        await redis.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider-json-mode",
        action="store_true",
        help="Enforce the exact output schema locally if Groq rejects its native form",
    )
    parser.add_argument("--agreement", action="store_true")
    parser.add_argument("--probe-key2-headers", action="store_true")
    parser.add_argument(
        "--folder",
        action="append",
        choices=("flashlite", "gemini38", "flashlite-v2", "gemini38-v2", "flashlite-v3"),
        default=[],
    )
    parser.add_argument("--key-label", choices=("key1", "key2"))
    args = parser.parse_args()
    asyncio.run(
        main(
            provider_json_mode=args.provider_json_mode,
            agreement=args.agreement,
            probe=args.probe_key2_headers,
            folders=args.folder,
            key_label=args.key_label,
        )
    )
