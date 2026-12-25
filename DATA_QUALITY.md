# Data Quality Report (M1) — Zippto Night Owl

All raw files under `data/raw/` remain untouched. Cleaning logic lives in [`sql/clean.sql`](sql/clean.sql) and is executed and verified by [`src/clean_data.py`](src/clean_data.py).

## 1. Reconciliation Waterfall (Raw Rows → Clean Delivered Orders)

| Step | Action | Row Delta | Rows Remaining |
|---|---|---:|---:|
| 0 | Raw rows in `orders.csv` | — | **340,249** |
| 1 | Remove exact duplicate rows (all 15 columns identical) | -1,133 | 339,116 |
| 2 | Remove cross-source / city-variant duplicate rows (after UTC→IST & city normalization) | -2,569 | **336,547** |
| 3 | Separate `REFUNDED` rows (`-R` suffix) and aggregate onto original `order_id` | -10,005 | 326,542 |
| 4 | Exclude test orders (`is_test = TRUE`: 870 delivered + 30 cancelled) | -900 | 325,642 |
| 5 | Exclude non-test `CANCELLED` orders | -8,661 | **316,981** |

**Exact check:** `340,249 - 3,702 - 10,005 - 900 - 8,661 = 316,981` (asserted in code).

- **Q10 — Duplicate order rows removed:** **3,702** (1,133 byte-exact + 2,569 cross-source/city-variant).
- **Q11 — Raw rows stamped in UTC:** **102,224** (100,367 after deduplication; 100% of `legacy_pos` rows).

---

## 2. Issue-by-Issue Audit

### 2.1 Mixed UTC / IST Timestamps (Critical — Fixed First)
- **Evidence:**
  1. **Format & source:** Every `legacy_pos` row (102,224 rows) uses ISO-8601 UTC format with trailing `Z` (`YYYY-MM-DDTHH:MM:SSZ`), while every `app` row (238,025 rows) uses timezone-naive `YYYY-MM-DD HH:MM:SS`.
  2. **Hour distribution:** Stores are closed **04:00–05:59 IST**. In raw timestamps, `app` has **0** orders at hours `04` and `05`. `legacy_pos` has **0** orders at hour `23` and peaks shifted by **5h 30m** earlier. Converting `legacy_pos` by `+05:30` aligns both distributions identically (0 rows at IST hours `04` and `05` after conversion).
  3. **Cross-source pairs:** Same `order_id` appearing in both `app` and `legacy_pos` differs by *exactly* 5 hours 30 minutes (e.g., `O0002805`: `2026-08-07 23:30:34` in `app` vs `2026-08-07T18:00:34Z` in `legacy_pos`).
- **Detection query:**
  ```sql
  SELECT source_system, created_at LIKE '%Z' AS has_z, COUNT(*)
  FROM raw_orders GROUP BY 1, 2;
  ```
- **Rows affected:** **102,224** raw rows (all `legacy_pos`).
- **Fix:** Convert `created_at` ending in `Z` to IST via `+ INTERVAL 330 MINUTE` **before** deduplication, date cutoffs, or night/day assignment.
- **Before / After:** 102,224 UTC rows → 0 UTC rows remaining (`0` clean delivered orders in closed hours 04:00–05:59 IST).

