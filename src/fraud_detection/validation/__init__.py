"""
Schema checks on raw or engineered input frames.
"""
from typing import List, Optional

import pandas as pd

from fraud_detection.core import BaseValidator, ValidationResult


class FeatureValidator(BaseValidator):
    """Checks that a frame has every required column and no missing values. Never modifies its input."""

    def __init__(self, raw_features: List[str], feature_order: Optional[List[str]] = None):
        self.raw_features = list(raw_features)
        self.feature_order = list(feature_order or [])

    def is_engineered(self, df: pd.DataFrame) -> bool:
        """True if the frame already contains model features rather than raw transaction fields."""
        return any(name in df.columns for name in self.feature_order)

    def validate(self, df: pd.DataFrame) -> ValidationResult:
        if not isinstance(df, pd.DataFrame) or df.empty:
            return ValidationResult(is_valid=False, errors=["Input must be a non-empty DataFrame."])

        required = self.feature_order if self.is_engineered(df) else self.raw_features
        errors, warnings = [], []

        missing = [name for name in required if name not in df.columns]
        if len(missing) == 1:
            errors.append(f"Missing required feature column: '{missing[0]}'.")
        elif missing:
            errors.append(f"Missing {len(missing)} required feature columns: {missing[:4]}.")

        present = [name for name in required if name in df.columns]
        with_nulls = [name for name in present if df[name].isnull().any()]
        if with_nulls:
            errors.append(f"Missing values in columns: {with_nulls[:4]}.")

        extra = [name for name in df.columns if name not in set(required)]
        if extra:
            warnings.append(f"Ignored {len(extra)} unknown columns, for example {extra[:3]}.")

        return ValidationResult(not errors, errors, warnings, passed_count=len(present) - len(with_nulls))
