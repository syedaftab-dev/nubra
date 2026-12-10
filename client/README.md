# Nubra Python SDK

Install from the project root.

```sh
pip install ./client
```

## Synchronous

```python
from nubra_client import NubraClient, PlanRequest

with NubraClient("http://127.0.0.1:8000", timeout=125, max_cost_usd=0.10) as client:
    result = client.plan(
        PlanRequest(scenario="A broker offers a client-written trading algorithm.")
    )
    print(result.plan, result.open_questions)
```

## Asynchronous

```python
import asyncio

from nubra_client import AsyncNubraClient


async def main() -> None:
    async with AsyncNubraClient("http://127.0.0.1:8000") as client:
        result = await client.plan(
            "A broker offers a client-written trading algorithm.", max_cost_usd=0.10
        )
        print(result.usage)


asyncio.run(main())
```

`max_cost_usd` is an optional request cap. A per-call cap takes precedence over
the client default. The server can apply a lower cap. The client also exposes
`health()`, `readiness()`, and `usage()` for status and budget checks.

Catch `NubraError` for all SDK request failures or catch a specific subtype,
such as `BudgetExceededError` or `RateLimitedError`. API exceptions expose the
error code, HTTP status, request ID and any valid `Retry-After` delay.

The clients default to two retries with exponential backoff. Read requests
can retry transient failures. Plan requests can retry a connection or pool
failure before dispatch, or the API's explicit embeddings preflight rejection.
A provider rate limit, gateway timeout, read/write failure, or malformed
response leaves the original plan request potentially billable. These failures
are returned to the caller immediately. Set `max_retries=0` to disable retries.
A server delay greater than `max_retry_delay` returns the error to the caller.

Run the SDK tests after installation.

```sh
pip install "./client[test]"
python -m pytest client/tests
```
