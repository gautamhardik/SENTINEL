"""
Small shared helpers: request ids and timestamp parsing.
"""
import uuid
from datetime import datetime, timezone
from typing import Any


def generate_request_id() -> str:
    """Generates a unique request tracing id."""
    return f"req_{uuid.uuid4().hex[:12]}"


def utc_now() -> datetime:
    """Current time as a naive UTC datetime, the convention used by the history store."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_timestamp(value: Any) -> datetime:
    """
    Parses an ISO 8601 timestamp into a naive UTC datetime.

    Values with an offset are converted to UTC; values without one are taken to be UTC.
    Raises ValueError for anything else, so that a bad timestamp can never be replaced silently.
    """
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text[-1] in "zZ":
            text = text[:-1] + "+00:00"
        if len(text) < 16:
            raise ValueError(f"Timestamp must contain a date and a time: {value!r}")
        parsed = datetime.fromisoformat(text)
    else:
        raise ValueError(f"Timestamp must be an ISO 8601 string or datetime, got {value!r}")

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed
