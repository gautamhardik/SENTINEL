"""
Time-since-previous-transaction features for sender and receiver.
"""
from datetime import datetime
from typing import Dict, Optional

from fraud_detection.core.contracts import HistoricalContext, RawTransaction
from fraud_detection.feature_engineering.builders.base_builder import BaseFeatureBuilder

NO_HISTORY_SECONDS = 999999.0
RAPID_WINDOW_SECONDS = 300.0
TRAINING_RESOLUTION = 60


class VelocityBuilder(BaseFeatureBuilder):
    """Computes elapsed-time features relative to the previous transaction of each party."""

    def build(self, transaction: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        sender_delta = _seconds_between(context.sender.nearest_time, transaction.event_time)
        receiver_delta = _seconds_between(context.receiver.nearest_time, transaction.event_time)

        return {
            "numeric__seconds_since_last_tx": sender_delta,
            "numeric__receiver_seconds_since_last_tx": receiver_delta,
            "numeric__rapid_transfer_flag": float(sender_delta <= RAPID_WINDOW_SECONDS),
            "numeric__days_since_last_transaction": sender_delta / 86400.0,
            "numeric__receiver_rapid_flag": float(receiver_delta <= RAPID_WINDOW_SECONDS),
        }


def _seconds_between(other: Optional[datetime], current: datetime) -> float:
    if other is None:
        return NO_HISTORY_SECONDS
    # The training data records whole minutes, so the model only knows gaps of 0, 60, 120, ... seconds. A gap of 10
    # seconds must reach it as 0, or a burst would look like ordinary traffic. The other transaction is later only
    # if this one arrived out of order.
    return float(int(abs((current - other).total_seconds())) // TRAINING_RESOLUTION * TRAINING_RESOLUTION)
