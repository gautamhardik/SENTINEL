"""
Load test for a running API: a fixed number of workers sends distinct transactions as fast as it can.

Every request is recorded in the history store of the target, so do not point this at a production deployment.
"""
import argparse
import asyncio
import json
import os
import statistics
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Dict, List

import httpx


def payload(run: str, index: int) -> Dict[str, object]:
    return {
        "transaction_id": f"LOAD-{run}-{index}", "Timestamp": "2026-08-11T14:15:00Z",
        "From_Account": f"LOAD-{run}-S{index % 50}", "To_Account": f"LOAD-{run}-R{index % 50}",
        "From_Bank": "10", "To_Bank": "20", "Amount_Paid": 1250.0 + index, "Amount_Received": 1250.0 + index,
        "Payment_Format": "ACH", "Payment_Currency": "USD", "Receiving_Currency": "USD",
    }


async def run_level(url: str, headers: Dict[str, str], workers: int, requests: int) -> Dict[str, object]:
    run, latencies, outcomes = uuid.uuid4().hex[:8], [], Counter()
    queue = iter(range(requests))

    async def worker(client: httpx.AsyncClient) -> None:
        for index in queue:  # the iterator is shared, so each index is sent once
            started = time.perf_counter()
            try:
                response = await client.post(url, json=payload(run, index), headers=headers)
                outcomes[response.status_code] += 1
                if response.status_code == 200:
                    latencies.append((time.perf_counter() - started) * 1000)
            except httpx.HTTPError as exc:
                outcomes[type(exc).__name__] += 1

    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=workers)) as client:
        started = time.perf_counter()
        await asyncio.gather(*(worker(client) for _ in range(workers)))
        elapsed = time.perf_counter() - started

    cuts: List[float] = statistics.quantiles(latencies, n=100) if len(latencies) > 1 else [float("nan")] * 99
    return {
        "workers": workers, "requests": requests, "outcomes": dict(outcomes),
        "ok_per_second": round(len(latencies) / elapsed, 1),
        "p50_ms": round(cuts[49], 1), "p95_ms": round(cuts[94], 1), "p99_ms": round(cuts[98], 1),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000/api/v1/predict")
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 10, 25, 50])
    parser.add_argument("--requests", type=int, default=200, help="requests per level")
    parser.add_argument("--output", type=Path, help="also write the results to this JSON file")
    args = parser.parse_args()

    key = os.getenv("SENTINEL_API_KEY")
    headers = {"X-API-Key": key} if key else {}
    print("Note: the API's own rate limit (RATE_LIMIT_PER_MINUTE) must be above the planned request rate.")
    results = []
    for workers in args.workers:
        results.append(await run_level(args.url, headers, workers, args.requests))
        print(results[-1])
    if args.output:
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
