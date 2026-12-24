"""
Artifact loader: reads the verified model artifacts into memory.
"""
import json
from typing import Any, Dict, Optional

import joblib

from fraud_detection.artifacts import ArtifactManager
from fraud_detection.core.contracts import RAW_FIELDS
from fraud_detection.exceptions import ArtifactNotFoundError


class ArtifactLoader:
    """Loads the champion artifacts once and keeps them."""

    def __init__(self, manager: Optional[ArtifactManager] = None):
        self.manager = manager or ArtifactManager()
        self._assets: Optional[Dict[str, Any]] = None

    def load_assets(self) -> Dict[str, Any]:
        if self._assets is None:
            self._assets = self._load()
        return self._assets

    def _load(self) -> Dict[str, Any]:
        threshold = self._read_json("threshold")
        if "optimal_threshold" not in threshold:
            raise ArtifactNotFoundError("The threshold artifact has no 'optimal_threshold'.")
        model = self._read_joblib("model")
        if hasattr(model, "set_params") and "n_jobs" in model.get_params():
            model.set_params(n_jobs=1)  # requests are small; a thread pool per request only adds latency
        return {
            "model": model,
            "preprocessor": self._read_joblib("preprocessing"),
            "calibrator": self._read_joblib("calibrator"),
            "optimal_threshold": float(threshold["optimal_threshold"]),
            "tier_thresholds": {
                name: float(threshold[name]) for name in ("monitoring_threshold", "critical_threshold")
                if name in threshold
            },
            "metadata": {**self._read_json("metadata"), "version": self.manager.version},
            "feature_order": self._read_json("feature_order"),
            "reference_priors": self._read_json("reference_priors"),
            "raw_features": list(RAW_FIELDS),
        }

    def _read_json(self, key: str) -> Any:
        path = self.manager.get_path(key)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ArtifactNotFoundError(f"Cannot read artifact '{key}': {exc}") from exc

    def _read_joblib(self, key: str) -> Any:
        path = self.manager.get_path(key)
        try:
            return joblib.load(path)
        except Exception as exc:  # unpickling can raise almost anything
            raise ArtifactNotFoundError(f"Cannot load artifact '{key}': {exc}") from exc
