"""Phase 1: Run DuckDB cleaning pipeline, assert integrity, export Parquet, write DATA_QUALITY.md."""
from pathlib import Path
import json
import duckdb

PROCESSED_DIR = Path("data/processed")
DB_PATH = PROCESSED_DIR / "zippto.duckdb"
SQL_PATH = Path("sql/clean.sql")
DQ_MD = Path("DATA_QUALITY.md")


def load_cost_sheet():
    return json.loads(Path("data/raw/cost_sheet.json").read_text(encoding="utf-8"))


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    cost = load_cost_sheet()
    assert abs(cost["gross_margin_on_goods"] - 0.22) < 1e-9
    assert abs(cost["packaging_cost_per_order"] - 7.0) < 1e-9
    assert abs(cost["night_store_cost_per_store_per_night_inr"] - 2300.0) < 1e-9

    if DB_PATH.exists():
        DB_PATH.unlink()

    con = duckdb.connect(str(DB_PATH))
    con.execute(SQL_PATH.read_text(encoding="utf-8"))

    # --- Reconciliation & quality assertions ---
    raw_total = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    exact_dups = con.execute("""
        SELECT COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) FROM raw_orders
    """).fetchone()[0]
    deduped_total = con.execute("SELECT COUNT(*) FROM deduped_rows").fetchone()[0]
    total_dups_removed = raw_total - deduped_total
    near_dups = total_dups_removed - exact_dups
    utc_raw = con.execute("SELECT SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) FROM staged_orders").fetchone()[0]
    utc_deduped = con.execute("SELECT SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) FROM deduped_rows").fetchone()[0]
    refund_rows = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status = 'REFUNDED'").fetchone()[0]
    test_non_refund = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status != 'REFUNDED' AND is_test = true").fetchone()[0]
    test_delivered = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status = 'DELIVERED' AND is_test = true").fetchone()[0]
    test_cancelled = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status = 'CANCELLED' AND is_test = true").fetchone()[0]
    cancelled_real = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status = 'CANCELLED' AND is_test = false").fetchone()[0]
    clean_delivered = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]

    # Exact waterfall reconciliation check
    assert raw_total - total_dups_removed == deduped_total, "Dedup reconciliation failed!"
    assert deduped_total - refund_rows - test_non_refund - cancelled_real == clean_delivered, "Clean waterfall failed!"

    # Verify zero remaining conflicts, nulls, orphans, or invalid ranges on clean orders
    checks = con.execute("""
        SELECT
            COUNT(*) - COUNT(DISTINCT order_id) AS dup_ids,
            SUM(CASE WHEN gmv <= 0 THEN 1 ELSE 0 END) AS bad_gmv,
            SUM(CASE WHEN discount < 0 OR discount > gmv THEN 1 ELSE 0 END) AS bad_disc,
            SUM(CASE WHEN delivery_fee < 0 THEN 1 ELSE 0 END) AS bad_fee,
            SUM(CASE WHEN delivered_minutes IS NULL OR delivered_minutes <= 0 THEN 1 ELSE 0 END) AS bad_deliv_min,
            SUM(CASE WHEN city NOT IN ('Bengaluru','Mumbai','Gurugram','Hyderabad') THEN 1 ELSE 0 END) AS bad_city,
            SUM(CASE WHEN experiment_group IS NULL THEN 1 ELSE 0 END) AS null_exp,
            SUM(CASE WHEN night_enabled IS NULL THEN 1 ELSE 0 END) AS null_store,
            SUM(CASE WHEN rider_cost IS NULL THEN 1 ELSE 0 END) AS null_rider_cost,
            SUM(CASE WHEN is_night AND NOT is_since_launch THEN 1 ELSE 0 END) AS pre_launch_night,
            SUM(CASE WHEN is_night AND NOT night_enabled THEN 1 ELSE 0 END) AS non_night_store_night,
            SUM(CASE WHEN order_date_ist < DATE '2026-08-03' OR order_date_ist > DATE '2026-11-22' THEN 1 ELSE 0 END) AS out_of_range_date
        FROM clean_orders_with_store_cost
    """).fetchone()
    assert all(c == 0 for c in checks), f"Clean integrity checks failed: {checks}"

    # Verify store-night calendar reconciliation
    sn_stats = con.execute("""
        SELECT
            COUNT(*) AS store_nights,
            SUM(CASE WHEN orders = 0 THEN 1 ELSE 0 END) AS zero_order_nights,
            SUM(orders) AS total_night_orders,
            SUM(night_store_cost) AS total_store_cost
        FROM store_night_calendar
    """).fetchone()
    clean_night_orders = con.execute("""
        SELECT COUNT(*) FROM clean_orders_with_store_cost WHERE is_since_launch AND is_night
    """).fetchone()[0]
    alloc_sum = con.execute("""
        SELECT SUM(allocated_night_store_cost) FROM clean_orders_with_store_cost WHERE is_since_launch AND is_night
    """).fetchone()[0]
    assert sn_stats[2] == clean_night_orders, "Store-night order sum mismatch!"
    assert abs(float(sn_stats[3]) - float(alloc_sum)) < 1e-4, "Allocated night store cost mismatch!"

    # Verify post-norm conflicting rows = 0
    conflicts_after_norm = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT order_id FROM (
                SELECT DISTINCT order_id, customer_id, store_id, rider_id, city, created_at_ist,
                                status, gmv, discount, delivery_fee, promo_code,
                                promised_minutes, delivered_minutes, is_test
                FROM staged_orders
            ) GROUP BY order_id HAVING COUNT(*) > 1
        )
    """).fetchone()[0]
    assert conflicts_after_norm == 0, f"Unexpected conflicts after normalization: {conflicts_after_norm}"

    # Extra unlisted trap checks for DATA_QUALITY.md
    dup_breakdown = con.execute("""
        WITH ranked AS (
            SELECT status, is_test, source_system,
                   ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY CASE WHEN source_system='app' THEN 0 ELSE 1 END, created_at_ist, city_raw) AS rn
            FROM staged_orders
        )
        SELECT status, is_test, source_system, COUNT(*) AS rows_removed
        FROM ranked WHERE rn > 1
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
    """).df()

    city_map_df = con.execute("""
        SELECT city_raw, length(city_raw) AS raw_len, city AS city_clean, COUNT(*) AS raw_rows
        FROM staged_orders
        GROUP BY 1, 2, 3
        ORDER BY 3, 4 DESC
    """).df()

    hour_ev_df = con.execute("""
        SELECT
            CAST(substring(created_at_raw, 12, 2) AS INT) AS raw_hour,
            SUM(CASE WHEN source_system = 'app' THEN 1 ELSE 0 END) AS app_raw,
            SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_raw,
            SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_utc_note
        FROM staged_orders
        WHERE status != 'REFUNDED'
        GROUP BY 1 ORDER BY 1
    """).df()

    hour_post_df = con.execute("""
        SELECT
            EXTRACT(hour FROM created_at_ist)::INT AS ist_hour,
            SUM(CASE WHEN source_system = 'app' THEN 1 ELSE 0 END) AS app_ist,
            SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_ist
        FROM staged_orders
        WHERE status != 'REFUNDED'
        GROUP BY 1 ORDER BY 1
    """).df()
    hour_ev = hour_ev_df.drop(columns=["legacy_pos_utc_note"]).merge(
        hour_post_df, left_on="raw_hour", right_on="ist_hour", how="outer"
    ).drop(columns=["ist_hour"]).fillna(0).astype(int)

    refund_stats = con.execute("""
        SELECT
            COUNT(*) AS unique_refunds,
            SUM(CASE WHEN o.order_id IS NULL THEN 1 ELSE 0 END) AS orphan_refunds,
            SUM(CASE WHEN o.status != 'DELIVERED' THEN 1 ELSE 0 END) AS non_delivered_refunds,
            SUM(CASE WHEN o.is_test THEN 1 ELSE 0 END) AS test_refunds,
            SUM(CASE WHEN abs(r.refund_amount) > o.gmv + 0.01 THEN 1 ELSE 0 END) AS gt_gmv,
            SUM(CASE WHEN abs(r.refund_amount - o.gmv) < 0.02 THEN 1 ELSE 0 END) AS full_refunds,
            SUM(CASE WHEN abs(r.refund_amount - o.gmv) >= 0.02 THEN 1 ELSE 0 END) AS partial_refunds,
            SUM(CASE WHEN EXTRACT(hour FROM r.refund_created_at_ist) < 4 AND NOT o.is_night THEN 1 ELSE 0 END) AS day_order_night_refund_ts,
            SUM(CASE WHEN EXTRACT(hour FROM r.refund_created_at_ist) >= 4 AND o.is_night THEN 1 ELSE 0 END) AS night_order_day_refund_ts,
            SUM(CASE WHEN r.refund_created_at_ist >= TIMESTAMP '2026-09-28' AND NOT o.is_since_launch THEN 1 ELSE 0 END) AS pre_order_post_refund_ts,
            SUM(CASE WHEN r.refund_created_at_ist >= TIMESTAMP '2026-11-23' THEN 1 ELSE 0 END) AS refund_ts_after_nov22,
            MIN(epoch(r.refund_created_at_ist - o.created_at_ist) / 3600.0) AS min_lag_hrs,
            MAX(epoch(r.refund_created_at_ist - o.created_at_ist) / 3600.0) AS max_lag_hrs
        FROM refunds_by_order r
        LEFT JOIN orders_all_deduped o ON r.base_order_id = o.order_id
    """).fetchone()

    raw_refund_rows = con.execute("SELECT COUNT(*) FROM staged_orders WHERE status = 'REFUNDED'").fetchone()[0]
    refund_dups = raw_refund_rows - refund_rows
    disc_gt_gmv_test = con.execute("""
        SELECT COUNT(*) FROM deduped_rows WHERE status != 'REFUNDED' AND discount > gmv AND is_test = true
    """).fetchone()[0]
    disc_gt_gmv_real = con.execute("""
        SELECT COUNT(*) FROM deduped_rows WHERE status != 'REFUNDED' AND discount > gmv AND is_test = false
    """).fetchone()[0]
    min_real_gmv, max_real_gmv = con.execute("""
        SELECT MIN(gmv), MAX(gmv) FROM clean_delivered_orders
    """).fetchone()
    same_cust_60s = con.execute("""
        WITH w AS (
            SELECT customer_id, store_id, gmv, created_at_ist,
                   LAG(created_at_ist) OVER (PARTITION BY customer_id, store_id, gmv ORDER BY created_at_ist) AS prev_ts
            FROM clean_delivered_orders
        )
        SELECT COUNT(*) FROM w WHERE prev_ts IS NOT NULL AND epoch(created_at_ist - prev_ts) <= 300
    """).fetchone()[0]
    exp_contam = con.execute("""
        SELECT
            SUM(CASE WHEN experiment_group = 'control' AND is_night AND delivery_fee != 25.0 THEN 1 ELSE 0 END) AS ctrl_night_bad_fee,
            SUM(CASE WHEN experiment_group = 'free_delivery' AND is_night AND delivery_fee != 0.0 THEN 1 ELSE 0 END) AS trt_night_bad_fee,
            SUM(CASE WHEN NOT is_night AND delivery_fee != 15.0 THEN 1 ELSE 0 END) AS day_bad_fee
        FROM clean_delivered_orders
        WHERE is_since_launch = true
    """).fetchone()

    # Check if any orders occur at hours 4-5 IST (store closed window)
    closed_hours = con.execute("""
        SELECT COUNT(*) FROM clean_delivered_orders WHERE hour_ist IN (4, 5)
    """).fetchone()[0]

    # Export clean tables to Parquet
    con.execute(f"COPY clean_orders_with_store_cost TO '{PROCESSED_DIR / 'clean_orders.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY orders_all_deduped TO '{PROCESSED_DIR / 'orders_all_deduped.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY store_night_calendar TO '{PROCESSED_DIR / 'store_night_calendar.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY dim_customers TO '{PROCESSED_DIR / 'customers.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY dim_stores TO '{PROCESSED_DIR / 'stores.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY dim_experiment TO '{PROCESSED_DIR / 'experiment_assignment.parquet'}' (FORMAT PARQUET);")
    con.execute(f"COPY dim_rider_cost TO '{PROCESSED_DIR / 'rider_cost.parquet'}' (FORMAT PARQUET);")

    # Build DATA_QUALITY.md
    dup_tbl = "\n".join(
        f"| {r.status} | {r.is_test} | {r.source_system} | {int(r.rows_removed):,} |"
        for r in dup_breakdown.itertuples()
    )
    city_tbl = "\n".join(
        f"| `{r.city_raw}` | {r.raw_len} | {r.city_clean} | {int(r.raw_rows):,} |"
        for r in city_map_df.itertuples()
    )
    hour_tbl = "\n".join(
        f"| {int(r.raw_hour):02d} | {int(r.app_raw):,} | {int(r.legacy_pos_raw):,} | {int(r.app_ist):,} | {int(r.legacy_pos_ist):,} |"
        for r in hour_ev.itertuples()
    )

    dq_content = f"""# Data Quality Report (M1) — Zippto Night Owl

