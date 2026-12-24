"""
ContextService: combines stored history with the population baseline exported at training time.
"""
from typing import Any, Dict, List, Optional

from fraud_detection.core.contracts import HistoricalContext, PopulationStats, RawTransaction
from fraud_detection.history.repository import HistoryRepository, PriorState


class ContextService:
    """Builds the HistoricalContext used by the feature builders."""

    def __init__(self, repository: HistoryRepository, reference_priors: Optional[Dict[str, Any]] = None):
        self.repository = repository
        self.reference_priors = reference_priors or {}

    def get_context_for_transaction(self, raw_tx: RawTransaction) -> HistoricalContext:
        """Reads the context of a transaction without recording it."""
        return self._to_context(raw_tx, self.repository.read_state(raw_tx))

    def record_and_get_contexts(self, raw_transactions: List[RawTransaction]) -> List[HistoricalContext]:
        """Reads the context of each transaction and records it, atomically and in the given order."""
        states = self.repository.read_state_and_record(raw_transactions)
        return [self._to_context(tx, state) for tx, state in zip(raw_transactions, states)]

    def _to_context(self, tx: RawTransaction, state: PriorState) -> HistoricalContext:
        warnings = []
        if state.later_sender_transactions:
            warnings.append(
                f"Timestamp is earlier than {state.later_sender_transactions} transaction(s) already recorded for "
                "this sender."
            )
        return HistoricalContext(
            sender=state.sender,
            receiver=state.receiver,
            population=self._with_baseline(tx, state.population),
            reference_priors=self.reference_priors,
            warnings=warnings,
        )

    def _with_baseline(self, tx: RawTransaction, live: PopulationStats) -> PopulationStats:
        """Adds the totals seen in training, so that the ratios continue from where training stopped."""
        base = self.reference_priors.get("population_baseline", {})
        overall = base.get("all", {})
        return PopulationStats(
            bank_count=live.bank_count + base.get("bank", {}).get(tx.From_Bank, 0),
            format_count=live.format_count + base.get("format", {}).get(tx.Payment_Format, 0),
            currency_count=live.currency_count + base.get("currency", {}).get(tx.Payment_Currency, 0),
            total_count=live.total_count + overall.get("count", 0),
            amount_sum=live.amount_sum + overall.get("amount_sum", 0.0),
            amount_sum_sq=live.amount_sum_sq + overall.get("amount_sum_sq", 0.0),
        )
