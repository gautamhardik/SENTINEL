"""
Preprocessor: orders features, checks them, and applies the fitted transformer if the model has one.
"""
from typing import Any, List

import numpy as np
import pandas as pd

from fraud_detection.exceptions import PredictionEngineError, SchemaMismatchError


class ProductionPreprocessor:
    """Turns a feature DataFrame into the exact matrix the model expects."""

    def __init__(self, preprocessor_binary: Any, feature_order: List[str]):
        self.pipeline = preprocessor_binary
        self.feature_order = list(feature_order)
        self._input_names = list(getattr(preprocessor_binary, "feature_names_in_", self.feature_order))

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        missing = [name for name in self._input_names if name not in df.columns]
        if missing:
            raise SchemaMismatchError(f"Missing {len(missing)} model features, for example {missing[:4]}")

        selected = df[self._input_names]
        try:
            matrix = self.pipeline.transform(selected) if hasattr(self.pipeline, "transform") else selected
            matrix = np.asarray(matrix.toarray() if hasattr(matrix, "toarray") else matrix, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise PredictionEngineError(f"Preprocessing failed: {exc}") from exc

        if matrix.shape[1] != len(self.feature_order):
            raise SchemaMismatchError(f"Got {matrix.shape[1]} features, the model expects {len(self.feature_order)}")
        if not np.all(np.isfinite(matrix)):
            bad = [name for name, ok in zip(self.feature_order, np.isfinite(matrix).all(axis=0)) if not ok]
            raise PredictionEngineError(f"Features contain non-finite values: {bad[:4]}")
        return matrix
