# SQL guide

## Connecting

```bash
docker compose exec postgres psql -U sentinel_user -d fraud_detection     # online history store
```

```python
import duckdb
duckdb.connect("data/warehouse.duckdb", read_only=True).sql("SELECT * FROM vw_daily_transactions LIMIT 10")
```

## Online history store

Most active senders of the last day:

```sql
SELECT from_account, COUNT(*) AS transactions, SUM(amount_paid) AS total_paid
FROM transaction_history
WHERE timestamp >= CURRENT_TIMESTAMP - INTERVAL '24 hours'
GROUP BY from_account
ORDER BY transactions DESC
LIMIT 10;
```

`is_laundering` is always 0 here: the API does not know the true outcome of a transaction, and scores are not stored. Amounts are in different currencies, so sums over several currencies mean little.

## Warehouse

- [`sql/02_views.sql`](../sql/02_views.sql) and [`sql/05_reporting_views.sql`](../sql/05_reporting_views.sql): views per day, account, bank and payment format
- [`sql/04_business_analytics.sql`](../sql/04_business_analytics.sql): example analyses

All of them are run on DuckDB and PostgreSQL by [`tests/test_warehouse.py`](../tests/test_warehouse.py).
