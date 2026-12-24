"""
Features of accounts without history, as in training.
"""
from fraud_detection.core import RawTransaction


def test_cold_start_features(engine, make_tx):
    service = engine.service.online_feature_service
    row = service.build_features_single(make_tx(Amount_Paid=500.0)).iloc[0]
    for name in ("account_transaction_count", "account_avg_amount", "lag_amount_1", "rolling_mean_5",
                 "account_total_received", "receiver_in_degree"):
        assert row[f"numeric__{name}"] == 0.0, name
    assert row["numeric__seconds_since_last_tx"] == 999999.0
    assert row["numeric__rapid_transfer_flag"] == 0.0
    assert row["numeric__unique_counterparties"] == 1.0
    assert row["numeric__payment_format_encoded"] == 15000779.0  # ACH in the training period


def test_building_features_alone_records_nothing(engine, make_tx):
    service = engine.service.online_feature_service
    service.build_features_single(make_tx())
    assert engine.history.get_account_history(["ACC_A"]).empty
    service.record_and_build([RawTransaction.from_dict(make_tx())])
    assert len(engine.history.get_account_history(["ACC_A"])) == 1