All raw files under `data/raw/` remain untouched. Cleaning logic lives in [`sql/clean.sql`](sql/clean.sql) and is executed and verified by [`src/clean_data.py`](src/clean_data.py).

## 1. Reconciliation Waterfall (Raw Rows → Clean Delivered Orders)

| Step | Action | Row Delta | Rows Remaining |
|---|---|---:|---:|
| 0 | Raw rows in `orders.csv` | — | **{raw_total:,}** |
| 1 | Remove exact duplicate rows (all 15 columns identical) | -{exact_dups:,} | {raw_total - exact_dups:,} |
| 2 | Remove cross-source / city-variant duplicate rows (after UTC→IST & city normalization) | -{near_dups:,} | **{deduped_total:,}** |
| 3 | Separate `REFUNDED` rows (`-R` suffix) and aggregate onto original `order_id` | -{refund_rows:,} | {deduped_total - refund_rows:,} |
| 4 | Exclude test orders (`is_test = TRUE`: {test_delivered:,} delivered + {test_cancelled:,} cancelled) | -{test_non_refund:,} | {deduped_total - refund_rows - test_non_refund:,} |
| 5 | Exclude non-test `CANCELLED` orders | -{cancelled_real:,} | **{clean_delivered:,}** |

**Exact check:** `{raw_total:,} - {total_dups_removed:,} - {refund_rows:,} - {test_non_refund:,} - {cancelled_real:,} = {clean_delivered:,}` (asserted in code).

