# Zippto Night Owl — Execution Plan

**Competition:** AccioJob India AI Open, Round 2 — "Zippto Night Owl"  
**Deadline:** 27 Dec 2026, 11:59 PM IST (target finish ≥6 hours early)  
**Owner:** CharanReddy-17  
**Core Question:** The CFO says night delivery (00:00–04:00 IST) burns cash. Growth says it builds a habit. Settle it with data.

## Principles
- **Correctness first, live link second, originality third, polish last.**
- **Stack:** DuckDB SQL for all business logic, Python (`pandas`, `numpy`, `scipy`, `statsmodels`) for statistics & independent verification, Streamlit + Plotly for the dashboard.
- **Reproducibility:** One command (`python src/run_all.py`) regenerates every Parquet table, check, markdown answer table, and CFO memo PDF from raw files. Raw data is untouched and gitignored; download URL is documented in `README.md`.
- **No invented numbers:** Every figure in any document or dashboard comes directly from code executed in this repo.
- **Dataset conflicts:** Dataset files (`questions.md`, `cost_sheet.json`, `cost_rider_by_hour.csv`, `README.md`) override prompt defaults. Every conflict and ambiguity is recorded in `DECISIONS.md` with sensitivity impact.

## Phases

### Phase 0: Setup & Plan
- [x] Read all dataset documentation (`README.md`, `questions.md`, `cost_sheet.json`, `cost_rider_by_hour.csv`, dimension tables).
- [ ] Place raw dataset untouched under `data/raw/` (gitignored).
- [ ] Initialize git repository, install any missing Python packages, write `PLAN.md`, `DECISIONS.md`, `PROGRESS.md`, `AI_LOG.md`.

