# Warehouse star schema

Defined in [`sql/01_schema.sql`](../sql/01_schema.sql) and loaded by [`etl_engine.py`](../src/warehouse/etl_engine.py).

| Table | Key | Columns |
| :--- | :--- | :--- |
| `fact_transactions` | `transaction_key` | `transaction_id` (unique), foreign keys to all dimensions, `amount_paid`, `amount_received`, `is_amount_outlier`, `is_laundering` |
| `dim_time` | `time_key`, YYYYMMDDHHMM as `BIGINT` | timestamp to the minute, year, quarter, month, day, weekday, hour, minute, `is_weekend` |
| `dim_bank` | `bank_key` | `bank_id` (unique), name, country |
| `dim_account` | `account_key` | `account_number` (unique), `bank_id`, type |
| `dim_currency` | `currency_key` | `currency_code` (unique), name |
| `dim_payment_format` | `payment_format_key` | `format_name` (unique) |

Loading is incremental: known entries keep their keys and new ones continue the numbering. A fact row whose bank, account, currency or format is unknown stops the load.

`dim_bank.country_code` and `dim_account.account_type` hold default values; the dataset does not contain them.
