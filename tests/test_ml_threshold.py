"""
Tier boundaries of the decision policy.
"""
import numpy as np
import pytest

from fraud_detection.exceptions import ConfigurationError, PredictionEngineError
from fraud_detection.thresholding import ThresholdEngine

T = 0.2556561085972851


@pytest.mark.parametrize("probability, level, action", [
    (0.0, "LOW", "APPROVE"), (np.nextafter(0.10, 0), "LOW", "APPROVE"),
    (0.10, "MEDIUM", "MONITOR"), (np.nextafter(T, 0), "MEDIUM", "MONITOR"),
    (T, "HIGH", "HOLD_FOR_MANUAL_INVESTIGATION"), (np.nextafter(0.75, 0), "HIGH", "HOLD_FOR_MANUAL_INVESTIGATION"),
    (0.75, "CRITICAL", "DECLINE_IMMEDIATELY"), (1.0, "CRITICAL", "DECLINE_IMMEDIATELY"),
])
def test_boundaries(probability, level, action):
    result = ThresholdEngine(T).evaluate(probability)
    assert (result.risk_level.value, result.action) == (level, action)


def test_invalid_policies_and_probabilities_raise():
    for thresholds in ((0.05,), (0.8,), (0.3, 0.4, 0.5), (0.3, 0.0, 0.5)):
        with pytest.raises(ConfigurationError):
            ThresholdEngine(*thresholds)
    with pytest.raises(PredictionEngineError):
        ThresholdEngine(T).evaluate(float("nan"))
