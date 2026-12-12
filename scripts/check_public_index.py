"""Check a portable corpus artifact for credentials and evaluation content before publication."""

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

from planner.bootstrap import ArtifactHeader
from planner.evaluation import JUDGE_PROMPT
from planner.knowledge import DENSE_VECTOR_SIZE, Evidence

BLOCKED_FIELDS = {
    "gold",
    "gold_answer",
    "key_points",
    "expect",
    "expectations",
    "rubric",
    "scenario",
    "evaluation",
}
KEY_PATTERN = re.compile(r"\b(?:AIza[\w-]{30,}|gsk_[\w-]{30,}|sk-(?:proj-|or-v1-)?[\w-]{30,})\b")


def normalized(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def blocked_field(value):
    if isinstance(value, dict):
        return bool(BLOCKED_FIELDS.intersection(value)) or any(
            blocked_field(v) for v in value.values()
        )
    return isinstance(value, list) and any(blocked_field(item) for item in value)


def check(path):
    secrets = []
    env = Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            value = value.strip().strip("\"'")
            if re.search(r"(?:_KEY|_TOKEN|_SECRET)(?:_\d+)?$", key.strip()) and len(value) >= 12:
                secrets.append(value)
    cases = [
        json.loads(line)
        for line in Path("eval/scenarios.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    points = {normalized(point["text"]) for case in cases for point in case["key_points"]}
    rubric = {normalized(line) for line in JUDGE_PROMPT.splitlines() if len(line.split()) >= 7}
    forbidden_text = {text for text in points | rubric if text}
    hits = {key: 0 for key in ("credentials", "evaluation_fields", "evaluation_text")}
    with gzip.open(path, "rb") as stream:
        header_line = stream.readline()
        header = ArtifactHeader.model_validate_json(header_line)
        archive_digest = hashlib.sha256(header_line)
        count = 0
        for _ in range(header.manifest.point_count):
            raw_line = stream.readline()
            archive_digest.update(raw_line)
            line = raw_line.decode("utf-8")
            point = json.loads(line)
            count += 1
            if KEY_PATTERN.search(line) or any(secret in line for secret in secrets):
                hits["credentials"] += 1
            if blocked_field(point) or set(point) != {"id", "vector", "payload"}:
                hits["evaluation_fields"] += 1
            payload = Evidence.model_validate(point["payload"])
            vectors = point["vector"]
            if len(vectors["dense"]) != DENSE_VECTOR_SIZE or not vectors["sparse"]["indices"]:
                raise ValueError("Index point missing a required vector")
            text = normalized(
                payload.trusted_text + "\n" + point["payload"].get("retrieval_text", "")
            )
            if any(f" {entry} " in f" {text} " for entry in forbidden_text):
                hits["evaluation_text"] += 1
        if json.loads(stream.readline()) != {"sha256": archive_digest.hexdigest()} or stream.read(
            1
        ):
            raise ValueError("Index archive checksum or trailer is invalid")
        header_text = header.model_dump_json()
        hits["credentials"] += bool(
            KEY_PATTERN.search(header_text) or any(secret in header_text for secret in secrets)
        )
        hits["evaluation_fields"] += blocked_field(header.model_dump())
    if count != header.manifest.point_count or not header.manifest.complete:
        raise ValueError("Index inventory or completeness does not match its manifest")
    with path.open("rb") as stream:
        artifact_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    print(json.dumps({"points": count, "sha256": artifact_hash, "findings": hits}), flush=True)
    return not any(hits.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    raise SystemExit(0 if check(parser.parse_args().artifact) else 2)
