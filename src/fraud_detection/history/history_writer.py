"""
HistoryWriter: records transactions in the history store without scoring them (for example a backfill).
"""
from typing import Any, Dict, List, Union

import pandas as pd

from fraud_detection.core.contracts import RawTransaction
from fraud_detection.history.repository import HistoryRepository


class HistoryWriter:
    """Converts supported inputs to RawTransaction and stores them. Errors are never swallowed."""

    def __init__(self, repository: HistoryRepository):
        self.repository = repository

    def persist_transaction(self, transaction: Union[RawTransaction, Dict[str, Any], pd.DataFrame]) -> int:
        """Stores one transaction, or every row of a DataFrame. Returns how many were new."""
        items: List[RawTransaction]
        if isinstance(transaction, RawTransaction):
            items = [transaction]
        elif isinstance(transaction, dict):
            items = [RawTransaction.from_dict(transaction)]
        elif isinstance(transaction, pd.DataFrame):
            items = [RawTransaction.from_dict(record) for record in transaction.to_dict(orient="records")]
        else:
            raise TypeError(f"Unsupported transaction type: {type(transaction).__name__}")
        return self.repository.add_transactions(items)
