"""Save sanitized mock-mode HTTP responses for the assignment examples."""

import argparse
import json
from pathlib import Path

import httpx

SCENARIOS = (
    ("broker-python", "Broker enables retail Python strategies."),
    ("analyst-black-box", "Research analyst offers black-box strategies through multiple brokers."),
    ("fintech-shared-key", "Fintech attempts to use one shared API key."),
)


def demo(base_url: str, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=base_url, timeout=120, trust_env=False) as client:
        for path in ("/healthz", "/readyz"):
            check = client.get(path)
            check.raise_for_status()
            assert check.headers["X-Nubra-Mode"] == "mock"
            print(f"{path} {check.status_code} {check.json()} (mock)")
        for name, scenario in SCENARIOS:
            body = {"scenario": scenario, "max_cost_usd": 0}
            response = client.post("/v1/plan", json=body)
            response.raise_for_status()
            assert response.headers["X-Nubra-Mode"] == "mock"
            result = response.json()
            assert set(result) == {"plan", "not_allowed", "open_questions", "usage"}
            for item in result["plan"] + result["not_allowed"]:
                for citation in item["citations"]:
                    assert citation["quote"]
                    citation["quote"] = "[REDACTED]"
            record = {
                "mode": "mock",
                "request": body,
                "http_status": response.status_code,
                "response": result,
            }
            (output / f"{name}.json").write_text(
                json.dumps(record, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(record))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("data/processed/task005d"))
    args = parser.parse_args()
    demo(args.base_url, args.output)
