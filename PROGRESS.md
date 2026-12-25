# Progress Log — Zippto Night Owl

## Phase 0: Setup & Plan (2026-12-25)
- Read all dataset files (`README.md`, `questions.md`, `cost_sheet.json`, `cost_rider_by_hour.csv`, `stores.csv`, `riders.csv`).
- Saved `PLAN.md`, initialized git repository (`main`), organized untouched raw files under `data/raw/` (gitignored).
- Installed `duckdb`, `reportlab`, `statsmodels`, `pypdf` alongside existing `pandas`, `numpy`, `scipy`, `streamlit`, `plotly`.
- Ready for Phase 1 profiling and cleaning.

## Phase 1: Data Quality (M1) — PASSED (2026-12-25)
- Profiled all 6 raw tables before modifying; kept `data/raw/` untouched and gitignored.
- Built DuckDB pipeline (`sql/clean.sql` + `src/clean_data.py`): UTC→IST (`+330 min`) and city alias normalization *before* deduplication.
- Reconciled waterfall exactly: `340,249 - 3,702 dups - 10,005 refunds - 900 test - 8,661 cancelled = 316,981` clean delivered orders; `102,224` raw UTC rows.
- Caught and verified exact +6h refund lag (would misclassify 2,946 day refunds as night, 1,357 night refunds as day, 33 pre-launch as post-launch, 36 into Nov 23).
- Generated `DATA_QUALITY.md` and exported clean Parquet files; all integrity assertions passed.

## Phase 2: 12 Questions (M3) & Unit Economics (M2) — PASSED (2026-12-25)
- Implemented all 12 questions and full P&L unit economics in DuckDB SQL (`src/generate_answers.py`).
- Independently re-implemented cleaning + all 12 questions from raw CSVs in pure pandas (`src/verify_pandas.py`): **22/22 checks PASSED with exact match**.
- Key finding: Nights are NOT margin-positive (**-₹21.52/order** vs Day **+₹97.17/order**; total night contribution **-₹631,513.43**). Hyderabad is worst (**-₹52.14/order**).
- Checked refund sensitivities (-₹24.36 and -₹34.44/night order); logged all conflicts & ambiguities in `DECISIONS.md`.
- Exported <1 MB precomputed dashboard tables to `data/app/`.

## Phase 3: Experiment Analysis (M4) — PASSED (2026-12-25)
- Verified 100% compliance (control night=₹25, treatment night=₹0, all day=₹15) across all 42,000 assigned users (20,902 vs 21,098).
- Randomisation passed SRM (chi2=0.91, p=0.339) and covariate balance (max |SMD|=0.0256).
- Average lift was +14.86% night orders/user (CUPED p=1.64e-10) but **−₹12.48/user** night contribution before store cost (p=5.50e-48) and **−₹7.47/user** total contribution (p=0.020); marginal cost of each incremental night order was **−₹129.20**.
- Fixed rank-deficient OLS formula in novelty test (logged in `AI_LOG.md`): true trend is **−0.003375 orders/user/week (p=5.37e-14)**; weekly lift decayed from **+36.57% (W9)** to **−0.03% (W16)**.
- Exported precomputed experiment tables to `data/app/` and `data/processed/experiment_results.json`.

## Phase 4: Differentiators — PASSED (2026-12-25)
- Keep/Fix/Close map (both blended & control-only ₹25 counterfactual) trained on W9–W12 and evaluated out-of-sample on W13–W16: keeping the 4 profitable Bengaluru stores at ₹25 fee swings W13–W16 from **−₹172,811** to **+₹31,296** (+₹204,107).
- City × hour analysis shows 00:00–02:00 IST profitable in Bengaluru (+₹517/+₹205 per store-hr) and Mumbai (+₹373/+₹113) at ₹25 fee; 02:00–04:00 loses money in every city if fixed cost scales pro-rata.
- Habit test exposes naive vs causal gap: naive `total_contrib_pre` appears **+₹107.54/user** higher for night users vs day-only active, yet RCT proves free delivery cuts total contribution **−₹7.47/user (p=0.020)** and produces no significant day-order lift (`p=0.275`, CUPED `p=0.112`); `corr(night, day) = 0.0007`.
- Computed exact algebraic break-even thresholds (blended: 47.22 orders/night or ₹33.10 fee; paid ₹25: 37.11 orders/night) and 4-week pilot kill rules.

## Phase 5: Dashboard (M5) — BUILT & VERIFIED (2026-12-25)
- Built `app.py` reading exclusively compact precomputed files from `data/app/` (~1.1 MB total).
- 6 tabs: Executive Decision & Drill-Down (`City → Store → Hour`), Unit Economics (P&L waterfall + refund sensitivity), Experiment & Habit Test (SRM, balance, novelty decay, naive vs causal), Keep/Fix/Close & Interactive Simulator, Data Quality (UTC→IST proof), and 12 Answers.
- Verified with `streamlit.testing.v1.AppTest`: zero exceptions, unfiltered Orders (`173,726`), Night Margin (`−₹21.52`), Repeat Rate (`85.72%`), Q1/Q10/Q11 match `ANSWERS.md`; empty-filter warning and Simulator sliders pass.

## Phase 6: Documents — COMPLETE (2026-12-25)
- Generated strictly 1-page `CFO_MEMO.pdf` with Unicode `DejaVuSans` (visually verified page image, zero glyph bugs).
- Wrote `REPORT.md`, `README.md`, `WALKTHROUGH.md` (with 25 interview Q&As), `src/run_all.py`, and finalized `AI_LOG.md`.
- Pending user action: create public GitHub repo under `CharanReddy-17` (no `gh` CLI installed) and deploy to Streamlit Community Cloud, then test public URL logged out.
