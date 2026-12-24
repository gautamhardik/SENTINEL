"""
Lag and rolling-window features over the sender's previous amounts.
"""
from typing import Dict

import numpy as np

from fraud_detection.core.contracts import HistoricalContext, RawTransaction
from fraud_detection.feature_engineering.builders.base_builder import BaseFeatureBuilder


class RollingBuilder(BaseFeatureBuilder):
    """Computes lags and rolling statistics. As in training, an incomplete window yields 0."""

    def build(self, transaction: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        paid = transaction.Amount_Paid
        amounts = context.sender.recent_amounts

        def lag(n: int) -> float:
            return float(amounts[-n]) if len(amounts) >= n else 0.0

        last5 = np.asarray(amounts[-5:], dtype=float) if len(amounts) >= 5 else None
        last20 = np.asarray(amounts[-20:], dtype=float) if len(amounts) >= 20 else None
        mean5 = float(last5.mean()) if last5 is not None else 0.0

        return {
            "numeric__lag_amount_1": lag(1),
            "numeric__lag_amount_2": lag(2),
            "numeric__lag_amount_5": lag(5),
            "numeric__rolling_mean_5": mean5,
            "numeric__rolling_mean_20": float(last20.mean()) if last20 is not None else 0.0,
            "numeric__rolling_std_5": float(last5.std(ddof=1)) if last5 is not None else 0.0,
            "numeric__rolling_max_5": float(last5.max()) if last5 is not None else 0.0,
            "numeric__rolling_min_5": float(last5.min()) if last5 is not None else 0.0,
            "numeric__rolling_sum_5": float(last5.sum()) if last5 is not None else 0.0,
            "numeric__rolling_sum_20": float(last20.sum()) if last20 is not None else 0.0,
            "numeric__amount_diff_lag1": paid - lag(1),
            "numeric__amount_diff_rolling5": paid - mean5,
        }
