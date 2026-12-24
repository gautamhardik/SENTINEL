"""
Computes the model features for the IBM AML LI-Large dataset.

Order matters here: history features are computed from EVERY transaction, and only then are legitimate rows
sampled. Sampling first (all fraud, 1 in 92 legitimate rows) would make an account's stored history dense exactly
when the account is fraudulent, so the features would leak the label and could not be reproduced when serving.

The dataset does not fit in memory. DuckDB sorts and partitions it on disk; Polars then processes one group of
accounts at a time, using the feature definitions in fraud_detection.feature_engineering.offline.
"""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

import duckdb
import polars as pl

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from fraud_detection.core.contracts import CURRENCY_ALIASES  # noqa: E402
from fraud_detection.feature_engineering import offline  # noqa: E402

TRAIN_FRACTION = 0.70
COMPLETE = "complete.json"  # written when sorting and partitioning are done
JOIN_RANGES = 24
RAW_COLUMNS = [
    "Timestamp", "From_Account", "To_Account", "From_Bank", "To_Bank", "Amount_Paid", "Amount_Received",
    "Payment_Format", "Payment_Currency", "Receiving_Currency", "Is_Laundering",
]


def connect(work: Path, memory_limit: str) -> duckdb.DuckDBPyConnection:
    """Whole-dataset steps run here and not in Polars, because DuckDB has a hard memory limit."""
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{memory_limit}'")
    con.execute(f"SET temp_directory = '{(work / 'spill').as_posix()}'")
    return con


def order_and_partition(source: Path, work: Path, partitions: int, memory_limit: str) -> int:
    """Writes the rows in time order, and again grouped by sender and by receiver. Returns the row count."""
    work.mkdir(parents=True)
    con = connect(work, memory_limit)
    ordered = (work / "ordered.parquet").as_posix()
    columns = ", ".join(RAW_COLUMNS)
    con.execute(f"""
        COPY (
            SELECT row_number() OVER (ORDER BY Timestamp, file_row_number) - 1 AS {offline.ROW}, {columns}
            FROM read_parquet('{source.as_posix()}', file_row_number = true) ORDER BY {offline.ROW}
        ) TO '{ordered}' (FORMAT parquet)
    """)  # nosec B608
    for key in ("From_Account", "To_Account"):
        con.execute(f"""
            COPY (SELECT *, hash({key}) % {partitions} AS part FROM read_parquet('{ordered}'))
            TO '{(work / key).as_posix()}' (FORMAT parquet, PARTITION_BY (part))
        """)  # nosec B608
    rows = con.execute(f"SELECT COUNT(*) FROM read_parquet('{ordered}')").fetchone()[0]  # nosec B608
    con.close()
    (work / COMPLETE).write_text(json.dumps({"rows": rows}), encoding="utf-8")
    return rows


def take_sample(
    ordered: Path, target: Path, keep_one_in: int, keep_one_in_later: int, training_rows: int,
    con: duckdb.DuckDBPyConnection,
) -> None:
    """
    All fraud rows plus one in N of the others, with weights that restore the true class balance.

    After the training period N can be smaller: precision there rests on few legitimate rows, so every row that
    stands for many others adds noise to the metrics.
    """
    n = f"CASE WHEN {offline.ROW} < {training_rows} THEN {keep_one_in} ELSE {keep_one_in_later} END"
    con.execute(f"""
        COPY (
            SELECT *, (CASE WHEN Is_Laundering = 1 THEN 1 ELSE {n} END)::DOUBLE AS sample_weight
            FROM read_parquet('{ordered.as_posix()}')
            WHERE Is_Laundering = 1 OR {offline.ROW} % ({n}) = 0 ORDER BY {offline.ROW}
        ) TO '{target.as_posix()}' (FORMAT parquet)
    """)  # nosec B608


def count_by(con: duckdb.DuckDBPyConnection, ordered: Path, column: str, first_rows: int) -> Dict[str, int]:
    """Transactions per value of a column, among the first rows in time."""
    return {str(value): int(count) for value, count in con.execute(
        f"SELECT {column}, COUNT(*) FROM read_parquet('{ordered.as_posix()}') "  # nosec B608
        f"WHERE {offline.ROW} < {first_rows} GROUP BY 1 ORDER BY 1").fetchall()}


