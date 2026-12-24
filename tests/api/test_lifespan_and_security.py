"""
Authentication, rate limiting, request limits, CORS and startup rules.
"""
import pytest

from fraud_detection.api.app import app
from fraud_detection.api.security import MAX_BODY_BYTES, ApiSettings, RateLimiter
from fraud_detection.exceptions import ConfigurationError

PREDICT = "/api/v1/predict"


@pytest.mark.parametrize("path", [PREDICT, f"{PREDICT}/batch"])
@pytest.mark.parametrize("key", ["", "wrong-key", "test-only-key-012345678", "käy"])
def test_scoring_needs_the_right_key(client, make_tx, path, key):
    tx = make_tx("TX-AUTH")
    body = tx if path == PREDICT else {"transactions": [tx]}
    response = client.post(path, json=body, headers={"X-API-Key": key.encode("utf-8")})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"
    assert app.state.engine.history.get_account_history([tx["From_Account"]]).query(
        "transaction_key == 'TX-AUTH'").empty


def test_rate_limit_counts_every_transaction_of_a_batch(client, make_tx):
    app.state.limiter = RateLimiter(3)
    batch = {"transactions": [make_tx(f"RL-{i}", From_Account="RL") for i in range(4)]}
    response = client.post(f"{PREDICT}/batch", json=batch)
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    assert app.state.engine.history.get_account_history(["RL"]).empty


def test_wrong_keys_are_limited_separately(client, make_tx):
    app.state.limiter = RateLimiter(2)
    wrong = {"X-API-Key": "wrong"}
    codes = [client.post(PREDICT, json=make_tx("RL-X"), headers=wrong).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
    assert client.post(PREDICT, json=make_tx("RL-OK", From_Account="RL-OK")).status_code == 200


def test_rate_limiter_window_and_memory():
    limiter = RateLimiter(2)
    assert limiter.allow("a", now=0) and limiter.allow("a", now=30)
    assert not limiter.allow("a", now=59.9)
    assert limiter.allow("a", now=60)
    limiter.MAX_CLIENTS = 5
    for i in range(20):
        limiter.allow(f"c{i}", now=61)
    assert len(limiter._events) == 5


def test_large_and_unsized_bodies_are_refused(client):
    big = client.post(PREDICT, content=b"x" * (MAX_BODY_BYTES + 1))
    assert big.status_code == 413
    chunked = client.post(PREDICT, content=iter([b"{}"]))
    assert chunked.status_code == 411


def test_request_id_is_kept_only_if_it_is_safe(client):
    assert client.get("/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    for bad in ("a b", "x" * 65, '{"a":1}'):
        assert client.get("/health", headers={"X-Request-ID": bad}).headers["X-Request-ID"].startswith("req_")


def test_cors_allows_only_configured_origins(client):
    allowed = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-credentials" not in allowed.headers
    assert "access-control-allow-origin" not in client.get("/health", headers={"Origin": "https://evil.example"}).headers


@pytest.mark.parametrize("name, value", [
    ("MAX_TRANSACTION_AGE_DAYS", "ninety"), ("MAX_TRANSACTION_AGE_DAYS", "0"), ("MAX_TRANSACTION_AGE_DAYS", "-1"),
    ("MAX_TRANSACTION_AGE_DAYS", "nan"), ("MAX_TRANSACTION_AGE_DAYS", "1e12"),
    ("RATE_LIMIT_PER_MINUTE", "many"), ("RATE_LIMIT_PER_MINUTE", "0"), ("RATE_LIMIT_PER_MINUTE", "-5"),
])
def test_invalid_numbers_stop_the_start(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError, match=name):
        ApiSettings.from_env()


def test_old_transactions_are_refused_if_configured(client, make_tx, monkeypatch):
    assert client.post("/api/v1/predict", json=make_tx("A", Timestamp="2001-01-01T00:00:00Z")).status_code == 200
    monkeypatch.setenv("MAX_TRANSACTION_AGE_DAYS", "90")
    assert client.post("/api/v1/predict", json=make_tx("B", Timestamp="2001-01-01T00:00:00Z")).status_code == 422


def test_production_needs_a_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ConfigurationError, match="SENTINEL_API_KEY"):
        ApiSettings.from_env()
    monkeypatch.setenv("SENTINEL_API_KEY", "short")
    with pytest.raises(ConfigurationError, match="16"):
        ApiSettings.from_env()
    monkeypatch.setenv("SENTINEL_API_KEY", "k" * 32)
    settings = ApiSettings.from_env()
    assert settings.key_is_valid("k" * 32) and not settings.key_is_valid(None)
    monkeypatch.delenv("SENTINEL_API_KEY")
    monkeypatch.setenv("ALLOW_UNAUTHENTICATED", "true")
    assert ApiSettings.from_env().api_key is None
