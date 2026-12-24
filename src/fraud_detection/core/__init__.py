"""
Core enums, result types and protocol interfaces.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Protocol

import numpy as np
import pandas as pd

from fraud_detection.core.contracts import (
    HistoricalContext,
    PopulationStats,
    RawTransaction,
    ReceiverStats,
    SenderStats,
)

__all__ = [
    "BaseCalibrator", "BaseExplainer", "BaseThresholdEngine", "BaseValidator", "BusinessExplanation",
    "HistoricalContext", "PopulationStats", "PredictionSession", "RawTransaction", "ReceiverStats", "RiskLevel",
    "RiskResult", "SenderStats", "ValidationResult",
]


class RiskLevel(str, Enum):
    """Risk tiers assigned from the calibrated probability."""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass
class ValidationResult:
    """Outcome of a feature schema check."""
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    passed_count: int = 0


@dataclass
class RiskResult:
    """Risk tier, decision and action for one probability."""
    decision: str
    risk_level: RiskLevel
    threshold: float
    action: str
    trigger_reason: str


@dataclass
class BusinessExplanation:
    """Explanation shown to an investigator."""
    investigator_card: str
    top_risk_drivers: List[Dict[str, Any]]


@dataclass
class PredictionSession:
    """Result returned by PredictionEngine."""
    request_id: str
    decision: str
    risk_level: RiskLevel
    recommended_action: str
    raw_probability: float
    calibrated_probability: float
    threshold: float
    top_risk_drivers: List[Dict[str, Any]]
    investigator_card: str
    model_version: str
    total_latency_ms: float
    stage_latencies_ms: Dict[str, float]
    timestamp: str
    risk_tiers: Dict[str, float] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    earlier_transactions: Dict[str, int] = field(default_factory=dict)


class BaseValidator(Protocol):
    def validate(self, df: pd.DataFrame) -> ValidationResult: ...


class BaseCalibrator(Protocol):
    def calibrate(self, raw_probs: np.ndarray) -> np.ndarray: ...


class BaseThresholdEngine(Protocol):
    optimal_threshold: float
    monitoring_threshold: float
    critical_threshold: float

    def evaluate(self, calibrated_prob: float) -> RiskResult: ...


class BaseExplainer(Protocol):
    def shap_matrix(self, features: np.ndarray) -> np.ndarray: ...

    def explain(
        self, sample_row: np.ndarray, shap_row: np.ndarray, probability: float, risk: RiskResult
    ) -> BusinessExplanation: ...
