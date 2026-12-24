"""
Transaction history repository: reads the aggregates the features need and records new transactions.
"""
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple, Union

import pandas as pd

from fraud_detection.core.contracts import PopulationStats, RawTransaction, ReceiverStats, SenderStats
from fraud_detection.exceptions import DuplicateTransactionError
from fraud_detection.history.database import HistoryDatabase, Session

RECENT_WINDOW = 20
LOCK_TIMEOUT = "10s"
STATEMENT_TIMEOUT = "30s"

_COLUMNS = (
    'transaction_key, timestamp AS "Timestamp", from_account AS "From_Account", to_account AS "To_Account", '
    'from_bank AS "From_Bank", to_bank AS "To_Bank", amount_paid AS "Amount_Paid", '
    'amount_received AS "Amount_Received", payment_format AS "Payment_Format", '
    'payment_currency AS "Payment_Currency", receiving_currency AS "Receiving_Currency", is_laundering'
)
_COLUMN_NAMES = [
    "transaction_key", "Timestamp", "From_Account", "To_Account", "From_Bank", "To_Bank", "Amount_Paid",
    "Amount_Received", "Payment_Format", "Payment_Currency", "Receiving_Currency", "is_laundering",
]


class _Existing(NamedTuple):
    """An already recorded transaction: its place in the order of arrival and the totals it was scored with."""
    seq: int
    population: Optional[PopulationStats]


class PriorState(NamedTuple):
    """The state recorded before a transaction arrived."""
    sender: SenderStats
    receiver: ReceiverStats
    population: PopulationStats
    later_sender_transactions: int


