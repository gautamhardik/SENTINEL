"""
Small building blocks: timestamps, logging, latency, explanations, drift.
"""
import json
import math
from datetime import datetime

import numpy as np
import pytest

from fraud_detection.exceptions import ConfigurationError
from fraud_detection.explainability import ExplainabilityEngine
from fraud_detection.logging import StructuredLogger
from fraud_detection.monitoring.drift_detector import DriftDetector
from fraud_detection.registry import ArtifactLoader
from fraud_detection.telemetry import LatencyProfiler
from fraud_detection.utils import parse_timestamp


@pytest.mark.parametrize("text", ["2026-08-11T12:00:00", "2026-08-11 12:00:00", "2026-08-11T12:00:00Z",
                                  "2026-08-11T14:00:00+02:00", "2026-08-11T12:00"])
def test_timestamps_become_naive_utc(text):
    assert parse_timestamp(text) == datetime(2026, 8, 11, 12)


@pytest.mark.parametrize("value", ["", "now", "2026-08-11", "11/08/2026 12:00", 5, None])
def test_other_timestamps_raise(value):
    with pytest.raises(ValueError):
        parse_timestamp(value)


def test_logger_masks_nested_sensitive_fields(caplog):
    logger = StructuredLogger("masking-test", sensitive_keys=["SSN"])
    with caplog.at_level("INFO", logger="masking-test"):
        logger.info("message", {"ssn": "123-45-6789", "inner": {"customer_ssn": "987"}, "amount": 5})
    context = json.loads(caplog.records[-1].message)["context"]
    assert context == {"ssn": "***MASKED***", "inner": {"customer_ssn": "***MASKED***"}, "amount": 5}


def test_profiler_records_a_stage_that_fails():
    profiler = LatencyProfiler()
    with pytest.raises(ZeroDivisionError), profiler.stage("bad"):
        raise ZeroDivisionError
    assert 0 <= profiler.stage_latencies["bad"] <= profiler.total_latency_ms


def test_shap_values_add_up_to_the_model_score():
    assets = ArtifactLoader().load_assets()
    features = np.random.default_rng(1).lognormal(3, 3, (20, 61))
    engine = ExplainabilityEngine(assets["model"], assets["feature_order"])
    booster = assets["model"].booster_
    expected_value = booster.predict(features, pred_contrib=True)[:, -1]
    np.testing.assert_allclose(engine.shap_matrix(features).sum(1) + expected_value, booster.predict(features, raw_score=True))
    with pytest.raises(ConfigurationError):
        ExplainabilityEngine(object(), [])


def test_drift_detector():
    rng = np.random.default_rng(0)
    reference, same = rng.normal(size=5000), rng.normal(size=5000)
    detector = DriftDetector()
    assert detector.calculate_psi(reference, same) < 0.02
    assert detector.calculate_psi(reference, same + 1) > 0.2
    assert detector.calculate_psi(reference, np.full(500, 99.0)) > 0.2  # outside the reference range
    flags = rng.integers(0, 2, 1000)
    assert detector.calculate_psi(flags, np.ones(1000)) > 0.2
    assert detector.calculate_psi(np.zeros(100), np.zeros(100)) == pytest.approx(0, abs=1e-9)
    assert detector.calculate_psi(np.zeros(100), np.ones(100)) > 0.2
    with pytest.raises(ValueError):
        detector.calculate_psi(reference, [math.nan])
    report = detector.evaluate_feature_drift(
        {"a": reference, "b": reference, "c": reference}, {"a": same + 3, "b": [1.0]}
    )
    assert report["overall_drift_alert"] is True
    assert [report["feature_metrics"][k]["status"] for k in "abc"] == ["HIGH_DRIFT", "INSUFFICIENT_DATA", "MISSING"]
