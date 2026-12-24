"""
Explainability engine: turns SHAP attributions into a ranked driver list and a short investigator card.
"""
from typing import Any, List

import numpy as np

from fraud_detection.core import BaseExplainer, BusinessExplanation, RiskResult
from fraud_detection.exceptions import ConfigurationError, PredictionEngineError

MAX_DRIVERS = 25  # many features say the same thing, so the caller needs enough of them to group
CARD_DRIVERS = 5


class ExplainabilityEngine(BaseExplainer):
    """
    Explains the raw model score with TreeSHAP.

    Uses LightGBM's built-in TreeSHAP (pred_contrib), which returns the same values as shap.TreeExplainer.
    Attributions are in log-odds of the raw LightGBM score, before calibration.
    """

    def __init__(self, raw_model: Any, feature_order: List[str]):
        self.feature_order = list(feature_order)
        self.booster = getattr(raw_model, "booster_", raw_model)
        if not hasattr(self.booster, "num_trees"):
            raise ConfigurationError(f"Explanations need a LightGBM model, got {type(raw_model).__name__}")

    def shap_matrix(self, features: np.ndarray) -> np.ndarray:
        """SHAP values for the fraud class, one row per transaction."""
        contributions = np.asarray(self.booster.predict(features, pred_contrib=True, num_threads=1))
        if contributions.shape != (features.shape[0], features.shape[1] + 1):
            raise PredictionEngineError(f"Unexpected SHAP output shape {contributions.shape}")
        return contributions[:, :-1]  # the last column is the expected value

    def explain(
        self, sample_row: np.ndarray, shap_row: np.ndarray, probability: float, risk: RiskResult
    ) -> BusinessExplanation:
        drivers = []
        for index in np.argsort(-np.abs(shap_row))[:MAX_DRIVERS]:
            impact = float(shap_row[index])
            if impact == 0.0:
                continue
            drivers.append({
                "feature": self.feature_order[index],
                "value": round(float(sample_row[index]), 4),
                "shap_impact": round(impact, 4),
                "direction": "RISK_INCREASING" if impact > 0 else "RISK_REDUCING",
            })

        lines = [
            "### Fraud Investigator Decision Card",
            "",
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| **Fraud Probability** | `{probability:.2%}` |",
            f"| **Risk Level** | {risk.risk_level.value} |",
            f"| **Decision Threshold** | `{risk.threshold:.2%}` |",
            f"| **Recommended Action** | {risk.action} |",
            "",
            "#### Main drivers of the model score",
        ]
        lines += [f"- **{d['feature']}** = `{d['value']}` (SHAP `{d['shap_impact']:+}` log-odds)"
              for d in drivers[:CARD_DRIVERS]]
        return BusinessExplanation(investigator_card="\n".join(lines), top_risk_drivers=drivers)
