"""Ceiling probe: can a model answer well when it sees every in-force chunk?
Usage:  python probe3.py data/processed/index-v1.jsonl.gz eval/scenarios.jsonl
Needs env GEMINI_API_KEY (optional GEMINI_MODEL). Sends corpus text and scenario
text to Google. Gold key points are never sent. Writes probe3_<model>.json."""
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

IDS = ["S01", "S05", "S10", "S15", "S19"]
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
SYSTEM = """You are a SEBI/NSE compliance planner. Use only the passages given.
Work in two steps inside your head: first collect every passage that bears on
the scenario across ALL documents, including later circulars and amendments.
Then write one item per separate requirement. Even a narrow question needs
every condition that comes with the answer. Check each of these:
- what is required, by whom, and the exact numbers, thresholds and time periods
- how it must be done or held, to whom it is owed, what must be rejected
- records, retention periods, exceptions and the limits of each exception
- if something is forbidden: also state the lawful way to do it
- if documents differ: apply the later rule in force, and state in the claim
  which document controls and its effective date
- if the text gives no precise answer: say so and say whom to ask
Each claim must itself state the facts; never leave a fact only in the quote.
Cite 1-2 passages per claim: the passage id shown immediately before the text,
and an exact quote of 6 to 30 words copied from that passage.
Return JSON only:
{"items":[{"type":"plan|not_allowed|open_question","claim":"...",
"citations":[{"id":"E1","quote":"..."}]}]}"""


def find(x):
    if isinstance(x, dict):
        if "trusted_text" in x:
            return x
        for v in x.values():
            found = find(v)
            if found:
                return found


def norm(text):
    text = re.sub(r"\d{1,3}(?=\[)|(?<=[a-z)])\d{1,2}(?=[\s,.;:])", "", text)  # footnote marks
    return re.sub(r"[^a-z0-9]", "", text.lower())


def main():
    index, scenarios = sys.argv[1], sys.argv[2]
    with gzip.open(index, "rt", encoding="utf-8") as f:
        chunks = [p for p in (find(json.loads(line)) for line in f) if p]
    live = [p for p in chunks
            if p["content_type"] not in ("footnote_history", "revision_marked")
            and p["regulatory_status"] != "non_operative"
            and p["document_status"] not in ("superseded_version", "historical_version")]
    live.sort(key=lambda p: (p["document_id"], int(p["page"])))
    by_id, parts, last = {}, [], None
    for n, p in enumerate(live, 1):
        if p["document_id"] != last:
            last = p["document_id"]
            parts.append(f"\n## {p['document_name']} (status: {p['document_status']})")
        by_id[f"E{n}"] = p
        parts.append(f"[E{n} p{p['page']}] {p['trusted_text']}")
    corpus = "\n".join(parts)
    print(f"{len(live)} chunks, about {len(corpus) // 4} tokens, model {MODEL}")
    if "--dry" in sys.argv:
        return
    key = os.environ["GEMINI_API_KEY"]
    with open(scenarios, encoding="utf-8") as f:
        rows = [r for r in map(json.loads, f) if r["id"] in IDS]
    results = []
    for number, row in enumerate(rows):
        if number:
            time.sleep(65)  # stay under tokens-per-minute
        body = {"model": MODEL, "temperature": 0,
                "reasoning_effort": os.environ.get("EFFORT", "high"),
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": corpus + "\n\nSCENARIO: " + row["scenario"]}]}
        request = urllib.request.Request(
            URL, json.dumps(body).encode(),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        started = time.time()
        items = None
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(request, timeout=300) as response:
                    reply = json.load(response)
                text = reply["choices"][0]["message"]["content"].strip()
                text = re.sub(r"^```(?:json)?|```$", "", text).strip()
                items = json.loads(text)["items"]
                break
            except urllib.error.HTTPError as error:
                print(row["id"], "HTTP", error.code, error.read().decode()[:400])
                break
            except Exception as error:
                print(row["id"], "try", attempt, "failed:", type(error).__name__, str(error)[:200])
                time.sleep(65)
        if items is None:
            continue
        good_pages, total, matched = set(), 0, 0
        for item in items:
            for cite in item.get("citations", []):
                total += 1
                p = by_id.get(cite.get("id"))
                quote = norm(cite.get("quote", ""))
                if quote and not (p and quote in norm(p["trusted_text"])):
                    found = [c for c in live if quote in norm(c["trusted_text"])]
                    p = found[0] if found else None  # right quote, wrong id
                if p and quote:
                    matched += 1
                    cite["doc"], cite["page"] = p["document_id"], int(p["page"])
                    good_pages.add((cite["doc"], cite["page"]))
        points = [k for k in row["key_points"] if k["acceptable_citations"]]
        hit = sum(any((d, int(g)) in good_pages for d, g, *_ in k["acceptable_citations"])
                  for k in points)
        usage = reply.get("usage", {})
        print(f"{row['id']}: items {len(items)}, quotes matched {matched}/{total}, "
              f"gold pages cited {hit}/{len(points)}, {time.time() - started:.0f}s, "
              f"tokens {usage.get('prompt_tokens')}/{usage.get('completion_tokens')}")
        results.append({"id": row["id"], "model": MODEL, "items": items, "usage": usage})
        with open(f"probe3_{MODEL}.json", "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()