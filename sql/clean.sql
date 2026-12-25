-- sql/clean.sql
-- Zippto Night Owl — Phase 1 Data Cleaning Pipeline (DuckDB SQL)
-- All raw inputs are read-only from data/raw/. Never mutates raw files.
--
-- Pipeline order (critical for correctness):
--   1. Normalize timestamps (UTC legacy_pos 'Z' -> IST +05:30) BEFORE dedup & filtering
--   2. Normalize city spelling variants (trim + alias map) BEFORE dedup
--   3. Deduplicate on normalized keys (order_id); prefer 'app' when cross-source dup
--   4. Separate REFUNDED rows (-R suffix) from orders and aggregate onto base order_id
--   5. Exclude test orders (is_test = TRUE) and CANCELLED orders for delivered_orders table

CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('data/raw/orders.csv', all_varchar=true, header=true);

CREATE OR REPLACE TABLE dim_customers AS
SELECT * FROM read_csv_auto('data/raw/customers.csv', header=true);

CREATE OR REPLACE TABLE dim_stores AS
SELECT * FROM read_csv_auto('data/raw/stores.csv', header=true);

CREATE OR REPLACE TABLE dim_riders AS
SELECT * FROM read_csv_auto('data/raw/riders.csv', header=true);

CREATE OR REPLACE TABLE dim_experiment AS
SELECT * FROM read_csv_auto('data/raw/experiment_assignment.csv', header=true);

CREATE OR REPLACE TABLE dim_rider_cost AS
SELECT * FROM read_csv_auto('data/raw/cost_rider_by_hour.csv', header=true);

