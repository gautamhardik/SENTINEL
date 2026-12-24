"""
History store on a real PostgreSQL server. Runs only if TEST_DATABASE_URL points to a disposable database.
"""
import os
import threading
import time
import uuid

import psycopg2
import pytest

from fraud_detection import EngineFactory, HistoryRepository
from fraud_detection.core import RawTransaction
from fraud_detection.exceptions import DuplicateTransactionError
from fraud_detection.history import repository as repository_module
from fraud_detection.history.database import SCHEMA_VERSION

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def database(monkeypatch):
    """A fresh schema per test."""
    schema = f"hist_{uuid.uuid4().hex[:10]}"
    admin = psycopg2.connect(URL)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f"CREATE SCHEMA {schema}")
    monkeypatch.setenv("DATABASE_URL", f"{URL}?options=-csearch_path%3D{schema}")
    yield admin, schema
    with admin.cursor() as cur:
        cur.execute(f"DROP SCHEMA {schema} CASCADE")
    admin.close()


@pytest.fixture
def pg(database):
    repository = HistoryRepository(engine_type="postgresql")
    yield repository
    repository.close()


@pytest.fixture
def raw(make_tx):
    return lambda *args, **kwargs: RawTransaction.from_dict(make_tx(*args, **kwargs))


def run_threads(count, target):
    errors = []

    def guarded(i):
        try:
            target(i)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=guarded, args=(i,)) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_same_results_as_duckdb(pg, repository, raw):
    txs = [
        raw(f"T{i}", Timestamp=f"2026-08-11T12:{i:02d}:00", From_Account=f"A{i % 2}", Amount_Paid=10.5 * (i + 1))
        for i in range(25)
    ]
    assert pg.read_state_and_record(txs) == repository.read_state_and_record(txs)
    assert pg.read_state_and_record([txs[3]]) == repository.read_state_and_record([txs[3]])


def test_two_processes_cannot_race_one_account(database, pg, raw):
    """Two repositories have separate pools, like two API processes."""
    other, counts = HistoryRepository(engine_type="postgresql"), []
    run_threads(30, lambda i: counts.append(
        (pg if i % 2 else other).read_state_and_record([raw(f"R{i}")])[0].sender.count))
    other.close()
    assert sorted(counts) == list(range(30))


def test_many_senders_cannot_race_one_receiver(database, pg, raw):
    other, counts = HistoryRepository(engine_type="postgresql"), []
    run_threads(30, lambda i: counts.append(
        (pg if i % 2 else other).read_state_and_record([raw(f"R{i}", From_Account=f"S{i}")])[0].receiver.count))
    other.close()
    assert sorted(counts) == list(range(30))


def test_a_scoring_request_does_not_wait_for_an_unrelated_open_batch(database, pg, raw):
    """The totals over all transactions are one shared row; it must not be held while a batch is being scored."""
    other = HistoryRepository(engine_type="postgresql")
    inside, finish, insert = threading.Event(), threading.Event(), other._insert

    def slow_insert(*args):
        done = insert(*args)
        inside.set()
        assert finish.wait(30)
        return done

    other._insert = slow_insert
    batch = threading.Thread(target=other.read_state_and_record, args=([raw("SLOW", From_Account="X", To_Account="Y")],))
    batch.start()
    try:
        assert inside.wait(30)
        started = time.perf_counter()
        pg.read_state_and_record([raw("FAST")])
        assert time.perf_counter() - started < 5  # lock_timeout is 10 s
    finally:
        finish.set()
        batch.join()
    other.close()
    assert pg.read_state(raw("NEXT")).population.total_count == 2


def test_a_stricter_default_isolation_level_changes_nothing(database, raw, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["DATABASE_URL"] + "%20-cdefault_transaction_isolation%3Dserializable")
    repository, counts = HistoryRepository(engine_type="postgresql"), []
    run_threads(15, lambda i: counts.append(repository.read_state_and_record([raw(f"I{i}")])[0].sender.count))
    repository.close()
    assert sorted(counts) == list(range(15))


