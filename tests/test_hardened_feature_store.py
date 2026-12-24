"""
History store: persistence, idempotency, isolation and failure behaviour on DuckDB.
"""
import threading

import duckdb
import pytest

from fraud_detection import HistoryRepository, HistoryWriter
from fraud_detection.core import RawTransaction
from fraud_detection.exceptions import ConfigurationError, DuplicateTransactionError, HistoryStoreError


@pytest.fixture
def raw(make_tx):
    return lambda *args, **kwargs: RawTransaction.from_dict(make_tx(*args, **kwargs))


def test_state_before_a_transaction_excludes_it(repository, raw):
    first, second = raw("T1", Amount_Paid=100.0), raw("T2", Timestamp="2026-08-11T12:02:00", Amount_Paid=300.0)
    states = repository.read_state_and_record([first]) + repository.read_state_and_record([second])
    assert states[0].sender.count == 0 and states[0].population.total_count == 0
    assert states[1].sender.count == 1 and states[1].sender.recent_amounts == [100.0]
    assert states[1].receiver.total_received == 500.0
    assert states[1].population.amount_sum == 100.0


def test_replay_returns_the_original_state_and_stores_nothing(repository, raw):
    txs = [raw(f"T{i}", Timestamp="2026-08-11T12:00:00", Amount_Paid=10.0 * (i + 1)) for i in range(3)]
    original = [repository.read_state_and_record([tx])[0] for tx in txs]
    repository.read_state_and_record([raw("OTHER", From_Account="X", To_Account="Y", Amount_Paid=9e6)])
    for tx, state in zip(txs, original):
        assert repository.read_state_and_record([tx]) == [state]  # including the totals over all transactions
        assert repository.read_state(tx) == state
    assert len(repository.get_account_history(["ACC_A"])) == 3


@pytest.mark.parametrize("change", [
    {"Amount_Paid": 1.0}, {"To_Account": "OTHER"}, {"Timestamp": "2026-08-11T12:00:01"}, {"Payment_Format": "Wire"},
])
def test_reusing_an_id_for_another_transaction_is_refused(repository, raw, change):
    repository.read_state_and_record([raw("T1")])
    with pytest.raises(DuplicateTransactionError):
        repository.read_state_and_record([raw("T1", **change)])
    with pytest.raises(DuplicateTransactionError):
        HistoryWriter(repository).persist_transaction(raw("T1", **change))


def test_a_backdated_transaction_still_sees_what_was_recorded_before_it(repository, raw):
    first = raw("T1", Timestamp="2026-08-12T12:00:00")
    repository.read_state_and_record([first])
    state = repository.read_state_and_record([raw("T2", Timestamp="2026-08-11T12:00:00")])[0]
    assert state.sender.count == state.receiver.count == state.later_sender_transactions == 1
    assert state.sender.nearest_time == state.receiver.nearest_time == first.event_time


def test_descending_timestamps_do_not_hide_a_burst(repository, raw):
    """Same accounts and amounts, one minute apart, once in time order and once in reverse."""
    def burst(name, minutes):
        return [
            repository.read_state_and_record([raw(
                f"{name}{i}", From_Account=name, To_Account=f"{name}-R", Timestamp=f"2026-08-11T12:{minute:02d}:00",
            )])[0]
            for i, minute in enumerate(minutes)
        ]

    forward, backward = burst("F", range(10)), burst("B", range(9, -1, -1))
    for a, b in zip(forward, backward):
        assert (a.sender.count, a.sender.recent_amounts) == (b.sender.count, b.sender.recent_amounts)
        assert (a.receiver.count, a.receiver.total_received) == (b.receiver.count, b.receiver.total_received)


def test_a_duckdb_file_of_an_older_version_is_refused_and_unchanged(tmp_path, raw):
    path = tmp_path / "old.duckdb"
    with duckdb.connect(str(path)) as old:
        old.execute("CREATE TABLE transaction_history (transaction_key VARCHAR PRIMARY KEY, timestamp TIMESTAMP)")
        old.execute("INSERT INTO transaction_history VALUES ('OLD', '2026-08-01')")
    repository = HistoryRepository(duckdb_path=path, engine_type="duckdb")
    for _ in range(2):  # the first failure must not mark the file as upgraded
        with pytest.raises(HistoryStoreError, match="older version"):
            repository.read_state_and_record([raw("T1")])
    repository.close()
    with duckdb.connect(str(path)) as old:
        assert old.execute("SELECT transaction_key FROM transaction_history").fetchall() == [("OLD",)]


def test_history_survives_a_restart(tmp_path, raw):
    path = tmp_path / "new" / "folder" / "h.duckdb"
    first = HistoryRepository(duckdb_path=path, engine_type="duckdb")
    first.add_transactions([raw("T1")])
    first.close()
    second = HistoryRepository(duckdb_path=path, engine_type="duckdb")
    state = second.read_state(raw("T2", Timestamp="2026-08-11T13:00:00"))
    second.close()
    assert state.sender.count == 1 and state.population.format_count == 1


def test_parallel_requests_of_one_account_see_each_other(repository, raw):
    """Every request must see a different number of earlier transactions, or velocity checks could be raced."""
    counts, errors = [], []

    def work(i):
        try:
            counts.append(repository.read_state_and_record([raw(f"P{i}")])[0].sender.count)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(counts) == list(range(12))


def test_unusable_store_is_an_error_not_an_empty_history(tmp_path, raw):
    not_a_database = tmp_path / "h.duckdb"
    not_a_database.write_text("this is not a database file" * 200)
    repository = HistoryRepository(duckdb_path=not_a_database, engine_type="duckdb")
    assert repository.ping() is False
    with pytest.raises(HistoryStoreError):
        repository.read_state_and_record([raw("T1")])


def test_configuration_errors(monkeypatch):
    with pytest.raises(ConfigurationError):
        HistoryRepository(engine_type="sqlite")
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ConfigurationError, match="POSTGRES_PASSWORD"):
        HistoryRepository(engine_type="postgresql").ping()


@pytest.mark.parametrize("amount, expected", [(9999.99, 0.0), (10000.0, 0.0), (10000.01, 1.0)])
def test_outlier_flag_is_always_derived(make_tx, amount, expected):
    tx = RawTransaction.from_dict({**make_tx(Amount_Paid=amount), "is_amount_outlier": 1.0 - expected})
    assert tx.is_amount_outlier == expected
