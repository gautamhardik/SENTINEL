"""
Population Stability Index (PSI) between a reference sample and a current sample.
"""
from typing import Any, Dict, Mapping, Sequence

import numpy as np

MODERATE_DRIFT = 0.1
HIGH_DRIFT = 0.2


class DriftDetector:
    """Compares feature distributions with PSI."""

    def __init__(self, num_buckets: int = 10, min_samples: int = 100):
        self.num_buckets = num_buckets
        self.min_samples = min_samples

    def calculate_psi(self, baseline: Sequence[float], current: Sequence[float]) -> float:
        """
        PSI below 0.1 is usually read as stable, 0.1 to 0.2 as moderate and above 0.2 as high drift.

        The outer buckets are open-ended, so values outside the reference range count as drift.
        """
        reference, observed = np.asarray(baseline, dtype=float), np.asarray(current, dtype=float)
        if reference.size == 0 or observed.size == 0:
            raise ValueError("PSI needs at least one value in both samples.")
        if not (np.isfinite(reference).all() and np.isfinite(observed).all()):
            raise ValueError("PSI needs finite values.")

        values = np.unique(reference)
        if values.size <= self.num_buckets:
            # Few distinct values, for example flags: one bucket per value.
            inner = (values[:-1] + values[1:]) / 2 if values.size > 1 else np.array([])
            if values.size == 1:
                inner = np.array([np.nextafter(values[0], -np.inf), np.nextafter(values[0], np.inf)])
        else:
            inner = np.unique(np.quantile(reference, np.linspace(0, 1, self.num_buckets + 1)[1:-1]))
        edges = np.concatenate(([-np.inf], inner, [np.inf]))

        eps = 1e-4
        expected = np.maximum(np.histogram(reference, edges)[0] / reference.size, eps)
        actual = np.maximum(np.histogram(observed, edges)[0] / observed.size, eps)
        return float(np.sum((actual - expected) * np.log(actual / expected)))

    def evaluate_feature_drift(
        self, baseline_data: Mapping[str, Sequence[float]], current_data: Mapping[str, Sequence[float]]
    ) -> Dict[str, Any]:
        """Evaluates every reference feature. Missing or too small samples are reported, not treated as stable."""
        results: Dict[str, Dict[str, Any]] = {}
        for name, reference in baseline_data.items():
            observed = current_data.get(name)
            if observed is None:
                results[name] = {"psi": None, "status": "MISSING"}
            elif min(len(reference), len(observed)) < self.min_samples:
                results[name] = {"psi": None, "status": "INSUFFICIENT_DATA"}
            else:
                psi = self.calculate_psi(reference, observed)
                status = "HIGH_DRIFT" if psi >= HIGH_DRIFT else "MODERATE_DRIFT" if psi >= MODERATE_DRIFT else "STABLE"
                results[name] = {"psi": round(psi, 4), "status": status}
        return {
            "overall_drift_alert": any(r["status"] == "HIGH_DRIFT" for r in results.values()),
            "feature_metrics": results,
        }