### Phase 1: Data Quality (M1)
- Profile every raw file (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`) before transforming anything.
- Detect UTC timestamps from evidence (suffix, `source_system`, hour distribution) and convert to IST *before* deduplicating and *before* any date or night filter.
- Deduplicate exact and near-duplicate rows; normalize city variants; flag and exclude test orders; search for unlisted traps (nulls, impossible timestamps, orphan foreign keys, extreme outliers, currency/unit errors, negative/excess discounts, refund anomalies, experiment contamination).
- Aggregate `REFUNDED` rows (`-R` suffix / negative GMV) onto their original order without treating refund rows as orders and anchoring refunds to the original order's timestamp.
- Build DuckDB cleaning pipeline (`src/clean_data.py` + `sql/clean.sql`) outputting clean Parquet files under `data/processed/`.
- Generate `DATA_QUALITY.md` with detection queries, rows affected, fixes, before/after counts, and exact reconciliation waterfall from raw rows to clean delivered orders.
- Explicitly count duplicates removed (Q10) and raw UTC rows (Q11).
- Gate: All reconciliation assertions pass before Phase 2.

### Phase 2: The 12 Questions (M3) & Unit Economics (M2)
- Implement all 12 questions and unit economics in DuckDB SQL (`sql/answers.sql`, `sql/unit_economics.sql`).
- Follow `cost_sheet.json` strictly: `Net revenue = 0.22 * (GMV - discount) + delivery_fee` (plus sensitivity for refunds on net revenue logged in `DECISIONS.md`).
- Build complete `store × night` calendar for every night-enabled store since launch (including zero-order store-nights), left-join delivered night orders, and allocate ₹2,300/store-night across orders.
- Report contribution margin per order by hour band and city, full waterfall (GMV → refunds/discounts → net revenue → rider cost → packaging → night store cost), and state plainly whether nights are margin-positive.
- Independently verify **all 12 answers** in pure pandas (`src/verify_pandas.py`). Fail build on any mismatch.
- Auto-generate `ANSWERS.md` (`src/generate_answers.py`).
- Gate: DuckDB vs pandas exact match across all 12 questions.

### Phase 3: Experiment (M4)
- Verify from data who was assigned, when, and whether free delivery applied exclusively to night orders (check compliance / contamination / spillovers).
- Randomisation checks: Sample Ratio Mismatch (chi-square) and pre-launch covariate balance (standardized mean differences across pre-launch orders, GMV, city, signup date, night-store access).
- Unit of analysis: assigned user (`n = all assigned`), including zero-order users.
- Metrics: conversion (any night order), night orders per user, conditional AOV, conditional margin per order, total contribution per user. Report effect, 95% CI, p-value; use user-level bootstrap for ratio metrics and CUPED with pre-launch orders where applicable.
- Novelty: lift by week since launch with 95% CIs + formal statistical trend test (e.g., interaction regression / trend slope test).
- Explicitly list threats to validity / what could make the result wrong.
- Save stats JSON/Parquet via `src/experiment.py`.

### Phase 4: Differentiators (Original Analysis)
1. **Keep / Fix / Close Map:** contribution per store-night and city × hour, break-even orders/night. Policy trained/selected on early weeks (e.g., W9–W12) and out-of-sample tested on later weeks (e.g., W13–W16).
2. **Habit Test (Causal vs Naive):** did free night delivery raise *day* orders and *total* contribution per assigned user? Compare randomized causal result side-by-side with the naive night-user vs day-user comparison and quantify the selection bias gap.
3. **Scenario Simulator:** precompute baseline inputs for interactive sliders (delivery fee, rider cost, night store cost, demand multiplier) showing margin and break-even point. Explicitly labelled as assumption-based.
4. **Decision Thresholds & 4-Week Pilot:** exact thresholds where the recommendation flips + concrete 4-week pilot design with numeric kill rules.

### Phase 5: Dashboard (M5)
- Streamlit app (`app.py` + small precomputed Parquet files in `data/app/`).
- First screen: the decision + 4 headline numbers.
- Tabs/pages: Executive Decision, Unit Economics, Experiment & Habit Test, Keep/Fix/Close & Simulator, Data Quality, 12 Answers.
- Metrics: orders, GMV, AOV, margin per order, repeat rate, on-time %.
- Filters: city, hour band, week, experiment group. Drill-down: city → store → hour → orders.
- Transparent store-cost allocation under filters (explicit warning where allocation is undefined/not meaningful).
- Clean contrast, labeled axes, shapes/text + color (no color-only meaning), graceful empty-filter handling.
- Deploy to Streamlit Community Cloud, verify public URL logged out in a fresh browser, test filters/drill-downs/empty states, verify unfiltered metrics match `ANSWERS.md`.

### Phase 6: Documents & Repo
- `CFO_MEMO.pdf`: exactly 1 page, decision in sentence 1, 3 evidence points with numbers + CIs, risks, next action, numeric kill rule.
- `REPORT.md`: full method, M1–M7 checklist, links to artifacts & live dashboard.
- `AI_LOG.md`: updated continuously throughout execution (real errors caught with before/after).
- `README.md`: live link, memo link, answers summary, dataset download instructions, single reproduction command.
- `WALKTHROUGH.md`: plain-language code guide, decision rationale, and 25 likely interviewer Q&As including hard experiment validity challenges.
- Create new public GitHub repo under `CharanReddy-17` (check auth/credentials when needed), push clean repo without raw data or secrets.

## Verification Checklist
- [ ] Phase 1: `DATA_QUALITY.md` reconciled waterfall, raw untouched
- [ ] Phase 2: All 12 answers match DuckDB == pandas
- [ ] Phase 3: SRM, balance, bootstrap CIs, CUPED, novelty trend test
- [ ] Phase 4: Out-of-sample Keep/Fix/Close, causal vs naive habit test, simulator, kill rules
- [ ] Phase 5: Live Streamlit URL tested logged-out & matches `ANSWERS.md`
- [ ] Phase 6: 1-page `CFO_MEMO.pdf`, `REPORT.md`, `AI_LOG.md`, `README.md`, `WALKTHROUGH.md`
