"""Sync and async HTTP clients sharing wire validation and retry policy."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from time import sleep
from types import TracebackType
from typing import Literal, Self, TypeVar

import httpx
from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from .errors import (
    BudgetExceededError,
    NubraError,
    RateLimitedError,
    RequestTimeoutError,
    RequestValidationError,
    ResponseValidationError,
    ServerError,
    ServiceUnavailableError,
    TransportError,
)
from .models import (
    ErrorResponse,
    HealthStatus,
    LedgerUsage,
    PlanRequest,
    PlanResponse,
    ReadinessStatus,
    RequestBudget,
    ResponseModel,
)

Response = TypeVar("Response", bound=ResponseModel)
Method = Literal["GET", "POST"]
Timeout = float | httpx.Timeout
DEFAULT_TIMEOUT = 125.0
PRE_DISPATCH_ERRORS = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
SAFE_READ_ERRORS = (httpx.NetworkError, httpx.TimeoutException, httpx.RemoteProtocolError)
ERROR_TYPES: dict[int, type[NubraError]] = {
    400: RequestValidationError,
    402: BudgetExceededError,
    408: RequestTimeoutError,
    422: RequestValidationError,
    429: RateLimitedError,
    503: ServiceUnavailableError,
    504: RequestTimeoutError,
}
BUDGET = TypeAdapter(RequestBudget | None)


def _retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            stamp = parsedate_to_datetime(value)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=UTC)
            seconds = (stamp - datetime.now(UTC)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(seconds, 0.0) if isfinite(seconds) else None


def _decode(response: httpx.Response, schema: type[Response]) -> Response:
    status = response.status_code
    request_id = response.headers.get("X-Request-ID")
    if response.is_success:
        try:
            return schema.model_validate_json(response.content, strict=True)
        except PydanticValidationError as exc:
            raise ResponseValidationError(
                "The API response did not match its schema.",
                code="invalid_response",
                status_code=status,
                request_id=request_id,
            ) from exc
    error_type = ERROR_TYPES.get(status, ServerError if status >= 500 else NubraError)
    try:
        detail = ErrorResponse.model_validate_json(response.content, strict=True).error
    except PydanticValidationError:
        detail = None
    raise error_type(
        detail.message if detail else f"The API returned HTTP {status}.",
        code=detail.type if detail else "http_error",
        status_code=status,
        request_id=request_id,
        retry_after=_retry_after(response.headers.get("Retry-After")),
        server_retryable=detail.retryable if detail else None,
    )


def _transport_error(error: httpx.RequestError) -> NubraError:
    if isinstance(error, httpx.TimeoutException):
        return RequestTimeoutError("The HTTP request timed out.", code="transport_timeout")
    return TransportError("The HTTP request failed.", code="transport_error")


class _Policy:
    def __init__(
        self, max_cost_usd: float | None, max_retries: int, max_retry_delay: float
    ) -> None:
        if type(max_retries) is not int or not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be an integer between zero and five")
        if not isfinite(max_retry_delay) or not 0 <= max_retry_delay <= 60:
            raise ValueError("max_retry_delay must be between zero and 60 seconds")
        self.max_retries = max_retries
        self.max_retry_delay = max_retry_delay
        try:
            self.budget = BUDGET.validate_python(max_cost_usd)
        except PydanticValidationError:
            raise RequestValidationError(
                "The default request budget must be a finite, nonnegative number.",
                code="invalid_request",
            ) from None

    def plan_body(self, scenario: str | PlanRequest, max_cost_usd: float | None) -> dict:
        if isinstance(scenario, PlanRequest):
            if max_cost_usd is None:
                max_cost_usd = scenario.max_cost_usd
            scenario = scenario.scenario
        try:
            request = PlanRequest(
                scenario=scenario,
                max_cost_usd=max_cost_usd if max_cost_usd is not None else self.budget,
            )
        except PydanticValidationError as exc:
            raise RequestValidationError(
                "The plan request did not match its schema.", code="invalid_request"
            ) from exc
        return request.model_dump(mode="json", exclude_none=True)

    def retry_delay(
        self, method: Method, attempt: int, error: NubraError | httpx.RequestError
    ) -> float | None:
        if attempt >= self.max_retries:
            return None
        retry_after = None
        if isinstance(error, httpx.RequestError):
            safe = isinstance(error, PRE_DISPATCH_ERRORS) or (
                method == "GET" and isinstance(error, SAFE_READ_ERRORS)
            )
        else:
            # A provider rate limit or timeout can occur after earlier stages spent
            # money. Only this explicit API preflight code authorizes a POST replay.
            safe = error.server_retryable is not False and (
                (method == "GET" and error.status_code in {429, 502, 503, 504})
                or (error.status_code == 503 and error.code == "embeddings_unavailable")
            )
            retry_after = error.retry_after
        if not safe:
            return None
        backoff = min(0.25 * 2**attempt, self.max_retry_delay)
        if retry_after is not None and retry_after > self.max_retry_delay:
            return None
        return max(backoff, retry_after or 0.0)


class NubraClient:
    """Synchronous client. Use a context manager or call close()."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_cost_usd: float | None = None,
        max_retries: int = 2,
        max_retry_delay: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._policy = _Policy(max_cost_usd, max_retries, max_retry_delay)
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def __enter__(self) -> Self:
        self._http.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._http.__exit__(exc_type, exc, traceback)

    def close(self) -> None:
        self._http.close()

    def plan(
        self, scenario: str | PlanRequest, *, max_cost_usd: float | None = None
    ) -> PlanResponse:
        return self._request(
            "POST", "v1/plan", PlanResponse, body=self._policy.plan_body(scenario, max_cost_usd)
        )

    def usage(self) -> LedgerUsage:
        return self._request("GET", "v1/usage", LedgerUsage)

    def health(self) -> HealthStatus:
        return self._request("GET", "healthz", HealthStatus)

    def readiness(self) -> ReadinessStatus:
        return self._request("GET", "readyz", ReadinessStatus)

    def _request(
        self, method: Method, path: str, schema: type[Response], *, body: dict | None = None
    ) -> Response:
        for attempt in range(self._policy.max_retries + 1):
            try:
                response = self._http.request(method, path, json=body)
                return _decode(response, schema)
            except (NubraError, httpx.RequestError) as error:
                delay = self._policy.retry_delay(method, attempt, error)
                if delay is None:
                    if isinstance(error, httpx.RequestError):
                        raise _transport_error(error) from error
                    raise
                sleep(delay)
        raise AssertionError("The final attempt must return or raise")


