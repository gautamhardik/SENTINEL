"""
Integrity checks on the warehouse, and the pipeline audit log.
"""
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

from src.warehouse.database import WarehouseConnection

_FOREIGN_KEYS = (
    ("time_key", "dim_time", "time_key"),
    ("from_bank_key", "dim_bank", "bank_key"), ("to_bank_key", "dim_bank", "bank_key"),
    ("from_account_key", "dim_account", "account_key"), ("to_account_key", "dim_account", "account_key"),
    ("payment_format_key", "dim_payment_format", "payment_format_key"),
    ("payment_currency_key", "dim_currency", "currency_key"), ("receiving_currency_key", "dim_currency", "currency_key"),
)


class WarehouseValidator:
    """Counts rows and rule violations."""

    def __init__(self, db_conn: WarehouseConnection):
        self.db_conn = db_conn

    def _scalar(self, sql: str) -> int:
        return int(self.db_conn.fetch(sql)[1][0][0] or 0)

    def validate_warehouse(self) -> Tuple[Dict[str, Any], float]:
        """Returns the results and the duration. The status is PASSED only if every rule holds."""
        started = time.time()
        facts = self._scalar("SELECT COUNT(*) FROM fact_transactions")
        counts = {
            f"{table}_count": self._scalar(f"SELECT COUNT(*) FROM {table}")  # nosec B608
            for table in ("dim_time", "dim_account", "dim_bank", "dim_currency", "dim_payment_format")
        }
        orphans = sum(
            self._scalar(
                f"SELECT COUNT(*) FROM fact_transactions f LEFT JOIN {table} d ON f.{column} = d.{key} "  # nosec B608
                f"WHERE d.{key} IS NULL"
            )
            for column, table, key in _FOREIGN_KEYS
        )
        invalid = self._scalar("SELECT COUNT(*) FROM fact_transactions WHERE amount_paid < 0 OR amount_received < 0")
        nulls = self._scalar(
            "SELECT COUNT(*) FROM fact_transactions WHERE amount_paid IS NULL OR amount_received IS NULL"
        )
        duplicates = {
            "duplicate_transaction_ids": self._duplicates("fact_transactions", "transaction_id"),
            "duplicate_accounts": self._duplicates("dim_account", "account_number"),
            "duplicate_banks": self._duplicates("dim_bank", "bank_id"),
        }
        passed = facts > 0 and not any((orphans, invalid, nulls, *duplicates.values()))

        def share(violations: int) -> float:
            return round(100.0 * (1 - violations / facts), 2) if facts else 0.0

        return {
            "fact_transaction_count": facts,
            **counts,
            "orphan_keys": orphans,
            "invalid_negative_amounts": invalid,
            "null_amounts": nulls,
            **duplicates,
            "total_fraud_events": self._scalar("SELECT SUM(is_laundering) FROM fact_transactions"),
            "completeness_score_pct": share(nulls),
            "validity_score_pct": share(invalid),
            "uniqueness_score_pct": share(duplicates["duplicate_transaction_ids"]),
            "validation_status": "PASSED" if passed else "FAILED",
        }, round(time.time() - started, 3)

    def _duplicates(self, table: str, column: str) -> int:
        return self._scalar(f"SELECT COUNT(*) - COUNT(DISTINCT {column}) FROM {table}")  # nosec B608


class WarehouseAudit:
    """Writes one row per pipeline run to etl_pipeline_log. The caller commits."""

    def __init__(self, db_conn: WarehouseConnection):
        self.db_conn = db_conn

    def log_pipeline_run(
        self, pipeline_name: str, status: str, rows_extracted: int, rows_inserted: int, duration_sec: float
    ) -> Dict[str, Any]:
        run_id = f"RUN_{uuid.uuid4().hex[:8].upper()}"
        log_id = self.db_conn.fetch("SELECT COALESCE(MAX(log_id), 0) + 1 FROM etl_pipeline_log")[1][0][0]
        values = (log_id, run_id, pipeline_name, status, rows_extracted, rows_inserted, duration_sec)
        sql = (
            "INSERT INTO etl_pipeline_log (log_id, run_id, pipeline_name, status, rows_extracted, rows_inserted, "
            "execution_duration_sec) VALUES (?, ?, ?, ?, ?, ?, ?)"
        )
        conn = self.db_conn.connect()
        if self.db_conn.engine_type == "postgresql":
            with conn.cursor() as cur:
                cur.execute(sql.replace("?", "%s"), values)
        else:
            conn.execute(sql, values)
        return {
            "run_id": run_id, "pipeline_name": pipeline_name, "status": status, "rows_extracted": rows_extracted,
            "rows_inserted": rows_inserted, "execution_duration_sec": duration_sec,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
