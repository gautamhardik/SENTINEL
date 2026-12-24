"""
Behaviour of the public API with the real model.
"""
import uuid
from datetime import timedelta

import pytest

from fraud_detection.api.app import app
from fraud_detection.api.dependencies import get_engine
from fraud_detection.exceptions import HistoryStoreError
from fraud_detection.utils import utc_now

PREDICT = "/api/v1/predict"


@pytest.fixture
def payload(make_tx):
    """A valid payload with fresh ids, so tests do not share history."""
    def build(**overrides):
        run = uuid.uuid4().hex[:10]
        return make_tx(f"TX-{run}", **{"From_Account": f"S-{run}", "To_Account": f"R-{run}", **overrides})
    return build


def test_predict_returns_a_consistent_result(client, payload):
    tx = payload(Payment_Format="ACH Outbound", Amount_Paid=5000.0, Amount_Received=5000.0)
    response = client.post(PREDICT, json=tx)
    body = response.json()
    assert response.status_code == 200, body
    assert body["transaction_id"] == tx["transaction_id"]
    assert body["calibrated_probability"] == body["fraud_probability"] != body["raw_probability"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert set(body["risk_tiers"]) == {"monitoring", "decision", "critical"}
    flagged = body["calibrated_probability"] >= body["threshold"]
    assert body["decision"].startswith("FLAGGED") == flagged
    assert (body["recommended_action"] in ("HOLD_FOR_MANUAL_INVESTIGATION", "DECLINE_IMMEDIATELY")) == flagged
    drivers = body["explanation"]["top_risk_drivers"]
    assert drivers and all((d["shap_impact"] > 0) == (d["direction"] == "RISK_INCREASING") for d in drivers)
    assert body["risk_level"] in body["explanation"]["investigator_card"]


def test_payment_format_changes_the_score(client, payload):
    """It is the model's strongest feature and used to be served as a constant."""
    scores = {
        name: client.post(PREDICT, json=payload(Payment_Format=name)).json()["raw_probability"]
        for name in ("ACH", "Wire Transfer")
    }
    assert scores["ACH"] > 10 * scores["Wire Transfer"]


@pytest.mark.parametrize("change", [
    {"Amount_Paid": 0}, {"Amount_Paid": -5}, {"Amount_Paid": 1e13}, {"Amount_Paid": "abc"},
    {"From_Account": "   "}, {"From_Account": "a" * 101}, {"To_Bank": "x\ny"}, {"From_Bank": "nul\u0000"},
    {"Payment_Format": "Barter"}, {"Payment_Currency": "XXX"},
    {"Timestamp": "not a date"}, {"Timestamp": "now"}, {"Timestamp": "2026-08-11"}, {"Timestamp": 1754900000},
    {"Timestamp": ""},
])
def test_invalid_values_are_rejected(client, payload, change):
    response = client.post(PREDICT, json={**payload(), **change})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"][0]["loc"][-1] in change


@pytest.mark.parametrize("literal", ["Infinity", "NaN", "1e999"])
def test_non_finite_amounts_are_rejected(client, payload, literal):
    import json
    text = json.dumps(payload(Amount_Paid=123.25)).replace("123.25", literal)
    response = client.post(PREDICT, content=text, headers={"Content-Type": "application/json"})
    assert response.status_code == 422


def test_missing_and_unknown_fields_are_rejected(client, payload):
    incomplete = payload()
    del incomplete["Payment_Format"]
    assert client.post(PREDICT, json=incomplete).status_code == 422
    assert client.post(PREDICT, json={**payload(), "is_amount_outlier": 0}).status_code == 422
    malformed = client.post(PREDICT, content="{", headers={"Content-Type": "application/json"})
    assert malformed.status_code == 422 and malformed.json()["error"]["code"] == "VALIDATION_ERROR"


def test_future_timestamp_is_rejected_and_offsets_are_converted(client, payload):
    future = (utc_now() + timedelta(minutes=10)).isoformat()
    assert client.post(PREDICT, json=payload(Timestamp=future)).status_code == 422
    for stamp in ("2026-08-11T12:00:00Z", "2026-08-11T17:30:00+05:30", "2026-08-11 12:00:00"):
        assert client.post(PREDICT, json=payload(Timestamp=stamp)).status_code == 200


def test_replay_gives_the_same_score_and_reused_id_is_a_conflict(client, payload):
    tx = payload()
    first, second = client.post(PREDICT, json=tx).json(), client.post(PREDICT, json=tx).json()
    assert first["raw_probability"] == second["raw_probability"]
    conflict = client.post(PREDICT, json={**tx, "Amount_Paid": 9999.0})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "DUPLICATE_TRANSACTION_ID"


def test_backdated_transaction_is_reported(client, payload):
    tx = payload(Timestamp="2026-08-11T12:00:00")
    client.post(PREDICT, json=tx)
    earlier = client.post(PREDICT, json=payload(From_Account=tx["From_Account"], Timestamp="2026-08-01T12:00:00"))
    assert "earlier than 1 transaction" in earlier.json()["warnings"][0]
    assert earlier.json()["earlier_transactions"] == {"sender": 1, "receiver": 0}


def test_batch_keeps_order_and_validates(client, payload):
    items = [payload(Payment_Format=f) for f in ("ACH", "Wire", "Cheque")]
    body = client.post(f"{PREDICT}/batch", json={"transactions": items, "include_explanations": False}).json()
    assert body["processed"] == 3
    assert [p["transaction_id"] for p in body["predictions"]] == [t["transaction_id"] for t in items]
    assert all(p["explanation"]["top_risk_drivers"] == [] for p in body["predictions"])
    assert client.post(f"{PREDICT}/batch", json={"transactions": []}).status_code == 422
    too_many = client.post(f"{PREDICT}/batch", json={"transactions": [payload()] * 501})
    assert too_many.status_code == 422


def test_batch_with_a_reused_id_records_nothing(client, payload):
    good, tx = payload(), payload()
    response = client.post(f"{PREDICT}/batch", json={"transactions": [good, tx, {**tx, "Amount_Paid": 7.0}]})
    assert response.status_code == 409
    history = app.state.engine.history.get_account_history([good["From_Account"], tx["From_Account"]])
    assert history.empty


class _FailingEngine:
    def __init__(self, error):
        self.error = error

    def predict(self, *args, **kwargs):
        raise self.error


@pytest.mark.parametrize("error, status, code", [
    (HistoryStoreError("password=hunter2 host=db"), 503, "HISTORY_STORE_UNAVAILABLE"),
    (RuntimeError("password=hunter2"), 500, "INTERNAL_ERROR"),
])
def test_internal_errors_do_not_leak_details(client, payload, error, status, code):
    app.dependency_overrides[get_engine] = lambda: _FailingEngine(error)
    response = client.post(PREDICT, json=payload(), headers={"Origin": "http://localhost:3000"})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert "hunter2" not in response.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_unknown_path_uses_the_common_error_shape(client):
    assert client.get("/nope").json()["error"]["code"] == "HTTP_404"


def test_health_information_and_metrics(client, payload):
    assert client.get("/health").json()["status"] == "healthy"
    for path in ("/ready", "/health/ready"):
        assert client.get(path).json() == {"status": "ready", "model_loaded": True, "database_ready": True}
    info = client.get("/api/v1/model/info").json()
    assert info["algorithm"] == "LGBMClassifier" and info["feature_count"] == 61
    assert info["degraded_features"] == []  # every feature has its true training state
    assert client.get("/api/v1/features").json() == {"raw_feature_count": 11, "processed_feature_count": 61}
    before = client.get("/metrics").json()["total_predictions"]
    client.post(PREDICT, json=payload())
    client.post(PREDICT, json={**payload(), "Amount_Paid": -1})
    assert client.get("/metrics").json()["total_predictions"] == before + 1


def test_readiness_fails_when_the_history_store_fails(client, monkeypatch):
    monkeypatch.setattr(app.state.engine.history, "ping", lambda: False)
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json()["database_ready"] is False
    assert client.get("/health").status_code == 200
