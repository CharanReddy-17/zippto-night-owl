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
