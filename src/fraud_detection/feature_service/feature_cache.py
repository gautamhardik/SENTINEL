"""
In-memory sliding-window velocity counters.

Not used by the scoring API, whose features come from the history store. This is a standalone utility: state is
held in one process and lost on restart.
"""
import threading
import time
from collections import OrderedDict, deque
from typing import Deque, Dict, List, Optional, Tuple

Event = Tuple[float, float, str]  # time, amount, counterparty


class FeatureCache:
    """Thread-safe recent-activity windows per sender and per receiver."""

    def __init__(self, ttl_seconds: int = 86400, max_events_per_key: int = 1000, max_keys: int = 100_000):
        self.ttl_seconds = ttl_seconds
        self.max_events_per_key = max_events_per_key
        self.max_keys = max_keys
        self._sent: "OrderedDict[str, Deque[Event]]" = OrderedDict()
        self._received: "OrderedDict[str, Deque[Event]]" = OrderedDict()
        self._lock = threading.Lock()

    def record_transaction(
        self, from_account: str, to_account: str, amount: float, timestamp: Optional[float] = None
    ) -> None:
        """Adds a transaction to the sender's and the receiver's window."""
        moment = time.time() if timestamp is None else float(timestamp)
        with self._lock:
            self._append(self._sent, str(from_account), (moment, float(amount), str(to_account)))
            self._append(self._received, str(to_account), (moment, float(amount), str(from_account)))

    def get_velocity_metrics(
        self, from_account: str, to_account: str, current_ts: Optional[float] = None
    ) -> Dict[str, float]:
        """Activity in the time-to-live window before current_ts, not counting the current transaction."""
        now = time.time() if current_ts is None else float(current_ts)
        with self._lock:
            sent = self._window(self._sent.get(str(from_account)), now)
            received = self._window(self._received.get(str(to_account)), now)

        def within(seconds: float) -> List[Event]:
            return [event for event in sent if now - event[0] <= seconds]

        never = float(self.ttl_seconds)
        return {
            "sender_transaction_count": float(len(sent)),
            "sender_volume": sum(event[1] for event in sent),
            "sender_unique_receivers": float(len({event[2] for event in sent})),
            "sender_seconds_since_last_tx": now - max(event[0] for event in sent) if sent else never,
            "receiver_transaction_count": float(len(received)),
            "receiver_volume": sum(event[1] for event in received),
            "receiver_unique_senders": float(len({event[2] for event in received})),
            "receiver_seconds_since_last_tx": now - max(event[0] for event in received) if received else never,
            "velocity_10s_count": float(len(within(10))),
            "velocity_1m_count": float(len(within(60))),
            "velocity_1h_count": float(len(within(3600))),
            "velocity_1h_volume": sum(event[1] for event in within(3600)),
        }

    def clear(self) -> None:
        with self._lock:
            self._sent.clear()
            self._received.clear()

    def _append(self, store: "OrderedDict[str, Deque[Event]]", key: str, event: Event) -> None:
        store.setdefault(key, deque(maxlen=self.max_events_per_key)).append(event)
        store.move_to_end(key)
        while len(store) > self.max_keys:
            store.popitem(last=False)

    def _window(self, events: Optional[Deque[Event]], now: float) -> List[Event]:
        return [event for event in events or () if 0 <= now - event[0] <= self.ttl_seconds]
