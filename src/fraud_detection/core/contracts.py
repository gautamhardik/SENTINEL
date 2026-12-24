"""
Data contracts for online feature engineering and inference.
"""
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional

from fraud_detection.exceptions import FeatureValidationError
from fraud_detection.utils import parse_timestamp

RAW_FIELDS = (
    "transaction_id", "Timestamp", "From_Account", "To_Account", "From_Bank", "To_Bank",
    "Amount_Paid", "Amount_Received", "Payment_Format", "Payment_Currency", "Receiving_Currency",
)

# The model was trained on the dataset's own names. The API also accepts the longer names used by the web form.
PAYMENT_FORMAT_ALIASES = {
    "Wire": "Wire",
    "Wire Transfer": "Wire",
    "ACH": "ACH",
    "ACH Outbound": "ACH",
    "Cheque": "Cheque",
    "Credit Card": "Credit Card",
    "Cash": "Cash",
    "Cash Deposit": "Cash",
    "Reinvestment": "Reinvestment",
    "Bitcoin": "Bitcoin",
}

# Currency names of the IBM AML dataset and their ISO codes.
CURRENCY_ALIASES = {
    "US Dollar": "USD", "Euro": "EUR", "UK Pound": "GBP", "Canadian Dollar": "CAD", "Australian Dollar": "AUD",
    "Yen": "JPY", "Yuan": "CNY", "Rupee": "INR", "Ruble": "RUB", "Swiss Franc": "CHF", "Shekel": "ILS",
    "Saudi Riyal": "SAR", "Mexican Peso": "MXN", "Brazil Real": "BRL", "Bitcoin": "BTC",
}

HIGH_VALUE_THRESHOLD = 10000.0


@dataclass(frozen=True)
class RawTransaction:
    """A validated raw transaction. Build it with from_dict, which never fills in missing fields."""
    transaction_id: str
    event_time: datetime
    From_Account: str
    To_Account: str
    From_Bank: str
    To_Bank: str
    Amount_Paid: float
    Amount_Received: float
    Payment_Format: str
    Payment_Currency: str
    Receiving_Currency: str

    @classmethod
    def from_dict(cls, data: Mapping[Any, Any]) -> "RawTransaction":
        missing = [name for name in RAW_FIELDS if _is_missing(data.get(name))]
        if missing:
            raise FeatureValidationError(f"Transaction is missing required fields: {missing}")

        try:
            event_time = parse_timestamp(_to_native(data["Timestamp"]))
        except ValueError as exc:
            raise FeatureValidationError(f"Invalid Timestamp: {exc}") from exc

        payment_format = PAYMENT_FORMAT_ALIASES.get(str(data["Payment_Format"]).strip())
        if payment_format is None:
            raise FeatureValidationError(
                f"Unknown Payment_Format {data['Payment_Format']!r}. Allowed: {sorted(PAYMENT_FORMAT_ALIASES)}"
            )

        return cls(
            transaction_id=str(data["transaction_id"]).strip(),
            event_time=event_time,
            From_Account=str(data["From_Account"]).strip(),
            To_Account=str(data["To_Account"]).strip(),
            From_Bank=str(data["From_Bank"]).strip(),
            To_Bank=str(data["To_Bank"]).strip(),
            Amount_Paid=_to_amount(data["Amount_Paid"], "Amount_Paid"),
            Amount_Received=_to_amount(data["Amount_Received"], "Amount_Received"),
            Payment_Format=payment_format,
            Payment_Currency=_to_currency(data["Payment_Currency"]),
            Receiving_Currency=_to_currency(data["Receiving_Currency"]),
        )

    @property
    def is_amount_outlier(self) -> float:
        """Always derived here; a caller cannot supply it."""
        return 1.0 if self.Amount_Paid > HIGH_VALUE_THRESHOLD else 0.0


def _to_native(value: Any) -> Any:
    """Converts pandas timestamps to datetime and leaves everything else unchanged."""
    return value.to_pydatetime() if hasattr(value, "to_pydatetime") else value


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def _to_currency(value: Any) -> str:
    name = str(value).strip()
    return CURRENCY_ALIASES.get(name, name)


def _to_amount(value: Any, name: str) -> float:
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise FeatureValidationError(f"{name} must be a number, got {value!r}") from exc
    if not math.isfinite(amount) or amount < 0:
        raise FeatureValidationError(f"{name} must be a finite, non-negative number, got {value!r}")
    return amount


@dataclass(frozen=True)
class SenderStats:
    """Aggregates over the sender's transactions that were recorded earlier."""
    count: int = 0
    total_paid: float = 0.0
    sum_sq_paid: float = 0.0
    max_paid: float = 0.0
    min_paid: float = 0.0
    unique_receivers: int = 0
    nearest_time: Optional[datetime] = None
    recent_amounts: List[float] = field(default_factory=list)  # oldest first, at most 20


@dataclass(frozen=True)
class ReceiverStats:
    """Aggregates over transactions into the receiving account that were recorded earlier."""
    count: int = 0
    total_received: float = 0.0
    nearest_time: Optional[datetime] = None


@dataclass(frozen=True)
class PopulationStats:
    """Running totals over every earlier transaction, used by the volume-ratio and z-score features."""
    bank_count: float = 0.0
    format_count: float = 0.0
    currency_count: float = 0.0
    total_count: float = 0.0
    amount_sum: float = 0.0
    amount_sum_sq: float = 0.0


@dataclass(frozen=True)
class HistoricalContext:
    """Everything the feature builders need to know about the past."""
    sender: SenderStats = field(default_factory=SenderStats)
    receiver: ReceiverStats = field(default_factory=ReceiverStats)
    population: PopulationStats = field(default_factory=PopulationStats)
    reference_priors: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    @property
    def is_cold_start_sender(self) -> bool:
        return self.sender.count == 0

    @property
    def is_cold_start_receiver(self) -> bool:
        return self.receiver.count == 0