class AsyncNubraClient:
    """Asynchronous client. Use an async context manager or await aclose()."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        timeout: Timeout = DEFAULT_TIMEOUT,
        max_cost_usd: float | None = None,
        max_retries: int = 2,
        max_retry_delay: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._policy = _Policy(max_cost_usd, max_retries, max_retry_delay)
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._http.__aexit__(exc_type, exc, traceback)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def plan(
        self, scenario: str | PlanRequest, *, max_cost_usd: float | None = None
    ) -> PlanResponse:
        return await self._request(
            "POST", "v1/plan", PlanResponse, body=self._policy.plan_body(scenario, max_cost_usd)
        )

    async def usage(self) -> LedgerUsage:
        return await self._request("GET", "v1/usage", LedgerUsage)

    async def health(self) -> HealthStatus:
        return await self._request("GET", "healthz", HealthStatus)

    async def readiness(self) -> ReadinessStatus:
        return await self._request("GET", "readyz", ReadinessStatus)

    async def _request(
        self, method: Method, path: str, schema: type[Response], *, body: dict | None = None
    ) -> Response:
        for attempt in range(self._policy.max_retries + 1):
            try:
                response = await self._http.request(method, path, json=body)
                return _decode(response, schema)
            except (NubraError, httpx.RequestError) as error:
                delay = self._policy.retry_delay(method, attempt, error)
                if delay is None:
                    if isinstance(error, httpx.RequestError):
                        raise _transport_error(error) from error
                    raise
                await asyncio.sleep(delay)
        raise AssertionError("The final attempt must return or raise")
