# Data quality checks

`src/data/` checks and cleans raw data for the warehouse; [`cleaner.py`](../src/data/cleaner.py) and [`validator.py`](../src/data/validator.py) contain the rules.

Cleaning, in this order: normalise column names, trim text, parse timestamps (failures are counted), remove exact duplicates, assign transaction ids, flag outliers (3 × IQR), shrink integer types.

| Score | Meaning |
| :--- | :--- |
| Completeness | Share of cells that are not empty |
| Validity | Share of rows that pass the most often broken rule (negative or non-finite amounts, unknown currency or format, future time) |
| Uniqueness | Share of rows that are not exact duplicates |
| Overall | The lowest of the three |
| Accuracy, consistency, timeliness | Not measured, and reported as such |

Self transfers, zero amounts and outliers are reported but do not lower a score, because they can be signs of fraud.

`is_amount_outlier` in the warehouse uses the IQR rule. The model feature of the same name uses a fixed limit of 10,000.

Checks on API requests are described in [Validation_Framework.md](Validation_Framework.md).
