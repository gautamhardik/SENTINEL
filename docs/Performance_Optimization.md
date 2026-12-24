# Performance

Measurements are in the README and in [`reports/benchmark_metrics.json`](../reports/benchmark_metrics.json) (engine, with PostgreSQL in Docker on the same laptop).

```bash
python scripts/benchmark_and_verify.py       # engine alone, with the configured database
python scripts/benchmark_api_load.py         # running API with several clients; records transactions
```

What determines latency:

- **Commit.** PostgreSQL flushes every request to disk before it answers. In a profile of 200 single transactions this was the largest part. A batch commits once, which is why it is much faster per transaction.
- **Database round trips.** One transaction needs about ten short statements. Keep the API close to PostgreSQL.
- **History length.** Totals are computed from all earlier transactions of both accounts, using the indexes on account.
- **Model.** Scoring and TreeSHAP take a few milliseconds. Both use one thread per request. TreeSHAP is LightGBM's own implementation, which gives the same values as the `shap` package without its long import time.
- **One global counter row.** Every request updates the same row of `population_stats`. It is locked only by the last statement of a request, but PostgreSQL still commits those requests one after another.
- **Lock table.** A request holds one PostgreSQL advisory lock per account, up to 1,000 for a batch of 500. All databases of a server share the lock table. If it is full, requests fail with 503 and nothing is recorded. Docker Compose sets `max_locks_per_transaction=256`; set it on your own server too if several API processes score large batches.
- **Shared accounts.** Requests that share a sender or receiver wait for each other. That is intended, because each one must see the others.

Run the HTTP client close to the API. Through Docker Desktop's port forwarding from Windows, the same test showed less than half the throughput.

DuckDB is made for analytics and is slow at single-row writes. Use it for development only.
