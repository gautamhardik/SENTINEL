"""
Star schema loading and validation on DuckDB, and on PostgreSQL if TEST_DATABASE_URL is set.
"""
import os
from datetime import datetime

import polars as pl
import pytest

from src.analytics.executor import AnalyticsExecutor
from src.data.repository import WarehouseRepository
from src.warehouse.database import SQL_DIR, WarehouseConnection
from src.warehouse.etl_engine import WarehouseETLEngine
from src.warehouse.exceptions import ConnectionError, ETLError
from src.warehouse.logger import SQLRunner
from src.warehouse.validator import WarehouseAudit, WarehouseValidator

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture(params=[
    "duckdb",
    pytest.param("postgresql", marks=pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set")),
])
def warehouse(request, tmp_path, monkeypatch):
    if request.param == "postgresql":
        monkeypatch.setenv("WAREHOUSE_DATABASE_URL", TEST_DATABASE_URL)
    conn = WarehouseConnection(request.param, tmp_path / "wh.duckdb")
    if request.param == "postgresql":
        with conn.connect().cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS wh_test CASCADE; CREATE SCHEMA wh_test; SET search_path TO wh_test")
        conn.connect().commit()
    runner = SQLRunner(conn)
    for name in ("01_schema.sql", "02_views.sql", "05_reporting_views.sql"):
        runner.execute_file(SQL_DIR / name)
    yield conn
    if request.param == "postgresql":
        conn.connect().rollback()
        with conn.connect().cursor() as cur:
            cur.execute("DROP SCHEMA wh_test CASCADE")
        conn.connect().commit()
    conn.close()


def frame(*rows):
    return pl.DataFrame([
        {
            "TransactionID": tx, "Timestamp": when, "From_Bank": 1, "From_Account": sender, "To_Bank": 2,
            "To_Account": receiver, "Payment_Currency": "US Dollar", "Receiving_Currency": currency,
            "Payment_Format": "Wire", "Amount_Paid": amount, "Amount_Received": amount, "Is_Laundering": fraud,
        }
        for tx, when, sender, receiver, currency, amount, fraud in rows
    ])


FIRST = frame(
    ("T1", datetime(2026, 12, 31, 23, 59, 58), "A", "B", "Euro", 100.0, 0),
    ("T2", datetime(2026, 12, 31, 23, 59, 59), "B", "C", "US Dollar", 300.0, 1),
)
SECOND = frame(
    ("T2", datetime(2026, 12, 31, 23, 59, 59), "B", "C", "US Dollar", 300.0, 1),
    ("T3", datetime(2027, 1, 1, 0, 0), "D", "A", "Australian Dollar", 50.0, 0),
)


def load(conn, df):
    engine = WarehouseETLEngine(conn)
    return engine.load_dimensions(df)[0], engine.load_fact(df)[0]


def test_incremental_loads_keep_keys_and_values(warehouse, monkeypatch):
    dimensions, facts = load(warehouse, FIRST)
    assert dimensions == {"dim_time": 1, "dim_bank": 2, "dim_account": 3, "dim_currency": 2, "dim_payment_format": 1}
    assert facts == {"total_extracted": 2, "total_inserted": 2}
    dimensions, facts = load(warehouse, SECOND)
    assert dimensions == {"dim_time": 1, "dim_bank": 0, "dim_account": 1, "dim_currency": 1, "dim_payment_format": 0}
    assert facts == {"total_extracted": 2, "total_inserted": 1}

    keys = warehouse.fetch("SELECT time_key FROM dim_time ORDER BY 1")[1]
    assert [k[0] for k in keys] == [202612312359, 202701010000]

    results, _ = WarehouseValidator(warehouse).validate_warehouse()
    assert results["validation_status"] == "PASSED" and results["total_fraud_events"] == 1

    with monkeypatch.context() as patch:
        patch.setattr(warehouse, "close", lambda: None)  # the repository closes it; the fixture still needs it
        loaded = WarehouseRepository(warehouse).load_transactions()
    assert loaded.select("transaction_id", "From_Account", "To_Account", "Receiving_Currency").rows() == [
        ("T1", "A", "B", "Euro"), ("T2", "B", "C", "US Dollar"), ("T3", "D", "A", "Australian Dollar")]


def test_facts_without_dimensions_are_refused(warehouse):
    with pytest.raises(ETLError, match="missing from dim_bank"):
        WarehouseETLEngine(warehouse).load_fact(FIRST)


def test_empty_warehouse_fails_validation(warehouse):
    assert WarehouseValidator(warehouse).validate_warehouse()[0]["validation_status"] == "FAILED"


def test_audit_log(warehouse):
    audit = WarehouseAudit(warehouse)
    for _ in range(2):
        audit.log_pipeline_run("test", "PASSED", 2, 2, 0.1)
    assert warehouse.fetch("SELECT log_id, status FROM etl_pipeline_log ORDER BY 1")[1] == [(1, "PASSED"), (2, "PASSED")]


def test_views_and_every_analytics_query_run(warehouse):
    load(warehouse, FIRST)
    views = warehouse.fetch(
        "SELECT DISTINCT table_name FROM information_schema.tables "
        "WHERE table_type = 'VIEW' AND table_name LIKE 'vw%'"
    )[1]
    assert len(views) >= 10
    for (name,) in views:
        warehouse.fetch(f"SELECT * FROM {name}")
    results = AnalyticsExecutor(warehouse).execute_script(SQL_DIR / "04_business_analytics.sql")
    errors = [(r["statement_index"], r["dataframe"]["error"][0]) for r in results if "error" in r["dataframe"].columns]
    assert len(results) >= 40 and errors == []
    totals = results[0]["dataframe"].row(0, named=True)
    assert float(totals["fraud_loss_pct"]) == 75.0


def test_weekly_summary_groups_by_week(warehouse):
    load(warehouse, frame(
        ("M1", datetime(2026, 12, 28, 0, 0), "A", "B", "Euro", 1.0, 0),  # Monday
        ("S1", datetime(2027, 1, 3, 23, 59), "A", "B", "Euro", 1.0, 1),  # Sunday of the same week, next year
        ("M2", datetime(2027, 1, 4, 0, 0), "A", "B", "Euro", 1.0, 0),
    ))
    rows = warehouse.fetch("SELECT week_start, total_transactions FROM vw_weekly_fraud_summary ORDER BY 1")[1]
    assert [(str(week), count) for week, count in rows] == [("2026-12-28", 2), ("2027-01-04", 1)]


def test_a_failed_statement_does_not_break_the_following_ones(warehouse, tmp_path):
    script = tmp_path / "script.sql"
    script.write_text(
        "CREATE TABLE kept AS SELECT 7 AS n; SELECT * FROM no_such_table; SELECT 42 AS answer; SELECT n FROM kept;"
    )
    created, failed, after, kept = AnalyticsExecutor(warehouse).execute_script(script)
    assert "error" not in created["dataframe"].columns and "error" in failed["dataframe"].columns
    assert after["dataframe"]["answer"].to_list() == [42]
    assert kept["dataframe"]["n"].to_list() == [7]


def test_unreachable_postgres_is_an_error(monkeypatch):
    monkeypatch.setenv("WAREHOUSE_DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
    connection = WarehouseConnection("postgresql")
    assert connection.test_connection() is False
    assert connection.engine_type == "postgresql"
    with pytest.raises(ConnectionError):
        connection.connect()
