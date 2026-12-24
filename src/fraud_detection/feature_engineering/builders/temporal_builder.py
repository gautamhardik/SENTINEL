"""
Calendar and cyclical time features.
"""
import math
from typing import Dict

from fraud_detection.core.contracts import HistoricalContext, RawTransaction
from fraud_detection.feature_engineering.builders.base_builder import BaseFeatureBuilder


class TemporalBuilder(BaseFeatureBuilder):
    """Computes calendar and cyclical features from the transaction time (UTC)."""

    def build(self, transaction: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        moment = transaction.event_time
        hour, weekday, month = moment.hour, moment.isoweekday(), moment.month

        return {
            "numeric__hour": float(hour),
            "numeric__weekday": float(weekday),
            "numeric__month": float(month),
            "numeric__quarter": float((month - 1) // 3 + 1),
            "numeric__weekend_flag": float(weekday >= 6),
            "numeric__business_hours_flag": float(8 <= hour < 18),
            "numeric__night_transaction_flag": float(hour < 6 or hour >= 22),
            "numeric__sin_hour": math.sin(2 * math.pi * hour / 24.0),
            "numeric__cos_hour": math.cos(2 * math.pi * hour / 24.0),
            "numeric__sin_day": math.sin(2 * math.pi * weekday / 7.0),
            "numeric__cos_day": math.cos(2 * math.pi * weekday / 7.0),
        }
