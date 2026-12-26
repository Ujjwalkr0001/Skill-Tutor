"""Application-level exceptions and HTTP error handling for HunarVerse AI."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.schemas.common import ErrorResponse

logger = logging.getLogger("hunarverse.exceptions")


class HunarVerseError(Exception):
    """Base exception for all application-level errors in HunarVerse AI."""

    def __init__(
        self,
        message: str,
        error_code: str = "INTERNAL_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Human-readable error description safe to return to API clients.
            error_code (str):
                Machine-readable uppercase error identifier.
            status_code (int):
                HTTP status code associated with this error.
            details (dict[str, str] | None):
                Optional mapping of safe diagnostic key-value pairs.

        Processing:
            1. Initialize the base Exception with the supplied message.
            2. Store error_code, status_code, and sanitized details on the instance.

        Output:
            None: Initializes the exception instance in place.

        Edge Cases Considered:
            - Defaults details to None when omitted so no mutable dict is shared.
        """
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details


class ConfigurationError(HunarVerseError):
    """Raised when application settings or provider credentials are invalid."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Explanation of the configuration failure.
            details (dict[str, str] | None):
                Optional safe key-value context without secrets.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'CONFIGURATION_ERROR' and HTTP 500 status.

        Output:
            None: Initializes the ConfigurationError instance in place.

        Edge Cases Considered:
            - None details are passed through cleanly without modification.
        """
        super().__init__(
            message=message,
            error_code="CONFIGURATION_ERROR",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            details=details,
        )


class ProviderError(HunarVerseError):
    """Raised when an AI provider fails during inference or initialization."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Safe description of the provider failure.
            details (dict[str, str] | None):
                Optional safe metadata such as provider name or capability.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'PROVIDER_ERROR' and HTTP 502 status.

        Output:
            None: Initializes the ProviderError instance in place.

        Edge Cases Considered:
            - Maps upstream provider failures to HTTP 502 Bad Gateway.
        """
        super().__init__(
            message=message,
            error_code="PROVIDER_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details=details,
        )


class ProviderTimeoutError(HunarVerseError):
    """Raised when an AI provider operation exceeds the configured timeout."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Safe description of the timeout event.
            details (dict[str, str] | None):
                Optional safe metadata such as provider name or timeout value.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'PROVIDER_TIMEOUT' and HTTP 504 status.

        Output:
            None: Initializes the ProviderTimeoutError instance in place.

        Edge Cases Considered:
            - Maps provider timeouts to HTTP 504 Gateway Timeout.
        """
        super().__init__(
            message=message,
            error_code="PROVIDER_TIMEOUT",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            details=details,
        )


class ValidationError(HunarVerseError):
    """Raised when domain or input validation fails."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Description of the validation failure.
            details (dict[str, str] | None):
                Optional field-level validation messages.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'VALIDATION_ERROR' and HTTP 422 status.

        Output:
            None: Initializes the ValidationError instance in place.

        Edge Cases Considered:
            - Uses HTTP 422 Unprocessable Entity for domain validation errors.
        """
        super().__init__(
            message=message,
            error_code="VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=details,
        )


class ResourceNotFoundError(HunarVerseError):
    """Raised when a requested resource cannot be located."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Description of the missing resource.
            details (dict[str, str] | None):
                Optional safe resource identifiers.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'RESOURCE_NOT_FOUND' and HTTP 404 status.

        Output:
            None: Initializes the ResourceNotFoundError instance in place.

        Edge Cases Considered:
            - Maps missing resources to HTTP 404 Not Found.
        """
        super().__init__(
            message=message,
            error_code="RESOURCE_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
            details=details,
        )


