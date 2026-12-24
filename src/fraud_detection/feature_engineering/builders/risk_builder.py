"""
Volume-ratio features for the sending bank, payment format and currency.

The feature names (bank_fraud_rate, payment_format_risk, currency_risk) are historical and misleading:
the champion was trained on label-free volume ratios, not on fraud rates. The names are kept because
they are part of the model's feature schema.
"""
from typing import Dict

from fraud_detection.core.contracts import HistoricalContext, RawTransaction
from fraud_detection.exceptions import ConfigurationError
from fraud_detection.feature_engineering.builders.base_builder import BaseFeatureBuilder

EPS = 1e-5


class RiskBuilder(BaseFeatureBuilder):
    """Computes volume ratios and the payment-format frequency encoding."""

    def build(self, transaction: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        population = context.population
        denominator = context.sender.count + EPS

        frequencies = context.reference_priors.get("payment_format_frequency")
        if not frequencies:
            raise ConfigurationError("Reference priors contain no payment_format_frequency table.")
        if transaction.Payment_Format not in frequencies:
            raise ConfigurationError(f"No training frequency recorded for payment format {transaction.Payment_Format!r}.")

        return {
            "numeric__bank_fraud_rate": population.bank_count / denominator,
            "numeric__payment_format_risk": population.format_count / denominator,
            "numeric__currency_risk": population.currency_count / denominator,
            "numeric__payment_format_encoded": float(frequencies[transaction.Payment_Format]),
        }
