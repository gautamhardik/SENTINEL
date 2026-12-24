"""
Request and response schemas of the public API.
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fraud_detection.api.security import max_transaction_age
from fraud_detection.core.contracts import PAYMENT_FORMAT_ALIASES
from fraud_detection.utils import parse_timestamp, utc_now

ALLOWED_CURRENCIES = ("USD", "EUR", "GBP", "CAD", "AUD")
MAX_FUTURE_SKEW = timedelta(minutes=5)
MAX_AMOUNT = 1e12
MAX_BATCH_SIZE = 500


class PredictionRequest(BaseModel):
    """The 11 raw transaction fields. Unknown fields are rejected."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, json_schema_extra={"example": {
        "transaction_id": "TX-89201492", "Timestamp": "2026-08-12T14:30:00Z", "From_Account": "ACC_1029",
        "To_Account": "ACC_8841", "From_Bank": "10", "To_Bank": "99", "Amount_Paid": 7500.0,
        "Amount_Received": 7500.0, "Payment_Format": "ACH", "Payment_Currency": "USD", "Receiving_Currency": "USD",
    }})

    transaction_id: str = Field(min_length=1, max_length=100, description="Unique transaction id")
    Timestamp: datetime = Field(description="ISO 8601 date and time; UTC is assumed if no offset is given")
    From_Account: str = Field(min_length=1, max_length=100)
    To_Account: str = Field(min_length=1, max_length=100)
    From_Bank: str = Field(min_length=1, max_length=100)
    To_Bank: str = Field(min_length=1, max_length=100)
    Amount_Paid: float = Field(gt=0, le=MAX_AMOUNT, allow_inf_nan=False, description="In the payment currency")
    Amount_Received: float = Field(gt=0, le=MAX_AMOUNT, allow_inf_nan=False, description="In the receiving currency")
    Payment_Format: str
    Payment_Currency: str
    Receiving_Currency: str

    @field_validator("transaction_id", "From_Account", "To_Account", "From_Bank", "To_Bank")
    @classmethod
    def no_control_characters(cls, value: str) -> str:
        if not value.isprintable():
            raise ValueError("must not contain control characters")
        return value

    @field_validator("Payment_Format")
    @classmethod
    def known_payment_format(cls, value: str) -> str:
        if value not in PAYMENT_FORMAT_ALIASES:
            raise ValueError(f"must be one of {sorted(PAYMENT_FORMAT_ALIASES)}")
        return value

    @field_validator("Payment_Currency", "Receiving_Currency")
    @classmethod
    def known_currency(cls, value: str) -> str:
        if value not in ALLOWED_CURRENCIES:
            raise ValueError(f"must be one of {list(ALLOWED_CURRENCIES)}")
        return value

    @field_validator("Timestamp", mode="before")
    @classmethod
    def plausible_timestamp(cls, value: Any) -> datetime:
        try:
            moment = parse_timestamp(value)
        except (ValueError, OverflowError) as exc:
            raise ValueError("must be an ISO 8601 date and time such as 2026-08-12T14:30:00Z") from exc
        now = utc_now()
        if moment > now + MAX_FUTURE_SKEW:
            raise ValueError("must not be in the future")
        max_age = max_transaction_age()
        if max_age is not None and now - moment > max_age:
            raise ValueError("is older than this deployment accepts")
        return moment

    def to_raw_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class BatchPredictionRequest(BaseModel):
    """Several transactions scored in time order."""
    model_config = ConfigDict(extra="forbid")

    transactions: List[PredictionRequest] = Field(min_length=1, max_length=MAX_BATCH_SIZE)
    include_explanations: bool = True


class HealthResponse(BaseModel):
    status: str
    timestamp: str


class ReadinessResponse(BaseModel):
    status: str
    model_loaded: bool
    database_ready: bool


class ModelInfoResponse(BaseModel):
    """Facts about the deployed model, including known limits of its features."""
    model_config = ConfigDict(protected_namespaces=())

    model_name: str
    algorithm: str
    model_version: str
    feature_count: int
    calibration_method: str
    threshold: float
    degraded_features: List[str] = Field(description="Features that differ from training because their state was not saved")
    supported_api_version: str


class RiskDriver(BaseModel):
    feature: str
    value: float
    shap_impact: float = Field(description="SHAP value in log-odds of the raw model score")
    direction: str


class Explanation(BaseModel):
    top_risk_drivers: List[RiskDriver]
    investigator_card: str


class PredictionResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    transaction_id: str
    request_id: str
    decision: str
    risk_level: str
    calibrated_probability: float
    fraud_probability: float = Field(description="Same as calibrated_probability; kept for older clients")
    raw_probability: float = Field(description="Model score before calibration")
    threshold: float
    risk_tiers: Dict[str, float] = Field(description="Lower bounds of the monitoring, decision and critical tiers")
    recommended_action: str
    explanation: Explanation
    warnings: List[str]
    earlier_transactions: Dict[str, int] = Field(
        description="Recorded transactions the score could build on: sent by the sender, received by the receiver"
    )
    inference_latency_ms: float
    model_version: str
    timestamp: str = Field(description="When the transaction was scored (UTC)")


class BatchPredictionResponse(BaseModel):
    processed: int
    successful: int
    predictions: List[PredictionResponse]
    batch_latency_ms: float


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str
    details: List[Dict[str, Any]] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    """Every error response has this shape."""
    error: ErrorDetail
