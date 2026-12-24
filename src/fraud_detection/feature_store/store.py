"""
Small time-to-live cache for account profiles. Not used by the scoring API.
"""
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple


class FeatureStore:
    """Thread-safe in-memory cache with expiry and a size limit."""

    def __init__(self, ttl_seconds: int = 300, max_entries: int = 100_000):
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._cache: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()
        self._lock = threading.Lock()

    def get_account_profile(self, account_id: str) -> Optional[Dict[str, Any]]:
        """Returns the cached profile, or None if it is absent or expired."""
        with self._lock:
            entry = self._cache.get(account_id)
            if entry is None:
                return None
            if time.monotonic() - entry[0] > self.ttl_seconds:
                del self._cache[account_id]
                return None
            return entry[1]

    def put_account_profile(self, account_id: str, profile_data: Dict[str, Any]) -> None:
        with self._lock:
            self._cache[account_id] = (time.monotonic(), profile_data)
            self._cache.move_to_end(account_id)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
