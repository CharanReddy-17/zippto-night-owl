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
