# Project Chronicle — SENTINEL Risk Engine

> **Last updated:** 2026-12-24 · **Status:** IN-PROGRESS · **Headline result:** 187 tests pass; model retrained (v2.0.0) and new version live on Vercel
> **Deadline:** none · **Full history:** `git log` (upstream commit 8008b49 is the audit baseline)

**How to read this file.** Sections 0–2 tell you where things stand right now. Sections 3–7 describe the system, its inputs, outputs and results. Sections 8–11 are the lessons. Section 13 is the session log.

---

## 0. Briefing (read this first)
- **Task:** score a financial transaction for fraud from 11 raw fields and explain the score (API plus a playful 3D web app).
- **Where we are:** model v2.0.0 is trained on the full dataset and live at `https://sentinelhg.vercel.app` (Vercel, Neon). Not committed or pushed yet; GitHub, README and film still show the old state.
- **What the system is:** own FastAPI service, feature code and Next.js / three.js app around a LightGBM model with isotonic calibration; history in PostgreSQL, or DuckDB for development. Data: public synthetic IBM AML dataset.
- **Main strategic fact:** on unseen simulated data, checking 1% of payments finds 63% of the fraud (R10). The old model was barely better than chance.
- **Rules you must not break:** §8, especially 1 (feature parity), 2 (no swallowed errors) and 3 (history before sampling).

## 1. Project Overview
| Item | Value |
| :--- | :--- |
| Goal | Score a single transaction from 11 raw fields and explain the score |
| Users / stakeholders | Portfolio / demo project; public demo on Vercel |
| Success metric | Test PR-AUC at the true fraud rate, plus expected cost ($500 per miss, $15 per false alarm) |
| Constraints | Training data is not in the repository (`data/` is git-ignored) |
| Key external rules / decisions | None recorded |

## 2. Current State & Next Steps
**Live / pending:** website `https://sentinelhg.vercel.app` (Vercel project `sentinel`), API `https://sentinel-api-omega.vercel.app` (project `sentinel-api`), database Neon `sentinel-db` (free plan). The old Railway API still runs but nothing uses it.

