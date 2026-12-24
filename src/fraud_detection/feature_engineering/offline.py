"""
Offline feature computation with Polars: the reference definition of the 61 model features.

The online builders in feature_engineering/builders must give the same values; tests/test_feature_parity.py
checks this for every feature. All history features use strictly earlier rows only.

The input must contain EVERY transaction of the period, not a sample. If legitimate rows are dropped before this
step while fraud rows are kept, history features such as account_transaction_count reveal the label. Sample rows,
if needed, after the features exist.
"""
import math
from typing import Dict, List, Optional

import polars as pl

HIGH_VALUE_THRESHOLD = 10000.0
EPS = 1e-5
NO_HISTORY_SECONDS = 999999.0
ROW = "_row"

_P = "numeric__"


def with_row_order(df: pl.DataFrame) -> pl.DataFrame:
    """Sorts by time (stable) and numbers the rows. Every group below assumes this order."""
    return df.sort("Timestamp", maintain_order=True).with_row_index(ROW)


def transaction_features(df: pl.DataFrame, payment_format_frequency: Dict[str, int]) -> pl.DataFrame:
    """Features that depend only on the transaction itself."""
    paid, received, moment = pl.col("Amount_Paid"), pl.col("Amount_Received"), pl.col("Timestamp").dt
    hour, weekday = moment.hour().cast(pl.Float64), moment.weekday().cast(pl.Float64)
    return df.select(
        ROW,
        paid.alias(_P + "Amount_Paid"),
        received.alias(_P + "Amount_Received"),
        (paid > HIGH_VALUE_THRESHOLD).cast(pl.Float64).alias(_P + "is_amount_outlier"),
        paid.alias(_P + "amount_paid"),
        received.alias(_P + "amount_received"),
        (paid - received).alias(_P + "amount_difference"),
        (paid / (received + EPS)).alias(_P + "amount_ratio"),
        (paid + 1.0).log().alias(_P + "log_amount"),
        (pl.col("From_Account") == pl.col("To_Account")).cast(pl.Float64).alias(_P + "self_transfer_flag"),
        (pl.col("From_Bank") != pl.col("To_Bank")).cast(pl.Float64).alias(_P + "cross_bank_flag"),
        (paid >= HIGH_VALUE_THRESHOLD).cast(pl.Float64).alias(_P + "high_value_flag"),
        (paid == 0.0).cast(pl.Float64).alias(_P + "zero_amount_flag"),
        (pl.col("Payment_Currency") != pl.col("Receiving_Currency"))
        .cast(pl.Float64).alias(_P + "currency_mismatch_flag"),
        pl.col("Payment_Format").replace_strict(payment_format_frequency, return_dtype=pl.Float64)
        .alias(_P + "payment_format_encoded"),
        hour.alias(_P + "hour"),
        weekday.alias(_P + "weekday"),
        moment.month().cast(pl.Float64).alias(_P + "month"),
        moment.quarter().cast(pl.Float64).alias(_P + "quarter"),
        (weekday >= 6).cast(pl.Float64).alias(_P + "weekend_flag"),
        ((hour >= 8) & (hour < 18)).cast(pl.Float64).alias(_P + "business_hours_flag"),
        ((hour < 6) | (hour >= 22)).cast(pl.Float64).alias(_P + "night_transaction_flag"),
        (2 * math.pi * hour / 24.0).sin().alias(_P + "sin_hour"),
        (2 * math.pi * hour / 24.0).cos().alias(_P + "cos_hour"),
        (2 * math.pi * weekday / 7.0).sin().alias(_P + "sin_day"),
        (2 * math.pi * weekday / 7.0).cos().alias(_P + "cos_day"),
    )


