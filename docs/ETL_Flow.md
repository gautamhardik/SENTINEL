# Data flow

## Scoring one transaction

```mermaid
flowchart TD
    A["11 raw fields"] --> B["Validation"]
    B --> C["One database transaction:<br/>lock both accounts, read earlier activity, record"]
    C --> D["61 features"]
    D --> E["LightGBM score"]
    E --> F["Isotonic calibration"]
    F --> G["Decision tier"]
    E --> H["TreeSHAP drivers"]
    G --> I["Response"]
    H --> I
```

- The sending and the receiving account are locked while their history is read, so simultaneous requests that share an account cannot miss each other. A request waits at most 10 seconds for a lock.
- History is ordered by arrival, not by the time a transaction claims. A sender therefore cannot hide a burst by sending it with descending timestamps.
- A transaction is recorded before it is scored. If scoring fails, repeating the request is safe.
- A batch is processed in time order, and each item sees the earlier ones. It is recorded completely or not at all.
- Repeating a request ignores everything recorded after the original.

## Training

```mermaid
flowchart LR
    A["LI-Large_Trans.csv"] -->|profile_and_clean_large.py| B["transactions_clean.parquet"]
    B -->|compute_features_large.py| C["features_fraud.parquet<br/>feature_registry.json"]
    C -->|train_and_validate_large.py| D["models/candidates/&lt;version&gt;"]
    D -->|"--promote, if all gates pass"| E["models/registry.json"]
```

History features are computed from all transactions. Legitimate rows are sampled afterwards and get a weight, so that metrics and calibration refer to the true fraud rate.