| Hour | `app` (raw) | `legacy_pos` (raw) | `app` (IST) | `legacy_pos` (IST) |
|---:|---:|---:|---:|---:|
| 00 | 9,010 | 400 | 9,010 | 3,952 |
| 01 | 6,572 | 1,381 | 6,572 | 2,724 |
| 02 | 3,903 | 2,192 | 3,903 | 1,708 |
| 03 | 2,190 | 3,071 | 2,190 | 960 |
| 04 | 0 | 4,096 | 0 | 0 |
| 05 | 0 | 4,960 | 0 | 0 |
| 06 | 2,106 | 5,427 | 2,106 | 866 |
| 07 | 4,222 | 5,001 | 4,222 | 1,807 |
| 08 | 6,245 | 4,471 | 6,245 | 2,632 |
| 09 | 8,678 | 4,540 | 8,678 | 3,601 |
| 10 | 10,559 | 5,055 | 10,559 | 4,537 |
| 11 | 12,658 | 5,886 | 12,658 | 5,400 |
| 12 | 12,694 | 6,949 | 12,694 | 5,426 |
| 13 | 10,465 | 7,816 | 10,465 | 4,490 |
| 14 | 10,618 | 8,196 | 10,618 | 4,474 |
| 15 | 10,433 | 7,769 | 10,433 | 4,535 |
| 16 | 12,780 | 6,377 | 12,780 | 5,592 |
| 17 | 14,866 | 4,515 | 14,866 | 6,345 |
| 18 | 16,639 | 3,779 | 16,639 | 7,424 |
| 19 | 19,108 | 3,348 | 19,108 | 8,195 |
| 20 | 18,915 | 2,174 | 18,915 | 8,194 |
| 21 | 16,943 | 1,347 | 16,943 | 7,326 |
| 22 | 12,868 | 478 | 12,868 | 5,509 |
| 23 | 8,421 | 0 | 8,421 | 3,531 |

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
| `Bengaluru` | 9 | Bengaluru | 80,300 |
| `bengaluru ` | 10 | Bengaluru | 11,624 |
| `Bangalore` | 9 | Bengaluru | 11,578 |
| `BLR` | 3 | Bengaluru | 11,501 |
| `Gurugram` | 8 | Gurugram | 42,640 |
| `Gurgaon` | 7 | Gurugram | 9,228 |
| `gurugram` | 8 | Gurugram | 9,088 |
| `Hyderabad` | 9 | Hyderabad | 42,111 |
| `hyderabad ` | 10 | Hyderabad | 9,041 |
| `Hyd` | 3 | Hyderabad | 9,035 |
| `Mumbai` | 6 | Mumbai | 72,839 |
| `Bombay` | 6 | Mumbai | 15,687 |
| `mumbai` | 6 | Mumbai | 15,577 |

---

### 2.3 Duplicate Rows (Exact and Near/Cross-Source)
- **Detection query:**
  ```sql
  SELECT COUNT(*) - COUNT(DISTINCT order_id) AS extra_rows FROM raw_orders;
  -- Exact duplicates across all 15 columns:
  SELECT COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) FROM raw_orders;
  ```
- **Rows affected:** **3,702** extra rows removed (1,133 byte-exact raw duplicates + 2,569 cross-source/city-variant duplicates).
- **Fix:** After UTC→IST conversion and city normalization, keep 1 row per `order_id` (`ROW_NUMBER()` preferring `source_system = 'app'`). Zero conflicting fields remain across all 336,547 unique `order_id`s (`conflicts_after_norm = 0`).
- **Why ordering matters:** Naive exact-row deduplication misses **2,569** of the **3,702** duplicates (69.4%!).
- **Breakdown of removed duplicate rows:**

| Status | `is_test` | Source Removed | Rows Removed |
|---|---|---|---:|
| CANCELLED | False | app | 50 |
| CANCELLED | False | legacy_pos | 51 |
| CANCELLED | True | app | 1 |
| DELIVERED | False | app | 1,724 |
| DELIVERED | False | legacy_pos | 1,737 |
| DELIVERED | True | app | 11 |
| DELIVERED | True | legacy_pos | 5 |
| REFUNDED | False | app | 59 |
| REFUNDED | False | legacy_pos | 64 |

---

### 2.4 Refunds Stored as Separate Negative Rows
- **Detection query:**
  ```sql
  SELECT COUNT(*) FROM deduped_rows WHERE status = 'REFUNDED';
  ```
