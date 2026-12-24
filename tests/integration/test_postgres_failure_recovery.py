"""
An unreachable PostgreSQL server must be visible, never replaced by an empty local store.
"""
import pytest

from fraud_detection import EngineFactory, HistoryRepository
from fraud_detection.exceptions import HistoryStoreError


@pytest.fixture
def unreachable(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@127.0.0.1:1/none")
    return HistoryRepository(engine_type="postgresql")


def test_scoring_fails_and_readiness_reports_it(unreachable, make_tx):
    engine = EngineFactory.create(history_repository=unreachable)  # starting up needs no database
    engine.warmup()
    assert unreachable.ping() is False
    with pytest.raises(HistoryStoreError):
        engine.predict(make_tx())
    assert unreachable.db.engine_type == "postgresql"
