"""Centralized structured logging with request correlation and secret redaction."""

from __future__ import annotations

import logging
import re
import sys
from contextvars import ContextVar

_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)(api[_-]?key|secret|token|password|authorization)"
            r"(\s*[:=]\s*['\"]?)([^'\"\s,;]+)"
        ),
        r"\1\2[REDACTED]",
    ),
    (
        re.compile(r"(?i)(bearer\s+)([a-zA-Z0-9._\-]+)"),
        r"\1[REDACTED]",
    ),
)


def set_request_id_context(request_id: str) -> None:
    """
    Input:
        request_id (str):
            Unique correlation identifier for the active HTTP request.

    Processing:
        1. Store the supplied request_id in the async-safe ContextVar.

    Output:
        None: Updates the current async context variable.

    Edge Cases Considered:
        - Uses ContextVar so concurrent async requests do not overwrite each other.
    """
    _request_id_var.set(request_id)


def get_request_id_context() -> str:
    """
    Input:
        None.

    Processing:
        1. Retrieve the current request_id from the ContextVar.

    Output:
        str:
            The active request_id or '-' if outside a request context.

    Edge Cases Considered:
        - Returns '-' safely when called during startup/shutdown outside a request.
    """
    return _request_id_var.get()


def redact_sensitive_data(text: str) -> str:
    """
    Input:
        text (str):
            Log message or formatted string that may contain credentials.

    Processing:
        1. Apply compiled secret-detection regex patterns sequentially.
        2. Replace matched secret values with '[REDACTED]'.
        3. Return the sanitized string.

    Output:
        str:
            Text with sensitive credentials replaced by '[REDACTED]'.

    Edge Cases Considered:
        - Empty strings are returned unchanged.
        - Preserves key names (e.g., `api_key=[REDACTED]`) for debugging context.
    """
    if not text:
        return text

    sanitized = text
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class RequestContextFilter(logging.Filter):
    """Logging filter that injects request_id and redacts sensitive data."""

    def filter(self, record: logging.LogRecord) -> bool:
        """
        Input:
            record (logging.LogRecord):
                The log record emitted by a Python logger.

        Processing:
            1. Attach the current `request_id` from ContextVar to the record.
            2. Render the formatted message and redact any sensitive patterns.
            3. Replace `record.msg` and clear `record.args` with the redacted message.
            4. Return True so the record is emitted.

        Output:
            bool:
                Always True so filtered records continue to handlers.

        Edge Cases Considered:
            - Handles log records both with and without %-formatting arguments.
        """
        record.request_id = get_request_id_context()
        rendered = record.getMessage()
        record.msg = redact_sensitive_data(rendered)
        record.args = ()
        return True


def configure_logging(log_level: str = "INFO") -> None:
    """
    Input:
        log_level (str):
            Desired root logging level name (e.g., 'DEBUG', 'INFO', 'WARNING').

    Processing:
        1. Resolve the numeric logging level from the supplied string.
        2. Configure a StreamHandler writing to stdout with timestamp, level,
           request_id, logger name, and message.
        3. Attach RequestContextFilter to redact secrets and inject request_id.
        4. Reset existing handlers on the 'hunarverse' logger hierarchy.

    Output:
        None: Configures Python logging handlers in place.

    Edge Cases Considered:
        - Falls back to logging.INFO if an unrecognized level string is passed.
        - Clears prior handlers to avoid duplicate log lines on re-initialization.
    """
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | req=%(request_id)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setLevel(numeric_level)
    handler.setFormatter(formatter)
    handler.addFilter(RequestContextFilter())

    app_logger = logging.getLogger("hunarverse")
    app_logger.setLevel(numeric_level)
    app_logger.handlers.clear()
    app_logger.addHandler(handler)
    app_logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    """
    Input:
        name (str):
            Module or component name for the logger.

    Processing:
        1. Prefix the name with 'hunarverse.' if not already prefixed.
        2. Retrieve and return the corresponding Python Logger instance.

    Output:
        logging.Logger:
            Configured logger under the 'hunarverse' namespace.

    Edge Cases Considered:
        - Avoids double-prefixing if `name` already starts with 'hunarverse'.
    """
    full_name = name if name.startswith("hunarverse") else f"hunarverse.{name}"
    return logging.getLogger(full_name)
