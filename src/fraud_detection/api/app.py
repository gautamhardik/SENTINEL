"""
FastAPI application: health checks, model information and transaction scoring.
"""
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from fraud_detection import EngineFactory, HistoryRepository, PredictionEngine, __version__
from fraud_detection.api.dependencies import (
    RateLimitedError,
    ServiceNotReadyError,
    UnauthorizedError,
    charge_rate_limit,
    get_engine,
    require_api_key,
)
from fraud_detection.api.schemas import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    ErrorResponse,
    Explanation,
    HealthResponse,
    ModelInfoResponse,
    PredictionRequest,
    PredictionResponse,
    ReadinessResponse,
    RiskDriver,
)
from fraud_detection.api.security import MAX_BODY_BYTES, ApiSettings, RateLimiter
from fraud_detection.core import PredictionSession
from fraud_detection.exceptions import (
    DuplicateTransactionError,
    FeatureValidationError,
    FraudDetectionBaseException,
    HistoryStoreError,
)
from fraud_detection.utils import generate_request_id, utc_now

logger = logging.getLogger("fraud_detection.api")

_REQUEST_ID = re.compile(r"[A-Za-z0-9._\-]{1,64}")

# Errors the caller can act on: status, code, and whether the message is safe to return.
_ERRORS: Dict[type, tuple] = {
    FeatureValidationError: (422, "VALIDATION_ERROR", True),
    DuplicateTransactionError: (409, "DUPLICATE_TRANSACTION_ID", True),
    UnauthorizedError: (401, "UNAUTHORIZED", True),
    RateLimitedError: (429, "RATE_LIMITED", True),
    ServiceNotReadyError: (503, "SERVICE_UNAVAILABLE", True),
    HistoryStoreError: (503, "HISTORY_STORE_UNAVAILABLE", False),
}
_GENERIC_MESSAGES = {
    "HISTORY_STORE_UNAVAILABLE": "The transaction history store is unavailable, so the transaction was not scored.",
    "INTERNAL_ERROR": "The request could not be processed.",
}


class Metrics:
    """Process-local counters."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started = time.monotonic()
        self.transactions_scored = 0

    def add(self, count: int) -> None:
        with self._lock:
            self.transactions_scored += count


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Loads and warms up the engine. A bad model stops the startup; a missing database only fails readiness."""
    engine = EngineFactory.create(history_repository=HistoryRepository())
    engine.warmup()
    engine.history.ping()  # creates the schema now if possible, instead of during the first request
    app.state.engine = engine
    try:
        yield
    finally:
        app.state.engine = None
        engine.history.close()


settings = ApiSettings.from_env()

app = FastAPI(
    title="Sentinel Risk Engine API",
    description="Scores a financial transaction with a calibrated LightGBM model and explains the score.",
    version=__version__,
    lifespan=lifespan,
)
app.state.engine = None
app.state.settings = settings
app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
app.state.metrics = Metrics()


# ------------------------------------------------------------------ middleware and errors

def error_response(
    request: Request, status: int, code: str, message: str, details: Optional[List[Dict[str, Any]]] = None
) -> JSONResponse:
    headers = {401: {"WWW-Authenticate": "X-API-Key"}, 429: {"Retry-After": "60"}}.get(status)
    request_id = getattr(request.state, "request_id", "unknown")
    body = {"error": {"code": code, "message": message, "request_id": request_id, "details": details or []}}
    return JSONResponse(status_code=status, content=body, headers=headers)


