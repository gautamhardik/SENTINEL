"""
Profiles the raw IBM AML LI-Large file (16.7 GB) and writes it as a typed Parquet file.

DuckDB streams the file from disk, so memory use stays below --memory-limit whatever the size of the input.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# The raw header names two columns "Account", so the columns are named here and the header is skipped.
RAW_COLUMNS = {
    "Timestamp": "VARCHAR", "From_Bank": "INTEGER", "From_Account": "VARCHAR", "To_Bank": "INTEGER",
    "To_Account": "VARCHAR", "Amount_Received": "DOUBLE", "Receiving_Currency": "VARCHAR", "Amount_Paid": "DOUBLE",
    "Payment_Currency": "VARCHAR", "Payment_Format": "VARCHAR", "Is_Laundering": "TINYINT",
}


def clean(source: Path, output_dir: Path, memory_limit: str = "6GB") -> dict:
    """Writes transactions_clean.parquet and dataset_profile.json, and returns the profile."""
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "transactions_clean.parquet"
    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in RAW_COLUMNS.items())

    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{memory_limit}'")
    con.execute(f"SET temp_directory = '{(output_dir / 'spill').as_posix()}'")
    # File order is kept: it decides which of two transactions in the same minute came first.
    con.execute(f"""
        COPY (
            SELECT 'TX_' || row_number() OVER () AS TransactionID,
                   * REPLACE (strptime(Timestamp, '%Y/%m/%d %H:%M') AS Timestamp)
            FROM read_csv('{source.as_posix()}', header = true, auto_detect = false, delim = ',',
                          columns = {{{columns}}})
        ) TO '{target.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
    """)  # nosec B608
    table = f"read_parquet('{target.as_posix()}')"
    row = con.execute(f"""
        SELECT COUNT(*) AS total_rows, SUM(Is_Laundering) AS laundering_count, MIN(Timestamp) AS min_timestamp,
               MAX(Timestamp) AS max_timestamp, approx_count_distinct(From_Account) AS approx_unique_senders,
               approx_count_distinct(To_Account) AS approx_unique_receivers,
               COUNT(*) FILTER (WHERE Amount_Paid < 0 OR Amount_Received < 0) AS negative_amounts,
               COUNT(*) - COUNT(COLUMNS(*)) AS "missing_\\0"
        FROM {table}
    """)  # nosec B608
    names = [item[0] for item in row.description]
    profile = {name: str(value) if hasattr(value, "year") else int(value)
               for name, value in zip(names, row.fetchone())}
    profile["laundering_pct"] = 100 * profile["laundering_count"] / profile["total_rows"]
    # The simulation winds down at the end: the share of laundering per day shows where.
    profile["days"] = [
        {"day": str(day), "rows": rows, "laundering": int(laundering)}
        for day, rows, laundering in con.execute(
            f"SELECT Timestamp::DATE, COUNT(*), SUM(Is_Laundering) FROM {table} GROUP BY 1 ORDER BY 1"  # nosec B608
        ).fetchall()
    ]
    for column in ("Payment_Format", "Payment_Currency"):
        profile[column] = {
            value: {"rows": rows, "laundering": int(laundering)} for value, rows, laundering in con.execute(
                f"SELECT {column}, COUNT(*), SUM(Is_Laundering) FROM {table} GROUP BY 1 ORDER BY 2 DESC"  # nosec B608
            ).fetchall()
        }
    con.close()

    (output_dir / "dataset_profile.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    problems = {name: count for name, count in profile.items()
                if (name.startswith("missing_") or name == "negative_amounts") and count}
    if problems:
        raise ValueError(f"The cleaned data is not usable: {problems}")
    return profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=PROJECT_ROOT / "data/raw/LI-Large_Trans.csv")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data/cleaned")
    parser.add_argument("--memory-limit", default="6GB", help="DuckDB memory limit")
    args = parser.parse_args()
    if not args.input.exists():
        sys.exit(f"{args.input} is missing. The README says where to download it.")

    started = time.time()
    profile = clean(args.input, args.output_dir, args.memory_limit)
    print(json.dumps({name: value for name, value in profile.items() if name != "days"}, indent=2))
    print(f"Wrote {profile['total_rows']:,} rows in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
