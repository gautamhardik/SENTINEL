"""
Offline (training) and online (serving) features must be equal, value by value.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from fraud_detection.core import RawTransaction
from fraud_detection.feature_engineering.offline import compute_offline_features
from fraud_detection.feature_service import OnlineFeatureService
from fraud_detection.retrieval import ContextService

FEATURE_ORDER = json.loads(
    (Path(__file__).resolve().parents[1] / "models" / "champion" / "feature_order_v1.json").read_text()
)
FREQUENCY = {"ACH": 300, "Wire": 70, "Cheque": 760}


@pytest.fixture(scope="module")
def stream():
    """90 transactions over few accounts, with same-minute ties, self transfers and more than 20 per sender."""
    rng = np.random.default_rng(7)
    start = datetime(2026, 9, 28, 21, 0)  # crosses a weekend, a month and a quarter boundary
    minutes = np.sort(np.concatenate([rng.integers(0, 12000, 60), rng.integers(5000, 5030, 30)]))
    return [
        {
            "transaction_id": f"T{i}", "Timestamp": start + timedelta(minutes=int(m)),
            "From_Account": f"A{rng.integers(0, 3)}", "To_Account": f"A{rng.integers(0, 6)}",
            "From_Bank": str(rng.integers(1, 4)), "To_Bank": str(rng.integers(1, 4)),
            "Amount_Paid": round(float(rng.lognormal(7, 2)), 2),
            "Amount_Received": round(float(rng.lognormal(7, 2)), 2),
            "Payment_Format": str(rng.choice(list(FREQUENCY))),
            "Payment_Currency": str(rng.choice(["USD", "EUR"])),
            "Receiving_Currency": str(rng.choice(["USD", "EUR"])),
        }
        for i, m in enumerate(minutes)
    ]


@pytest.fixture(scope="module")
def offline(stream):
    return compute_offline_features(pl.DataFrame(stream), FREQUENCY, FEATURE_ORDER).select(FEATURE_ORDER).to_numpy()


@pytest.fixture
def service(repository):
    return OnlineFeatureService(ContextService(repository, {"payment_format_frequency": FREQUENCY}), FEATURE_ORDER)


def assert_same(online, expected):
    for i, name in enumerate(FEATURE_ORDER):
        # The variance of large amounts loses digits to cancellation, so compare it on the scale of the inputs.
        tolerance = 1e-4 if name.endswith(("variance", "_std", "variation", "zscore")) else 1e-9
        np.testing.assert_allclose(online[:, i], expected[:, i], rtol=tolerance, atol=1e-6, err_msg=name)


def test_one_request_per_transaction_matches_training(stream, offline, service):
    rows = [service.record_and_build([RawTransaction.from_dict(tx)]).features.to_numpy()[0] for tx in stream]
    assert_same(np.vstack(rows), offline)


def test_one_batch_matches_training(stream, offline, service):
    """Items of a batch must see the earlier items of the same batch."""
    batch = service.record_and_build([RawTransaction.from_dict(tx) for tx in stream])
    assert_same(batch.features.to_numpy(), offline)


def test_stream_exercises_every_feature_group(offline):
    varying = {name for i, name in enumerate(FEATURE_ORDER) if np.ptp(offline[:, i]) > 0}
    constant = set(FEATURE_ORDER) - varying
    assert constant <= {"numeric__zero_amount_flag"}, constant


def test_history_features_do_not_depend_on_the_future(stream, offline):
    """Dropping later rows must not change any earlier row."""
    half = compute_offline_features(pl.DataFrame(stream[:45]), FREQUENCY, FEATURE_ORDER)
    np.testing.assert_allclose(half.select(FEATURE_ORDER).to_numpy(), offline[:45], rtol=1e-12)


def test_gaps_between_payments_use_the_resolution_of_the_training_data(service):
    """Two payments 10 seconds apart fall into the same minute there, and the model has never seen a gap of 10."""
    moment = datetime(2026, 1, 5, 12, 0, 0)

    def pay(number: int, after: float) -> RawTransaction:
        return RawTransaction(
            transaction_id=f"GAP{number}", event_time=moment + timedelta(seconds=after), From_Account="GAP_A",
            To_Account=f"GAP_B{number}", From_Bank="1", To_Bank="2", Amount_Paid=10.0, Amount_Received=10.0,
            Payment_Format="ACH", Payment_Currency="USD", Receiving_Currency="USD")

    gaps = [float(service.record_and_build([pay(i, after)]).features["numeric__seconds_since_last_tx"].iloc[0])
            for i, after in enumerate((0, 10, 71, 200))]
    assert gaps == [999999.0, 0.0, 60.0, 120.0]
