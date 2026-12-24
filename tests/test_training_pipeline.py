"""
Feature computation and training scripts, run on a small synthetic dataset.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import numpy as np
import polars as pl
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compute_features_large as compute  # noqa: E402
import profile_and_clean_large as cleaning  # noqa: E402
import train_and_validate_large as train  # noqa: E402

from fraud_detection import EngineFactory, HistoryRepository  # noqa: E402
from fraud_detection.artifacts import ArtifactManager  # noqa: E402
from fraud_detection.config import AppConfig  # noqa: E402
from fraud_detection.feature_engineering import offline  # noqa: E402

ORDER = json.loads((ROOT / "models/champion/feature_order_v1.json").read_text())


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    """6,000 rows; fraud is about 2% and more likely for ACH and for large amounts."""
    rng, n = np.random.default_rng(3), 6000
    formats = rng.choice(["ACH", "Cheque", "Wire"], n, p=[0.3, 0.5, 0.2])
    amount = np.round(rng.lognormal(6, 1.5, n), 2)
    fraud = rng.random(n) < np.where((formats == "ACH") & (amount > 800), 0.12, 0.004)
    start = datetime(2022, 8, 1)
    frame = pl.DataFrame({
        "Timestamp": [start + timedelta(minutes=int(m)) for m in np.sort(rng.integers(0, 60 * 24 * 90, n))],
        "From_Bank": rng.integers(1, 6, n), "From_Account": [f"A{i}" for i in rng.integers(0, 200, n)],
        "To_Bank": rng.integers(1, 6, n), "To_Account": [f"A{i}" for i in rng.integers(0, 200, n)],
        "Amount_Received": amount, "Receiving_Currency": ["US Dollar"] * n, "Amount_Paid": amount,
        "Payment_Currency": rng.choice(["US Dollar", "Euro"], n), "Payment_Format": formats,
        "Is_Laundering": fraud.astype(np.int8),
    }).with_columns(TransactionID=pl.format("TX_{}", pl.int_range(pl.len())))
    path = tmp_path_factory.mktemp("data") / "clean.parquet"
    frame.write_parquet(path)
    return path, frame


@pytest.fixture(scope="module")
def built(dataset, tmp_path_factory):
    out = tmp_path_factory.mktemp("features")
    compute.build_features(
        dataset[0], out, ORDER, keep_one_in=4, partitions=5, chunk_rows=700, keep_one_in_later=2)
    return out, pl.read_parquet(out / "features_fraud.parquet"), json.loads((out / "feature_registry.json").read_text())


RAW_HEADER = ("Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,Amount Paid,"
              "Payment Currency,Payment Format,Is Laundering\n")


def test_cleaning_keeps_order_types_and_counts(tmp_path):
    raw = tmp_path / "raw.csv"
    raw.write_text(
        RAW_HEADER + "2022/08/01 00:18,03196,B1,020,B2,9.5,Euro,10.25,US Dollar,Cheque,0\n"
        "2022/08/01 00:15,020,A1,03196,A2,7,US Dollar,7,US Dollar,ACH,1\n", encoding="utf-8")
    profile = cleaning.clean(raw, tmp_path / "out")
    table = pl.read_parquet(tmp_path / "out/transactions_clean.parquet")
    assert table["TransactionID"].to_list() == ["TX_1", "TX_2"]
    assert table["Timestamp"].to_list() == [datetime(2022, 8, 1, 0, 18), datetime(2022, 8, 1, 0, 15)]
    assert table["From_Bank"].to_list() == [3196, 20]
    assert table["Amount_Paid"].to_list() == [10.25, 7.0] and table["Amount_Received"].to_list() == [9.5, 7.0]
    assert profile["total_rows"] == 2 and profile["laundering_count"] == 1
    assert profile["days"] == [{"day": "2022-08-01", "rows": 2, "laundering": 1}]


def test_cleaning_rejects_missing_values(tmp_path):
    raw = tmp_path / "raw.csv"
    raw.write_text(RAW_HEADER + "2022/08/01 00:18,1,B1,2,B2,9.5,Euro,,US Dollar,Cheque,0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing_Amount_Paid"):
        cleaning.clean(raw, tmp_path / "out")


def test_calendar_features_cannot_influence_the_model(built):
    parts = train.split_by_time(built[1], built[2]["total_rows"], 0.70, 0.15)
    model = train.fit_model(parts["train"], ORDER, {"n_estimators": 20}, 1)
    gain = dict(zip(ORDER, model.booster_.feature_importance("gain")))
    assert all(gain[name] == 0 for name in train.CALENDAR_FEATURES) and sum(gain.values()) > 0


def test_partitioned_features_equal_the_reference(dataset, built):
    _, features, info = built
    reference = offline.compute_offline_features(dataset[1], info["payment_format_frequency"], ORDER)
    expected = reference.join(features.select("_row"), on="_row", how="semi").select(ORDER).to_numpy()
    np.testing.assert_allclose(features.select(ORDER).to_numpy(), expected, rtol=1e-6, atol=1e-6)


def test_sampling_keeps_all_fraud_and_the_weights_restore_the_total(dataset, built):
    out, features, info = built
    assert features["Is_Laundering"].sum() == dataset[1]["Is_Laundering"].sum() == info["fraud_rows"]
    assert features["sample_weight"].sum() == pytest.approx(info["total_rows"], rel=0.02)
    assert features.height < info["total_rows"]
    assert sum(info["payment_format_frequency"].values()) == int(info["total_rows"] * 0.7)
    assert info["population_baseline"]["all"]["count"] == info["total_rows"]
    assert set(info["population_baseline"]["currency"]) == {"USD", "EUR"}
    assert not (out / "_work").exists()


def test_later_periods_keep_more_legitimate_rows(built):
    _, features, info = built
    legitimate = features.filter(pl.col("Is_Laundering") == 0)
    early = pl.col("_row") < int(info["total_rows"] * 0.7)
    assert set(legitimate.filter(early)["sample_weight"]) == {4.0}
    assert set(legitimate.filter(~early)["sample_weight"]) == {2.0}
    assert features["_row"].is_sorted() and features["_row"].n_unique() == features.height


def test_an_interrupted_run_can_be_resumed(dataset, built, tmp_path, monkeypatch):
    def run(**more):
        return compute.build_features(
            dataset[0], tmp_path, ORDER, keep_one_in=4, partitions=5, chunk_rows=700, keep_one_in_later=2, **more)

    monkeypatch.setattr(compute, "population_baseline", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run()
    monkeypatch.undo()
    with pytest.raises(FileExistsError, match="resume"):
        run()
    monkeypatch.setattr(compute, "order_and_partition", lambda *_: 1 / 0)  # must not be repeated
    run(resume=True)
    assert pl.read_parquet(tmp_path / "features_fraud.parquet").equals(built[1])


def test_split_is_ordered_and_complete(built):
    parts = train.split_by_time(built[1], built[2]["total_rows"], 0.70, 0.15)
    bounds = [(p["Timestamp"].min(), p["Timestamp"].max()) for p in parts.values()]
    assert all(a[1] <= b[0] for a, b in zip(bounds, bounds[1:]))
    assert sum(p.height for p in parts.values()) == built[1].height


def test_the_tail_of_the_simulation_is_cut(built):
    end = built[1]["Timestamp"].max() - timedelta(days=5)
    lazy, total = train.usable_period(built[1], built[2]["total_rows"], end.isoformat())
    kept = lazy.collect()
    assert kept["Timestamp"].max() < end and kept["_row"].max() < total < built[2]["total_rows"]
    assert built[1].filter(pl.col("_row") >= total)["Timestamp"].min() >= end
    assert train.usable_period(built[1], 6000, None)[1] == 6000


def test_threshold_minimises_cost_by_brute_force():
    rng = np.random.default_rng(0)
    probability = np.round(rng.random(400), 2)
    y = (rng.random(400) < probability * 0.3).astype(int)
    weight = np.where(y == 1, 1.0, 7.0)
    chosen = train.choose_threshold(y, probability, weight, 500, 15)
    costs = {t: train.expected_cost(y, probability >= t, weight, 500, 15) for t in np.unique(probability[probability > 0])}
    assert costs[chosen] == min(costs.values())


def test_candidate_is_saved_served_and_never_live_by_itself(built, tmp_path):
    config = yaml.safe_load((ROOT / "configs/ml_config.yaml").read_text(encoding="utf-8"))
    space = yaml.safe_load((ROOT / "configs/hyperparameters.yaml").read_text(encoding="utf-8"))["lightgbm"]
    space["n_estimators"] = {"low": 20, "high": 40}  # keep the test fast; the other bounds are the real ones
    artifacts, metadata = train.train_candidate(built[1], built[2], config, space, trials=1)
    test = metadata["test_period"]
    assert test["fraud_rate"] == pytest.approx(0.02, abs=0.015)  # the true rate, not the enriched one
    assert set(metadata["gates"]) == {"pr_auc_lift", "calibration", "cheaper_than_trivial_policies"}

    models = tmp_path / "models"
    registry = train.save_candidate(artifacts, models, "v-test", metadata)
    assert not (models / "registry.json").exists()
    (models / "registry.json").write_bytes(registry.read_bytes())
    assert ArtifactManager(models / "registry.json").version == "v-test"

    app_config = AppConfig()
    app_config.registry_pointer_path = models / "registry.json"
    repository = HistoryRepository(duckdb_path=":memory:", engine_type="duckdb")
    engine = EngineFactory.create(app_config, repository)
    session = engine.predict({
        "transaction_id": "T", "Timestamp": "2022-11-01T00:00:00", "From_Account": "A1", "To_Account": "A2",
        "From_Bank": "1", "To_Bank": "2", "Amount_Paid": 900.0, "Amount_Received": 900.0, "Payment_Format": "ACH",
        "Payment_Currency": "USD", "Receiving_Currency": "USD",
    })
    repository.close()
    assert session.model_version == "v-test"
    assert session.threshold == artifacts["threshold_v1.json"]["optimal_threshold"]


@pytest.mark.parametrize("flags, gates_pass, live", [
    ([], True, "old"), (["--promote"], False, "old"), (["--promote"], True, "v-new"),
])
def test_only_a_passing_candidate_with_promote_goes_live(built, tmp_path, monkeypatch, flags, gates_pass, live):
    champion = ROOT / "models/champion"
    artifacts = {
        path.name: joblib.load(path) if path.suffix == ".joblib" else json.loads(path.read_text(encoding="utf-8"))
        for path in champion.iterdir()
    }
    metadata = {"test_period": {}, "gates": {"a": True, "b": gates_pass}}
    monkeypatch.setattr(train, "train_candidate", lambda *_: (artifacts, metadata))
    models = tmp_path / "models"
    models.mkdir()
    (models / "registry.json").write_text('{"champion_model_version": "old"}')
    monkeypatch.setattr(sys, "argv", [
        "train", "--features-dir", str(built[0]), "--models-dir", str(models), "--version", "v-new", *flags,
    ])
    if gates_pass:
        train.main()
    else:
        with pytest.raises(SystemExit, match="not changed"):
            train.main()
    assert json.loads((models / "registry.json").read_text())["champion_model_version"] == live
    if live == "v-new":
        assert ArtifactManager(models / "registry.json").version == "v-new"  # paths and checksums are valid


def test_gates():
    good = {"pr_auc": 0.3, "fraud_rate": 0.01, "mean_probability": 0.011, "cost": 5.0,
            "cost_approving_everything": 10.0, "cost_flagging_everything": 20.0}
    limits = {"min_pr_auc_lift": 10.0, "max_relative_calibration_error": 0.25}
    assert all(train.check_gates(good, limits).values())
    assert not train.check_gates({**good, "pr_auc": 0.05}, limits)["pr_auc_lift"]
    assert not train.check_gates({**good, "mean_probability": 0.05}, limits)["calibration"]
    assert not train.check_gates({**good, "cost": 10.0}, limits)["cheaper_than_trivial_policies"]
