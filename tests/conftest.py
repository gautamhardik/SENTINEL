"""
Shared fixtures. Tests never touch the repository's own data directory or a configured database.
"""
import os
import tempfile

os.environ["DB_ENGINE_TYPE"] = "duckdb"
os.environ.setdefault("OMP_NUM_THREADS", "2")  # small models; more threads only fight over the CPU
_folder = tempfile.mkdtemp(prefix="sentinel-tests-")
os.environ["DUCKDB_PATH"] = os.path.join(_folder, "online_store.duckdb")
os.environ["WAREHOUSE_DUCKDB_PATH"] = os.path.join(_folder, "warehouse.duckdb")
os.environ["WAREHOUSE_ENGINE_TYPE"] = "duckdb"
for _name in ("DATABASE_URL", "ENVIRONMENT", "SENTINEL_API_KEY", "ALLOW_UNAUTHENTICATED", "CORS_ORIGINS"):
    os.environ.pop(_name, None)

import pytest  # noqa: E402

from fraud_detection import EngineFactory, HistoryRepository  # noqa: E402


@pytest.fixture
def repository():
    repo = HistoryRepository(duckdb_path=":memory:", engine_type="duckdb")
    yield repo
    repo.close()


@pytest.fixture
def engine(repository):
    return EngineFactory.create(history_repository=repository)


@pytest.fixture
def make_tx():
    """Builds a valid raw transaction; keyword arguments replace individual fields."""
    def build(transaction_id="TX-1", **overrides):
        tx = {
            "transaction_id": transaction_id, "Timestamp": "2026-08-11T12:00:00",
            "From_Account": "ACC_A", "To_Account": "ACC_B", "From_Bank": "10", "To_Bank": "20",
            "Amount_Paid": 500.0, "Amount_Received": 500.0, "Payment_Format": "ACH",
            "Payment_Currency": "USD", "Receiving_Currency": "USD",
        }
        unknown = set(overrides) - set(tx)
        assert not unknown, f"Unknown fields: {unknown}"
        return {**tx, **overrides}
    return build
