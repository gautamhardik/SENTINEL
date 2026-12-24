"""
Connection management for the analytics warehouse (DuckDB or PostgreSQL).

The online transaction history used for scoring is separate: see fraud_detection.history.database.
"""
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

import duckdb

from src.warehouse.exceptions import ConnectionError

logger = logging.getLogger("WarehouseConnection")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = PROJECT_ROOT / "sql"
CLEAN_DATA_PATH = PROJECT_ROOT / "data" / "cleaned" / "transactions_clean.parquet"
DUCKDB_PATH = Path(os.getenv("WAREHOUSE_DUCKDB_PATH") or PROJECT_ROOT / "data" / "warehouse.duckdb")
DOCS_DIR = PROJECT_ROOT / "docs"
LOGS_DIR = PROJECT_ROOT / "logs"
DB_ENGINE_TYPE = os.getenv("WAREHOUSE_ENGINE_TYPE", "duckdb")


class WarehouseConnection:
    """One lazily opened connection. Never switches engines or falls back to an in-memory database."""

    def __init__(self, engine_type: Optional[str] = None, db_path: Optional[Path] = None):
        self.engine_type = (engine_type or DB_ENGINE_TYPE).lower()
        if self.engine_type not in ("duckdb", "postgresql"):
            raise ValueError(f"Unknown warehouse engine: {self.engine_type}")
        self.db_path = Path(db_path) if db_path else DUCKDB_PATH
        self.conn: Any = None

    def connect(self) -> Any:
        """Returns the open connection, opening it on first use."""
        if self.conn is not None:
            return self.conn
        if self.engine_type == "postgresql":
            import psycopg2

            try:
                self.conn = psycopg2.connect(**_postgres_settings())
            except psycopg2.Error as exc:
                raise ConnectionError(f"Cannot connect to the PostgreSQL warehouse: {exc}") from exc
        else:
            try:
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
                self.conn = duckdb.connect(str(self.db_path))
            except (duckdb.Error, OSError) as exc:
                raise ConnectionError(f"Cannot open the DuckDB warehouse {self.db_path}: {exc}") from exc
        return self.conn

    def fetch(self, sql: str) -> Any:
        """Runs a query on either engine and returns (column names, rows)."""
        conn = self.connect()
        if self.engine_type == "postgresql":
            with conn.cursor() as cur:
                cur.execute(sql)
                return [d[0] for d in cur.description or []], cur.fetchall() if cur.description else []
        result = conn.execute(sql)
        return [d[0] for d in result.description or []], result.fetchall() if result.description else []

    def test_connection(self) -> bool:
        try:
            return self.fetch("SELECT 1")[1][0][0] == 1
        except ConnectionError as exc:
            logger.warning("Connection test failed: %s", exc)
            return False

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None


def _postgres_settings() -> Dict[str, Any]:
    url = os.getenv("WAREHOUSE_DATABASE_URL") or os.getenv("DATABASE_URL")
    if url:
        return {"dsn": url, "connect_timeout": 10}
    password = os.getenv("POSTGRES_PASSWORD")
    if not password:
        raise ConnectionError("Set WAREHOUSE_DATABASE_URL or POSTGRES_PASSWORD to use PostgreSQL.")
    return {
        "host": os.getenv("POSTGRES_HOST", "localhost"), "port": int(os.getenv("POSTGRES_PORT", "5432")),
        "dbname": os.getenv("POSTGRES_DB", "fraud_detection"), "user": os.getenv("POSTGRES_USER", "postgres"),
        "password": password, "sslmode": os.getenv("POSTGRES_SSLMODE", "prefer"), "connect_timeout": 10,
    }
