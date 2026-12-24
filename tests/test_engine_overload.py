"""
PredictionEngine inputs: raw transactions and ready-made feature rows.
"""
import pandas as pd
import pytest

from fraud_detection.exceptions import FeatureValidationError


def test_dict_and_one_row_frame_give_the_same_score(engine, make_tx):
    from_dict = engine.predict(make_tx())
    from_frame = engine.predict(pd.DataFrame([make_tx()]))  # a replay of the same transaction
    assert from_dict.raw_probability == from_frame.raw_probability
    assert 0.0 <= from_dict.calibrated_probability <= 1.0


def test_feature_rows_are_scored_but_not_recorded(engine, make_tx):
    features = engine.service.online_feature_service.build_features_single(make_tx())
    session = engine.predict(features)
    assert engine.history.get_account_history(["ACC_A"]).empty
    assert session.raw_probability == engine.predict(make_tx()).raw_probability


@pytest.mark.parametrize("field", ["transaction_id", "Amount_Paid", "Timestamp", "Payment_Currency"])
def test_missing_fields_are_never_filled_in(engine, make_tx, field):
    tx = make_tx()
    with pytest.raises(FeatureValidationError, match=field):
        engine.predict({k: v for k, v in tx.items() if k != field})
    with pytest.raises(FeatureValidationError, match=field):
        engine.predict({**tx, field: None})
    assert engine.history.get_account_history(["ACC_A"]).empty


def test_incomplete_feature_rows_are_refused(engine, make_tx):
    features = engine.service.online_feature_service.build_features_single(make_tx())
    with pytest.raises(FeatureValidationError):
        engine.predict(features.drop(columns="numeric__hour"))


def test_predict_takes_exactly_one_row(engine, make_tx):
    with pytest.raises(FeatureValidationError):
        engine.predict(pd.DataFrame([make_tx("A"), make_tx("B")]))
