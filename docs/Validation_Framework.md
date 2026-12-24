# Input validation

| Step | Where | What is checked | Result if it fails |
| :--- | :--- | :--- | :--- |
| 1 | `api/app.py` | Body size (1 MB) and Content-Length header | 413, 411 |
| 2 | `api/dependencies.py` | API key, rate limit | 401, 429 |
| 3 | `api/schemas.py` | All 11 fields present and no others; lengths; amounts finite, above 0 and at most 10¹²; known formats and currencies; ISO 8601 time, at most 5 minutes in the future and, if configured, not too old | 422 |
| 4 | `history/repository.py` | The transaction id was not used for a different transaction | 409 |
| 5 | `feature_service/` and `preprocessing/` | All 61 features are produced and finite | 500, logged with the request id |
| 6 | `calibration/` and `thresholding/` | The score is finite, and the calibrator was fitted on probabilities | 500 |

Nothing is filled in: a missing value, an unknown category or an unreadable timestamp is always an error.

`is_amount_outlier` and all other derived values are computed by the server. A client that sends them gets a 422.

Python callers of `PredictionEngine` pass through steps 4 to 6, and through the checks in `core/contracts.py` instead of steps 1 to 3.