def write_sampled(frames: Iterable[pl.DataFrame], rows: pl.DataFrame, folder: Path) -> str:
    """Keeps the sampled rows of each frame and writes them to a folder. Returns the pattern to read them."""
    folder.mkdir()
    for number, frame in enumerate(frames):
        frame.join(rows, on=offline.ROW, how="semi").write_parquet(folder / f"{number:04d}.parquet")
    return (folder / "*.parquet").as_posix()


def feature_groups(folder: Path, compute: Callable[[pl.DataFrame], pl.DataFrame]) -> Iterator[pl.DataFrame]:
    """Runs a feature function on each complete group of accounts."""
    for part in sorted(folder.iterdir()):
        yield compute(pl.read_parquet(part / "*.parquet", hive_partitioning=False).sort(offline.ROW))


def population_features_in_chunks(ordered: Path, total_rows: int, chunk_rows: int) -> Iterator[pl.DataFrame]:
    """Same values as offline.population_features, reading the ordered file piece by piece."""
    counts: Dict[str, Dict[object, int]] = {"From_Bank": {}, "Payment_Format": {}, "Payment_Currency": {}}
    names = {"From_Bank": "_bank", "Payment_Format": "_format", "Payment_Currency": "_currency"}
    seen, total, total_sq = 0, 0.0, 0.0
    paid = pl.col("Amount_Paid")
    lazy = pl.scan_parquet(ordered).select(offline.ROW, "Amount_Paid", *counts)

    for start in range(0, total_rows, chunk_rows):
        chunk = lazy.slice(start, chunk_rows).collect()
        n = seen + pl.int_range(pl.len()).cast(pl.Float64)
        mean = (total + paid.shift(1).cum_sum().fill_null(0.0)) / (n + offline.EPS)
        square = (total_sq + (paid ** 2).shift(1).cum_sum().fill_null(0.0)) / (n + offline.EPS)
        std = (square - mean ** 2).clip(lower_bound=0.0).sqrt()
        yield chunk.select(
            offline.ROW,
            ((paid - mean) / (std + offline.EPS)).alias("numeric__amount_zscore"),
            *[
                (
                    pl.int_range(pl.len()).over(column)
                    + (pl.col(column).replace_strict(counts[column], default=0, return_dtype=pl.Int64)
                       if counts[column] else 0)
                ).cast(pl.Float64).alias(name)
                for column, name in names.items()
            ],
        )
        for column in counts:
            for value, count in chunk[column].value_counts().iter_rows():
                counts[column][value] = counts[column].get(value, 0) + count
        seen += chunk.height
        total += float(chunk["Amount_Paid"].sum())
        total_sq += float((chunk["Amount_Paid"] ** 2).sum())


def population_baseline(con: duckdb.DuckDBPyConnection, ordered: Path, rows: int) -> Dict[str, Dict[str, float]]:
    """Totals at the end of the dataset, from which the online counters continue."""
    count, total, total_sq = con.execute(
        "SELECT COUNT(*), SUM(Amount_Paid), SUM(Amount_Paid * Amount_Paid) "
        f"FROM read_parquet('{ordered.as_posix()}')").fetchone()  # type: ignore[misc]  # nosec B608
    baseline: Dict[str, Dict[str, float]] = {"all": {"count": count, "amount_sum": total, "amount_sum_sq": total_sq}}
    for name, column in (("bank", "From_Bank"), ("format", "Payment_Format"), ("currency", "Payment_Currency")):
        # The API stores ISO currency codes, so the baseline must use them too.
        baseline[name] = {CURRENCY_ALIASES.get(value, value): n
                          for value, n in count_by(con, ordered, column, rows).items()}
    return baseline


