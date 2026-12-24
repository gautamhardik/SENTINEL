"""
Calibration must be the mapping that was fitted, never a silent pass-through.
"""
import numpy as np
import pandas as pd
import pytest
from sklearn.isotonic import IsotonicRegression

from fraud_detection.calibration import CalibrationEngine
from fraud_detection.exceptions import CalibrationError
from fraud_detection.registry import ArtifactLoader


@pytest.fixture(scope="module")
def assets():
    return ArtifactLoader().load_assets()


def test_champion_scores_equal_the_fitted_calibrator(assets):
    """The fitted isotonic regression, applied to the raw scores, is the reference."""
    order = assets["feature_order"]
    features = pd.DataFrame(np.random.default_rng(0).lognormal(3, 4, (300, len(order))), columns=order)
    raw = assets["model"].predict_proba(features)[:, 1]
    calibrated = CalibrationEngine(assets["calibrator"]).calibrate(raw)
    expected = assets["calibrator"].predict(raw)
    np.testing.assert_allclose(calibrated, expected, atol=1e-12)
    assert not np.allclose(calibrated, raw)


def test_plain_isotonic_regression_is_supported():
    fitted = IsotonicRegression(out_of_bounds="clip").fit([0.0, 0.5, 1.0], [0.0, 0.1, 1.0])
    np.testing.assert_allclose(CalibrationEngine(fitted).calibrate(np.array([0.25, 0.5])), [0.05, 0.1])


def test_bad_calibrators_and_scores_raise():
    with pytest.raises(CalibrationError):
        CalibrationEngine(object())
    with pytest.raises(CalibrationError):
        CalibrationEngine(IsotonicRegression())
    with pytest.raises(CalibrationError, match="not fitted on probabilities"):
        CalibrationEngine(IsotonicRegression().fit([-3, 2], [0, 1]))
    engine = CalibrationEngine(IsotonicRegression().fit([0, 1], [0, 1]))
    for scores in (np.array([np.nan]), np.zeros((2, 2))):
        with pytest.raises(CalibrationError):
            engine.calibrate(scores)
