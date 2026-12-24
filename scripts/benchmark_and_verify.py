"""
Verifies the live artifacts and measures engine latency with realistic raw transactions.

Uses the history store configured in the environment, or a temporary DuckDB file with --temporary-store.
Writes reports/benchmark_metrics.json.
"""
import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from fraud_detection import EngineFactory, HistoryRepository  # noqa: E402

FORMATS = ("ACH", "Cheque", "Credit Card", "Wire", "Cash")


def transactions(count: int, run: str) -> List[Dict[str, Any]]:
    """Distinct transactions over a small set of accounts, so that history lookups return rows."""
    return [
        {
            "transaction_id": f"BENCH-{run}-{i}", "Timestamp": f"2026-08-11T{i // 3600 % 24:02d}:{i // 60 % 60:02d}:{i % 60:02d}",
            "From_Account": f"BENCH-{run}-S{i % 20}", "To_Account": f"BENCH-{run}-R{i % 30}",
            "From_Bank": str(i % 5), "To_Bank": str(i % 7), "Amount_Paid": 50.0 + 13.7 * i,
            "Amount_Received": 50.0 + 13.7 * i, "Payment_Format": FORMATS[i % len(FORMATS)],
            "Payment_Currency": "USD", "Receiving_Currency": "USD",
        }
        for i in range(count)
    ]


def measure(engine: Any, single_requests: int, batch_size: int) -> Dict[str, Any]:
    items = transactions(single_requests + batch_size, uuid.uuid4().hex[:8])
    latencies, stages = [], []
    for tx in items[:single_requests]:
        started = time.perf_counter()
        stages.append(engine.predict(tx).stage_latencies_ms)
        latencies.append((time.perf_counter() - started) * 1000)
    started = time.perf_counter()
    engine.predict_batch(items[single_requests:])
    batch_ms = (time.perf_counter() - started) * 1000

    cuts = statistics.quantiles(latencies, n=100)
    return {
        "single_requests": single_requests,
        "single_p50_ms": round(cuts[49], 2),
        "single_p95_ms": round(cuts[94], 2),
        "single_p99_ms": round(cuts[98], 2),
        "stage_median_ms": {name: round(statistics.median(s[name] for s in stages), 2) for name in stages[0]},
        "batch_size": batch_size,
        "batch_ms_per_transaction": round(batch_ms / batch_size, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--temporary-store", action="store_true", help="use a throw-away DuckDB file")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "reports/benchmark_metrics.json")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as folder:
        repository = (
            HistoryRepository(duckdb_path=Path(folder) / "bench.duckdb", engine_type="duckdb")
            if args.temporary_store else HistoryRepository()
        )
        try:
            engine = EngineFactory.create(history_repository=repository)  # verifies every checksum
            engine.warmup()
            result = measure(engine, args.requests, args.batch_size)
        finally:
            repository.close()

    result.update(
        history_store=repository.db.engine_type, python=platform.python_version(), system=platform.system(),
        measured_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
