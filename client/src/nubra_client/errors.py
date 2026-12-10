"""Typed failures from the API, HTTP transport, and local validation."""


class NubraError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
        server_retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.request_id = request_id
        self.retry_after = retry_after
        self.server_retryable = server_retryable


class BudgetExceededError(NubraError):
    """The supplied or global budget cannot cover the request."""


class RateLimitedError(NubraError):
    """The API or an upstream model reached a limit."""


class RequestTimeoutError(NubraError):
    """The HTTP transport or the API reported a timeout."""


class ValidationError(NubraError):
    """Request or response validation failed."""


class RequestValidationError(ValidationError):
    """The SDK or the API rejected the request."""


class ResponseValidationError(ValidationError):
    """A successful response did not match the declared schema."""


class ServiceUnavailableError(NubraError):
    """The API is temporarily unavailable or a dependency is offline."""


class ServerError(NubraError):
    """The API returned a server or upstream error."""


class TransportError(NubraError):
    """The HTTP exchange failed without a usable response."""
