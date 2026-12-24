"""
Trains a candidate model, calibrates it, chooses the decision threshold and evaluates it once on later data.

The candidate is written to models/candidates/<version>/. The live model only changes with --promote, and only if
every gate passes. All metrics use sample weights, so they describe the true fraud rate and not the enriched sample.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import joblib
import lightgbm as lgb
import numpy as np
import polars as pl
import yaml
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from fraud_detection.artifacts import sha256_of  # noqa: E402

ROW = "_row"
Frame = Union[pl.DataFrame, pl.LazyFrame]
# The data covers a few months of one year. Trees would learn those dates instead of behaviour, and every later
# transaction would fall outside them. The columns stay in the contract, but the model never sees their values.
THREADS = min(6, os.cpu_count() or 1)  # more was 4 times slower on a 22-thread laptop processor
CALENDAR_FEATURES = ("numeric__month", "numeric__quarter")


def usable_period(rows: Frame, total_rows: int, end_before: Optional[str]) -> Tuple[pl.LazyFrame, int]:
    """Drops the rows from end_before onwards. Earlier rows keep their features, which never look ahead."""
    if not end_before:
        return rows.lazy(), total_rows
    end = datetime.fromisoformat(end_before)
    # Rows are numbered in time order, so the first late row marks the end.
    first_late = rows.lazy().filter(pl.col("Timestamp") >= end).select(pl.col(ROW).min()).collect().item()
    return rows.lazy().filter(pl.col("Timestamp") < end), total_rows if first_late is None else int(first_late)


def split_by_time(df: Frame, total_rows: int, train: float, validation: float) -> Dict[str, pl.DataFrame]:
    """
    Splits on the position in the full dataset, so every part covers a fixed share of real time.

    The validation period is halved: the first half fits the calibrator, the second half sets the threshold.
    """
    cuts = [0, int(total_rows * train), int(total_rows * (train + validation / 2)),
            int(total_rows * (train + validation)), total_rows]
    names = ("train", "calibration", "threshold", "test")
    parts = {
        name: df.lazy().filter((pl.col(ROW) >= low) & (pl.col(ROW) < high)).collect()
        for name, low, high in zip(names, cuts, cuts[1:])
    }
    for name, part in parts.items():
        if part["Is_Laundering"].n_unique() < 2:
            raise ValueError(f"The {name} period needs both fraud and legitimate rows.")
    return parts


def expected_cost(y: np.ndarray, flagged: np.ndarray, weight: np.ndarray, fn_cost: float, fp_cost: float) -> float:
    """Total cost of missed fraud and false alarms."""
    missed, false_alarm = (y == 1) & ~flagged, (y == 0) & flagged
    return float(fn_cost * weight[missed].sum() + fp_cost * weight[false_alarm].sum())


def choose_threshold(
    y: np.ndarray, probability: np.ndarray, weight: np.ndarray, fn_cost: float, fp_cost: float
) -> float:
    """The probability cut-off (flag if probability >= cut-off) with the lowest expected cost."""
    order = np.argsort(-probability, kind="stable")
    p, fraud = probability[order], y[order] == 1
    caught = np.cumsum(np.where(fraud, weight[order], 0.0))
    alarms = np.cumsum(np.where(fraud, 0.0, weight[order]))
    cost = fn_cost * (caught[-1] - caught) + fp_cost * alarms
    last_of_value = np.append(p[1:] != p[:-1], True)  # equal probabilities can only be flagged together
    positive = last_of_value & (p > 0)
    if not positive.any():
        raise ValueError("The model gives every row probability 0.")
    candidates = np.flatnonzero(positive)
    return float(p[candidates[np.argmin(cost[candidates])]])


def evaluate(
    y: np.ndarray, probability: np.ndarray, weight: np.ndarray, threshold: float, fn_cost: float, fp_cost: float
) -> Dict[str, float]:
    """Metrics at the true fraud rate."""
    flagged = probability >= threshold
    caught = weight[(y == 1) & flagged].sum()
    precision = caught / max(weight[flagged].sum(), 1e-12)
    recall = caught / weight[y == 1].sum()
    prevalence = weight[y == 1].sum() / weight.sum()
    return {
        "rows": int(len(y)),
        "fraud_rate": float(prevalence),
        "roc_auc": float(roc_auc_score(y, probability, sample_weight=weight)),
        "pr_auc": float(average_precision_score(y, probability, sample_weight=weight)),
        "brier_score": float(brier_score_loss(y, probability, sample_weight=weight)),
        "mean_probability": float(np.average(probability, weights=weight)),
        "precision": float(precision),
        "recall": float(recall),
        "f1_score": float(2 * precision * recall / max(precision + recall, 1e-12)),
        "cost": expected_cost(y, flagged, weight, fn_cost, fp_cost),
        "cost_approving_everything": expected_cost(y, np.zeros(len(y), bool), weight, fn_cost, fp_cost),
        "cost_flagging_everything": expected_cost(y, np.ones(len(y), bool), weight, fn_cost, fp_cost),
    }


def check_gates(test: Dict[str, float], gates: Dict[str, float]) -> Dict[str, bool]:
    """Release conditions, all measured on the test period."""
    calibration_error = abs(test["mean_probability"] - test["fraud_rate"]) / test["fraud_rate"]
    return {
        "pr_auc_lift": test["pr_auc"] >= gates["min_pr_auc_lift"] * test["fraud_rate"],
        "calibration": calibration_error <= gates["max_relative_calibration_error"],
        "cheaper_than_trivial_policies":
            test["cost"] < min(test["cost_approving_everything"], test["cost_flagging_everything"]),
    }


def tune(train: pl.DataFrame, features: List[str], space: Dict[str, Any], trials: int, seed: int) -> Dict[str, Any]:
    """Optuna search with two expanding time windows inside the training period."""
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    n = train.height
    folds = [(0, int(n * 0.6), int(n * 0.8)), (0, int(n * 0.8), n)]

    def suggest(trial: "optuna.Trial") -> Dict[str, Any]:
        params = {}
        for name, bounds in space.items():
            method = trial.suggest_int if isinstance(bounds["low"], int) else trial.suggest_float
            params[name] = method(name, bounds["low"], bounds["high"], log=bounds.get("log", False))
        return params

    def objective(trial: "optuna.Trial") -> float:
        params, scores = suggest(trial), []
        for start, middle, end in folds:
            model = fit_model(train[start:middle], features, params, seed)
            held_out = train[middle:end]
            scores.append(average_precision_score(
                held_out["Is_Laundering"], score(model, held_out, features), sample_weight=held_out["sample_weight"]
            ))
        return float(np.mean(scores))

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=trials)
    return dict(study.best_params)


def matrix(df: pl.DataFrame, features: List[str]) -> Any:
    """The model input as pandas, so that LightGBM stores the feature names."""
    hidden = [pl.lit(0.0).alias(name) for name in CALENDAR_FEATURES if name in features]
    return df.select(features).with_columns(hidden).to_pandas()


def fit_model(df: pl.DataFrame, features: List[str], params: Dict[str, Any], seed: int) -> lgb.LGBMClassifier:
    # subsample only has an effect in LightGBM when subsample_freq is positive.
    model = lgb.LGBMClassifier(**params, subsample_freq=1, random_state=seed, deterministic=True, verbose=-1, n_jobs=THREADS)
    return model.fit(matrix(df, features), df["Is_Laundering"].to_numpy())


def score(model: lgb.LGBMClassifier, df: pl.DataFrame, features: List[str]) -> np.ndarray:
    return model.predict_proba(matrix(df, features))[:, 1]


def train_candidate(
    df: Frame, feature_info: Dict[str, Any], config: Dict[str, Any], space: Dict[str, Any], trials: int
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Returns the artifacts to save and the metadata, including the gate results."""
    features, seed = feature_info["features"], config["seed"]
    costs, split = config["threshold"]["business_cost"], config["temporal_split"]
    fn_cost, fp_cost = costs["false_negative_cost"], costs["false_positive_cost"]
    df, total_rows = usable_period(df, feature_info["total_rows"], split.get("end_before"))
    parts = split_by_time(df, total_rows, split["train_ratio"], split["validation_ratio"])

    params = tune(parts["train"], features, space, trials, seed) if trials else {}
    model = fit_model(parts["train"], features, params, seed)

    def arrays(name: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        part = parts[name]
        return part["Is_Laundering"].to_numpy(), score(model, part, features), part["sample_weight"].to_numpy()

    y, raw, weight = arrays("calibration")
    calibrator = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(raw, y, sample_weight=weight)

    y, raw, weight = arrays("threshold")
    probability = calibrator.predict(raw)
    threshold = choose_threshold(y, probability, weight, fn_cost, fp_cost)
    threshold_metrics = evaluate(y, probability, weight, threshold, fn_cost, fp_cost)

    y, raw, weight = arrays("test")
    test_metrics = evaluate(y, calibrator.predict(raw), weight, threshold, fn_cost, fp_cost)
    gates = check_gates(test_metrics, config["gates"])

    tiers = config["threshold"]["tiers"]
    artifacts = {
        "model_v1.joblib": model,
        "calibrator_v1.joblib": calibrator,
        "preprocessing_v1.joblib": {"feature_order": features},
        "threshold_v1.json": {
            "optimal_threshold": threshold,
            "monitoring_threshold": threshold * tiers["monitoring_fraction_of_threshold"],
            "critical_threshold": max(tiers["critical_threshold"], min(1.0, threshold * 1.5)),
            "selection": f"minimum expected cost, {fn_cost} per missed fraud and {fp_cost} per false alarm",
        },
        "feature_order_v1.json": features,
        "feature_schema_v1.json": {name: "float64" for name in features},
        "reference_priors_v1.json": {
            "payment_format_frequency": feature_info["payment_format_frequency"],
            "population_baseline": feature_info["population_baseline"],
        },
    }
    metadata = {
        "model_type": type(model).__name__,
        "dataset": config["dataset"],
        "hyperparameters": params,
        "training_rows": parts["train"].height,
        "total_rows": total_rows,
        "periods": {name: [str(part["Timestamp"].min()), str(part["Timestamp"].max())] for name, part in parts.items()},
        "metrics_note": "Weighted to the true fraud rate. The test period was used once.",
        "threshold_period": threshold_metrics,
        "test_period": test_metrics,
        "gates": gates,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    artifacts["metadata_v1.json"] = metadata
    return artifacts, metadata


def save_candidate(artifacts: Dict[str, Any], models_dir: Path, version: str, metadata: Dict[str, Any]) -> Path:
    """Writes the artifacts and a registry entry with checksums to models/candidates/<version>/."""
    folder = models_dir / "candidates" / version
    folder.mkdir(parents=True)
    for name, content in artifacts.items():
        if name.endswith(".joblib"):
            joblib.dump(content, folder / name)
        else:
            (folder / name).write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
    registry = {
        "champion_model_version": version,
        "artifact_directory": f"models/candidates/{version}",
        "artifacts": {name.rsplit("_v1", 1)[0]: name for name in artifacts},
        "sha256": {name: sha256_of(folder / name) for name in artifacts},
        "metrics": metadata,
    }
    path = folder / "registry.json"
    path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--features-dir", type=Path, default=PROJECT_ROOT / "data/features")
    parser.add_argument("--models-dir", type=Path, default=PROJECT_ROOT / "models")
    parser.add_argument("--version", default=time.strftime("v%Y%m%d-%H%M%S"))
    parser.add_argument("--promote", action="store_true", help="make the candidate live if all gates pass")
    args = parser.parse_args()

    config = yaml.safe_load((PROJECT_ROOT / "configs/ml_config.yaml").read_text(encoding="utf-8"))
    spaces = yaml.safe_load((PROJECT_ROOT / "configs/hyperparameters.yaml").read_text(encoding="utf-8"))
    info = json.loads((args.features_dir / "feature_registry.json").read_text(encoding="utf-8"))
    df = pl.scan_parquet(args.features_dir / "features_fraud.parquet")

    trials = config["tuning"]["n_trials"] if config["tuning"]["enabled"] else 0
    artifacts, metadata = train_candidate(df, info, config, spaces["lightgbm"], trials)
    registry = save_candidate(artifacts, args.models_dir, args.version, metadata)
    print(json.dumps({"test_period": metadata["test_period"], "gates": metadata["gates"]}, indent=2))
    print(f"Candidate saved to {registry.parent}")

    if not all(metadata["gates"].values()):
        sys.exit("Gates failed: the live model was not changed.")
    if args.promote:
        (args.models_dir / "registry.json").write_bytes(registry.read_bytes())
        print(f"Promoted {args.version}: {args.models_dir / 'registry.json'} now points to it.")


if __name__ == "__main__":
    main()
