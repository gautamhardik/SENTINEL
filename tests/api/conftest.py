import pytest
from fastapi.testclient import TestClient

from fraud_detection.api.app import app
from fraud_detection.api.security import ApiSettings, RateLimiter

API_KEY = "test-only-key-0123456789"


@pytest.fixture(scope="session")
def _started_app():
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def client(_started_app):
    """A client with a valid API key, a fresh rate limit and default settings."""
    state = app.state
    state.settings = ApiSettings(API_KEY, ["http://localhost:3000"], 10_000)
    state.limiter = RateLimiter(10_000)
    _started_app.headers["X-API-Key"] = API_KEY
    yield _started_app
    app.dependency_overrides.clear()
