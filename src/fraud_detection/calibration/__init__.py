"""
Calibration engine: maps raw model scores to calibrated probabilities.
"""
from typing import Any, Callable, List

import numpy as np

from fraud_detection.core import BaseCalibrator
from fraud_detection.exceptions import CalibrationError


class CalibrationEngine(BaseCalibrator):
    """
    Applies a fitted calibrator to raw scores.

    Accepts a fitted IsotonicRegression, or a fitted CalibratedClassifierCV, from which the score-to-probability
    mapping is taken. CalibratedClassifierCV.predict_proba itself expects the feature matrix, not scores.
    """

    def __init__(self, calibrator_binary: Any):
        self.calibrator = calibrator_binary
        self._mappings = self._extract_mappings(calibrator_binary)

    @staticmethod
    def _extract_mappings(calibrator: Any) -> List[Callable[[np.ndarray], np.ndarray]]:
        if hasattr(calibrator, "calibrated_classifiers_"):
            mappings = []
            for fold in calibrator.calibrated_classifiers_:
                if len(fold.calibrators) != 1:
                    raise CalibrationError("Only binary classifiers are supported.")
                mappings.append(CalibrationEngine._checked(fold.calibrators[0]))
            if mappings:
                return mappings
        elif hasattr(calibrator, "X_thresholds_") and hasattr(calibrator, "predict"):
            return [CalibrationEngine._checked(calibrator)]
        raise CalibrationError(f"Unsupported or unfitted calibrator: {type(calibrator).__name__}")

    @staticmethod
    def _checked(mapping: Any) -> Callable[[np.ndarray], np.ndarray]:
        """
        Refuses a mapping that was fitted on log-odds instead of probabilities.

        LightGBM 4.7 added decision_function, which scikit-learn prefers when it fits or applies a calibrator.
        """
        low, high = getattr(mapping, "X_min_", 0.0), getattr(mapping, "X_max_", 1.0)
        if low < 0.0 or high > 1.0:
            raise CalibrationError(f"The calibrator was not fitted on probabilities (input range {low} to {high}).")
        return mapping.predict

    def calibrate(self, raw_probs: np.ndarray) -> np.ndarray:
        scores = np.asarray(raw_probs, dtype=float)
        if scores.ndim != 1:
            raise CalibrationError(f"Expected a one-dimensional score array, got shape {scores.shape}")
        if not np.all(np.isfinite(scores)):
            raise CalibrationError("Raw scores contain non-finite values.")
        try:
            calibrated = np.mean([mapping(scores) for mapping in self._mappings], axis=0)
        except Exception as exc:
            raise CalibrationError(f"Calibration failed: {exc}") from exc
        return np.clip(calibrated, 0.0, 1.0)
