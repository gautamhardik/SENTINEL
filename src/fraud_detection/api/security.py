"""
API settings, key check, rate limit and request size limit.
"""
import hmac
import logging
import math
import os
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import timedelta
from typing import Deque, List, Optional, Tuple

from fraud_detection.exceptions import ConfigurationError

logger = logging.getLogger("fraud_detection.api")

MAX_BODY_BYTES = 1_000_000
MAX_AGE_LIMIT_DAYS = 36_500
_TRUE = ("1", "true", "yes")


def max_transaction_age() -> Optional[timedelta]:
    """Limit on how old a transaction may be, or None if MAX_TRANSACTION_AGE_DAYS is not set."""
    raw = os.getenv("MAX_TRANSACTION_AGE_DAYS", "").strip()
    if not raw:
        return None
    try:
        days = float(raw)
    except ValueError:
        days = math.nan
    if not 0 < days <= MAX_AGE_LIMIT_DAYS:  # also false for NaN
        raise ConfigurationError(f"MAX_TRANSACTION_AGE_DAYS must be a number above 0 and at most {MAX_AGE_LIMIT_DAYS}.")
    return timedelta(days=days)


@dataclass(frozen=True)
class ApiSettings:
    """Security-related settings, read from the environment once at startup."""
    api_key: Optional[str]
    cors_origins: List[str]
    rate_limit_per_minute: int

    @classmethod
    def from_env(cls) -> "ApiSettings":
        api_key = os.getenv("SENTINEL_API_KEY") or None
        production = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
        allow_open = os.getenv("ALLOW_UNAUTHENTICATED", "").strip().lower() in _TRUE

        if api_key is not None and len(api_key) < 16:
            raise ConfigurationError("SENTINEL_API_KEY must have at least 16 characters.")
        if api_key is None:
            if production and not allow_open:
                raise ConfigurationError(
                    "ENVIRONMENT=production needs SENTINEL_API_KEY. To run an open API on purpose, "
                    "set ALLOW_UNAUTHENTICATED=true."
                )
            logger.warning("SENTINEL_API_KEY is not set: anyone who can reach this API can score and record transactions.")

        origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
        raw_limit = os.getenv("RATE_LIMIT_PER_MINUTE", "").strip() or "600"
        if not raw_limit.isdecimal() or int(raw_limit) < 1:
            raise ConfigurationError("RATE_LIMIT_PER_MINUTE must be a whole number of at least 1.")
        max_transaction_age()  # an invalid value must stop the start, not fail the first request
        return cls(api_key, origins, int(raw_limit))

    def key_is_valid(self, provided: Optional[str]) -> bool:
        if self.api_key is None:
            return True
        return hmac.compare_digest((provided or "").encode(), self.api_key.encode())


class RateLimiter:
    """Sliding one-minute window per client, held in this process only."""

    MAX_CLIENTS = 10_000

    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self._events: "OrderedDict[str, Deque[Tuple[float, int]]]" = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, client: str, cost: int = 1, now: Optional[float] = None) -> bool:
        """Records the request and returns True, or returns False if it would exceed the limit."""
        moment = time.monotonic() if now is None else now
        with self._lock:
            events = self._events.setdefault(client, deque())
            self._events.move_to_end(client)
            while events and moment - events[0][0] >= 60.0:
                events.popleft()
            if sum(amount for _, amount in events) + cost > self.limit:
                return False
            events.append((moment, cost))
            while len(self._events) > self.MAX_CLIENTS:
                self._events.popitem(last=False)
            return True