class HistoryRepository:
    """Persistent, thread-safe access to transaction history."""

    def __init__(self, duckdb_path: Optional[Union[Path, str]] = None, engine_type: Optional[str] = None):
        self.db = HistoryDatabase(engine_type=engine_type, duckdb_path=duckdb_path)

    # ------------------------------------------------------------------ scoring path

    def read_state_and_record(self, transactions: Iterable[RawTransaction]) -> List[PriorState]:
        """
        For each transaction in order: reads the state before it, then records it.

        Everything runs in one database transaction that holds a lock per account, for senders and receivers.
        Simultaneous requests that share an account therefore cannot miss each other, and a later item in a batch
        sees the earlier ones.
        """
        items = list(transactions)
        with self.db.transaction() as session:
            self._lock_accounts(session, items)
            population = _PopulationCounters(session, items)
            states = [self._read_and_insert(session, tx, population) for tx in items]
            population.save(session)
            return states

    def read_state(self, transaction: RawTransaction) -> PriorState:
        """Reads the state before a transaction without recording it."""
        with self.db.transaction() as session:
            existing = self._find_existing(session, transaction)
            return self._read_state(session, transaction, existing, _PopulationCounters(session, [transaction]))

    def add_transactions(self, transactions: Iterable[RawTransaction]) -> int:
        """Records transactions without scoring them. Returns how many were new."""
        items = list(transactions)
        with self.db.transaction() as session:
            self._lock_accounts(session, items)
            population = _PopulationCounters(session, items)
            added = sum(
                self._insert(session, tx, population) for tx in items if self._find_existing(session, tx) is None
            )
            population.save(session)
            return added

    # ------------------------------------------------------------------ inspection

    def get_account_history(self, account_ids: List[str]) -> pd.DataFrame:
        """All stored transactions sent by the given accounts, oldest first."""
        return self._history("from_account", account_ids)

    def get_receiver_history(self, account_ids: List[str]) -> pd.DataFrame:
        """All stored transactions received by the given accounts, oldest first."""
        return self._history("to_account", account_ids)

    def ping(self) -> bool:
        return self.db.ping()

    def close(self) -> None:
        self.db.close()

    # ------------------------------------------------------------------ internals

    def _history(self, column: str, account_ids: List[str]) -> pd.DataFrame:
        if not account_ids:
            return pd.DataFrame(columns=_COLUMN_NAMES)
        marks = ",".join("?" * len(account_ids))
        # column is one of two literals above; values are always bound parameters
        sql = f"SELECT {_COLUMNS} FROM transaction_history WHERE {column} IN ({marks}) ORDER BY timestamp, seq"  # nosec B608
        with self.db.transaction() as session:
            session.execute(sql, list(account_ids))
            return pd.DataFrame(session.fetchall(), columns=_COLUMN_NAMES)

    @staticmethod
    def _lock_accounts(session: Session, items: List[RawTransaction]) -> None:
        """Locks every account involved, in one fixed order so that overlapping requests cannot deadlock."""
        if session.engine_type != "postgresql" or not items:
            return  # DuckDB transactions already run one at a time
        session.execute(
            "SELECT set_config('lock_timeout', ?, true), set_config('statement_timeout', ?, true)",
            (LOCK_TIMEOUT, STATEMENT_TIMEOUT),
        )
        accounts = sorted({account for tx in items for account in (tx.From_Account, tx.To_Account)})
        session.execute(
            """SELECT pg_advisory_xact_lock(id) FROM (
                   SELECT DISTINCT hashtextextended(account, 0) AS id FROM unnest(?::text[]) AS account ORDER BY id
               ) AS ordered""",
            (accounts,),
        )

    def _read_and_insert(
        self, session: Session, tx: RawTransaction, population: "_PopulationCounters"
    ) -> PriorState:
        existing = self._find_existing(session, tx)
        state = self._read_state(session, tx, existing, population)
        if existing is None and not self._insert(session, tx, population):
            # The id was used at the same moment for a transaction between other accounts.
            self._find_existing(session, tx)
        return state

    @staticmethod
    def _find_existing(session: Session, tx: RawTransaction) -> Optional[_Existing]:
        """Returns the stored entry for this id, or raises if the id belongs to a different transaction."""
        session.execute(
            """SELECT seq, population_before, timestamp, from_account, to_account, from_bank, to_bank, amount_paid,
                      amount_received, payment_format, payment_currency, receiving_currency
               FROM transaction_history WHERE transaction_key = ?""",
            (tx.transaction_id,),
        )
        row = session.fetchone()
        if row is None:
            return None
        if tuple(row[2:]) != _row_values(tx):
            raise DuplicateTransactionError(
                f"Transaction id {tx.transaction_id!r} was already used for a different transaction."
            )
        return _Existing(int(row[0]), PopulationStats(**json.loads(row[1])) if row[1] else None)

    def _read_state(
        self, session: Session, tx: RawTransaction, existing: Optional[_Existing], population: "_PopulationCounters"
    ) -> PriorState:
        """
        "Earlier" means recorded earlier, whatever time the transaction claims. If the claimed time decided, a
        sender could hide a burst by sending it with descending timestamps.
        """
        before, params = ("AND seq < ?", (existing.seq,)) if existing else ("", ())

        session.execute(
            f"""SELECT COUNT(*), COALESCE(SUM(amount_paid), 0), COALESCE(SUM(amount_paid * amount_paid), 0),
                       COALESCE(MAX(amount_paid), 0), COALESCE(MIN(amount_paid), 0), COUNT(DISTINCT to_account),
                       MAX(timestamp) FILTER (WHERE timestamp <= ?), MIN(timestamp) FILTER (WHERE timestamp > ?),
                       COUNT(*) FILTER (WHERE timestamp > ?)
                FROM transaction_history WHERE from_account = ? {before}""",  # nosec B608
            (tx.event_time, tx.event_time, tx.event_time, tx.From_Account, *params),
        )
        count, total, total_sq, largest, smallest, unique, previous, following, later = _single(session)

        recent: List[float] = []
        if count:
            session.execute(
                f"""SELECT amount_paid FROM transaction_history WHERE from_account = ? {before}
                    ORDER BY seq DESC LIMIT {RECENT_WINDOW}""",  # nosec B608
                (tx.From_Account, *params),
            )
            recent = [float(row[0]) for row in session.fetchall()][::-1]

        session.execute(
            f"""SELECT COUNT(*), COALESCE(SUM(amount_received), 0),
                       MAX(timestamp) FILTER (WHERE timestamp <= ?), MIN(timestamp) FILTER (WHERE timestamp > ?)
                FROM transaction_history WHERE to_account = ? {before}""",  # nosec B608
            (tx.event_time, tx.event_time, tx.To_Account, *params),
        )
        r_count, r_total, r_previous, r_following = _single(session)

        return PriorState(
            sender=SenderStats(
                count=int(count), total_paid=float(total), sum_sq_paid=float(total_sq), max_paid=float(largest),
                min_paid=float(smallest), unique_receivers=int(unique),
                nearest_time=_nearest(tx.event_time, previous, following), recent_amounts=recent,
            ),
            receiver=ReceiverStats(
                count=int(r_count), total_received=float(r_total),
                nearest_time=_nearest(tx.event_time, r_previous, r_following),
            ),
            population=(existing and existing.population) or population.before(tx),
            later_sender_transactions=int(later),
        )

    @staticmethod
    def _insert(session: Session, tx: RawTransaction, population: "_PopulationCounters") -> bool:
        session.execute(
            """INSERT INTO transaction_history (
                   transaction_key, timestamp, from_account, to_account, from_bank, to_bank, amount_paid,
                   amount_received, payment_format, payment_currency, receiving_currency, population_before
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (transaction_key) DO NOTHING RETURNING seq""",
            (tx.transaction_id, *_row_values(tx), json.dumps(asdict(population.before(tx)))),
        )
        if session.fetchone() is None:
            return False
        population.add(tx)
        return True