def build_features(
    source: Path, output_dir: Path, feature_order: List[str], keep_one_in: int, partitions: int,
    chunk_rows: int = 2_000_000, memory_limit: str = "5GB", resume: bool = False,
    keep_one_in_later: Optional[int] = None,
) -> Dict[str, Any]:
    """Runs all steps, writes features_fraud.parquet and feature_registry.json, and returns the registry."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work = output_dir / "_work"
    reuse = resume and (work / COMPLETE).exists()
    if work.exists() and not reuse:
        raise FileExistsError(f"{work} is left over from an interrupted run. Remove it, or use --resume if it is complete.")
    try:
        total_rows = json.loads((work / COMPLETE).read_text(encoding="utf-8"))["rows"] if reuse else (
            order_and_partition(source, work, partitions, memory_limit))
        ordered, sampled, results = work / "ordered.parquet", work / "sample.parquet", work / "results"
        shutil.rmtree(results, ignore_errors=True)
        results.mkdir()
        training_rows = int(total_rows * TRAIN_FRACTION)

        con = connect(work, memory_limit)
        take_sample(ordered, sampled, keep_one_in, keep_one_in_later or keep_one_in, training_rows, con)
        # The frequency encoding is fitted on the training period only.
        frequency = count_by(con, ordered, "Payment_Format", training_rows)
        baseline = population_baseline(con, ordered, total_rows)
        con.close()

        rows = pl.read_parquet(sampled, columns=[offline.ROW])
        groups = [
            write_sampled(frames, rows, results / name) for name, frames in (
                ("sender", feature_groups(work / "From_Account", offline.sender_features)),
                ("receiver", feature_groups(work / "To_Account", offline.receiver_features)),
                ("population", population_features_in_chunks(ordered, total_rows, chunk_rows)),
            )
        ]

        # Joined in ranges of rows, so that only a part is in memory.
        target, heights, fraud = output_dir / "features_fraud.parquet", 0, 0
        finished = results / "finished"
        finished.mkdir()
        for number, low in enumerate(range(0, total_rows, max(1, total_rows // JOIN_RANGES))):
            inside = pl.col(offline.ROW).is_between(low, low + max(1, total_rows // JOIN_RANGES), closed="left")
            sample = pl.scan_parquet(sampled).filter(inside).collect()
            if not sample.height:
                continue
            features = offline.combine(
                offline.transaction_features(sample, frequency),
                *[pl.scan_parquet(group).filter(inside).collect() for group in groups], feature_order,
            ).join(sample.select(offline.ROW, "Timestamp", "Is_Laundering", "sample_weight"), on=offline.ROW).sort(offline.ROW)
            if features.height != sample.height:
                raise RuntimeError(f"Feature join lost rows: {features.height} of {sample.height}")
            if features.select(pl.sum_horizontal(pl.all().exclude("Timestamp").is_null().sum())).item():
                raise RuntimeError("Features contain null values.")
            features.write_parquet(finished / f"{number:04d}.parquet")
            heights, fraud = heights + features.height, fraud + int(features["Is_Laundering"].sum())
        if heights != rows.height:
            raise RuntimeError(f"Feature join lost rows: {heights} of {rows.height}")

        pl.scan_parquet((finished / "*.parquet").as_posix()).sink_parquet(target, compression="zstd")
        registry = {
            "features": feature_order,
            "total_rows": total_rows,
            "sampled_rows": heights,
            "fraud_rows": fraud,
            "keep_one_legitimate_row_in": {
                "training_period": keep_one_in, "later": keep_one_in_later or keep_one_in},
            "payment_format_frequency": frequency,
            "population_baseline": baseline,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        (output_dir / "feature_registry.json").write_text(json.dumps(registry, indent=2), encoding="utf-8")
    except BaseException:
        if not (work / COMPLETE).exists():  # sorting takes longest, so a finished sort is kept for --resume
            shutil.rmtree(work, ignore_errors=True)
        raise
    shutil.rmtree(work)
    return registry


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=PROJECT_ROOT / "data/cleaned/transactions_clean.parquet")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data/features")
    parser.add_argument("--keep-one-in", type=int, default=40, help="keep one legitimate row in N")
    parser.add_argument("--keep-one-in-later", type=int, default=20, help="the same after the training period")
    parser.add_argument("--partitions", type=int, default=64)
    parser.add_argument("--memory-limit", default="5GB", help="DuckDB memory limit")
    parser.add_argument("--resume", action="store_true", help="reuse the sorted files of an interrupted run")
    args = parser.parse_args()

    order = json.loads((PROJECT_ROOT / "models/champion/feature_order_v1.json").read_text(encoding="utf-8"))
    started = time.time()
    registry = build_features(
        args.input, args.output_dir, order, args.keep_one_in, args.partitions, memory_limit=args.memory_limit,
        resume=args.resume, keep_one_in_later=args.keep_one_in_later,
    )
    print(f"Wrote {registry['sampled_rows']:,} rows with {len(order)} features in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
