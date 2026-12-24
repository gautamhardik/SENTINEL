"""
Compares models on the test period and writes reports/model_evaluation.json.

Every model scores the same rows: the last part of the dataset, which training never sees. Sample weights restore
the true fraud rate. The confidence interval of PR-AUC comes from resampling whole days, because transactions of
one day are not independent.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import polars as pl
import yaml
from sklearn.metrics import average_precision_score, roc_auc_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from train_and_validate_large import evaluate, split_by_time, usable_period  # noqa: E402

from fraud_detection.calibration import CalibrationEngine  # noqa: E402

ALERT_SHARES = [0.0001, 0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0]


def caught_by_alerts(y: np.ndarray, probability: np.ndarray, weight: np.ndarray) -> List[Dict[str, float]]:
    """If the riskiest share of all payments is checked: the share of fraud found, and of alerts that are fraud."""
    order = np.argsort(-probability, kind="stable")
    alerts, fraud = np.cumsum(weight[order]), np.cumsum(np.where(y[order] == 1, weight[order], 0.0))
    total, all_fraud = alerts[-1], fraud[-1]
    rows = []
    for share in ALERT_SHARES:
        found = float(np.interp(share * total, alerts, fraud))
        rows.append({"checked": share, "fraud_found": found / all_fraud, "precision": found / (share * total)})
    return rows


def reliability(y: np.ndarray, probability: np.ndarray, weight: np.ndarray, bins: int = 10) -> List[Dict[str, float]]:
    """Predicted against observed fraud rate, in groups that hold about the same number of fraud cases."""
    order = np.argsort(probability, kind="stable")
    p, fraud, w = probability[order], y[order] == 1, weight[order]
    group = np.minimum((np.cumsum(fraud) - fraud) * bins // max(fraud.sum(), 1), bins - 1)
    # Equal probabilities belong to one group.
    first = np.append(0, np.flatnonzero(p[1:] != p[:-1]) + 1)
    group = np.repeat(group[first], np.diff(np.append(first, len(p))))
    rows = []
    for g in np.unique(group):
        inside = group == g
        rows.append({
            "predicted": float(np.average(p[inside], weights=w[inside])),
            "observed": float(w[inside & fraud].sum() / w[inside].sum()), "fraud_cases": int(fraud[inside].sum()),
        })
    return rows


def interval_by_day(
    y: np.ndarray, probability: np.ndarray, weight: np.ndarray, day: np.ndarray, rounds: int = 200
) -> Tuple[float, float]:
    rng = np.random.default_rng(0)
    rows_of = [np.flatnonzero(day == d) for d in np.unique(day)]
    values = []
    for _ in range(rounds):
        rows = np.concatenate([rows_of[i] for i in rng.integers(0, len(rows_of), len(rows_of))])
        if 0 < y[rows].sum() < len(rows):
            values.append(average_precision_score(y[rows], probability[rows], sample_weight=weight[rows]))
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)


def assess(folder: Path, test: pl.DataFrame, costs: Dict[str, float]) -> Dict[str, Any]:
    read = {name: json.loads((folder / f"{name}_v1.json").read_text(encoding="utf-8"))
            for name in ("feature_order", "threshold")}
    model, calibrator = (joblib.load(folder / f"{name}_v1.joblib") for name in ("model", "calibrator"))
    y, weight = test["Is_Laundering"].to_numpy(), test["sample_weight"].to_numpy()
    # The complete inputs, as in serving; the training script hides the calendar columns.
    raw = model.predict_proba(test.select(read["feature_order"]).to_pandas())[:, 1]
    probability = CalibrationEngine(calibrator).calibrate(raw)
    low, high = interval_by_day(y, probability, weight, test["Timestamp"].dt.date().to_numpy())
    return {
        "at_threshold": evaluate(y, probability, weight, read["threshold"]["optimal_threshold"],
                                 costs["false_negative_cost"], costs["false_positive_cost"]),
        "threshold": read["threshold"]["optimal_threshold"],
        "pr_auc_95": [low, high],
        "raw_roc_auc": float(roc_auc_score(y, raw, sample_weight=weight)),
        "caught_by_alerts": caught_by_alerts(y, probability, weight),
        "reliability": reliability(y, probability, weight),
        "top_probability": float(probability.max()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", type=Path, nargs="+", help="folders with model files")
    parser.add_argument("--features-dir", type=Path, default=PROJECT_ROOT / "data/features")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "reports/model_evaluation.json")
    args = parser.parse_args()

    config = yaml.safe_load((PROJECT_ROOT / "configs/ml_config.yaml").read_text(encoding="utf-8"))
    info = json.loads((args.features_dir / "feature_registry.json").read_text(encoding="utf-8"))
    split = config["temporal_split"]
    rows, total = usable_period(
        pl.scan_parquet(args.features_dir / "features_fraud.parquet"), info["total_rows"], split.get("end_before"))
    test = split_by_time(rows, total, split["train_ratio"], split["validation_ratio"])["test"]
    report = {
        "test_period": {"from": str(test["Timestamp"].min()), "to": str(test["Timestamp"].max()),
                        "transactions": round(float(test["sample_weight"].sum())),
                        "fraud": int(test["Is_Laundering"].sum())},
        "models": {folder.name: assess(folder, test, config["threshold"]["business_cost"]) for folder in args.models},
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({name: {**m["at_threshold"], "pr_auc_95": m["pr_auc_95"]} for name, m in report["models"].items()},
                     indent=2))


if __name__ == "__main__":
    main()