class _PopulationCounters:
    """
    Running totals over all transactions, for the duration of one database transaction.

    They are read once at the start and written once at the end, so the shared rows stay locked only for the last
    statement. Totals can lag behind by the requests in progress, which is negligible for these features. The
    totals used for a transaction are stored with it, so that a replay sees the same values.
    """

    def __init__(self, session: Session, items: List[RawTransaction]):
        keys = sorted({key for tx in items for key in self._keys(tx)})
        self._totals: Dict[Tuple[str, str], List[float]] = {key: [0, 0.0, 0.0] for key in keys}
        self._added: Dict[Tuple[str, str], List[float]] = {}
        if keys:
            marks = " OR ".join(["(dimension = ? AND item = ?)"] * len(keys))
            session.execute(
                f"SELECT dimension, item, tx_count, amount_sum, amount_sum_sq FROM population_stats WHERE {marks}",  # nosec B608
                [part for key in keys for part in key],
            )
            for dimension, item, *values in session.fetchall():
                self._totals[(dimension, item)] = values

    @staticmethod
    def _keys(tx: RawTransaction) -> Tuple[Tuple[str, str], ...]:
        return (
            ("all", "all"), ("bank", tx.From_Bank), ("format", tx.Payment_Format), ("currency", tx.Payment_Currency)
        )

    def before(self, tx: RawTransaction) -> PopulationStats:
        overall, bank, payment_format, currency = (self._totals[key] for key in self._keys(tx))
        return PopulationStats(
            bank_count=float(bank[0]), format_count=float(payment_format[0]), currency_count=float(currency[0]),
            total_count=float(overall[0]), amount_sum=float(overall[1]), amount_sum_sq=float(overall[2]),
        )

    def add(self, tx: RawTransaction) -> None:
        change = (1, tx.Amount_Paid, tx.Amount_Paid * tx.Amount_Paid)
        for key in self._keys(tx):
            for table in (self._totals, self._added):
                old = table.get(key, [0, 0.0, 0.0])
                table[key] = [a + b for a, b in zip(old, change)]

    def save(self, session: Session) -> None:
        if not self._added:
            return
        # Sorted, and ('all', 'all') sorts first: concurrent writers lock the rows in the same order.
        rows = sorted(self._added.items())
        marks = ", ".join(["(?, ?, ?, ?, ?)"] * len(rows))
        session.execute(
            f"""INSERT INTO population_stats (dimension, item, tx_count, amount_sum, amount_sum_sq) VALUES {marks}
                ON CONFLICT (dimension, item) DO UPDATE SET
                    tx_count = population_stats.tx_count + EXCLUDED.tx_count,
                    amount_sum = population_stats.amount_sum + EXCLUDED.amount_sum,
                    amount_sum_sq = population_stats.amount_sum_sq + EXCLUDED.amount_sum_sq""",  # nosec B608
            [part for key, values in rows for part in (*key, *values)],
        )


def _nearest(moment: datetime, previous: Optional[datetime], following: Optional[datetime]) -> Optional[datetime]:
    """The recorded time closest to a moment. For transactions sent in time order this is simply the last one."""
    if previous is None or following is None:
        return previous or following
    return previous if moment - previous <= following - moment else following


def _row_values(tx: RawTransaction) -> Tuple[Union[datetime, str, float], ...]:
    return (
        tx.event_time, tx.From_Account, tx.To_Account, tx.From_Bank, tx.To_Bank, tx.Amount_Paid,
        tx.Amount_Received, tx.Payment_Format, tx.Payment_Currency, tx.Receiving_Currency,
    )


def _single(session: Session) -> Tuple[Any, ...]:
    row = session.fetchone()
    if row is None:  # an aggregate query always returns a row
        raise RuntimeError("Aggregate query returned no row")
    return row
