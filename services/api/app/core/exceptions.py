"""Domain and application exception hierarchy."""


class DomainError(Exception):
    """Base class for domain and application errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "domain_error",
        status_code: int = 400,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class NotFoundError(DomainError):
    """Resource not found."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message, code="not_found", status_code=404, details=details)


class InvalidTransitionError(DomainError):
    """Invalid case lifecycle transition."""

    def __init__(self, current_status: str, target_status: str) -> None:
        super().__init__(
            f"Transition from '{current_status}' to '{target_status}' is not allowed.",
            code="invalid_transition",
            status_code=409,
            details={"current_status": current_status, "target_status": target_status},
        )


class ConflictError(DomainError):
    """Optimistic concurrency or uniqueness conflict."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message, code="conflict", status_code=409, details=details)


class ValidationDomainError(DomainError):
    """Business validation failure."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message, code="validation_error", status_code=422, details=details)


class IntegrationError(DomainError):
    """External integration provider failure."""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(
            f"{provider} integration error: {message}",
            code="integration_error",
            status_code=502,
            details={"provider": provider, **(details or {})},
        )


class UnauthorizedError(DomainError):
    """Authentication required or invalid credentials."""

    def __init__(self, message: str = "Authentication required.") -> None:
        super().__init__(message, code="unauthorized", status_code=401)


class ForbiddenError(DomainError):
    """Authenticated user lacks permission or CSRF token."""

    def __init__(self, message: str = "Permission denied.") -> None:
        super().__init__(message, code="forbidden", status_code=403)


class RateLimitError(DomainError):
    """Rate limit exceeded."""

    def __init__(self, retry_after: int = 60, message: str = "Rate limit exceeded.") -> None:
        super().__init__(
            message,
            code="rate_limit_exceeded",
            status_code=429,
            details={"retry_after": retry_after},
        )
        self.retry_after = retry_after


class ServiceUnavailableError(DomainError):
    """Authoritative dependency unavailable."""

    def __init__(self, message: str = "Service temporarily unavailable.") -> None:
        super().__init__(message, code="service_unavailable", status_code=503)
