# Zippto Night Owl — Analysis Report

**Competition:** AccioJob India AI Open, Round 2  
**Question:** *The CFO says night delivery (00:00–04:00 IST) burns cash. Growth says it builds a habit. Settle it with data.*  
**Author:** CharanReddy-17

## Executive Verdict
**Stop free night delivery immediately, close Hyderabad and Gurugram night shifts, and run a 4-week paid-delivery (₹25+) pilot in Bengaluru and Mumbai.**

Night delivery is **not margin-positive overall** (−₹21.52/order vs +₹97.17/order day), free night delivery was a **novelty subsidy** (+36.6% lift in W9 → −0.03% in W16, `p = 5.37e-14`) that **destroyed total contribution** (−₹7.47/user, `p = 0.020`) without lifting day orders (`p = 0.275`). Yet removing the ₹25 promo reveals strong city heterogeneity: **Bengaluru earns +₹324/store-night at full ₹25 fee** (42.4 vs 37.2 break-even orders/night).

## Milestone Checklist (M1–M7)

| Milestone | Deliverable | Key Verified Result |
|---|---|---|
| **M1 — Data Quality** | [`DATA_QUALITY.md`](DATA_QUALITY.md), [`sql/clean.sql`](sql/clean.sql), [`src/clean_data.py`](src/clean_data.py) | `340,249 → 316,981` clean delivered orders; `3,702` dups removed (`1,133` exact + `2,569` cross-src/city); `102,224` UTC rows converted to IST before dedup; `10,005` refunds anchored to original order time (`+6.0h` lag caught); `900` test & `8,661` cancelled excluded. |
| **M2 — Unit Economics** | [`ANSWERS.md`](ANSWERS.md), [`src/generate_answers.py`](src/generate_answers.py) | Full P&L waterfall using `cost_sheet.json` & `cost_rider_by_hour.csv` + `896` store-nights calendar (`16 × 56`). Night **−₹21.52/order** (total **−₹631,513.43**); Day **+₹97.17/order**. Refund sensitivity holds (−₹24.36 & −₹34.44). |
| **M3 — 12 Questions** | [`ANSWERS.md`](ANSWERS.md), [`src/verify_pandas.py`](src/verify_pandas.py) | All 12 answers computed in DuckDB SQL and independently re-implemented from raw CSVs in pure pandas: **22/22 checks PASS**. |
| **M4 — Experiment** | [`src/experiment.py`](src/experiment.py), `data/app/experiment_results.json` | `n = 42,000` assigned users; SRM `p = 0.339`; max `|SMD| = 0.0256`; 0 fee contamination. Night orders/user `+14.86%` (`CUPED p = 1.64e-10`), conv `+0.35 pp` (`p = 0.377`), night contrib pre-store `−₹12.48/user` (`p = 5.50e-48`), total contrib pre-store `−₹7.47/user` (`p = 0.020`), marginal cost `−₹129.20/incremental order`. Novelty OLS slope `−0.003375/wk` (`p = 5.37e-14`). |
| **M5 — Dashboard** | [`app.py`](app.py) (`<1.2 MB` precomputed Parquet in `data/app/`) | Live decision banner, 4 headline KPIs, global filters, City → Store → Hour drill-down, P&L waterfall, novelty chart, naive vs causal habit test, OOS Keep/Fix/Close, interactive scenario simulator, DQ alignment charts, 12 answers. |
| **M6 — CFO Memo** | [`CFO_MEMO.pdf`](CFO_MEMO.pdf) | Strictly 1 page A4, decision in sentence 1, 3 evidence blocks with CIs, risks, break-even thresholds, 4-week pilot & numeric kill rules. |
| **M7 — AI Log** | [`AI_LOG.md`](AI_LOG.md) | Continuous honest log including real caught bugs (`GROUP BY ALL` profiler error, refund join fan-out, rank-deficient OLS novelty formula turning `p=5.37e-14` into `p=0.8744`). |

## Method & Architecture
1. **Engine separation:** DuckDB SQL (`sql/clean.sql`, `src/generate_answers.py`) handles all business logic, joins, store-night calendar (`CROSS JOIN` + `LEFT JOIN`), and unit economics. Python (`scipy`, `numpy`, `statsmodels`) handles SRM, CUPED, 2,000-resample user-level cluster bootstraps, and clustered panel OLS.
2. **Independent verification:** `src/verify_pandas.py` reads directly from `data/raw/*` without touching DuckDB outputs and asserts exact agreement across all 12 answers (22 checks).
3. **Out-of-sample policy validation:** Store-level Keep/Fix/Close labels are assigned strictly on **W9–W12** and evaluated on held-out **W13–W16**. Keeping the 4 profitable Bengaluru stores at full ₹25 fee swings W13–W16 net contribution from **−₹172,810.74** (all 16 stores) to **+₹31,295.81** (+₹204,107 swing).
4. **Habit test (causal vs naive):** Side-by-side comparison exposes why naive total contribution looks +₹107.54/user higher for night users vs day-only active users, while night and day ordering are uncorrelated (`r = 0.0007`) and the randomized experiment finds no day-order lift (`p = 0.275`, CUPED `p = 0.112`) and lower total contribution (`−₹7.47/user`, `p = 0.020`).
5. **Reproducibility & conflicts:** Every conflict/ambiguity and numerical sensitivity is documented in [`DECISIONS.md`](DECISIONS.md). One command (`python src/run_all.py`) rebuilds everything from raw CSVs.

## Links
- **Executive Memo (1 page):** [`CFO_MEMO.pdf`](CFO_MEMO.pdf)
- **12 Answers + SQL:** [`ANSWERS.md`](ANSWERS.md)
- **Data Quality Audit:** [`DATA_QUALITY.md`](DATA_QUALITY.md)
- **Decisions & Sensitivities:** [`DECISIONS.md`](DECISIONS.md)
- **AI Log:** [`AI_LOG.md`](AI_LOG.md)
- **Code Walkthrough & Interview Prep:** [`WALKTHROUGH.md`](WALKTHROUGH.md)
- **Live Dashboard:** https://zippto-night-owl-123.streamlit.app/
- **GitHub Repository:** https://github.com/CharanReddy-17/zippto-night-owl