class UnauthorizedError(HunarVerseError):
    """Raised when authentication credentials are missing or invalid."""

    def __init__(
        self,
        message: str = "Authentication required.",
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Safe authentication error description.
            details (dict[str, str] | None):
                Optional safe diagnostic context.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'UNAUTHORIZED' and HTTP 401 status.

        Output:
            None: Initializes the UnauthorizedError instance in place.

        Edge Cases Considered:
            - Never exposes token contents or password hashes in details.
        """
        super().__init__(
            message=message,
            error_code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
            details=details,
        )


class ForbiddenError(HunarVerseError):
    """Raised when an authenticated learner attempts to access another learner's data."""

    def __init__(
        self,
        message: str = "Access to this resource is forbidden.",
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Safe authorization failure message.
            details (dict[str, str] | None):
                Optional safe diagnostic context.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'FORBIDDEN' and HTTP 403 status.

        Output:
            None: Initializes the ForbiddenError instance in place.

        Edge Cases Considered:
            - Maps ownership violations to HTTP 403 Forbidden.
        """
        super().__init__(
            message=message,
            error_code="FORBIDDEN",
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )


class ConflictError(HunarVerseError):
    """Raised when a resource conflicts with existing state (e.g., duplicate email)."""

    def __init__(
        self,
        message: str,
        details: dict[str, str] | None = None,
    ) -> None:
        """
        Input:
            message (str):
                Safe conflict description.
            details (dict[str, str] | None):
                Optional safe diagnostic context.

        Processing:
            1. Delegate initialization to HunarVerseError with error_code
               'CONFLICT' and HTTP 409 status.

        Output:
            None: Initializes the ConflictError instance in place.

        Edge Cases Considered:
            - Maps uniqueness and state-transition conflicts to HTTP 409 Conflict.
        """
        super().__init__(
            message=message,
            error_code="CONFLICT",
            status_code=status.HTTP_409_CONFLICT,
            details=details,
        )


def build_error_response(
    error_code: str,
    message: str,
    request_id: str,
    status_code: int,
    details: dict[str, str] | None = None,
) -> JSONResponse:
    """
    Input:
        error_code (str):
            Machine-readable error code string.
        message (str):
            Safe human-readable error message.
        request_id (str):
            Unique correlation identifier for the current HTTP request.
        status_code (int):
            HTTP status code for the JSON response.
        details (dict[str, str] | None):
            Optional dictionary of safe diagnostic key-value pairs.

    Processing:
        1. Instantiate an ErrorResponse Pydantic model with the supplied fields.
        2. Serialize the model to a JSON-compatible dictionary.
        3. Return a FastAPI JSONResponse with the specified HTTP status code.

    Output:
        JSONResponse:
            A structured HTTP error response containing error_code, message,
            request_id, and optional details.

    Edge Cases Considered:
        - Omits details when None or empty if desired, preserving schema consistency.
        - Never includes stack traces or internal exception reprs.
    """
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=request_id,
        details=details,
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


def _extract_request_id(request: Request) -> str:
    """
    Input:
        request (Request):
            Incoming FastAPI/Starlette HTTP request object.

    Processing:
        1. Read the request_id attribute from request.state if present.
        2. Return 'unknown' if the middleware has not populated request_id.

    Output:
        str:
            The request correlation identifier or 'unknown'.

    Edge Cases Considered:
        - Handles requests where middleware did not run (e.g., malformed early requests).
    """
    request_id = getattr(request.state, "request_id", None)
    return str(request_id) if request_id else "unknown"


async def handle_application_exception(
    request: Request,
    exc: HunarVerseError,
) -> JSONResponse:
    """
    Input:
        request (Request):
            The HTTP request that triggered the application exception.
        exc (HunarVerseError):
            The raised application exception instance.

    Processing:
        1. Extract the correlation request_id from the request state.
        2. Log the application error code and message without stack traces or secrets.
        3. Build and return a standardized JSONResponse using build_error_response().

    Output:
        JSONResponse:
            Structured error response matching the exception status_code.

    Edge Cases Considered:
        - Falls back to 'unknown' request_id if missing from request.state.
    """
    request_id = _extract_request_id(request)
    logger.warning(
        "Application error handled: code=%s status=%s request_id=%s message=%s",
        exc.error_code,
        exc.status_code,
        request_id,
        exc.message,
    )
    return build_error_response(
        error_code=exc.error_code,
        message=exc.message,
        request_id=request_id,
        status_code=exc.status_code,
        details=exc.details,
    )


async def handle_validation_exception(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """
    Input:
        request (Request):
            The HTTP request whose input failed FastAPI/Pydantic validation.
        exc (RequestValidationError):
            FastAPI validation exception containing field-level errors.

    Processing:
        1. Extract the correlation request_id from the request state.
        2. Convert each validation error entry into a safe field-to-message mapping.
        3. Log the validation failure at info/warning level.
        4. Return a 422 JSONResponse via build_error_response().

    Output:
        JSONResponse:
            Standardized 422 validation error response.

    Edge Cases Considered:
        - Handles validation errors with empty location tuples by using 'body'.
    """
    request_id = _extract_request_id(request)
    details: dict[str, str] = {}
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "body"
        details[loc] = str(err.get("msg", "Invalid value"))

    logger.warning("Request validation error: request_id=%s details=%s", request_id, details)
    return build_error_response(
        error_code="REQUEST_VALIDATION_ERROR",
        message="Request validation failed.",
        request_id=request_id,
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        details=details,
    )


async def handle_unexpected_exception(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """
    Input:
        request (Request):
            The HTTP request during which an unhandled exception occurred.
        exc (Exception):
            The unexpected Python exception.

    Processing:
        1. Extract the correlation request_id from the request state.
        2. Log the full exception server-side for debugging.
        3. Return a generic 500 JSONResponse without exposing internal stack traces.

    Output:
        JSONResponse:
            Safe 500 Internal Server Error response.

    Edge Cases Considered:
        - Ensures raw exception messages and tracebacks are never leaked to clients.
    """
    request_id = _extract_request_id(request)
    logger.exception("Unhandled internal error: request_id=%s", request_id, exc_info=exc)
    return build_error_response(
        error_code="INTERNAL_SERVER_ERROR",
        message="An unexpected internal error occurred.",
        request_id=request_id,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        details=None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """
    Input:
        app (FastAPI):
            The FastAPI application instance to configure.

    Processing:
        1. Register handle_application_exception for HunarVerseError.
        2. Register handle_validation_exception for RequestValidationError.
        3. Register handle_unexpected_exception for base Exception.

    Output:
        None: Attaches exception handlers directly to the FastAPI app.

    Edge Cases Considered:
        - Registers handlers in order from most specific to most general.
    """
    app.add_exception_handler(HunarVerseError, handle_application_exception)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, handle_validation_exception)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, handle_unexpected_exception)
