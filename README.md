<div align="center">

<a href="https://sentinelhg.vercel.app"><img src="docs/assets/hero.webp" alt="Sentinel. The fraud detector you can ride." width="100%"></a>

### Every payment leaves a trail. We gave it a track.

Turn a payment into a glass marble, send it down a roller coaster above the clouds,<br>and a machine-learning model decides how the ride ends.

[![Ride it live](https://img.shields.io/badge/▶_Ride_it_live-ff5a1f?style=for-the-badge)](https://sentinelhg.vercel.app)
[![Watch the film](https://img.shields.io/badge/🎬_Watch_the_film-0f62e6?style=for-the-badge)](https://sentinelhg.vercel.app/film)
[![Model card](https://img.shields.io/badge/📋_Model_card-0b1a52?style=for-the-badge)](reports/explainability/model_card.md)

[![CI](https://img.shields.io/github/actions/workflow/status/gautamhardik/SENTINEL/ci.yml?label=CI&style=flat-square)](https://github.com/gautamhardik/SENTINEL/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11-3776ab?style=flat-square&logo=python&logoColor=white)
![LightGBM](https://img.shields.io/badge/LightGBM-4.6-3b8132?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs)
![three.js](https://img.shields.io/badge/three.js-000000?style=flat-square&logo=threedotjs)
![PostgreSQL](https://img.shields.io/badge/Neon_Postgres-4169e1?style=flat-square&logo=postgresql&logoColor=white)
[![MIT](https://img.shields.io/badge/license-MIT-f2a600?style=flat-square)](LICENSE)

[The ride](#-the-ride) · [Try these](#-try-these-three-tricks) · [Does it work?](#-does-the-model-work) · [How it works](#%EF%B8%8F-how-it-works) · [Run it](#-run-it) · [API](#-api) · [Limits](#-honest-limits)

</div>

---

<div align="center">
<a href="https://sentinelhg.vercel.app/film"><img src="docs/assets/film_poster.jpg" alt="Watch the launch film" width="88%"></a>
<br><sub><b>The launch film.</b> Filmed in the real app. Every score in it was given by the live model.</sub>
</div>

## 🎢 The ride

<img align="right" width="46%" src="docs/assets/ride.webp" alt="A marble rolling through the hoops">

**1. Make a marble.** The payment method sits inside the glass and the amount sets the size. $10 is a pebble, $1 million is a boulder.

**2. Let it roll.** The marble waits on top of the hill while the model scores it. Really: the drop starts when the answer arrives.

**3. Read the hoops.** Each hoop is one of the model's reasons. <b>Red, pointing up:</b> riskier. <b>Green, pointing down:</b> safer.

**4. See how it ends.** There are four endings, one for each decision.

<br clear="right">

| 🏁 **Through** | 🛸 **Watched** | 🪤 **Held** | 💥 **Stopped** |
| :---: | :---: | :---: | :---: |
| <img width="200" src="docs/assets/end_approved.jpg" alt="Approved"> | <img width="200" src="docs/assets/end_monitored.jpg" alt="Approved and watched"> | <img width="200" src="docs/assets/end_held.jpg" alt="Held for a person"> | <img width="200" src="docs/assets/end_declined.jpg" alt="Declined"> |
| below 0.97% | from 0.97% | from 2.42% | from 75% |
| approve | approve, keep an eye on it | hold for a person | decline |

It also works on a phone, with only a keyboard, without motion, and without 3D. The sky, the clouds, the glass and every sound are drawn or played by code; there is not one model, texture or sound file.

## 🎩 Try these three tricks

The model remembers every account, so the *story* matters more than the amount. Use new account names each time.

| | Do this | What happens | Why |
| :--- | :--- | :--- | :--- |
| **The echo** | Send $18,500 by bank transfer, then hit *Send it again* within a minute | 2.1% → **86%** 💥 | New accounts that fire off transfers in the same minute look like money being split up |
| **The pause** | The same two payments, five minutes apart | 2.1% → **0.4%** 🏁 | An unhurried repeat between the same two people is ordinary |
| **The circle** | Ana pays Ben, Ben pays Cleo, Cleo pays Ana, Ana pays Ben: an hour apart, 5% less each time (set the times under *Details*) | 2.1% → 2.1% → 2.1% → **3.0%** 🪤 | The money came back to where it started |

## 🎯 Does the model work?

**On payments it had never seen, checking the riskiest 1% finds 63% of the fraud.** Checking 5% finds 81%.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/model_fraud_found_dark.svg">
  <img src="docs/assets/model_fraud_found_light.svg" alt="Share of fraud found against the share of payments checked: at 1% checked, the new model finds 63% and the old model 0%" width="100%">
</picture>

Fraud is a needle in a haystack here: about 6 payments in 10,000. Both versions were tested on the same two weeks, 26.4 million payments with 16,025 frauds.

| Test period, 22 October to 5 November 2022 | First model | **This model** | |
| :--- | ---: | ---: | :--- |
| PR-AUC | 0.0009 | **0.155** | Guessing would score 0.0006 |
| ROC-AUC | 0.636 | **0.977** | |
| Fraud caught at the decision threshold | 2.6% | **50.1%** | |
| Alerts that are really fraud, at the threshold | 0.05% | **6.1%** | about 1 in 16 |
| Alerts that are really fraud, from 75% up | – | **71%** | |
| Cost of its decisions | $19.7M | **$5.8M** | Approving everything: $8.0M |

<sub>Cost assumes $500 per missed fraud and $15 per false alarm. 95% interval of the PR-AUC: 0.115 to 0.206. Source: <a href="reports/model_evaluation.json">model_evaluation.json</a>, written by <a href="scripts/evaluate_model.py">evaluate_model.py</a>.</sub>

**The percentages mean what they say.** Where the model says 3.1%, 3.3% turned out to be fraud. Where it says 91%, it was 88%.

<details>
<summary><b>What was wrong with the first model, and what changed</b></summary>

<br>

The first model claimed a PR-AUC of 0.657. It was an illusion, and finding out why was half the work:

| Trap | What it did | Now |
| :--- | :--- | :--- |
| History was computed after throwing away 99% of the normal payments | Fraudulent accounts kept their history, so *having* one gave the answer away | History comes from all 176 million payments, and rows are sampled afterwards |
| One feature counted future payments | The model could see tomorrow | Every feature looks back only; a test compares live scoring with training, value by value |
| The simulation stops on 5 November, but its last fraud patterns play out for weeks | About 6,500 leftover rows, more than half fraud, would all land in the test | They are cut from training and testing |
| Small leaves | The model memorised single cases | At least 567 payments per leaf; this doubled the score on validation data |
| Training data counts in whole minutes, the live API counted seconds | Bursts looked like ordinary traffic | Gaps are measured in minutes everywhere |

</details>

## ⚙️ How it works

```mermaid
flowchart LR
    A(["🔮 Your marble"]) --> B["Next.js app<br/><i>three.js world</i>"]
    B -->|"key added on the server"| C["FastAPI<br/><i>checks, limits</i>"]
    C <-->|"read history and record,<br/>in one transaction"| D[("Neon<br/>PostgreSQL")]
    C --> E["61 features<br/><i>same formulas as training</i>"]
    E --> F["LightGBM<br/><i>335 trees</i>"]
    F --> G["Calibration<br/><i>score to probability</i>"]
    G --> H{"Decision"}
    F --> I["TreeSHAP<br/><i>the reasons</i>"]
    H --> J(["🏁 🛸 🪤 💥"])
    I --> K(["Hoops"])
```

- **Two payments can't race past each other.** Both accounts are locked while a payment is scored, so a burst is always seen as a burst.
- **No history, no answer.** If the database is down, the API says so (503) instead of guessing.
- **Model files are checked** against their checksums before they are loaded.
- **187 tests**, including one that recomputes all 61 features the training way and compares.

Everything runs on free plans: the app and the API on [Vercel](https://vercel.com), the history in [Neon](https://neon.tech).

## 🚀 Run it

You need Docker with Compose 2.

```bash
git clone https://github.com/gautamhardik/SENTINEL.git
cd SENTINEL
cp .env.example .env        # then set SENTINEL_API_KEY and POSTGRES_PASSWORD in .env
docker compose up --build --wait
```

Open <http://localhost:3000>. The API is at <http://localhost:8000>, its documentation at `/docs`. Both are bound to this computer only.

<details>
<summary><b>Without Docker</b></summary>

```bash
pip install -r requirements-dev.txt && pip install -e . --no-deps
DB_ENGINE_TYPE=duckdb uvicorn fraud_detection.api.app:app --reload

cd frontend && npm ci && npm run dev      # in a second terminal
```

In PowerShell, set the variable first: `$env:DB_ENGINE_TYPE = "duckdb"`.

</details>

<details>
<summary><b>Your own copy on Vercel and Neon</b></summary>

1. API, from the repository's root folder: `vercel link` to a new project, then `vercel integration add neon --plan free_v3 -m region=sin1 -m auth=false`. Set `PORT=8000`, `ENVIRONMENT=production`, `DB_ENGINE_TYPE=postgresql` and a `SENTINEL_API_KEY`, and run `vercel deploy --prod`. Vercel builds the `Dockerfile`.
2. Web app: a second project with `frontend` as its root directory. Set `BACKEND_API_URL` to the address of the API and `SENTINEL_API_KEY` to the same key.

</details>

<details>
<summary><b>Train the model yourself</b></summary>

Download `LI-Large_Trans.csv` (16.7 GB) from [Kaggle](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) into `data/raw/`, then:

```bash
python scripts/profile_and_clean_large.py                       # 11 min
python scripts/compute_features_large.py                        # 12 min: history first, sampling afterwards
python scripts/train_and_validate_large.py --promote            # 25 min: goes live only if every gate passes
python scripts/evaluate_model.py models/champion                # the comparison above
```

Times and memory are from a laptop with 32 GB of RAM, of which the scripts used at most 7.5 GB. The gates: at least 10 times better than guessing, probabilities within 25% of the real fraud rate, and cheaper than approving or flagging everything. Settings are in [`ml_config.yaml`](configs/ml_config.yaml).

</details>

<details>
<summary><b>Configuration</b></summary>

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `SENTINEL_API_KEY` | none | Key for scoring, at least 16 characters. Required if `ENVIRONMENT=production`. |
| `ALLOW_UNAUTHENTICATED` | `false` | Set to `true` to run a production API without a key on purpose |
| `ENVIRONMENT` | `development` | `production` in Docker Compose |
| `DB_ENGINE_TYPE` | `postgresql` | `duckdb` for local development. The API never switches by itself. |
| `DATABASE_URL`, or `POSTGRES_HOST` / `_PORT` / `_DB` / `_USER` / `_PASSWORD` / `_SSLMODE` | | PostgreSQL connection |
| `POSTGRES_POOL_SIZE` | `10` | Connections per process |
| `DUCKDB_PATH` | `data/online_store.duckdb` | DuckDB file |
| `CORS_ORIGINS` | `http://localhost:3000` | Only needed if browsers call the API directly |
| `RATE_LIMIT_PER_MINUTE` | `600` | Transactions per client address and process |
| `MAX_TRANSACTION_AGE_DAYS` | none | Reject older transactions |
| `LOG_LEVEL` | `INFO` | |

The web server reads `BACKEND_API_URL` and `SENTINEL_API_KEY`. The browser never sees the key.

</details>

## 🔌 API

`POST /api/v1/predict` scores one transaction, `POST /api/v1/predict/batch` up to 500.

```bash
curl http://localhost:8000/api/v1/predict -H "X-API-Key: $SENTINEL_API_KEY" -H "Content-Type: application/json" -d '{
  "transaction_id": "TX-2", "Timestamp": "2026-12-24T09:30:20Z",
  "From_Account": "ACC_1029", "To_Account": "ACC_8842", "From_Bank": "10", "To_Bank": "99",
  "Amount_Paid": 7500.0, "Amount_Received": 7500.0,
  "Payment_Format": "ACH", "Payment_Currency": "USD", "Receiving_Currency": "USD"
}'
```

The answer when the same account had sent another transfer ten seconds earlier (shortened):

```json
{
  "decision": "FLAGGED_CRITICAL_FRAUD",
  "calibrated_probability": 0.863248,
  "recommended_action": "DECLINE_IMMEDIATELY",
  "risk_tiers": { "monitoring": 0.00968, "decision": 0.02421, "critical": 0.75 },
  "explanation": { "top_risk_drivers": [
    { "feature": "numeric__payment_format_encoded", "value": 15000779.0, "shap_impact": 3.9196 },
    { "feature": "numeric__seconds_since_last_tx", "value": 0.0, "shap_impact": 2.194 }
  ] },
  "earlier_transactions": { "sender": 1, "receiver": 0 },
  "model_version": "v2.0.0"
}
```

<details>
<summary><b>Rules, errors and other endpoints</b></summary>

| Field | Rule |
| :--- | :--- |
| `transaction_id` | Sending the same transaction again returns the same score. Reusing an id for a different transaction returns 409. |
| `Timestamp` | ISO 8601 date and time. UTC is assumed without an offset. More than 5 minutes in the future is rejected. |
| `Payment_Format` | `ACH`, `Wire`, `Cheque`, `Credit Card`, `Cash`, `Reinvestment`, `Bitcoin`; also `ACH Outbound`, `Wire Transfer`, `Cash Deposit` |
| Currencies | `USD`, `EUR`, `GBP`, `CAD`, `AUD` |
| Amounts | Greater than 0 and at most 10¹² |

Errors always look like `{"error": {"code", "message", "request_id", "details"}}`. SHAP values are in log-odds of the raw score, before calibration.

| Endpoint | |
| :--- | :--- |
| `GET /health`, `GET /health/ready` | Process is alive; model and database are ready |
| `GET /metrics` | Uptime and number of scored transactions |
| `GET /api/v1/model/info` | Model version, threshold, and features that cannot match training exactly (none at the moment) |

</details>

## ⚡ Speed

| Live site, 40 payments one after another from a home connection in India | |
| :--- | ---: |
| Marble to answer, median / 95% | 0.30 / 0.91 s |
| of which the engine: history, 61 features, model, reasons | 39 / 43 ms |

After a few idle minutes the free servers fall asleep, and the next answer takes a few seconds (up to 7 s in this test). The marble simply waits a little longer on the hill. What limits speed: [Performance](docs/Performance_Optimization.md).

## 🧭 Honest limits

- **The payments are simulated.** The model learned from [IBM's synthetic dataset](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml), because banks do not publish labelled fraud. How it would do on real payments has not been measured. Don't run your bank on it.
- **Most alerts are false alarms.** At 6 frauds in 10,000 payments, the cheapest policy checks about 16 payments for every fraud it finds.
- **Wire and Reinvestment almost always pass.** The data has 3 frauds among 6.3 million wires and none among reinvestments, so there was nothing to learn.
- **A young account that pays several people in one minute is stopped.** In the simulation that is mostly laundering. In real life it can also be a payroll.
- **Currencies are not converted**, neither in training nor when scoring.
- **The web app has no login.** Anyone who opens it can record payments, which changes later scores. Rate limits are kept per process.

<details>
<summary><b>For developers</b></summary>

```bash
ruff check . && mypy && bandit -c pyproject.toml -r src scripts -q -ll
pytest                                            # DuckDB only
TEST_DATABASE_URL=postgresql://... pytest         # adds the PostgreSQL tests; use a disposable database
cd frontend && npm run lint && npm run build && npm run typecheck
```

```
src/fraud_detection/    Scoring package: api, features, history store, calibration, decision tiers
src/data, warehouse, features, analytics, explainability    Offline data preparation used by the notebooks
scripts/                Cleaning, features, training, evaluation, benchmarks, model card
frontend/               Next.js app, its 3D world (src/world) and the server route that calls the API
models/champion/        Live model files, checked against the checksums in models/registry.json
notebooks/              Original data exploration, kept as a record
tests/                  Unit, API, PostgreSQL and training pipeline tests
docs/                   Reference documentation and the project chronicle
```

</details>

---

<div align="center">

**[Go make a marble. And let it roll. →](https://sentinelhg.vercel.app)**

<sub>Made by <a href="https://github.com/gautamhardik">Hardik Gautam</a> · <a href="LICENSE">MIT License</a></sub>

</div>