-- Step 1 & 2: Type cast, convert UTC -> IST (+330 min), and standardize city names
CREATE OR REPLACE TABLE staged_orders AS
SELECT
    trim(order_id) AS order_id,
    trim(customer_id) AS customer_id,
    trim(store_id) AS store_id,
    trim(rider_id) AS rider_id,
    city AS city_raw,
    CASE
        WHEN lower(trim(city)) IN ('bengaluru', 'bangalore', 'blr') THEN 'Bengaluru'
        WHEN lower(trim(city)) IN ('mumbai', 'bombay', 'bom') THEN 'Mumbai'
        WHEN lower(trim(city)) IN ('gurugram', 'gurgaon', 'ggn') THEN 'Gurugram'
        WHEN lower(trim(city)) IN ('hyderabad', 'hyd') THEN 'Hyderabad'
        ELSE trim(city)
    END AS city,
    created_at AS created_at_raw,
    CASE
        WHEN created_at LIKE '%Z' THEN true
        ELSE false
    END AS is_utc_raw,
    CASE
        WHEN created_at LIKE '%Z'
            THEN CAST(strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') AS TIMESTAMP) + INTERVAL 330 MINUTE
        ELSE CAST(strptime(created_at, '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
    END AS created_at_ist,
    trim(source_system) AS source_system,
    upper(trim(status)) AS status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    NULLIF(trim(promo_code), '') AS promo_code,
    CAST(promised_minutes AS INT) AS promised_minutes,
    TRY_CAST(NULLIF(trim(delivered_minutes), '') AS DOUBLE) AS delivered_minutes,
    CASE WHEN lower(trim(is_test)) = 'true' THEN true ELSE false END AS is_test
FROM raw_orders;

-- Step 3: Deduplicate across all rows after UTC->IST conversion & city normalization
-- Keeps 1 row per order_id; when both 'app' and 'legacy_pos' exist, prefers 'app'.
CREATE OR REPLACE TABLE deduped_rows AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                created_at_ist,
                city_raw
        ) AS rn
    FROM staged_orders
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;

-- Step 4: Aggregate refund rows (-R suffix) onto their original order_id
-- Refunds are never treated as orders, and they follow the ORIGINAL order's timestamp.
CREATE OR REPLACE TABLE refunds_by_order AS
SELECT
    regexp_replace(order_id, '-R$', '') AS base_order_id,
    COUNT(*) AS refund_count,
    SUM(-gmv) AS refund_amount,
    MIN(created_at_ist) AS refund_created_at_ist
FROM deduped_rows
WHERE status = 'REFUNDED'
GROUP BY 1;

-- Step 5: Build full non-refund order table (includes CANCELLED & test flags for auditing)
CREATE OR REPLACE TABLE orders_all_deduped AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city,
    o.created_at_ist,
    CAST(o.created_at_ist AS DATE) AS order_date_ist,
    EXTRACT(hour FROM o.created_at_ist)::INT AS hour_ist,
    CASE
        WHEN EXTRACT(hour FROM o.created_at_ist) < 4 THEN true
        ELSE false
    END AS is_night,
    CASE
        WHEN EXTRACT(hour FROM o.created_at_ist) < 4 THEN 'Night (00-04)'
        WHEN EXTRACT(hour FROM o.created_at_ist) < 10 THEN 'Morning (04-10)'
        WHEN EXTRACT(hour FROM o.created_at_ist) < 16 THEN 'Midday (10-16)'
        WHEN EXTRACT(hour FROM o.created_at_ist) < 22 THEN 'Evening (16-22)'
        ELSE 'Late Evening (22-24)'
    END AS hour_band,
    CASE
        WHEN o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' THEN true
        ELSE false
    END AS is_since_launch,
    (CAST(datediff('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) AS INT) // 7) + 1 AS week_num,
    o.status,
    o.is_test,
    o.source_system,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    COALESCE(r.refund_count, 0) > 0 AS is_refunded,
    COALESCE(r.refund_amount, 0.0) AS refund_amount,
    r.refund_created_at_ist,
    o.gmv - COALESCE(r.refund_amount, 0.0) AS net_gmv,
    CASE
        WHEN o.delivered_minutes IS NOT NULL THEN (o.delivered_minutes <= o.promised_minutes)
        ELSE NULL
    END AS is_on_time,
    s.night_enabled,
    e.experiment_group,
    c.signup_date,
    -- Unit economics (cost_sheet.json: Net revenue = 22% of (GMV - discount) + delivery_fee; packaging = Rs 7)
    0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    rc.rider_cost_per_order AS rider_cost,
    7.0 AS packaging_cost,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee) - rc.rider_cost_per_order - 7.0 AS contribution_before_store
FROM deduped_rows o
LEFT JOIN refunds_by_order r ON o.order_id = r.base_order_id
LEFT JOIN dim_stores s ON o.store_id = s.store_id
LEFT JOIN dim_experiment e ON o.customer_id = e.customer_id
LEFT JOIN dim_customers c ON o.customer_id = c.customer_id
LEFT JOIN dim_rider_cost rc ON EXTRACT(hour FROM o.created_at_ist)::INT = rc.hour
WHERE o.status != 'REFUNDED';

-- Primary analysis table: cleaned, non-test, DELIVERED orders
CREATE OR REPLACE TABLE clean_delivered_orders AS
SELECT *
FROM orders_all_deduped
WHERE status = 'DELIVERED'
  AND is_test = false;

-- Complete store x night calendar for every night-enabled store since launch (2026-09-28 .. 2026-11-22)
CREATE OR REPLACE TABLE store_night_calendar AS
WITH dates AS (
    SELECT d::DATE AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) t(d)
),
cal AS (
    SELECT
        s.store_id,
        s.city,
        d.night_date,
        (CAST(datediff('day', DATE '2026-08-03', d.night_date) AS INT) // 7) + 1 AS week_num
    FROM dim_stores s
    CROSS JOIN dates d
    WHERE s.night_enabled = true
),
agg AS (
    SELECT
        store_id,
        order_date_ist AS night_date,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(refund_amount) AS refund_amount,
        SUM(net_gmv) AS net_gmv,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(contribution_before_store) AS contribution_before_store
    FROM clean_delivered_orders
    WHERE is_since_launch = true
      AND is_night = true
    GROUP BY 1, 2
)
SELECT
    c.store_id,
    c.city,
    c.night_date,
    c.week_num,
    COALESCE(a.orders, 0) AS orders,
    COALESCE(a.gmv, 0.0) AS gmv,
    COALESCE(a.discount, 0.0) AS discount,
    COALESCE(a.delivery_fee, 0.0) AS delivery_fee,
    COALESCE(a.refund_amount, 0.0) AS refund_amount,
    COALESCE(a.net_gmv, 0.0) AS net_gmv,
    COALESCE(a.net_revenue, 0.0) AS net_revenue,
    COALESCE(a.rider_cost, 0.0) AS rider_cost,
    COALESCE(a.packaging_cost, 0.0) AS packaging_cost,
    COALESCE(a.contribution_before_store, 0.0) AS contribution_before_store,
    2300.0 AS night_store_cost,
    COALESCE(a.contribution_before_store, 0.0) - 2300.0 AS contribution_after_store
FROM cal c
LEFT JOIN agg a ON c.store_id = a.store_id AND c.night_date = a.night_date;

-- Enriched clean delivered orders WITH allocated night store cost per store-night
CREATE OR REPLACE TABLE clean_orders_with_store_cost AS
SELECT
    o.*,
    CASE
        WHEN o.is_since_launch = true AND o.is_night = true
            THEN 2300.0 / NULLIF(sn.orders, 0)
        ELSE 0.0
    END AS allocated_night_store_cost,
    o.contribution_before_store - CASE
        WHEN o.is_since_launch = true AND o.is_night = true
            THEN 2300.0 / NULLIF(sn.orders, 0)
        ELSE 0.0
    END AS contribution_margin
FROM clean_delivered_orders o
LEFT JOIN store_night_calendar sn
    ON o.store_id = sn.store_id AND o.order_date_ist = sn.night_date;
