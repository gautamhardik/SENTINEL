"""
Prediction service: validation, features, scoring, calibration, decision and explanation.
"""
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from fraud_detection.core import (
    BaseCalibrator,
    BaseExplainer,
    BaseThresholdEngine,
    BusinessExplanation,
    PredictionSession,
    RawTransaction,
)
from fraud_detection.exceptions import FeatureValidationError
from fraud_detection.feature_service import OnlineFeatureService
from fraud_detection.logging import StructuredLogger
from fraud_detection.preprocessing import ProductionPreprocessor
from fraud_detection.telemetry import LatencyProfiler
from fraud_detection.utils import generate_request_id, utc_now
from fraud_detection.validation import FeatureValidator


class PredictionService:
    """
    Scores raw transactions or ready-made feature rows. Single and batch requests share one code path.

    Raw transactions are recorded in the history store together with reading their context, so a transaction is
    visible to later ones even if scoring it fails. Feature rows carry no identity and are never recorded.
    """

    def __init__(
        self,
        model: Any,
        preprocessor: ProductionPreprocessor,
        validator: FeatureValidator,
        calibrator: BaseCalibrator,
        threshold_engine: BaseThresholdEngine,
        explainer: BaseExplainer,
        metadata: Dict[str, Any],
        raw_features: List[str],
        feature_order: List[str],
        online_feature_service: OnlineFeatureService,
        logger: Optional[StructuredLogger] = None,
    ):
        self.model = model
        self.preprocessor = preprocessor
        self.validator = validator
        self.calibrator = calibrator
        self.threshold_engine = threshold_engine
        self.explainer = explainer
        self.metadata = dict(metadata)
        self.raw_features = list(raw_features)
        self.feature_order = list(feature_order)
        self.online_feature_service = online_feature_service
        self.logger = logger or StructuredLogger("PredictionService")

    def predict_single(
        self, transaction_df: pd.DataFrame, include_explanations: bool = True, request_id: Optional[str] = None
    ) -> PredictionSession:
        """Scores exactly one transaction."""
        if len(transaction_df) != 1:
            raise FeatureValidationError(f"Expected exactly one transaction, got {len(transaction_df)}.")
        return self.predict_batch(transaction_df, include_explanations, request_id)[0]

    def predict_batch(
        self, transactions_df: pd.DataFrame, include_explanations: bool = True, request_id: Optional[str] = None
    ) -> List[PredictionSession]:
        """Scores every row and returns the results in input order."""
        profiler = LatencyProfiler()
        request_id = request_id or generate_request_id()

        with profiler.stage("validation"):
            result = self.validator.validate(transactions_df)
            if not result.is_valid:
                raise FeatureValidationError(f"Transaction validation failed: {'; '.join(result.errors)}")

        with profiler.stage("feature_engineering"):
            if self.validator.is_engineered(transactions_df):
                features = transactions_df
                warnings: List[List[str]] = [[] for _ in range(len(transactions_df))]
            else:
                transactions = [RawTransaction.from_dict(r) for r in transactions_df.to_dict(orient="records")]
                features, warnings = self.online_feature_service.record_and_build(transactions)

        with profiler.stage("preprocessing"):
            matrix = self.preprocessor.transform(features)
        with profiler.stage("model_scoring"):
            raw_scores = self.model.predict_proba(pd.DataFrame(matrix, columns=self.feature_order))[:, 1]
        with profiler.stage("calibration"):
            probabilities = self.calibrator.calibrate(raw_scores)
        with profiler.stage("explainability"):
            shap_values = self.explainer.shap_matrix(matrix) if include_explanations else None

        size = len(matrix)
        latency = profiler.total_latency_ms / size
        stages = {name: round(value / size, 4) for name, value in profiler.stage_latencies.items()}
        timestamp = utc_now().isoformat(timespec="milliseconds") + "Z"

        sessions = [
            self._build_session(
                request_id=request_id if size == 1 else f"{request_id}-{i}",
                raw_score=float(raw_scores[i]),
                probability=float(probabilities[i]),
                feature_row=matrix[i],
                shap_row=None if shap_values is None else shap_values[i],
                warnings=warnings[i], latency=latency, stages=stages, timestamp=timestamp,
            )
            for i in range(size)
        ]
        self.logger.info("Prediction completed", {
            "request_id": request_id,
            "transactions": size,
            "flagged": sum(s.decision.startswith("FLAGGED") for s in sessions),
            "latency_ms": profiler.total_latency_ms,
        })
        return sessions

    def _build_session(
        self, request_id: str, raw_score: float, probability: float, feature_row: np.ndarray,
        shap_row: Optional[np.ndarray], warnings: List[str], latency: float, stages: Dict[str, float], timestamp: str,
    ) -> PredictionSession:
        risk = self.threshold_engine.evaluate(probability)
        if shap_row is None:
            explanation = BusinessExplanation(investigator_card="Explanation not requested.", top_risk_drivers=[])
        else:
            explanation = self.explainer.explain(feature_row, shap_row, probability, risk)
        return PredictionSession(
            request_id=request_id,
            decision=risk.decision,
            risk_level=risk.risk_level,
            recommended_action=risk.action,
            raw_probability=raw_score,
            calibrated_probability=probability,
            threshold=risk.threshold,
            top_risk_drivers=explanation.top_risk_drivers,
            investigator_card=explanation.investigator_card,
            model_version=self.metadata["version"],
            total_latency_ms=round(latency, 4),
            stage_latencies_ms=stages,
            timestamp=timestamp,
            risk_tiers={
                "monitoring": self.threshold_engine.monitoring_threshold,
                "decision": self.threshold_engine.optimal_threshold,
                "critical": self.threshold_engine.critical_threshold,
            },
            warnings=warnings,
            earlier_transactions={
                "sender": self._count(feature_row, "numeric__account_transaction_count"),
                "receiver": self._count(feature_row, "numeric__receiver_in_degree"),
            },
        )

    def _count(self, feature_row: np.ndarray, name: str) -> int:
        return int(feature_row[self.feature_order.index(name)])