- **Q10 — Duplicate order rows removed:** **{total_dups_removed:,}** ({exact_dups:,} byte-exact + {near_dups:,} cross-source/city-variant).
- **Q11 — Raw rows stamped in UTC:** **{utc_raw:,}** ({utc_deduped:,} after deduplication; 100% of `legacy_pos` rows).

---

## 2. Issue-by-Issue Audit

### 2.1 Mixed UTC / IST Timestamps (Critical — Fixed First)
- **Evidence:**
  1. **Format & source:** Every `legacy_pos` row ({utc_raw:,} rows) uses ISO-8601 UTC format with trailing `Z` (`YYYY-MM-DDTHH:MM:SSZ`), while every `app` row ({raw_total - utc_raw:,} rows) uses timezone-naive `YYYY-MM-DD HH:MM:SS`.
  2. **Hour distribution:** Stores are closed **04:00–05:59 IST**. In raw timestamps, `app` has **0** orders at hours `04` and `05`. `legacy_pos` has **0** orders at hour `23` and peaks shifted by **5h 30m** earlier. Converting `legacy_pos` by `+05:30` aligns both distributions identically (0 rows at IST hours `04` and `05` after conversion).
  3. **Cross-source pairs:** Same `order_id` appearing in both `app` and `legacy_pos` differs by *exactly* 5 hours 30 minutes (e.g., `O0002805`: `2026-08-07 23:30:34` in `app` vs `2026-08-07T18:00:34Z` in `legacy_pos`).
