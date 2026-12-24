"""
Per-stage latency measurement.
"""
import time
from contextlib import contextmanager
from typing import Dict, Iterator


class LatencyProfiler:
    """Measures stage and total latency in milliseconds with a monotonic clock."""

    def __init__(self) -> None:
        self.stage_latencies: Dict[str, float] = {}
        self._start = time.perf_counter()

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self.stage_latencies[name] = round((time.perf_counter() - started) * 1000.0, 4)

    @property
    def total_latency_ms(self) -> float:
        return round((time.perf_counter() - self._start) * 1000.0, 4)
