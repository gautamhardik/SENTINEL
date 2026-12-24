# Databases

The project uses two separate databases.

| | Online history store | Analytics warehouse |
| :--- | :--- | :--- |
| Purpose | Features while scoring | Notebooks and SQL reports |
| Code | `src/fraud_detection/history/` | `src/warehouse/`, `sql/01`–`06` |
| Engine | `DB_ENGINE_TYPE`: PostgreSQL, or DuckDB for development | `WAREHOUSE_ENGINE_TYPE`: DuckDB (default) or PostgreSQL |
| DuckDB file | `data/online_store.duckdb` | `data/warehouse.duckdb` |

Neither switches to another engine or to memory if its database is unavailable.

## Online history store

The schema is created and upgraded by [`history/database.py`](../src/fraud_detection/history/database.py) at first use; [`sql/07_online_feature_store_schema.sql`](../sql/07_online_feature_store_schema.sql) shows it for reference.

- `transaction_history`: one row per transaction. `seq` records the order of arrival.
- `population_stats`: running count, sum and sum of squares over all transactions, and per bank, payment format and currency.
- `schema_version`

Version 1 PostgreSQL databases are upgraded in place: `seq`, `population_before` and `population_stats` are added, payment format names are unified, and the demo rows that version 1 inserted at startup (`TX_SEED_…`) are deleted. The table `account_states` is no longer used and is left alone. DuckDB files of version 1 are not upgraded; the application refuses them and asks for a new `DUCKDB_PATH`.

The warehouse is described in [Star_Schema.md](Star_Schema.md).
