# Zippto Night Owl — AccioJob India AI Open (Round 2)

> **Question:** The CFO says night delivery (00:00–04:00 IST) burns cash. Growth says it builds a habit. Settle it with data.  
> **Verdict:** **Stop free night delivery, close Hyderabad & Gurugram night shifts, and run a 4-week paid-delivery (₹25+) pilot in Bengaluru & Mumbai.**

## Quick Links
- **Live Dashboard:** *(to be updated after Streamlit Community Cloud deployment)*
- **1-Page CFO Memo:** [`CFO_MEMO.pdf`](CFO_MEMO.pdf)
- **12 Answers & Exact SQL:** [`ANSWERS.md`](ANSWERS.md)
- **Full Report (M1–M7):** [`REPORT.md`](REPORT.md)
- **Data Quality Audit:** [`DATA_QUALITY.md`](DATA_QUALITY.md)
- **Decisions & Sensitivities:** [`DECISIONS.md`](DECISIONS.md)
- **AI Log:** [`AI_LOG.md`](AI_LOG.md)
- **Code Walkthrough & 25 Interview Q&As:** [`WALKTHROUGH.md`](WALKTHROUGH.md)

## Headline Numbers (Verified: DuckDB == Pure Pandas, 22/22 PASS)
| Metric | Result |
|---|---|
| Clean delivered orders (all 16 weeks) | **316,981** (from 340,249 raw rows) |
| Night margin / order (since launch, blended) | **−₹21.52** (vs Day **+₹97.17**) |
| Free-delivery lift (night orders / user, W9–W16 avg) | **+14.86%** (`0.7467` vs `0.6501`, `p = 1.64e-10`) |
| Weekly lift decay (novelty effect, W9 → W16) | **+36.57% → −0.03%** (OLS `p = 5.37e-14`) |
| Total contribution / user (RCT, before store cost) | **−₹7.47** (95% CI `[−₹13.77, −₹1.16]`, `p = 0.020`) |
| Day orders / user lift (habit test) | `+0.0326` (`p = 0.275`; CUPED `p = 0.112` — NS) |
| Bengaluru paid ₹25 night (control-scaled) | **+₹324/store-night** (OOS W13–16: **+₹31,296** KEEP-4 vs **−₹172,811** all-16) |
| Duplicates removed (Q10) / Raw UTC rows (Q11) | **3,702** / **102,224** |

## Reproduce Everything in One Command
The raw dataset is **not committed** to git. To reproduce from scratch:

1. Download and extract the dataset zip into `data/raw/`:
   - URL: `https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip`
2. Install dependencies:
   ```bash
   pip install duckdb pandas numpy scipy statsmodels streamlit pyarrow plotly reportlab pypdf
   ```
3. Run the entire pipeline (cleaning → 12 answers → pandas verification → experiment → differentiators → dashboard assets → 1-page PDF):
   ```bash
   python src/run_all.py
   ```
4. Launch the dashboard locally:
   ```bash
   streamlit run app.py
   ```

> **Note:** Streamlit Community Cloud runs directly off the lightweight precomputed Parquet & JSON files in `data/app/` (~1.1 MB) using `requirements.txt`. Zero raw data or secrets required.

## Repository Structure
```text
├── app.py                   # Streamlit dashboard (reads only data/app/)
├── sql/clean.sql            # DuckDB cleaning & store-night calendar SQL
├── src/
│   ├── profile_raw.py       # Read-only raw data profiler
│   ├── clean_data.py        # Runs sql/clean.sql, asserts integrity, writes DATA_QUALITY.md
│   ├── generate_answers.py  # Q1–Q12 & unit economics in DuckDB -> ANSWERS.md
│   ├── verify_pandas.py     # Independent raw-CSV pure-pandas verification (22/22)
│   ├── experiment.py        # SRM, balance, CUPED, bootstrap CIs, novelty trend test
│   ├── differentiators.py   # OOS Keep/Fix/Close, habit test, thresholds, pilot
│   ├── build_app_assets.py  # Exports compact JSON/Parquet to data/app/
│   ├── generate_memo_pdf.py # Generates strictly 1-page CFO_MEMO.pdf
│   └── run_all.py           # One-command reproduction runner
├── data/app/                # Committed compact precomputed files (~1.1 MB)
├── CFO_MEMO.pdf             # 1-page executive memo
├── ANSWERS.md               # All 12 answers + exact DuckDB SQL
├── DATA_QUALITY.md          # Waterfall & issue-by-issue audit
├── DECISIONS.md             # Conflicts, ambiguities & numerical sensitivities
├── REPORT.md                # Full report & M1–M7 checklist
├── AI_LOG.md                # Honest AI usage & real caught errors
└── WALKTHROUGH.md           # Plain-language code guide + 25 interview Q&As
```
