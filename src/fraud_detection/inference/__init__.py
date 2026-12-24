"""
PredictionEngine: the public entry point of the package.
"""
from typing import Any, Dict, List, Optional, Union

import numpy as np
import pandas as pd

from fraud_detection.core import PredictionSession
from fraud_detection.history import HistoryRepository
from fraud_detection.services import PredictionService


class PredictionEngine:
    """
    Facade over PredictionService.

    >>> engine = EngineFactory.create()                                    # doctest: +SKIP
    >>> session = engine.predict({"transaction_id": "TX-1", ...})          # doctest: +SKIP
    >>> session.decision, session.calibrated_probability                   # doctest: +SKIP
    """

    def __init__(self, service: PredictionService):
        self.service = service

    def predict(
        self, transaction: Union[pd.DataFrame, Dict[str, Any]], include_explanations: bool = True,
        request_id: Optional[str] = None,
    ) -> PredictionSession:
        """Scores one transaction, given as a dict of raw fields or a one-row DataFrame."""
        frame = pd.DataFrame([transaction]) if isinstance(transaction, dict) else transaction
        return self.service.predict_single(frame, include_explanations, request_id)

    def predict_batch(
        self, transactions: Union[pd.DataFrame, List[Dict[str, Any]]], include_explanations: bool = True,
        request_id: Optional[str] = None,
    ) -> List[PredictionSession]:
        """Scores several transactions. Results keep the input order."""
        frame = pd.DataFrame(transactions) if isinstance(transactions, list) else transactions
        return self.service.predict_batch(frame, include_explanations, request_id)

    @property
    def history(self) -> HistoryRepository:
        return self.service.online_feature_service.context_service.repository

    def warmup(self) -> None:
        """Runs one dummy row through the model, calibrator and explainer. Writes nothing; raises on failure."""
        columns = self.service.feature_order
        self.service.predict_single(pd.DataFrame(np.zeros((1, len(columns))), columns=columns))
