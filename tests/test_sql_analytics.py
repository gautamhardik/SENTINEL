"""
Data cleaning and data quality checks.
"""
import polars as pl

from src.data.cleaner import clean_transaction_data
from src.data.validator import compute_enterprise_quality_dimensions, validate_domain_rules

RAW = pl.DataFrame({
    "Timestamp": ["2022/08/01 00:01", "2022/08/01 00:01", "2022/08/01 00:02", "bad"],
    "From Bank": [1, 1, 1, 1], "Account": ["A ", "A ", "B", "C"], "To Bank": [2, 2, 2, 2],
    "Account_duplicated_0": ["X", "X", "Y", "Z"], "Amount Received": [5.0, 5.0, 6.0, 7.0],
    "Receiving Currency": ["Euro"] * 4, "Amount Paid": [5.0, 5.0, 6.0, -7.0], "Payment Currency": ["Euro"] * 4,
    "Payment Format": ["ACH"] * 4, "Is Laundering": [0, 0, 1, 0],
})


def test_duplicates_are_removed_before_ids_are_assigned():
    clean, metrics, log = clean_transaction_data(RAW)
    assert metrics["removed_duplicates"] == 1 and clean.height == 3
    assert clean["TransactionID"].to_list() == ["TX_1", "TX_2", "TX_3"]
    assert clean["From_Account"].to_list() == ["A", "B", "C"]
    assert "1 could not be parsed" in log["Action"][2]


def test_quality_scores_come_from_the_data():
    clean = clean_transaction_data(RAW)[0]
    assert validate_domain_rules(clean)["negative_amounts"]["count"] == 1
    scores = dict(compute_enterprise_quality_dimensions(clean, 1).select("Dimension", "Score (%)").iter_rows())
    assert scores["Validity (worst rule)"] == "66.67"
    assert scores["Accuracy"] == "N/A"


def test_infinite_amounts_are_counted():
    frame = pl.DataFrame({"Amount_Paid": [1.0, float("inf"), float("nan"), None]})
    assert validate_domain_rules(frame)["nan_inf_amounts"]["count"] == 3