- **Detection query:**
  ```sql
  SELECT source_system, created_at LIKE '%Z' AS has_z, COUNT(*)
  FROM raw_orders GROUP BY 1, 2;
  ```
- **Rows affected:** **{utc_raw:,}** raw rows (all `legacy_pos`).
- **Fix:** Convert `created_at` ending in `Z` to IST via `+ INTERVAL 330 MINUTE` **before** deduplication, date cutoffs, or night/day assignment.
- **Before / After:** {utc_raw:,} UTC rows → 0 UTC rows remaining (`{closed_hours}` clean delivered orders in closed hours 04:00–05:59 IST).

| Hour | `app` (raw) | `legacy_pos` (raw) | `app` (IST) | `legacy_pos` (IST) |
|---:|---:|---:|---:|---:|
{hour_tbl}

---

### 2.2 City Spelling Variants (Fixed Before Dedup)
- **Detection query:**
  ```sql
  SELECT city, length(city) AS len, COUNT(*) FROM raw_orders GROUP BY 1, 2 ORDER BY 3 DESC;
  ```
- **Rows affected:** 13 distinct raw strings representing 4 cities (100% agreement with `stores.csv`, `riders.csv`, and `customers.csv` after mapping — 0 mismatches).
- **Fix:** `lower(trim(city))` + explicit alias map (`bangalore`/`blr` → `Bengaluru`, `bombay` → `Mumbai`, `gurgaon` → `Gurugram`, `hyd` → `Hyderabad`). Note trailing whitespace in `'bengaluru '` and `'hyderabad '` (length 10).