def sender_features(df: pl.DataFrame) -> pl.DataFrame:
    """Features over the sender's earlier transactions. Safe to run on complete groups of senders."""
    key, paid = "From_Account", pl.col("Amount_Paid")
    prior = paid.shift(1)
    first_seen = (pl.col(ROW) == pl.col(ROW).min().over(key, "To_Account")).cast(pl.Int64)

    base = df.with_columns(
        n=pl.int_range(pl.len()).over(key).cast(pl.Float64),
        total=prior.cum_sum().over(key).fill_null(0.0),
        total_sq=(paid ** 2).shift(1).cum_sum().over(key).fill_null(0.0),
        largest=prior.cum_max().over(key).fill_null(0.0),
        smallest=prior.cum_min().over(key).fill_null(0.0),
        seconds=_seconds_since_previous(key),
        # Distinct earlier receivers, plus one for the empty "no previous receiver" slot (see BehavioralBuilder).
        unique=(first_seen.cum_sum().over(key) - first_seen + 1).cast(pl.Float64),
        lag1=prior.over(key).fill_null(0.0),
        lag2=paid.shift(2).over(key).fill_null(0.0),
        lag5=paid.shift(5).over(key).fill_null(0.0),
        mean5=prior.rolling_mean(5).over(key).fill_null(0.0),
        mean20=prior.rolling_mean(20).over(key).fill_null(0.0),
        std5=prior.rolling_std(5).over(key).fill_null(0.0),
        max5=prior.rolling_max(5).over(key).fill_null(0.0),
        min5=prior.rolling_min(5).over(key).fill_null(0.0),
        sum5=prior.rolling_sum(5).over(key).fill_null(0.0),
        sum20=prior.rolling_sum(20).over(key).fill_null(0.0),
    ).with_columns(avg=pl.col("total") / (pl.col("n") + EPS))
    base = base.with_columns(
        variance=(pl.col("total_sq") / (pl.col("n") + EPS) - pl.col("avg") ** 2).clip(lower_bound=0.0)
    )

    std = pl.col("variance").sqrt()
    return base.select(
        ROW,
        pl.col("n").alias(_P + "account_transaction_count"),
        pl.col("total").alias(_P + "account_total_paid"),
        pl.col("avg").alias(_P + "account_avg_amount"),
        pl.col("largest").alias(_P + "account_max_amount"),
        pl.col("smallest").alias(_P + "account_min_amount"),
        (paid / (pl.col("avg") + EPS)).alias(_P + "ratio_to_account_average"),
        (paid / (pl.col("largest") + EPS)).alias(_P + "ratio_to_account_max"),
        pl.col("seconds").alias(_P + "seconds_since_last_tx"),
        (pl.col("seconds") <= 300).cast(pl.Float64).alias(_P + "rapid_transfer_flag"),
        (pl.col("seconds") / 86400.0).alias(_P + "days_since_last_transaction"),
        pl.col("variance").alias(_P + "account_variance"),
        std.alias(_P + "account_std"),
        (std / (pl.col("avg") + EPS)).alias(_P + "coefficient_of_variation"),
        pl.col("n").alias(_P + "sender_out_degree"),
        pl.col("unique").alias(_P + "unique_counterparties"),
        pl.col("lag1").alias(_P + "lag_amount_1"),
        pl.col("lag2").alias(_P + "lag_amount_2"),
        pl.col("lag5").alias(_P + "lag_amount_5"),
        pl.col("mean5").alias(_P + "rolling_mean_5"),
        pl.col("mean20").alias(_P + "rolling_mean_20"),
        pl.col("std5").alias(_P + "rolling_std_5"),
        pl.col("max5").alias(_P + "rolling_max_5"),
        pl.col("min5").alias(_P + "rolling_min_5"),
        pl.col("sum5").alias(_P + "rolling_sum_5"),
        pl.col("sum20").alias(_P + "rolling_sum_20"),
        (paid - pl.col("lag1")).alias(_P + "amount_diff_lag1"),
        (paid - pl.col("mean5")).alias(_P + "amount_diff_rolling5"),
    )


def receiver_features(df: pl.DataFrame) -> pl.DataFrame:
    """Features over earlier transactions into the receiver. Safe to run on complete groups of receivers."""
    key = "To_Account"
    return df.select(
        ROW,
        pl.col("Amount_Received").shift(1).cum_sum().over(key).fill_null(0.0).alias(_P + "account_total_received"),
        pl.int_range(pl.len()).over(key).cast(pl.Float64).alias(_P + "receiver_in_degree"),
        _seconds_since_previous(key).alias(_P + "receiver_seconds_since_last_tx"),
    ).with_columns(
        (pl.col(_P + "receiver_seconds_since_last_tx") <= 300).cast(pl.Float64).alias(_P + "receiver_rapid_flag")
    )


def population_features(df: pl.DataFrame) -> pl.DataFrame:
    """Running totals over all earlier transactions. Needs the complete, ordered dataset."""
    paid = pl.col("Amount_Paid")
    n = pl.int_range(pl.len()).cast(pl.Float64)
    mean = paid.shift(1).cum_sum().fill_null(0.0) / (n + EPS)
    variance = ((paid ** 2).shift(1).cum_sum().fill_null(0.0) / (n + EPS) - mean ** 2).clip(lower_bound=0.0)
    return df.select(
        ROW,
        ((paid - mean) / (variance.sqrt() + EPS)).alias(_P + "amount_zscore"),
        *[
            pl.int_range(pl.len()).over(column).cast(pl.Float64).alias(name)
            for column, name in (("From_Bank", "_bank"), ("Payment_Format", "_format"), ("Payment_Currency", "_currency"))
        ],
    )


def combine(
    transaction: pl.DataFrame, sender: pl.DataFrame, receiver: pl.DataFrame, population: pl.DataFrame,
    feature_order: Optional[List[str]] = None,
) -> pl.DataFrame:
    """Joins the feature groups on the row number and adds the features that need more than one group."""
    denominator = pl.col(_P + "account_transaction_count") + EPS
    joined = (
        transaction.join(sender, on=ROW).join(receiver, on=ROW).join(population, on=ROW).sort(ROW)
        .with_columns(
            (pl.col(_P + "account_total_paid") - pl.col(_P + "account_total_received"))
            .alias(_P + "account_net_flow"),
            (pl.col("_bank") / denominator).alias(_P + "bank_fraud_rate"),
            (pl.col("_format") / denominator).alias(_P + "payment_format_risk"),
            (pl.col("_currency") / denominator).alias(_P + "currency_risk"),
        ).drop("_bank", "_format", "_currency")
    )
    return joined.select(ROW, *feature_order) if feature_order else joined


def compute_offline_features(
    df: pl.DataFrame, payment_format_frequency: Dict[str, int], feature_order: Optional[List[str]] = None
) -> pl.DataFrame:
    """Computes all features for a complete dataset that fits in memory. Rows are returned in time order."""
    ordered = with_row_order(df)
    return combine(
        transaction_features(ordered, payment_format_frequency), sender_features(ordered),
        receiver_features(ordered), population_features(ordered), feature_order,
    )


def _seconds_since_previous(key: str) -> pl.Expr:
    moment = pl.col("Timestamp")
    return (
        (moment - moment.shift(1).over(key)).dt.total_seconds().cast(pl.Float64).fill_null(NO_HISTORY_SECONDS)
    )
