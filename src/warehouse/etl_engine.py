"""
Bulk loading of the star schema.

Loading is incremental: known banks, accounts, currencies, formats and transactions keep their keys, and new ones
continue the numbering. Nothing is committed here; the caller owns the transaction.
"""
import time
from typing import Any, Dict, List, Tuple

import polars as pl

from src.warehouse.database import WarehouseConnection
from src.warehouse.exceptions import ETLError

FACT_COLUMNS = [
    "transaction_key", "transaction_id", "time_key", "from_bank_key", "from_account_key", "to_bank_key",
    "to_account_key", "payment_format_key", "payment_currency_key", "receiving_currency_key", "amount_paid",
    "amount_received", "is_amount_outlier", "is_laundering",
]


def time_key(column: str = "Timestamp") -> pl.Expr:
    """YYYYMMDDHHMM as a 64-bit integer; the value does not fit into 32 bits."""
    moment = pl.col(column).dt
    return sum(
        (part.cast(pl.Int64) * factor for part, factor in (
            (moment.year(), 10 ** 8), (moment.month(), 10 ** 6), (moment.day(), 10 ** 4), (moment.hour(), 100),
            (moment.minute(), 1),
        )),
        start=pl.lit(0, dtype=pl.Int64),
    )


class WarehouseETLEngine:
    """Loads dimensions and facts from a cleaned transaction frame."""

    def __init__(self, db_conn: WarehouseConnection):
        self.db_conn = db_conn

    def load_dimensions(self, df: pl.DataFrame) -> Tuple[Dict[str, int], float]:
        """Adds missing dimension rows. Returns the number of rows added to each table."""
        started = time.time()
        both = [
            df.select(account_number=pl.col(f"{side}_Account"), bank_id=pl.col(f"{side}_Bank")) for side in ("From", "To")
        ]
        accounts = pl.concat(both).unique(subset="account_number", maintain_order=True)
        banks = pl.concat(both).select("bank_id").unique(maintain_order=True).with_columns(
            bank_name=pl.format("Bank_{}", "bank_id")
        )
        currencies = pl.concat([
            df.select(currency_code=pl.col(c)) for c in ("Payment_Currency", "Receiving_Currency")
        ]).unique(maintain_order=True).with_columns(currency_name=pl.col("currency_code"))
        formats = df.select(format_name=pl.col("Payment_Format")).unique(maintain_order=True)

        stats = {
            "dim_time": self._load_time(df),
            "dim_bank": self._add_new("dim_bank", "bank_key", "bank_id", banks),
            "dim_account": self._add_new("dim_account", "account_key", "account_number", accounts),
            "dim_currency": self._add_new("dim_currency", "currency_key", "currency_code", currencies),
            "dim_payment_format": self._add_new("dim_payment_format", "payment_format_key", "format_name", formats),
        }
        return stats, round(time.time() - started, 3)

    def load_fact(self, df: pl.DataFrame) -> Tuple[Dict[str, int], float]:
        """Adds transactions that are not in the fact table yet."""
        started = time.time()
        if "Is_Amount_Outlier_Flag" not in df.columns:
            df = df.with_columns(Is_Amount_Outlier_Flag=pl.lit(0))
        fact = df.rename({
            "TransactionID": "transaction_id", "Amount_Paid": "amount_paid", "Amount_Received": "amount_received",
            "Is_Amount_Outlier_Flag": "is_amount_outlier", "Is_Laundering": "is_laundering",
        }).with_columns(time_key=time_key())

        for source, table, natural, key, target in (
            ("From_Bank", "dim_bank", "bank_id", "bank_key", "from_bank_key"),
            ("To_Bank", "dim_bank", "bank_id", "bank_key", "to_bank_key"),
            ("From_Account", "dim_account", "account_number", "account_key", "from_account_key"),
            ("To_Account", "dim_account", "account_number", "account_key", "to_account_key"),
            ("Payment_Format", "dim_payment_format", "format_name", "payment_format_key", "payment_format_key"),
            ("Payment_Currency", "dim_currency", "currency_code", "currency_key", "payment_currency_key"),
            ("Receiving_Currency", "dim_currency", "currency_code", "currency_key", "receiving_currency_key"),
        ):
            lookup = self._lookup(table, natural, key, fact.schema[source])
            fact = fact.join(lookup, left_on=source, right_on=natural, how="left").rename({key: target} if key != target else {})
            unmatched = fact[target].null_count()
            if unmatched:
                raise ETLError(f"{unmatched} rows have a {source} that is missing from {table}. Load dimensions first.")

        added = self._add_new(
            "fact_transactions", "transaction_key", "transaction_id",
            fact.select([c for c in FACT_COLUMNS if c != "transaction_key"]).unique("transaction_id", maintain_order=True),
        )
        return {"total_extracted": df.height, "total_inserted": added}, round(time.time() - started, 3)

    # ------------------------------------------------------------------ helpers

    def _load_time(self, df: pl.DataFrame) -> int:
        moment = pl.col("full_timestamp").dt
        times = (
            df.select(full_timestamp=pl.col("Timestamp").dt.truncate("1m")).drop_nulls().unique(maintain_order=True)
            .select(
                time_key=time_key("full_timestamp"), full_timestamp="full_timestamp",
                year=moment.year(), quarter=moment.quarter(), month=moment.month(), month_name=moment.strftime("%B"),
                day=moment.day(), day_of_week=moment.weekday(), day_name=moment.strftime("%A"),
                hour=moment.hour(), minute=moment.minute(), is_weekend=moment.weekday() >= 6,
            )
        )
        known = self._lookup("dim_time", "time_key", "year", pl.Int64)
        new = times.join(known, on="time_key", how="anti")
        self._insert("dim_time", new)
        return new.height

    def _add_new(self, table: str, key: str, natural: str, rows: pl.DataFrame) -> int:
        """Inserts rows whose natural key is unknown, numbering them after the highest existing key."""
        rows = rows.drop_nulls(natural)
        new = rows.join(self._lookup(table, natural, key, rows.schema[natural]), on=natural, how="anti")
        highest = self.db_conn.fetch(f"SELECT COALESCE(MAX({key}), 0) FROM {table}")[1][0][0]  # nosec B608
        self._insert(table, new.with_columns(pl.int_range(highest + 1, highest + 1 + pl.len()).alias(key)))
        return new.height

    def _lookup(self, table: str, natural: str, key: str, dtype: Any) -> pl.DataFrame:
        rows: List[Tuple[Any, ...]] = self.db_conn.fetch(f"SELECT {natural}, {key} FROM {table}")[1]  # nosec B608
        return pl.DataFrame(rows, schema={natural: dtype, key: pl.Int64}, orient="row")

    def _insert(self, table: str, rows: pl.DataFrame) -> None:
        if rows.is_empty():
            return
        conn, columns = self.db_conn.connect(), ", ".join(rows.columns)
        if self.db_conn.engine_type == "postgresql":
            from psycopg2.extras import execute_values

            with conn.cursor() as cur:
                execute_values(cur, f"INSERT INTO {table} ({columns}) VALUES %s", rows.rows(), page_size=2000)  # nosec B608
        else:
            conn.register("etl_rows", rows.to_arrow())
            try:
                conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM etl_rows")  # nosec B608
            finally:
                conn.unregister("etl_rows")
