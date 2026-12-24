"""
Transaction, account-history, statistical and network-degree features.

Every formula mirrors feature_engineering/offline.py. Do not change one without the other:
tests/test_feature_parity.py compares them value by value.
"""
import math
from typing import Dict

from fraud_detection.core.contracts import HIGH_VALUE_THRESHOLD, HistoricalContext, RawTransaction
from fraud_detection.feature_engineering.builders.base_builder import BaseFeatureBuilder

EPS = 1e-5


class BehavioralBuilder(BaseFeatureBuilder):
    """Computes transaction, account-history, statistical and network-degree features."""

    def build(self, transaction: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        paid = transaction.Amount_Paid
        received = transaction.Amount_Received
        sender, receiver, population = context.sender, context.receiver, context.population

        avg = sender.total_paid / (sender.count + EPS)
        variance = max(0.0, sender.sum_sq_paid / (sender.count + EPS) - avg ** 2)
        std = math.sqrt(variance)

        pop_mean = population.amount_sum / (population.total_count + EPS)
        pop_var = max(0.0, population.amount_sum_sq / (population.total_count + EPS) - pop_mean ** 2)

        return {
            "numeric__Amount_Paid": paid,
            "numeric__Amount_Received": received,
            "numeric__is_amount_outlier": transaction.is_amount_outlier,
            "numeric__amount_paid": paid,
            "numeric__amount_received": received,
            "numeric__amount_difference": paid - received,
            "numeric__amount_ratio": paid / (received + EPS),
            "numeric__log_amount": math.log(paid + 1.0),
            "numeric__self_transfer_flag": float(transaction.From_Account == transaction.To_Account),
            "numeric__cross_bank_flag": float(transaction.From_Bank != transaction.To_Bank),
            "numeric__high_value_flag": float(paid >= HIGH_VALUE_THRESHOLD),
            "numeric__zero_amount_flag": float(paid == 0.0),
            "numeric__currency_mismatch_flag": float(transaction.Payment_Currency != transaction.Receiving_Currency),
            "numeric__account_transaction_count": float(sender.count),
            "numeric__account_total_paid": sender.total_paid,
            "numeric__account_total_received": receiver.total_received,
            "numeric__account_avg_amount": avg,
            "numeric__account_max_amount": sender.max_paid,
            "numeric__account_min_amount": sender.min_paid,
            "numeric__ratio_to_account_average": paid / (avg + EPS),
            "numeric__ratio_to_account_max": paid / (sender.max_paid + EPS),
            "numeric__account_net_flow": sender.total_paid - receiver.total_received,
            "numeric__amount_zscore": (paid - pop_mean) / (math.sqrt(pop_var) + EPS),
            "numeric__account_variance": variance,
            "numeric__account_std": std,
            "numeric__coefficient_of_variation": std / (avg + EPS),
            "numeric__sender_out_degree": float(sender.count),
            "numeric__receiver_in_degree": float(receiver.count),
            # The training data counted the empty "no previous receiver" slot as one value, hence the + 1.
            "numeric__unique_counterparties": float(sender.unique_receivers + 1),
        }