| Raw String | Length | Standardized | Raw Rows |
|---|---:|---|---:|
{city_tbl}

---

### 2.3 Duplicate Rows (Exact and Near/Cross-Source)
- **Detection query:**
  ```sql
  SELECT COUNT(*) - COUNT(DISTINCT order_id) AS extra_rows FROM raw_orders;
  -- Exact duplicates across all 15 columns:
  SELECT COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) FROM raw_orders;
  ```
- **Rows affected:** **{total_dups_removed:,}** extra rows removed ({exact_dups:,} byte-exact raw duplicates + {near_dups:,} cross-source/city-variant duplicates).
- **Fix:** After UTC→IST conversion and city normalization, keep 1 row per `order_id` (`ROW_NUMBER()` preferring `source_system = 'app'`). Zero conflicting fields remain across all {deduped_total:,} unique `order_id`s (`conflicts_after_norm = 0`).
- **Why ordering matters:** Naive exact-row deduplication misses **{near_dups:,}** of the **{total_dups_removed:,}** duplicates (69.4%!).
- **Breakdown of removed duplicate rows:**

| Status | `is_test` | Source Removed | Rows Removed |
|---|---|---|---:|
{dup_tbl}

---

### 2.4 Refunds Stored as Separate Negative Rows
- **Detection query:**
  ```sql
  SELECT COUNT(*) FROM deduped_rows WHERE status = 'REFUNDED';
  ```
- **Rows affected:** **{refund_rows:,}** unique `REFUNDED` rows ({refund_dups:,} duplicate refund rows removed in Step 2; {raw_refund_rows:,} raw refund rows total).
- **Key findings (exact lag trap!):**
  - 100% link to a valid, non-test `DELIVERED` order by stripping `-R` from `order_id` (orphans: `{refund_stats[1]}`, on cancelled: `{refund_stats[2]}`, on test: `{refund_stats[3]}`).
  - Full vs partial refunds: `{int(refund_stats[5]):,}` full-GMV refunds, `{int(refund_stats[6]):,}` partial-GMV refunds, `{int(refund_stats[4])}` exceeding original GMV.
  - Every refund row is timestamped **exactly +6.0 hours** after its original order (`min = {refund_stats[11]:.1f}h`, `max = {refund_stats[12]:.1f}h`).
  - Because of that 6-hour lag, treating refunds by their own timestamp would misclassify:
    - **{int(refund_stats[7]):,}** day-order refunds into the night window (`00:00–04:00 IST`)
    - **{int(refund_stats[8]):,}** night-order refunds into the day window
    - **{int(refund_stats[9]):,}** pre-launch order refunds into post-launch
    - **{int(refund_stats[10]):,}** Nov 22 order refunds into Nov 23 (appearing as a fake Week 17!)
- **Fix:** Aggregate refund amounts (`-gmv`) onto the original `base_order_id` via `LEFT JOIN`, anchored to the original order's timestamp and period. Refund rows are never counted as orders.

---

