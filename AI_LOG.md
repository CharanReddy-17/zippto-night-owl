# AI Log (M7) — Zippto Night Owl

Honest log of how AI was used, how every result was verified, and real errors caught during development (with before/after). Nothing staged.

## Workflow & Verification Protocol
- **Primary engine:** DuckDB SQL (`sql/*.sql`) for all data cleaning, unit economics, and business questions.
- **Independent verification:** Pure pandas re-implementation (`src/verify_pandas.py`) of all 12 answers; build fails on any discrepancy.
- **Rule:** Every number in any deliverable (`ANSWERS.md`, `DATA_QUALITY.md`, `CFO_MEMO.pdf`, `REPORT.md`, dashboard) is computed directly by scripts in this repo — zero hardcoded or invented figures.

## Real Errors Caught & Fixed During Build

### 1. DuckDB `GROUP BY ALL` Profiler Bug (Phase 1 Profiling)
- **What happened:** In `src/profile_raw.py` check #8, I wrote `SELECT COUNT(*) AS c FROM raw_orders_str GROUP BY ALL HAVING COUNT(*) > 1` intending to find exact duplicate rows. Because there were no non-aggregate columns in the `SELECT` list, DuckDB grouped the entire table into 1 row.
- **Before:** Reported `exact_dup_groups = 1`, `extra_exact_dup_rows = 340,248` (obviously wrong!).
- **How caught:** Sanity-checking the profiler output immediately flagged that `340,248` exact dup rows out of `340,249` made no sense.
- **After:** Computed exact duplicates properly using `COUNT(*) - COUNT(*)` on `SELECT DISTINCT * FROM raw_orders_str`, yielding **1,133** byte-exact duplicates and **2,569** cross-source/city-variant duplicates (**3,702** total).

### 2. Refund Audit Fan-Out Join Bug (Phase 1 Profiling)
- **What happened:** In `src/profile_raw.py` check #17, the `orig` CTE used `SELECT DISTINCT order_id, status, customer_id, store_id, created_at, ...` *before* UTC→IST conversion. Because 48 duplicate `order_id`s had both `app` and `legacy_pos` timestamps, joining refunds to `orig` caused a 1:2 fan-out.
- **Before:** Reported `refund_rows = 10,176` instead of the true `10,128` raw refund rows.
- **How caught:** Cross-checked against check #5 (`7,132 + 2,996 = 10,128` raw refund rows).
- **After:** Deduplicated `orders` after UTC→IST conversion and city normalization first; verified **10,005** unique refunds matching 100% 1:1 with non-test `DELIVERED` orders.

### 3. Template Bug in `DATA_QUALITY.md` Generator (Phase 1 Cleaning)
- **What happened:** While reviewing `src/clean_data.py` after a `Decimal - float` assertion error, I noticed line 244 interpolated `{raw_total - deduped_total}` (`3,702`) in prose that meant to report duplicate *refund* rows (`123`).
- **Before:** Would have printed "`3,702` dups included 123 refund duplicates".
- **How caught:** Manual code inspection right alongside fixing the `float()` cast on `sn_stats[3]`.
- **After:** Added an explicit SQL query computing `raw_refund_rows` and `refund_dups = raw_refund_rows - refund_rows` dynamically.

### 4. DuckDB Interval Syntax & Decimal/Float Assertion (Phase 1)
- **Before:** `+ INTERVAL 5 HOUR 30 MINUTE` raised `ParserException`; `abs(sn_stats[3] - alloc_sum)` raised `TypeError: Decimal - float`.
- **After:** Switched to `+ INTERVAL 330 MINUTE` and explicit `float(...)` casts; pipeline completed with all assertions passing.

### 5. Rank-Deficient OLS Formula in Novelty Trend Test (Phase 3 — Major Catch!)
- **What happened:** In `src/experiment.py`, I originally wrote `night_orders ~ is_trt * week_since_launch + C(week_num)`. Because `week_since_launch` is a linear function of `week_num`, it was **perfectly collinear** with the week fixed effects `C(week_num)` (`rank = 10` for `11` parameters).
- **Before:** Cluster-robust sandwich SE blew up (`SE(t) = 1.96e13`, `is_trt:week_since_launch` returned `coef = -0.003374, p = 0.8744`, or `NaN` in standalone rerun), which would have falsely concluded "no significant novelty trend!"
- **How caught:** Sanity-checked against the raw weekly lift table (+36.57% in W9 falling monotonically to −0.03% in W16), early-vs-late comparison (p = 5.47×10⁻⁹), and WLS slope test (−4.03 pp/week, p = 0.0027). The contradiction forced an immediate regression rank diagnostic.
- **After:** Switched to the full-rank formula `night_orders ~ is_trt + C(week_num) + is_trt:week_since_launch` and added a hard `np.linalg.matrix_rank` assertion. True result: **`coef = -0.003375 orders/user/week, SE = 0.000449, p = 5.37×10⁻¹⁴`** — decisive confirmation of a novelty effect!

### 6. PDF Rupee Glyph Rendering (`■`) & Template TypeError (Phase 6)
- **What happened:** First run of `src/generate_memo_pdf.py` failed with `TypeError` because `q9` mapped period → row dict instead of `refund_rate_pct`. Second run passed `pages == 1`, **but visual inspection via `read_file` caught black boxes (`■`) replacing every `₹` symbol** because ReportLab's built-in `Helvetica` lacks `U+20B9`.
- **Before:** Every rupee figure rendered as `■-21.52`, `■25+`, `■31,296`.
- **After:** Fixed `q9` dict comprehension and registered cross-platform Unicode `DejaVuSans` (bundled with `matplotlib`); re-inspected page 1 visually — all `₹`, `→`, `−`, `×`, `≥` symbols now render crisply on 1 exact A4 page.

### 7. Streamlit `use_container_width` Deprecation & Dashboard Smoke Test (Phase 5)
- **Caught via:** `streamlit.testing.v1.AppTest` run across initial load, empty City filter, single City filter, Control-group filter, and Simulator slider (`Delivery Fee = 35.0`). Zero exceptions; all unfiltered headline metrics matched `ANSWERS.md`. Replaced deprecated `use_container_width=True` with `width="stretch"`.