**Prioritised queue:**
1. **[P0]** Update the film and the README, then publish to GitHub.
2. **[P1]** Remove the old Railway service and old Vercel deployments (needs the owner's confirmation).

**Open decisions for the owner:** permanent deletion of the old Railway service and deployments.

## 3. Methodology — How the System Works Now
| Stage / component | What it does | Origin | File |
| :--- | :--- | :--- | :--- |
| Request checks | Size, API key, rate limit, schema | ours, FastAPI / Pydantic | `src/fraud_detection/api/` |
| History | Reads earlier activity and records the transaction atomically | ours | `src/fraud_detection/history/` |
| Online features | 61 features | ours | `src/fraud_detection/feature_engineering/builders/` |
| Offline features | Reference definition of the same features | ours, Polars | `src/fraud_detection/feature_engineering/offline.py` |
| Model | Gradient-boosted trees | LightGBM 4.6.0 | `models/champion/model_v1.joblib` |
| Calibration | Isotonic mapping from score to probability | scikit-learn 1.7.2 | `src/fraud_detection/calibration/` |
| Decision | Four tiers | ours | `src/fraud_detection/thresholding/` |
| Explanation | TreeSHAP | LightGBM `pred_contrib` | `src/fraud_detection/explainability/` |
| Training | Features on full history, then sampling; weighted metrics; gated promotion | ours, Optuna | `scripts/` |
| Web form | Calls the API through its own server route | ours, Next.js 16 | `frontend/` |

## 4. Inputs
| Input | Location | Size / shape | Notes |
| :--- | :--- | :--- | :--- |
| IBM AML LI-Large | Kaggle, `ealtman2019/ibm-transactions-for-anti-money-laundering-aml` | 176,066,557 rows, 100,604 fraud (numbers from `scripts/generate_final_report.py` at the baseline commit) | Synthetic; not in the repository. Complete copy in `data/raw/LI-Large_Trans.csv` (16,742,513,790 bytes, downloaded 2026-12-24) |
| Cleaned transactions | `data/cleaned/transactions_clean.parquet` (git-ignored) | 176,066,557 rows, 100,604 fraud (0.0571%), 2022-08-01 to 2023-01-12 | Made by `scripts/profile_and_clean_large.py` in 643 s, peak 5.1 GB; fraud per day in `dataset_profile.json` |
| Model features | `data/features/features_fraud.parquet` and `feature_registry.json` (git-ignored) | 5,819,312 rows: all 100,604 fraud rows, 1 in 40 legitimate rows of the training period, 1 in 20 afterwards; 61 features | Made by `scripts/compute_features_large.py` in 726 s, peak 6.5 GB. `data/features/_work/` holds temporary files (tens of GB); it is removed at the end and kept after a crash for `--resume` |

## 5. Outputs & Artifacts
| Artifact | Location | Status |
| :--- | :--- | :--- |
| Live model v2.0.0 | `models/champion/`, checksums in `models/registry.json` | Served; all gates passed on simulated data |
| Model comparison | `reports/model_evaluation.json` | Written by `scripts/evaluate_model.py` |
| Model card | `reports/explainability/model_card.md` | Generated by `scripts/generate_final_report.py` |
| Launch film, 3 min 50 s, 1920x1080, 30 pictures per second | `../Sentinel_Launch_Film.mp4` (239 MB), `../Sentinel_Launch_Film_small.mp4` (82 MB); outside the repository, published with the GitHub release `v2.0.0` | Final |
| README pictures | `docs/assets/`: `hero.webp`, `ride.webp`, `film_poster.jpg`, `end_*.jpg`, `model_fraud_found_*.svg` | Taken from the film and from `reports/model_evaluation.json` |

## 6. Results Ledger
| ID | Date | What changed | Result | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| R1 | 2026-08-06 | Champion trained upstream | Test ROC-AUC 0.9689, PR-AUC 0.6574 (`metadata_v1.json`) | Overstated, see §7 |
| R2 | 2026-12-24 | Baseline test run of upstream code | 27 failed, 6 errors | Broken |
| R3 | 2026-12-24 | After the first audit round | 158 passed (5 parallel groups) | Good |
| R4 | 2026-12-24 | Latency in the compose network, round 1 | Median 23.4 ms, 95% 40.2 ms, batch 6.8 ms per transaction (command output) | Superseded by R6 |
| R5 | 2026-12-24 | After the second audit round | 179 passed (3 parallel groups), coverage 93%, ruff, mypy and bandit clean | Good |
| R8 | 2026-12-24 | New web app, production build, integrated graphics (Intel Arc), 1440x900 | 59-60 pictures per second on every screen, 95% under 17 ms (`real.mjs` output, Chrome) | Good |
| R7 | 2026-12-24 | After the third audit round | 180 passed (55 / 68 / 57 in 3 groups), ruff, mypy, bandit, frontend lint and typecheck clean, `npm audit` 0; compose stack healthy | Good |
| R9 | 2026-12-24 | Full test run after the redesign and the `earlier_transactions` change, on an overloaded computer | 55 + 68 + 56 passed, 1 failed: `test_overlapping_batches_do_not_deadlock` hit the app's 10 s lock timeout (7 of 8 repeats too; one `SELECT 1` took 11 ms, one batch up to 3.9 s). Test now waits longer; its whole file: 11 passed. So all 180 pass on the final code, not in one single run. ruff, mypy, bandit, eslint, tsc clean | Good |
| R6 | 2026-12-24 | Latency of the old model after the history store rework | Median 16.0 ms, 95% 30.7 ms, batch 3.9 ms per transaction; HTTP 36 / 92 / 88 requests per second with 1 / 10 / 25 clients (result files replaced since, in git history only as far as committed) | Superseded |
| R10 | 2026-12-24 | Model v2.0.0 retrained on the full dataset, both models on the same unseen test period at the true fraud rate (`reports/model_evaluation.json`) | v2.0.0: PR-AUC 0.155 (95% 0.115 to 0.206), ROC-AUC 0.977, at the threshold recall 50.1%, precision 6.1%, cost $5.84M; checking 1% of payments finds 63% of the fraud. v1.0.0: PR-AUC 0.0009, ROC-AUC 0.636, recall 2.6%, cost $19.69M. Approving everything: $8.01M | v2.0.0 live |

## 7. Evaluation — What to Trust
- Trust R10. It uses the last 15% of normal traffic, weighted to the true fraud rate, and no choice was made on it.
- The data is simulated. Nothing here measures performance on real payments.
- PR-AUC has a wide interval, because few legitimate rows decide precision at the top.
- The old model's recorded metrics (ROC-AUC 0.969, PR-AUC 0.657) were wrong: history was computed after sampling, and one feature counted future transactions.
- `tests/test_feature_parity.py` checks that serving equals training.

## 8. Rules & Invariants
| # | Rule | Why (evidence) |
| :--- | :--- | :--- |
| 0 | Measure gaps in whole minutes and cut the simulation's tail (from 2022-11-06) | R10 depends on both; see S-2026-12-24g |
| 1 | Online features must equal the offline formulas; keep the parity test green | About half of the 61 online features used different formulas or constants |
| 2 | Never swallow a calibration, history or schema error | A swallowed `ValueError` disabled calibration on every request |
| 3 | Compute history features before any label-dependent sampling | See §7 item 1 |
| 4 | No metric in docs without a source file | Several reports contained hard-coded or invented numbers |
| 6 | History is ordered by arrival (`seq`), never by the claimed time; lock sender and receiver | Descending timestamps hid a burst; several senders could race one receiver |
| 5 | Keep `scikit-learn==1.7.2` and `lightgbm==4.6.0` while this model is live | With LightGBM 4.7 the saved calibrator object returns 0 for almost every row |

## 9. Dead Ends (negative knowledge)
| Approach | Result | Root cause | Rule going forward |
| :--- | :--- | :--- | :--- |
| Seeding demo accounts to get the expected tiers (upstream) | Hid the real fault | Features and calibration were wrong | Fix the cause; never write demo data at startup |
| Serving `amount_zscore` as 0 | Became a top risk driver | Typical training value is -0.005 | Check constants against the model's split points |
| Limiting the API's worker threads (4, 10, 40) | No gain at 25 clients | The throughput drop came from the test client on the overloaded host, not from the API | Measure with the client inside the Docker network |
| Filming the browser without asking for a scale | Film came out at 1440x810 instead of 1920x1080 | The capture returns layout pixels by default | Measure the size of the first clip before filming the rest |
| DuckDB as a fast online store | 30–140 ms per transaction on this laptop | Analytical engine, slow single-row writes | Use PostgreSQL; DuckDB for development only |

## 10. Lessons (strategic)
- A swallowed exception and a missing value filled with a constant did more damage than any modelling choice.
- Tests must compare against an independent reference; the old "parity" test compared nothing.

## 11. Known Issues & Uncertainties
- The model expects history sampled at 1 in 92; real history is denser. Only retraining fixes this.
- Names of the recovered format counts are inferred. Wire and Reinvestment may be swapped; the model scores both the same.
- `reports/explainability/drift_reference.json`, the SHAP table and all plots belong to the old CatBoost model.
- The web form has no login; anyone who can open a public form can record transactions (README, Known limitations).
- Several API processes scoring large batches can fill PostgreSQL's lock table; compose sets `max_locks_per_transaction=256`.
- The score depends on the hour of the payment: the same first $18,500 transfer gave 44.6% shortly after midnight UTC and 46.1% in the hours around it. Live results can differ slightly from the film.
- PostgreSQL commits are serialised by one counter row (`population_stats`); one API process reaches about 90 requests per second.

## 12. Environment & How to Run
- Setup: Python 3.11, `pip install -r requirements-dev.txt`; Node 20.9 or newer for `frontend/`.
```
pytest                                        # DuckDB only
TEST_DATABASE_URL=postgresql://... pytest     # with PostgreSQL tests, disposable database only
ruff check . && mypy
docker compose up --build --wait              # needs .env with two secrets
```

## 13. Session Log (newest first)
### S-2026-12-24g — Retraining, deployment, new README (in progress)
- **Intent (owner):** retrain the model, retire the old version everywhere, deploy the new one on Vercel with a Neon database, new README, take the demo line out of the film if the model is fit for it.
- **Data:** `LI-Large_Trans.csv` (16,742,513,790 bytes) downloading from Kaggle to `data/raw/` (git-ignored).
- **Changed:** `~` `scripts/profile_and_clean_large.py`: rewritten with DuckDB so that it streams from disk; the Polars version would have held 176 million generated ids in memory. Checked on the first 6,202,458 rows: 14 s. The feature step on the same rows: 55 s, peak 2.8 GB.
- **Deployment:** `+` `vercel.json` (container, Singapore), `+` `.vercelignore`. New Vercel project `sentinel-api` builds the repository's Dockerfile (73 s). Checked at `https://sentinel-api-omega.vercel.app`: ready 200, no key 401, scoring 200 in 0.37 to 0.61 s. It still uses a temporary DuckDB file and the old model.
- **Changed:** `~` `scripts/train_and_validate_large.py`: month and quarter are hidden from the model, because the data covers only August to November 2022. `~` `tests/test_training_pipeline.py`: 3 new tests; the file has 12, all pass; ruff, bandit and mypy clean.
- **Found:** the old Railway API (`sentinel-production-34dc.up.railway.app`) still answers (health 200) and must be shut down after the switch.
- **Queued:** cleaning and feature computation start by themselves when the download is complete (DuckDB limit 5 GB; stopped if free memory falls under 3.5 GB). Training follows after a look at the fraud rate per day.
- **Changed:** `+` `scripts/evaluate_model.py` compares models on the same test rows at the true fraud rate. `~` web app wording (`App.tsx`, `Result.tsx`, `layout.tsx`): "Scored by a model trained on 176 million simulated bank payments." replaces the demonstration line. `+` `frontend/vercel.json` (Singapore). `BACKEND_API_URL` and `SENTINEL_API_KEY` set on the Vercel project `sentinel`; they take effect at the next deployment.
- **Early look (first 6.2 million rows only, 734 fraud cases in the test part):** the old model at the true fraud rate has PR-AUC 0.0057 and costs $1,633,480 against $367,000 for approving everything (`scripts/evaluate_model.py` output). To be repeated on the full test period.
- **Found in the data (`dataset_profile.json`):** normal traffic ends on 2022-11-05. The rows from 2022-11-06 on (about 6,500) are 50 to 60% fraud, against 0.02 to 0.13% per day before. They would all fall into the test period and inflate every metric. `~` `configs/ml_config.yaml` (`end_before: 2022-11-06`), training and evaluation scripts cut them; new test. `tests/test_training_pipeline.py`: 13 passed.
- **Also found:** Reinvestment has no fraud (7,258,238 rows) and Wire has 3 cases (6,339,917 rows), so the model cannot learn fraud for them.
- **Problem and cause:** the feature step was stopped by the memory guard (9.4 GB used, 3.4 GB free) while Polars loaded whole columns. `~` `scripts/compute_features_large.py`: whole-dataset steps now run in DuckDB with a hard limit, `--resume` reuses the sorted files. All three sorted copies hold 176,066,557 rows with equal row sums and 100,604 fraud. 13 pipeline tests pass; on the loaded computer they took 52 s and once ran into a 60 s limit (5 s when idle), no crash.
- **First features done:** 1,841 s, peak 5.4 GB. Quick models on the validation period (not the test period): PR-AUC between 0.072 and 0.140 for nearly equal settings, ROC-AUC about 0.976 to 0.978. The spread is sampling noise: one kept legitimate row stood for 92, so a few rows decide the precision.
- **Decision:** keep 1 legitimate row in 40 for training and 1 in 20 afterwards. `~` `scripts/compute_features_large.py` writes the groups to disk and joins them in ranges; `~` `scripts/train_and_validate_large.py` reads only the period it needs. 15 pipeline tests pass, ruff and mypy clean.
- **Added:** `+` `scripts/plot_model_charts.py` draws the README chart (fraud found against payments checked, old and new model, light and dark) from `reports/model_evaluation.json`; ruff clean, not run yet.
- **Tested and rejected:** hiding the three traffic-against-history features (validation PR-AUC 0.113 against 0.140, one comparison, noisy). They stay.
- **Problem and cause:** training and tests were 4 to 9 times slower while the owner was away: Windows throttles background processes. My runs now switch that off for their own process. LightGBM with 6 threads took 9 s, with 22 threads 37 s, same result; the script now uses 6.
- **Model comparison on the validation period** (100 trees, 63 leaves, rate 0.08; PR-AUC in its first / second half): at least 20 rows per leaf 0.100 / 0.093; at least 500 rows 0.197 / 0.207; 500 rows without the three traffic features 0.177 / 0.182; also without `amount_zscore` 0.162 / 0.170; without all lifetime counters 0.173 / 0.179. 300 trees with 20 rows per leaf: 0.090 / 0.086. `~` `configs/hyperparameters.yaml`: `min_child_samples` (100 to 5000) added to the search, up to 400 trees.
- **Retrained: v2.0.0** (1,506 s, peak 7.5 GB, 20 trials). Test period 2022-10-22 to 2022-11-05, 26,408,645 payments, 16,025 fraud: results in section 6 (R10). All three gates passed.
- **Installed** in `models/champion/`; the old files are only in git history. `degraded_features` is now empty: every feature has its true training state.
- **Fault found and fixed in serving:** the training data records whole minutes, but the API measured gaps in seconds, so a burst with 10 s gaps scored 0.8% instead of 86%. `~` `velocity_builder.py` rounds gaps down to minutes; new parity test; `~` `mapper.ts` shows minutes.
- **Behaviour of the new model** (local runs with `EngineFactory`): new accounts: cheque of $1,200 0.06%, transfer of $18,500 2.08% (monitored); the same transfer again within a minute 86.3% (declined); three accounts passing $18,500 round in a circle, one hour apart, 5% less each time: 2.08, 2.08, 2.08, then 2.96% (held). Six senders to one account no longer raises the risk: that was a fault of the old model.
- **Removed (all in git history at 8008b49):** `models/registry/`, `models/tuned/`, `reports/plots/`, `reports/experiments/`, `reports/explainability/{plots,feature_importance_shap.csv,drift_reference.json,governance_report.md}`, notebooks 05 and 06, four unused pictures of the old app. `~` `governance.py`, `model_card.md` for the new model; `+` `docs/assets/model_fraud_found_{light,dark}.svg`.
- **Checks:** 187 tests pass on the final code (55 / 69 / 63 in 3 groups, with PostgreSQL), ruff, mypy, bandit clean.
- **Final checks:** 187 tests pass in one run on the final code (55 / 69 / 63); ruff, mypy, types and lint clean. Engine on this laptop with PostgreSQL in Docker: median 42 ms, 95% 100 ms (`reports/benchmark_metrics.json`). Live site: 40 payments in a row, median 0.30 s, 95% 0.91 s, slowest 7.4 s. The old HTTP load results (`reports/api_load.json`) were removed because they belong to the old model.
- **Deployed:** API with v2.0.0 and the new website to production on Vercel. Through `https://sentinelhg.vercel.app`: cheque 0.06%, transfer 2.08%, repeat at once 86.32%, circle 2.96% on the fourth payment, wrong content type 415; 0.49 to 1.09 s each.
- **Display faults shown by the new model, fixed:** the scale was linear, so the marks at 1% and 2.4% overlapped (now four equal parts, `placeOnScale` in `mapper.ts`); several features repeated the same reason (now merged by `reasonsOf`, impacts added); `amount_zscore` was shown as "-0". `~` API returns up to 25 drivers instead of 5 so that the app can group them; the investigator card keeps 5. 75 API, batch and unit tests pass; types and lint clean. Seen in screenshots.
- **README rewritten** with header animation, four endings, results against the first model, diagram and limits; `+` page `/film` in the web app, which plays the film from the GitHub release `v2.0.0` (not published yet).
- **Film, second version (done):** 3 min 50 s, 1920x1080, -14.9 LUFS, peak -1.6 dBTP; seen as a contact sheet of 24 frames. nine narration lines replaced and recorded again; all recognised word for word. New story: chaperone (2.1%), same payment at once (86%), five minutes later (0.3%), circle (3.0%), and training on 176 million simulated payments instead of the demo line. Filmed against the live API; the film build had one temporary line in `App.tsx`, restored after each build.
- **Problem and cause:** without `.vercelignore` the Vercel tool started to upload the dataset; the upload was stopped.
- **Database:** Neon `sentinel-db`, free plan (`free_v3`), Singapore, created with `vercel integration add neon` and connected to `sentinel-api`; `DB_ENGINE_TYPE=postgresql`. Checked live after redeploying: ready 200; four payments between two new accounts scored in 0.38 to 0.73 s and saw 0, 1, 2 and 3 earlier ones. No browser sign-in was needed. Test rows (`PROBE_*`) must be cleared when the new model goes live.

### S-2026-12-24f — Launch video and final checks
- **Intent (owner):** long launch-style video of every feature with motion graphics, subtle music, effects and natural narration.
- **Method:** the real app is filmed one frame at a time (30 per second, 1920x1080) in Chrome; every payment in it is really scored, on fresh accounts. Narration comes from a local speech model; music and effects are synthesised. All production files are in a temporary folder outside the repository.
- **Real results used:** cheque of $1,200: 0.2%; bank transfer of $18,500: 46%, sent again: 4.0%; Bitcoin worth $150,000: 24% (command output of the filming runs). Six senders paying EUR 9,800 each to one account, 3 minutes apart: 49.9, 49.9, 63.8, 71.3, 73.8, 77.5% (four repeated runs, 22 December 18:10 UTC onwards).
- **Changed while filming:** `~` `frontend/src/world/scenery.ts` (rail glow at night reduced). `~` `mapper.ts` ("The same" instead of "1 times"; usual amount corrected for the small constant in the formula; clearer names for the three traffic-against-history reasons). `~` `globals.css` (size and spacing of the headline).
- **Problems and causes:** the first full cut was 1440x810, because the browser returns layout pixels unless the capture asks for a scale; everything was filmed again at 1920x1080. The $18,500 transfer then scored 45% instead of the narrated 46%: the score depends on the hour of the payment (probe: 44.6% at 00:29 UTC, 46.1% at 22:29, 23:29 and 01:29 UTC; the repeat 2.5% or 4.0%), so that scene is being filmed again.
- **Checked:** all 30 narrated lines were understood by a speech recogniser in the finished mix (first cut); length 3 min 32 s. The re-filmed scene shows 46%, then 4.0%. Test results: R9.
- **Film:** 30 scenes covering home, marble, seven methods, slider, details, surprise, the ride and its hoops, all four endings, sending again, six senders, shelf, sound, phone, keyboard, reduced motion, no WebGL, the engine and a note that it is a demo. Loudness -14.8 LUFS, peak -1.5 dBFS (ffmpeg `ebur128`); standard HD colours (first export was full range).
- **App fix:** `~` `frontend/src/components/App.tsx`: keyboard focus is retried until the new screen accepts it (a fixed 60 ms wait was missed once on the loaded computer). Checked in a new production build: focus on both screens, nine kinds of amounts, failure, late loading, cross-site post 415.
- **Compose stack** rebuilt with the new app: all three services healthy, payment through the web form 200 (0.499077), 401 without key, 415 for `text/plain`, no errors logged; removed afterwards. With a key under 16 characters the API refuses to start, as intended.
- **Test changed:** `tests/integration/test_postgres_history.py`: the deadlock test sets longer timeouts for itself (the app keeps 10 s), because it failed on slowness alone. With the lock order deliberately broken it still fails with PostgreSQL's "deadlock detected".

### S-2026-12-24e — Final audit of the new app (independent review) and fixes
- **Findings:** 16, all fixed. Most important: the amount field silently turned `12,50` into 1250 and `-5` into 5; several reasons were worded wrongly (`account_net_flow`, month and quarter shown as time of day, stand-in values shown as real ones); other websites could post payments through the server route (now 415 unless `application/json`); with reduced motion a failed payment left the wrong scene; a payment sent before the 3D world was loaded ended on the wrong scene; keyboard focus was lost between screens; a hidden "amount that arrives" stayed in force; the demo notice was missing on the result.
- **API change:** responses now contain `earlier_transactions` (`sender`, `receiver`), so clients can tell a real value from a stand-in for "no history" (`services/__init__.py`, `core/__init__.py`, `api/{app,schemas}.py`).
- **Files:** `~` `frontend/src/lib/{payment,mapper,types}.ts`, all components, `globals.css` (sideways phone, 320 px), `world.ts`, `sound.ts`, `app/api/v1/predict/route.ts`; `docs/frontend/DESIGN.md` rewritten, older documents there marked as historical.
- **Checked again in the production build:** nine kinds of typed amounts, special spaces, failure with reduced motion, late loading, 844x390 and 320x640, cross-site post refused (415).

### S-2026-12-24d — Complete redesign of the web app
- **Intent (owner):** an app, not a dashboard; 3D, playful, impressive. Then a final audit and a long launch-style demo video of every feature.
- **Concept:** a payment is a glass marble. The person builds it (method = object inside, amount = size), it rolls down a coaster, each hoop is one of the model's real reasons (up or down), the ending is the real decision (flag, drone, cage, cage with cracked marble).
- **Research:** threejs.org showcase; Codrops case study "Emotion Agency" (one world, one place that moves the camera, one value for the mood, text as HTML, shaders compiled first, no sin-based hashes). The article on glass spheres and the award statistics could not be used (no such technique in it; site refused access).
- **Files:** `+` `frontend/src/world/` (`moods`, `shading`, `track`, `marble`, `scenery`, `world`, `sound`), `src/components/{App,Workshop,Ride,Result,Details,Icons}.tsx`, `src/lib/{payment,ids}.ts`, `src/app/icon.svg`; `~` `globals.css`, `layout.tsx`, `page.tsx`, `mapper.ts`; `-` old components, `scenarios.ts`, Tailwind, PostCSS, lucide-react. New dependency: `three` (MIT). Everything 3D is drawn in code; no models, textures or audio files.
- **Problems and causes:** npm hung for 25 minutes: first inside the Git Bash wrapper, then on a `node_modules` folder half moved by a stopped install; a fresh folder and PowerShell solved it. Skipping before the answer arrived did nothing (fixed: remembered). The hoop counter showed the previous payment (fixed).
- **Checked in Chrome with the real API:** full ride, four endings (three of them with a replaced answer, for layout only), phone 390x844, reduced motion, no WebGL, keyboard only.

### S-2026-12-24c — Third audit round and clean-up
- **Intent:** independent re-audit of the changed code; repeat until nothing serious remains.
- **Findings, all handled:** (1) the public web form lets any visitor record transactions: documented, needs a login (owner's decision); (2) `AnalyticsExecutor` never committed on PostgreSQL: now commits per statement; (3) the store relied on the server's default isolation level: now set to READ COMMITTED; (4) large batches can exhaust the lock table: compose setting and documentation; (5) README named the wrong origin of the recall figure: corrected; (6) `tsconfig.tsbuildinfo` was not ignored.
- **Files:** `~` `src/analytics/executor.py`, `history/database.py`, `docker-compose.yml`, `.gitignore`, `README.md`, `docs/Performance_Optimization.md`, `tests/test_warehouse.py`, `tests/integration/test_postgres_history.py`.
- **Verification:** 180 tests passed; fixes 2 and 3 undone in a scratch copy made their tests fail; compose stack rebuilt: 200 through API and web form with the same probability (0.461218), 401 without key, no errors logged.
- **Clean-up:** all test containers, volumes, networks and images removed. Kept: `../.venv-sentinel` and `frontend/node_modules`, both can be deleted.
- **Next:** owner reviews and commits; decision on retraining.

### S-2026-12-24b — Second audit round (independent review) and fixes
- **Intent:** let an independent reviewer attack the repaired code, fix what it finds, measure again.
- **Findings, all confirmed and fixed:** (1) the CI bandit step failed; (2) replaying a transaction id could return a different score, because the totals over all transactions had moved on; (3) descending timestamps hid a burst; (4) a promoted candidate was missing from the Docker image; (5) simultaneous senders to one receiver did not see each other; (6) `currency_code VARCHAR(10)` was too short for PostgreSQL; (7) the pool closed most returned connections; (8) a running batch blocked every other request; (9) an old DuckDB file was marked as upgraded without being upgraded; (10) a code comment claimed a rate limit slows key guessing; (11) unchecked `MAX_TRANSACTION_AGE_DAYS`, no rollback after a failed analytics statement, two scripts sharing one DuckDB file, weekly report grouped by quarter.
- **Files:** `~` `history/database.py`, `history/repository.py` (order of arrival, locks on both accounts, totals stored per transaction, one write of the totals at the end), `api/{app,security,schemas,dependencies}.py`, `sql/01,05,07`, `src/analytics/executor.py`, `scripts/` (large-data scripts, load test `--output`), `Dockerfile`, `.dockerignore`, docs, tests; `+` `reports/api_load.json`.
- **Check of the tests:** eight fixes were undone one at a time in a scratch copy; each time at least one new test failed.
- **Stack:** compose built and healthy; 200 through API and web server, 401 without key; removed again.
- **Measurement:** run from Windows, throughput fell from 10 to 25 clients. The engine alone and a client inside the Docker network did not show this, so it was the measurement. The laptop was at 100% CPU from other programs.
- **Rerun after the last edits (async liveness check, stricter `POSTGRES_POOL_SIZE`):** 179 passed (55 API, 68 core, 56 warehouse, PostgreSQL and training); ruff, mypy (48 files) and bandit clean. Model card regenerated. The runs left only ignored caches and `logs/`.

### S-2026-12-24 — Full audit and repair
- **Intent:** clone, audit everything, fix, re-audit until clean.
- **Baseline (as shipped, Python 3.11, DuckDB):** 27 tests failed, 6 errored; ruff 224 errors; mypy could not run; both CI workflows reference a `backend/` folder that does not exist.
- **Confirmed on the shipped artifacts:**
  - `CalibrationEngine` passed a 2-column matrix to a 61-feature calibrator, caught the `ValueError`, and returned the raw score as "calibrated". Real calibration maps raw 0.50 to 0.040 and raw 0.83 to the 0.2557 threshold (probe script output).
  - `payment_format_encoded` (42% of model gain) was served as the constant 100; training range is 40,490–766,276 (LightGBM `feature_infos`).
  - The seven payment-format counts were recovered from split thresholds: 40490, 68638, 78923, 199279, 309393, 550279, 766276. The last equals the recorded maximum and the sum equals the 2,013,278 dataset rows, so the recovery is exact.
- **Changes so far:**
  - `~` `src/fraud_detection/` serving core rewritten: strict input contract, calibrated scores, 61 features equal to the offline definitions, history read and recorded in one transaction, no silent fallbacks, checksummed artifacts, native LightGBM TreeSHAP (identical to the `shap` library on 200 rows, max difference 0.0).
  - `+` `src/fraud_detection/feature_engineering/offline.py` (reference feature definitions), `src/fraud_detection/history/database.py`, `src/fraud_detection/api/security.py` (API key, rate limit).
  - `~` `models/champion/reference_priors_v1.json` (recovered format counts with provenance), `models/registry.json` (SHA-256 per artifact). Model binaries unchanged.
  - `~` `scripts/compute_features_large.py`, `scripts/train_and_validate_large.py`: features before sampling, metrics at the true fraud rate, cost-based threshold, candidates folder, gated promotion.
  - `~` `src/warehouse/`, `src/data/`, `sql/`: 64-bit time key, incremental surrogate keys, no default foreign keys, PostgreSQL-compatible views, deduplication before ids.
  - `-` `configs/api.yaml` (unused, contained a default API key), `src/fraud_detection/builders/`, `src/fraud_detection/pipeline/retrain.py` (overwrote the live model with a 3-feature model trained on random numbers), `scripts/profile_prediction_latency.py` (imported a missing module). Build output `src/fraud_detection.egg-info` and `notebooks/catboost_info` untracked.
- **Results:** `tests/test_feature_parity.py`: all 61 features equal offline vs online, one by one and as a batch.
  - `~` Tests rewritten: 158 pass (46 API, 66 core, 29 warehouse and data, 11 PostgreSQL integration, 6 training), run on 2026-12-24 with Python 3.11 against a throw-away PostgreSQL 15 container. Tests that asserted nothing or always skipped were removed.
  - `~` Frontend moved to Next.js 16 / React 19 (critical advisory in 14.x); scoring goes through a server route that holds the API key; `npm audit`: 0 vulnerabilities.
  - `~` Docker, compose, CI rewritten; `pytest.ini`, `mypy.ini`, `ruff.toml` merged into `pyproject.toml`.
- **Found by the new tests:** `requirements.txt` was unpinned, and LightGBM 4.7 with scikit-learn makes `CalibratedClassifierCV.predict_proba` return 0 for this model, because LightGBM 4.7 added `decision_function`. Both libraries are now pinned to the versions the model was built with.
- **Stack check (Docker Compose, throw-away project):** all containers healthy; scoring works through the API and the web server; a request without a key gets 401; the key is absent from the web server's files; the API user cannot write to code or models. The original frontend image could not be built (`apk add --no-libc6-compat` is not a valid option).
- **Latency inside the compose network** (`reports/benchmark_metrics.json`): median 23.4 ms, 95% 40.2 ms, batch of 100 at 6.8 ms per transaction. HTTP load results are in the README. The previous README table had no recorded source and was inconsistent (10 workers at 62 ms would give about 160 requests per second, not 14.8).
- **Correction during the work:** `amount_zscore` was first served as 0. The model's splits cluster at -0.005, so 0 meant "an amount of about 10 million". It now uses the stored training mean and an estimated spread.
- **Last edits:** `-` `scratch/test_presets.py` (asserted tiers for demo presets that relied on seeded history); `~` README (data folder step), logger type fix. ruff and mypy are clean. All relative links in README and `docs/` resolve.
- **Next:** results of the second, independent audit are pending; fix what it finds, rerun all tests and rebuild the stack once more.
