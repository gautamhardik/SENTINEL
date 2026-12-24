"""
Engine factory: wires the serving components together.
"""
from typing import Optional

from fraud_detection.artifacts import ArtifactManager
from fraud_detection.calibration import CalibrationEngine
from fraud_detection.config import AppConfig
from fraud_detection.explainability import ExplainabilityEngine
from fraud_detection.feature_service import OnlineFeatureService
from fraud_detection.history import HistoryRepository
from fraud_detection.inference import PredictionEngine
from fraud_detection.logging import StructuredLogger
from fraud_detection.preprocessing import ProductionPreprocessor
from fraud_detection.registry import ArtifactLoader
from fraud_detection.retrieval import ContextService
from fraud_detection.services import PredictionService
from fraud_detection.thresholding import ThresholdEngine
from fraud_detection.validation import FeatureValidator


class EngineFactory:
    """Builds a ready-to-use PredictionEngine."""

    @staticmethod
    def create(
        config: Optional[AppConfig] = None, history_repository: Optional[HistoryRepository] = None
    ) -> PredictionEngine:
        cfg = config or AppConfig()
        logger = StructuredLogger("FraudEngine", cfg.log_level, cfg.mask_sensitive, cfg.sensitive_keys)
        assets = ArtifactLoader(ArtifactManager(cfg.registry_pointer_path)).load_assets()
        feature_order = assets["feature_order"]

        service = PredictionService(
            model=assets["model"],
            preprocessor=ProductionPreprocessor(assets["preprocessor"], feature_order),
            validator=FeatureValidator(assets["raw_features"], feature_order),
            calibrator=CalibrationEngine(assets["calibrator"]),
            threshold_engine=ThresholdEngine(assets["optimal_threshold"], **assets["tier_thresholds"]),
            explainer=ExplainabilityEngine(assets["model"], feature_order),
            metadata=assets["metadata"],
            raw_features=assets["raw_features"],
            feature_order=feature_order,
            online_feature_service=OnlineFeatureService(
                ContextService(history_repository or HistoryRepository(), assets["reference_priors"]), feature_order
            ),
            logger=logger,
        )
        logger.info("Prediction engine ready", {"model_version": assets["metadata"]["version"]})
        return PredictionEngine(service)
