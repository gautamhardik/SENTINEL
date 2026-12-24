"""
Database access for the online transaction history store (PostgreSQL or DuckDB).

The engine is chosen explicitly through DB_ENGINE_TYPE. There is no automatic fallback from one engine to the
other: scoring against an empty local store because PostgreSQL is down would hide every account's history.
"""
import logging
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, List, Optional, Sequence, Tuple, Union

from fraud_detection.exceptions import ConfigurationError, HistoryStoreError

logger = logging.getLogger("fraud_detection.history")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DUCKDB_PATH = PROJECT_ROOT / "data" / "online_store.duckdb"
SCHEMA_VERSION = 2
_MIGRATION_LOCK_ID = 727001

SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS schema_version (
        version INT PRIMARY KEY,
        description VARCHAR(255) NOT NULL,
        applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""",
    "CREATE SEQUENCE IF NOT EXISTS transaction_history_seq",
    """CREATE TABLE IF NOT EXISTS transaction_history (
        transaction_key VARCHAR(100) PRIMARY KEY,
        timestamp TIMESTAMP NOT NULL,
        from_account VARCHAR(100) NOT NULL,
        to_account VARCHAR(100) NOT NULL,
        from_bank VARCHAR(100) NOT NULL,
        to_bank VARCHAR(100) NOT NULL,
        amount_paid DOUBLE PRECISION NOT NULL,
        amount_received DOUBLE PRECISION NOT NULL,
        payment_format VARCHAR(50) NOT NULL,
        payment_currency VARCHAR(10) NOT NULL,
        receiving_currency VARCHAR(10) NOT NULL,
        is_laundering INT DEFAULT 0 NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        seq BIGINT DEFAULT nextval('transaction_history_seq'),
        population_before TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS population_stats (
        dimension VARCHAR(20) NOT NULL,
        item VARCHAR(100) NOT NULL,
        tx_count BIGINT NOT NULL,
        amount_sum DOUBLE PRECISION NOT NULL,
        amount_sum_sq DOUBLE PRECISION NOT NULL,
        PRIMARY KEY (dimension, item)
    )""",
)
INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_tx_from_acct_seq ON transaction_history (from_account, seq)",
    "CREATE INDEX IF NOT EXISTS idx_tx_to_acct_seq ON transaction_history (to_account, seq)",
)

# Schema version 1 had no seq and population_before columns and no population_stats table.
_POSTGRES_UPGRADE_FROM_V1 = (
    "ALTER TABLE transaction_history ADD COLUMN IF NOT EXISTS seq BIGINT DEFAULT nextval('transaction_history_seq')",
    "ALTER TABLE transaction_history ADD COLUMN IF NOT EXISTS population_before TEXT",
    "UPDATE transaction_history SET payment_format = 'Wire' WHERE payment_format = 'Wire Transfer'",
    "UPDATE transaction_history SET payment_format = 'ACH' WHERE payment_format = 'ACH Outbound'",
    "UPDATE transaction_history SET payment_format = 'Cash' WHERE payment_format = 'Cash Deposit'",
    # Demo rows with invented labels that version 1 inserted into every database at startup.
    "DELETE FROM transaction_history WHERE transaction_key LIKE 'TX!_SEED!_%' ESCAPE '!'",
)
_POPULATION_BACKFILL = """
    INSERT INTO population_stats (dimension, item, tx_count, amount_sum, amount_sum_sq)
    SELECT 'all', 'all', COUNT(*), SUM(amount_paid), SUM(amount_paid * amount_paid)
        FROM transaction_history HAVING COUNT(*) > 0
    UNION ALL
    SELECT 'bank', from_bank, COUNT(*), SUM(amount_paid), SUM(amount_paid * amount_paid)
        FROM transaction_history GROUP BY from_bank
    UNION ALL
    SELECT 'format', payment_format, COUNT(*), SUM(amount_paid), SUM(amount_paid * amount_paid)
        FROM transaction_history GROUP BY payment_format
    UNION ALL
    SELECT 'currency', payment_currency, COUNT(*), SUM(amount_paid), SUM(amount_paid * amount_paid)
        FROM transaction_history GROUP BY payment_currency
"""


class Session:
    """A single open transaction. SQL uses ? placeholders on both engines."""

    def __init__(self, cursor: Any, engine_type: str):
        self._cursor = cursor
        self.engine_type = engine_type

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        if self.engine_type == "postgresql":
            self._cursor.execute(sql.replace("%", "%%").replace("?", "%s"), tuple(params))
        else:
            self._cursor.execute(sql, list(params))

    def fetchone(self) -> Optional[Tuple[Any, ...]]:
        return self._cursor.fetchone()

    def fetchall(self) -> List[Tuple[Any, ...]]:
        return self._cursor.fetchall()


class HistoryDatabase:
    """Opens transactions on the configured engine and creates the schema on first use."""

    def __init__(self, engine_type: Optional[str] = None, duckdb_path: Optional[Union[Path, str]] = None):
        self.engine_type = (engine_type or os.getenv("DB_ENGINE_TYPE") or "postgresql").strip().lower()
        if self.engine_type not in ("postgresql", "duckdb"):
            raise ConfigurationError(f"DB_ENGINE_TYPE must be 'postgresql' or 'duckdb', got {self.engine_type!r}")

        self.duckdb_path = Path(duckdb_path or os.getenv("DUCKDB_PATH") or DEFAULT_DUCKDB_PATH)
        self._lock = threading.RLock()
        self._duckdb: Any = None
        self._pool: Any = None
        self._pool_slots = threading.BoundedSemaphore(self._pool_size())
        self._schema_ready = False

    @staticmethod
    def _pool_size() -> int:
        raw = os.getenv("POSTGRES_POOL_SIZE", "").strip() or "10"
        if not raw.isdecimal() or int(raw) < 1:
            raise ConfigurationError("POSTGRES_POOL_SIZE must be a whole number of at least 1.")
        return int(raw)

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        """Runs a block inside one database transaction: commits on success, rolls back on any error."""
        self._ensure_schema()
        with self._raw_transaction() as session:
            yield session

    def ping(self) -> bool:
        """True if the store answers a query and has its schema."""
        try:
            with self.transaction() as session:
                session.execute("SELECT 1")
                return session.fetchone() is not None
        except HistoryStoreError as exc:
            logger.warning("History store is not reachable: %s", exc)
            return False

    def close(self) -> None:
        with self._lock:
            if self._duckdb is not None:
                self._duckdb.close()
                self._duckdb = None
            if self._pool is not None:
                self._pool.closeall()
                self._pool = None
            self._schema_ready = False

    # ------------------------------------------------------------------ internals

    def _raw_transaction(self) -> Any:
        return self._postgres_transaction() if self.engine_type == "postgresql" else self._duckdb_transaction()

    @contextmanager
    def _duckdb_transaction(self) -> Iterator[Session]:
        import duckdb

        with self._lock:  # DuckDB connections must not be shared between threads
            try:
                if self._duckdb is None:
                    self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
                    # The store only runs small point queries, for which extra threads are pure overhead.
                    self._duckdb = duckdb.connect(str(self.duckdb_path), config={"threads": 1})
                connection = self._duckdb
                connection.execute("BEGIN TRANSACTION")
            except (duckdb.Error, OSError) as exc:
                raise HistoryStoreError(f"Cannot open DuckDB history store: {exc}") from exc
            try:
                yield Session(connection, "duckdb")
                connection.execute("COMMIT")
            except BaseException as exc:
                try:
                    connection.execute("ROLLBACK")
                except duckdb.Error:
                    pass  # the failed statement already ended the transaction
                if isinstance(exc, duckdb.Error):
                    raise HistoryStoreError(f"DuckDB history store error: {exc}") from exc
                raise

    @contextmanager
    def _postgres_transaction(self) -> Iterator[Session]:
        import psycopg2

        with self._pool_slots:
            try:
                connection = self._checkout_connection()
            except psycopg2.Error as exc:
                raise HistoryStoreError(f"Cannot connect to PostgreSQL: {exc}") from exc
            broken = False
            try:
                with connection.cursor() as cursor:
                    yield Session(cursor, "postgresql")
                connection.commit()
            except BaseException as exc:
                try:
                    connection.rollback()
                except psycopg2.Error:
                    broken = True
                if isinstance(exc, psycopg2.Error):
                    raise HistoryStoreError(f"PostgreSQL history store error: {exc}") from exc
                raise
            finally:
                self._return_connection(connection, discard=broken or bool(connection.closed))

    def _checkout_connection(self) -> Any:
        """Returns a live pooled connection, replacing any that the server has dropped."""
        import psycopg2

        pool = self._get_pool()
        for attempt in range(self._pool_size() + 1):
            connection = pool.getconn()
            try:
                # Under a stricter server default, the snapshot would be taken before the account locks are held.
                connection.set_session(isolation_level="READ COMMITTED")
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")  # also opens the transaction that the caller will use
                return connection
            except psycopg2.Error:
                pool.putconn(connection, close=True)
                if attempt == self._pool_size():
                    raise
        raise AssertionError("unreachable")

    def _return_connection(self, connection: Any, discard: bool) -> None:
        if self._pool is not None:
            self._pool.putconn(connection, close=discard)
        else:
            connection.close()

    def _get_pool(self) -> Any:
        from psycopg2.pool import ThreadedConnectionPool

        with self._lock:
            if self._pool is None:
                self._pool = ThreadedConnectionPool(1, self._pool_size(), **postgres_connection_settings())
                # psycopg2 closes returned connections beyond minconn. Raising it now keeps every connection that
                # was needed once, without opening all of them at startup.
                self._pool.minconn = self._pool_size()
            return self._pool

    def _ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with self._raw_transaction() as session:
                self._migrate(session)
            self._schema_ready = True

    def _migrate(self, session: Session) -> None:
        if self.engine_type == "postgresql":
            session.execute("SELECT pg_advisory_xact_lock(?)", (_MIGRATION_LOCK_ID,))
        for statement in SCHEMA_STATEMENTS:
            session.execute(statement)
        session.execute("SELECT 1 FROM schema_version WHERE version = ?", (SCHEMA_VERSION,))
        if session.fetchone() is not None:
            return
        if self.engine_type == "postgresql":
            for statement in _POSTGRES_UPGRADE_FROM_V1:
                session.execute(statement)
        else:
            session.execute("SELECT 1 FROM information_schema.columns "
                            "WHERE table_name = 'transaction_history' AND column_name = 'population_before'")
            if session.fetchone() is None:
                raise HistoryStoreError(
                    f"{self.duckdb_path} was created by an older version, and DuckDB files are not upgraded. "
                    "Set DUCKDB_PATH to a new file."
                )
        for statement in INDEX_STATEMENTS:
            session.execute(statement)
        session.execute("DELETE FROM population_stats")
        session.execute(_POPULATION_BACKFILL)
        session.execute(
            "INSERT INTO schema_version (version, description) VALUES (?, ?)",
            (SCHEMA_VERSION, "Insertion order and population statistics"),
        )


def postgres_connection_settings() -> dict:
    """Connection arguments from DATABASE_URL, or from the separate POSTGRES_* variables."""
    url = os.getenv("DATABASE_URL")
    if url:
        return {"dsn": url, "connect_timeout": 10}
    password = os.getenv("POSTGRES_PASSWORD")
    if not password:
        raise ConfigurationError("Set DATABASE_URL or POSTGRES_PASSWORD to use the PostgreSQL history store.")
    return {
        "host": os.getenv("POSTGRES_HOST", "localhost"),
        "port": int(os.getenv("POSTGRES_PORT", "5432")),
        "dbname": os.getenv("POSTGRES_DB", "fraud_detection"),
        "user": os.getenv("POSTGRES_USER", "postgres"),
        "password": password,
        "sslmode": os.getenv("POSTGRES_SSLMODE", "prefer"),
        "connect_timeout": 10,
    }