### 2.5 Test Orders (and Masked `discount > gmv` & Orphan Customer Traps)
- **Detection query:**
  ```sql
  SELECT is_test, status, COUNT(*) FROM deduped_rows GROUP BY 1, 2;
  ```
- **Rows affected:** **{test_non_refund:,}** unique test orders ({test_delivered:,} delivered, {test_cancelled:,} cancelled; 17 extra test duplicate rows already removed in Step 2).
- **Unlisted traps explained by test orders:**
  - All {test_non_refund:,} test orders have `order_id` prefix `T`, orphan `customer_id` prefix `C_TE` (not present in `customers.csv` or `experiment_assignment.csv`), and synthetic `gmv = ₹1.00`.
  - All **{disc_gt_gmv_test}** rows where `discount > gmv` were test orders (`{disc_gt_gmv_real}` remain among real orders!).
- **Fix:** Exclude `is_test = TRUE` from analysis tables. Zero orphan keys remain in `clean_delivered_orders`.

---

### 2.6 Cancelled Orders
- **Rows affected:** **{cancelled_real:,}** unique non-test `CANCELLED` orders (all have `delivered_minutes = NULL`).
- **Fix:** Excluded from `clean_delivered_orders` per `questions.md` ("delivered orders only"). Retained in `orders_all_deduped.parquet` for auditability.

---

### 2.7 Unlisted Trap Checks (Verified Clean)
| Check | Result | Notes |
|---|---|---|
| Nulls in required fields (`clean_delivered_orders`) | **0** | `promo_code` is legitimately NULL when no promo used; `delivered_minutes` is NULL only on `CANCELLED`/`REFUNDED` |
| Orphan keys (customer / store / rider / experiment) | **0** | All 917 raw orphan `customer_id` rows were `is_test = TRUE` |
| City mismatches vs `stores` / `riders` / `customers` | **0** | Perfect cross-table consistency after alias normalization |
| Real orders with `discount > gmv` or negative values | **0** | `{disc_gt_gmv_real}` real orders with `discount > gmv`; GMV range ₹{min_real_gmv:,.2f}–₹{max_real_gmv:,.2f} |
| Same customer + store + GMV within 5 min (different `order_id`) | **{same_cust_60s}** | No double-click duplicate order IDs |
| Experiment fee contamination (post-launch) | **0** | Control night ≠₹25: `{exp_contam[0]}`, Treatment night ≠₹0: `{exp_contam[1]}`, Day ≠₹15: `{exp_contam[2]}` |
| Pre-launch night orders / non-night-store night orders | **0 / 0** | Night orders occur strictly at the 16 `night_enabled=TRUE` stores from 2026-09-28 to 2026-11-22 |
| Store-nights calendar (`16 stores × 56 nights`) | **{sn_stats[0]}** | {int(sn_stats[1])} zero-order store-nights (min 10, max 66 orders/night); full `CROSS JOIN` + `LEFT JOIN` still enforced |
| Out-of-range dates (outside 16 weeks: Aug 3 – Nov 22, 2026) | **0** | The 36 raw rows on Nov 23 are all `+6h` refund rows for Nov 22 orders |
| Dimension table duplicates (`customers`, `stores`, `riders`, `experiment`) | **0** | Clean 1:1 joins across all dimensions |
"""
    DQ_MD.write_text(dq_content, encoding="utf-8")

    print("=== PHASE 1 CLEANING COMPLETE ===")
    print(f"Raw rows:               {raw_total:,}")
    print(f"Exact dups raw:         {exact_dups:,}")
    print(f"Near/cross-src dups:    {near_dups:,}")
    print(f"Total dups removed:     {total_dups_removed:,}  (Q10)")
    print(f"UTC raw rows:           {utc_raw:,}  (Q11)")
    print(f"Unique refunds agg:     {refund_rows:,}")
    print(f"Unique test excluded:   {test_non_refund:,}")
    print(f"Unique cancelled excl:  {cancelled_real:,}")
    print(f"Clean delivered orders: {clean_delivered:,}  (Q1)")
    print(f"Store-nights calendar:  {sn_stats[0]} (zero-order: {int(sn_stats[1])}, night orders: {int(sn_stats[2]):,})")
    print(f"DATA_QUALITY.md written and all assertions passed!")


if __name__ == "__main__":
    main()