@app.middleware("http")
async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Assigns the request id, enforces the body size limit and turns unexpected errors into a plain 500."""
    supplied = request.headers.get("X-Request-ID", "")
    request.state.request_id = supplied if _REQUEST_ID.fullmatch(supplied) else generate_request_id()
    started = time.perf_counter()

    length = request.headers.get("content-length")
    if "transfer-encoding" in request.headers:
        response: Response = error_response(request, 411, "LENGTH_REQUIRED", "Send a Content-Length header.")
    elif length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
        response = error_response(request, 413, "PAYLOAD_TOO_LARGE", f"The body may have {MAX_BODY_BYTES} bytes.")
    else:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error in request %s", request.state.request_id)
            response = error_response(request, 500, "INTERNAL_ERROR", _GENERIC_MESSAGES["INTERNAL_ERROR"])

    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Response-Time-Ms"] = f"{(time.perf_counter() - started) * 1000:.2f}"
    return response


# Added last, so it wraps everything above and error responses carry CORS headers too.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)


@app.exception_handler(RequestValidationError)
async def on_invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": [str(part) for part in e.get("loc", ())], "msg": str(e.get("msg", "")).removeprefix("Value error, "), "type": str(e.get("type", ""))}
        for e in exc.errors()
    ]
    return error_response(request, 422, "VALIDATION_ERROR", "Invalid transaction payload", details)


@app.exception_handler(StarletteHTTPException)
async def on_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return error_response(request, exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))


@app.exception_handler(FraudDetectionBaseException)
async def on_package_error(request: Request, exc: FraudDetectionBaseException) -> JSONResponse:
    status, code, expose = _ERRORS.get(type(exc), (500, "INTERNAL_ERROR", False))
    if status >= 500:
        logger.error("Request %s failed: %s", request.state.request_id, exc, exc_info=exc)
    return error_response(request, status, code, str(exc) if expose else _GENERIC_MESSAGES[code])


# ------------------------------------------------------------------ health and information

@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check() -> HealthResponse:
    """Liveness: the process answers requests. Async, so it does not wait for a thread while scoring is busy."""
    return HealthResponse(status="healthy", timestamp=utc_now().isoformat() + "Z")


@app.get("/ready", response_model=ReadinessResponse, tags=["Health"])
@app.get("/health/ready", response_model=ReadinessResponse, tags=["Health"])
def readiness_probe(request: Request, response: Response) -> ReadinessResponse:
    """Readiness: the model is loaded and the history store answers."""
    engine: Optional[PredictionEngine] = request.app.state.engine
    database_ready = engine is not None and engine.history.ping()
    if not database_ready:
        response.status_code = 503
    return ReadinessResponse(
        status="ready" if database_ready else "not_ready", model_loaded=engine is not None, database_ready=database_ready
    )


@app.get("/metrics", tags=["Health"])
def get_metrics(request: Request) -> Dict[str, float]:
    """Counters of this process."""
    metrics: Metrics = request.app.state.metrics
    return {
        "uptime_seconds": round(time.monotonic() - metrics.started, 2),
        "total_predictions": metrics.transactions_scored,
    }


@app.get("/api/v1/model", response_model=ModelInfoResponse, tags=["Metadata"])
@app.get("/api/v1/model/info", response_model=ModelInfoResponse, tags=["Metadata"])
def get_model_info(engine: PredictionEngine = Depends(get_engine)) -> ModelInfoResponse:
    """Describes the deployed model."""
    service = engine.service
    return ModelInfoResponse(
        model_name=f"Sentinel {type(service.model).__name__}",
        algorithm=type(service.model).__name__,
        model_version=service.metadata["version"],
        feature_count=len(service.feature_order),
        calibration_method="Isotonic Regression",
        threshold=service.threshold_engine.optimal_threshold,
        degraded_features=service.online_feature_service.degraded_features,
        supported_api_version=__version__,
    )


@app.get("/api/v1/features", tags=["Metadata"])
def get_feature_counts(engine: PredictionEngine = Depends(get_engine)) -> Dict[str, int]:
    """Number of raw input fields and of engineered model features."""
    return {
        "raw_feature_count": len(engine.service.raw_features),
        "processed_feature_count": len(engine.service.feature_order),
    }


@app.get("/api/v1/version", tags=["Metadata"])
@app.get("/api/v1/info", tags=["Metadata"])
def get_version() -> Dict[str, str]:
    """Package and API version."""
    return {"package_version": __version__, "api_version": __version__}


# ------------------------------------------------------------------ scoring

_SCORING_ERRORS: Dict[Any, Dict[str, Any]] = {
    status: {"model": ErrorResponse} for status in (401, 409, 413, 422, 429, 500, 503)
}


@app.post(
    "/api/v1/predict", response_model=PredictionResponse, tags=["Scoring"],
    dependencies=[Depends(require_api_key)], responses=_SCORING_ERRORS,
)
def predict_single_transaction(
    payload: PredictionRequest, request: Request, engine: PredictionEngine = Depends(get_engine)
) -> PredictionResponse:
    """Scores one transaction and records it in the history store."""
    session = engine.predict(payload.to_raw_dict(), request_id=request.state.request_id)
    request.app.state.metrics.add(1)
    return to_response(payload.transaction_id, session)


@app.post(
    "/api/v1/predict/batch", response_model=BatchPredictionResponse, tags=["Scoring"],
    dependencies=[Depends(require_api_key)], responses=_SCORING_ERRORS,
)
def predict_batch_transactions(
    payload: BatchPredictionRequest, request: Request, engine: PredictionEngine = Depends(get_engine)
) -> BatchPredictionResponse:
    """Scores up to 500 transactions in time order. Either all of them are recorded or none."""
    started = time.perf_counter()
    charge_rate_limit(request, len(payload.transactions) - 1)  # the request itself was already counted once
    sessions = engine.predict_batch(
        [tx.to_raw_dict() for tx in payload.transactions], payload.include_explanations, request.state.request_id
    )
    request.app.state.metrics.add(len(sessions))
    return BatchPredictionResponse(
        processed=len(sessions),
        successful=len(sessions),
        predictions=[to_response(tx.transaction_id, s) for tx, s in zip(payload.transactions, sessions)],
        batch_latency_ms=round((time.perf_counter() - started) * 1000, 2),
    )


def to_response(transaction_id: str, session: PredictionSession) -> PredictionResponse:
    probability = round(session.calibrated_probability, 6)
    return PredictionResponse(
        transaction_id=transaction_id,
        request_id=session.request_id,
        decision=session.decision,
        risk_level=session.risk_level.value,
        calibrated_probability=probability,
        fraud_probability=probability,
        raw_probability=round(session.raw_probability, 6),
        threshold=round(session.threshold, 6),
        risk_tiers=session.risk_tiers,
        recommended_action=session.recommended_action,
        explanation=Explanation(
            top_risk_drivers=[RiskDriver(**driver) for driver in session.top_risk_drivers],
            investigator_card=session.investigator_card,
        ),
        warnings=session.warnings,
        earlier_transactions=session.earlier_transactions,
        inference_latency_ms=round(session.total_latency_ms, 2),
        model_version=session.model_version,
        timestamp=session.timestamp,
    )
