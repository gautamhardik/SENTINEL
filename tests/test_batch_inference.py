"""
Batch scoring must equal scoring the same transactions one by one.
"""
import pytest

from fraud_detection import EngineFactory, HistoryRepository


@pytest.fixture
def second_engine():
    repository = HistoryRepository(duckdb_path=":memory:", engine_type="duckdb")
    yield EngineFactory.create(history_repository=repository)
    repository.close()


def test_burst_in_one_batch_is_not_hidden(engine, second_engine, make_tx):
    burst = [make_tx(f"B{i}", Timestamp=f"2026-08-11T12:00:{i:02d}", To_Account=f"R{i}") for i in range(8)]
    one_by_one = [engine.predict(tx).raw_probability for tx in burst]
    batch = second_engine.predict_batch(burst, include_explanations=False)
    assert [s.raw_probability for s in batch] == pytest.approx(one_by_one)


def test_items_are_processed_in_time_order_and_returned_in_input_order(engine, second_engine, make_tx):
    items = [make_tx(f"B{i}", Timestamp=f"2026-08-11T12:0{i}:00", Amount_Paid=100.0 * (i + 1)) for i in range(5)]
    forward = {i: s.raw_probability for i, s in enumerate(engine.predict_batch(items))}
    backward = second_engine.predict_batch(items[::-1])
    assert [s.raw_probability for s in backward] == pytest.approx([forward[i] for i in range(4, -1, -1)])
