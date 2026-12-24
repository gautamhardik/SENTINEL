"""
OnlineFeatureService: turns raw transactions into the model's ordered feature matrix.
"""
from typing import Any, Dict, List, NamedTuple, Optional, Union

import pandas as pd

from fraud_detection.core.contracts import HistoricalContext, RawTransaction
from fraud_detection.exceptions import SchemaMismatchError
from fraud_detection.feature_engineering.feature_registry import FeatureRegistry
from fraud_detection.retrieval.context_service import ContextService


class FeatureBatch(NamedTuple):
    """Feature rows in input order, with the data-quality warnings raised for each row."""
    features: pd.DataFrame
    warnings: List[List[str]]


class OnlineFeatureService:
    """Retrieves history and builds features for inference."""

    def __init__(
        self,
        context_service: ContextService,
        feature_order: List[str],
        registry: Optional[FeatureRegistry] = None,
    ):
        self.context_service = context_service
        self.feature_order = list(feature_order)
        self.registry = registry or FeatureRegistry()
        # Features that cannot be reproduced exactly because their training-time state was not saved with the model.
        self.degraded_features: List[str] = sorted(context_service.reference_priors.get("degraded_features", []))

    def build_features_single(self, raw_tx: Union[RawTransaction, Dict[str, Any]]) -> pd.DataFrame:
        """Builds features for one transaction without recording it."""
        tx = raw_tx if isinstance(raw_tx, RawTransaction) else RawTransaction.from_dict(raw_tx)
        return self._to_frame([self._build_row(tx, self.context_service.get_context_for_transaction(tx))])

    def record_and_build(self, transactions: List[RawTransaction]) -> FeatureBatch:
        """
        Builds features and records the transactions, so each one sees those before it.

        A batch is processed in time order, whatever order it was sent in; results keep the input order.
        """
        order = sorted(range(len(transactions)), key=lambda i: transactions[i].event_time)
        contexts = self.context_service.record_and_get_contexts([transactions[i] for i in order])

        rows: List[Dict[str, float]] = [{} for _ in transactions]
        warnings: List[List[str]] = [[] for _ in transactions]
        for index, context in zip(order, contexts):
            rows[index] = self._build_row(transactions[index], context)
            warnings[index] = context.warnings
        return FeatureBatch(self._to_frame(rows), warnings)

    def _build_row(self, tx: RawTransaction, context: HistoricalContext) -> Dict[str, float]:
        row: Dict[str, float] = {}
        for builder in self.registry.get_builders():
            row.update(builder.build(tx, context))
        return row

    def _to_frame(self, rows: List[Dict[str, float]]) -> pd.DataFrame:
        frame = pd.DataFrame(rows)
        missing = [name for name in self.feature_order if name not in frame.columns]
        if missing:
            raise SchemaMismatchError(f"No builder produces these model features: {missing}")
        return frame[self.feature_order].astype("float64")
