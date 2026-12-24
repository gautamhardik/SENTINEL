"""
FastAPI dependencies.
"""
from typing import Optional

from fastapi import Header, Request

from fraud_detection.exceptions import FraudDetectionBaseException
from fraud_detection.inference import PredictionEngine


class ServiceNotReadyError(FraudDetectionBaseException):
    """Raised when a request arrives before the engine is loaded."""


class UnauthorizedError(FraudDetectionBaseException):
    """Raised when the API key is missing or wrong."""


class RateLimitedError(FraudDetectionBaseException):
    """Raised when a client sends too many requests."""


async def get_engine(request: Request) -> PredictionEngine:
    """Returns the engine created at startup."""
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise ServiceNotReadyError("The prediction engine is not loaded.")
    return engine


def client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def charge_rate_limit(request: Request, cost: int = 1) -> None:
    """Counts a request, or the extra items of a batch, against the client's limit."""
    if not request.app.state.limiter.allow(client_id(request), cost):
        raise RateLimitedError("Too many requests.")


async def require_api_key(request: Request, x_api_key: Optional[str] = Header(None, alias="X-API-Key")) -> None:
    """Checks the API key, then charges the client's rate limit."""
    if not request.app.state.settings.key_is_valid(x_api_key):
        # Counted separately, so that wrong keys cannot use up the allowance of a client with a valid key. This only
        # limits load; what makes guessing hopeless is the length of the key.
        if not request.app.state.limiter.allow(f"denied:{client_id(request)}"):
            raise RateLimitedError("Too many requests.")
        raise UnauthorizedError("Missing or invalid X-API-Key header.")
    charge_rate_limit(request)