def test_connections_are_reused(database, pg, raw):
    backends, session_of = set(), pg.db.transaction

    def work(i):
        for n in range(5):
            pg.read_state_and_record([raw(f"C{i}-{n}", From_Account=f"S{i}", To_Account=f"R{i}")])
            with session_of() as session:
                session.execute("SELECT pg_backend_pid()")
                backends.add(session.fetchone()[0])

    run_threads(8, work)
    assert len(backends) <= pg.db._pool.maxconn


def test_overlapping_batches_do_not_deadlock(pg, raw, monkeypatch):
    # The batches queue for the same accounts. PostgreSQL reports a deadlock by itself after one second,
    # so a longer wait only keeps a slow computer from failing the test.
    monkeypatch.setattr(repository_module, "LOCK_TIMEOUT", "90s")
    monkeypatch.setattr(repository_module, "STATEMENT_TIMEOUT", "120s")

    def batch(worker):
        accounts = range(6) if worker % 2 else range(5, -1, -1)
        pg.read_state_and_record([
            raw(f"W{worker}-{a}", From_Account=f"A{a}", To_Account=f"A{5 - a}", From_Bank=str(a)) for a in accounts
        ])
    run_threads(12, batch)
    assert len(pg.get_account_history([f"A{a}" for a in range(6)])) == 72


def test_failed_batch_is_rolled_back_and_the_pool_stays_usable(pg, raw):
    pg.add_transactions([raw("T1")])
    for _ in range(15):  # more often than there are pooled connections
        with pytest.raises(DuplicateTransactionError):
            pg.read_state_and_record([raw("NEW"), raw("T1", Amount_Paid=1.0)])
    assert list(pg.get_account_history(["ACC_A"])["transaction_key"]) == ["T1"]


def test_dropped_connections_are_replaced(database, pg, raw):
    pg.add_transactions([raw("T1")])
    admin, _ = database
    assert pg.db._pool._pool
    for connection in list(pg.db._pool._pool):
        with admin.cursor() as cur:
            cur.execute("SELECT pg_terminate_backend(%s)", (connection.info.backend_pid,))
    assert pg.add_transactions([raw("T2")]) == 1


def test_upgrade_from_schema_version_1_keeps_history(database, raw):
    admin, schema = database
    with admin.cursor() as cur:
        cur.execute(f"""
            SET search_path TO {schema};
            CREATE TABLE schema_version (version INT PRIMARY KEY, description VARCHAR(255) NOT NULL,
                                         applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO schema_version VALUES (1, 'old');
            CREATE TABLE transaction_history (
                transaction_key VARCHAR(100) PRIMARY KEY, timestamp TIMESTAMP NOT NULL,
                from_account VARCHAR(100) NOT NULL, to_account VARCHAR(100) NOT NULL, from_bank VARCHAR(100) NOT NULL,
                to_bank VARCHAR(100) NOT NULL, amount_paid DOUBLE PRECISION NOT NULL,
                amount_received DOUBLE PRECISION NOT NULL, payment_format VARCHAR(50) NOT NULL,
                payment_currency VARCHAR(10) NOT NULL, receiving_currency VARCHAR(10) NOT NULL,
                is_laundering INT DEFAULT 0 NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO transaction_history VALUES
                ('OLD', '2026-08-01 10:00', 'ACC_A', 'ACC_B', '10', '20', 40, 40, 'ACH Outbound', 'USD', 'USD', 0);
        """)
    repository = HistoryRepository(engine_type="postgresql")
    state = repository.read_state_and_record([raw("NEW")])[0]
    assert state.sender.count == 1 and state.population.format_count == 1
    old = raw("OLD", Timestamp="2026-08-01T10:00:00", Amount_Paid=40.0, Amount_Received=40.0)
    assert repository.read_state_and_record([old])[0].sender.count == 0  # a replay of an entry without stored totals
    with admin.cursor() as cur:
        cur.execute(f"SELECT MAX(version) FROM {schema}.schema_version")
        assert cur.fetchone()[0] == SCHEMA_VERSION
    repository.close()


def test_engine_scores_on_postgres(pg, make_tx):
    session = EngineFactory.create(history_repository=pg).predict(make_tx())
    assert 0 <= session.calibrated_probability <= 1
