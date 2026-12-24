"""
Threshold engine: maps calibrated probabilities to risk tiers and actions.
"""
import math

from fraud_detection.core import BaseThresholdEngine, RiskLevel, RiskResult
from fraud_detection.exceptions import ConfigurationError, PredictionEngineError

MONITORING_THRESHOLD = 0.10
CRITICAL_THRESHOLD = 0.75


class ThresholdEngine(BaseThresholdEngine):
    """Single source of truth for the four-tier decision policy."""

    def __init__(
        self, optimal_threshold: float, monitoring_threshold: float = MONITORING_THRESHOLD,
        critical_threshold: float = CRITICAL_THRESHOLD,
    ):
        if not 0 < monitoring_threshold < optimal_threshold < critical_threshold <= 1:
            raise ConfigurationError(
                "Thresholds must satisfy 0 < monitoring < decision < critical <= 1, got "
                f"{monitoring_threshold}, {optimal_threshold}, {critical_threshold}"
            )
        self.optimal_threshold = optimal_threshold
        self.monitoring_threshold = monitoring_threshold
        self.critical_threshold = critical_threshold

    def evaluate(self, calibrated_prob: float) -> RiskResult:
        prob = float(calibrated_prob)
        if not math.isfinite(prob):
            raise PredictionEngineError("Cannot assign a risk tier to a non-finite probability.")

        if prob >= self.critical_threshold:
            risk, decision, action = RiskLevel.CRITICAL, "FLAGGED_CRITICAL_FRAUD", "DECLINE_IMMEDIATELY"
            reason = f"Probability {prob:.1%} is at or above the critical boundary {self.critical_threshold:.0%}."
        elif prob >= self.optimal_threshold:
            risk, decision, action = RiskLevel.HIGH, "FLAGGED_FRAUD", "HOLD_FOR_MANUAL_INVESTIGATION"
            reason = f"Probability {prob:.1%} is at or above the decision threshold {self.optimal_threshold:.1%}."
        elif prob >= self.monitoring_threshold:
            risk, decision, action = RiskLevel.MEDIUM, "APPROVED_WITH_MONITORING", "MONITOR"
            reason = f"Probability {prob:.1%} is below the decision threshold but above {self.monitoring_threshold:.0%}."
        else:
            risk, decision, action = RiskLevel.LOW, "APPROVED_LEGITIMATE", "APPROVE"
            reason = f"Probability {prob:.1%} is below {self.monitoring_threshold:.0%}."

        return RiskResult(
            decision=decision, risk_level=risk, threshold=self.optimal_threshold, action=action, trigger_reason=reason
        )