- **Rows affected:** **10,005** unique `REFUNDED` rows (123 duplicate refund rows removed in Step 2; 10,128 raw refund rows total).
- **Key findings (exact lag trap!):**
  - 100% link to a valid, non-test `DELIVERED` order by stripping `-R` from `order_id` (orphans: `0`, on cancelled: `0`, on test: `0`).
  - Full vs partial refunds: `66` full-GMV refunds, `9,939` partial-GMV refunds, `0` exceeding original GMV.
  - Every refund row is timestamped **exactly +6.0 hours** after its original order (`min = 6.0h`, `max = 6.0h`).
  - Because of that 6-hour lag, treating refunds by their own timestamp would misclassify:
    - **2,946** day-order refunds into the night window (`00:00–04:00 IST`)
    - **1,357** night-order refunds into the day window
    - **33** pre-launch order refunds into post-launch
    - **36** Nov 22 order refunds into Nov 23 (appearing as a fake Week 17!)
- **Fix:** Aggregate refund amounts (`-gmv`) onto the original `base_order_id` via `LEFT JOIN`, anchored to the original order's timestamp and period. Refund rows are never counted as orders.

---

### 2.5 Test Orders (and Masked `discount > gmv` & Orphan Customer Traps)
- **Detection query:**
  ```sql
  SELECT is_test, status, COUNT(*) FROM deduped_rows GROUP BY 1, 2;
  ```
- **Rows affected:** **900** unique test orders (870 delivered, 30 cancelled; 17 extra test duplicate rows already removed in Step 2).
- **Unlisted traps explained by test orders:**
  - All 900 test orders have `order_id` prefix `T`, orphan `customer_id` prefix `C_TE` (not present in `customers.csv` or `experiment_assignment.csv`), and synthetic `gmv = ₹1.00`.
  - All **168** rows where `discount > gmv` were test orders (`0` remain among real orders!).
- **Fix:** Exclude `is_test = TRUE` from analysis tables. Zero orphan keys remain in `clean_delivered_orders`.

---

### 2.6 Cancelled Orders
- **Rows affected:** **8,661** unique non-test `CANCELLED` orders (all have `delivered_minutes = NULL`).
- **Fix:** Excluded from `clean_delivered_orders` per `questions.md` ("delivered orders only"). Retained in `orders_all_deduped.parquet` for auditability.

---

### 2.7 Unlisted Trap Checks (Verified Clean)
| Check | Result | Notes |
|---|---|---|
| Nulls in required fields (`clean_delivered_orders`) | **0** | `promo_code` is legitimately NULL when no promo used; `delivered_minutes` is NULL only on `CANCELLED`/`REFUNDED` |
| Orphan keys (customer / store / rider / experiment) | **0** | All 917 raw orphan `customer_id` rows were `is_test = TRUE` |
| City mismatches vs `stores` / `riders` / `customers` | **0** | Perfect cross-table consistency after alias normalization |
| Real orders with `discount > gmv` or negative values | **0** | `0` real orders with `discount > gmv`; GMV range ₹53.51–₹4,088.40 |
| Same customer + store + GMV within 5 min (different `order_id`) | **0** | No double-click duplicate order IDs |
| Experiment fee contamination (post-launch) | **0** | Control night ≠₹25: `0`, Treatment night ≠₹0: `0`, Day ≠₹15: `0` |
| Pre-launch night orders / non-night-store night orders | **0 / 0** | Night orders occur strictly at the 16 `night_enabled=TRUE` stores from 2026-09-28 to 2026-11-22 |
| Store-nights calendar (`16 stores × 56 nights`) | **896** | 0 zero-order store-nights (min 10, max 66 orders/night); full `CROSS JOIN` + `LEFT JOIN` still enforced |
| Out-of-range dates (outside 16 weeks: Aug 3 – Nov 22, 2026) | **0** | The 36 raw rows on Nov 23 are all `+6h` refund rows for Nov 22 orders |
| Dimension table duplicates (`customers`, `stores`, `riders`, `experiment`) | **0** | Clean 1:1 joins across all dimensions |
