# Answers to the 12 Business Questions (M3) — Zippto Night Owl

Generated automatically by [`src/generate_answers.py`](src/generate_answers.py) from DuckDB (`data/processed/zippto.duckdb`). Independently verified against pure pandas in [`src/verify_pandas.py`](src/verify_pandas.py) — **all 12 match**.

Definitions applied uniformly (from `data/raw/questions.md` and `data/raw/cost_sheet.json`):
- **Night** = `00:00` to `<04:00 IST`. **Day** = all other hours (`06:00–23:59 IST`; stores closed `04:00–05:59 IST`).
- **Since launch** = `created_at_ist >= 2026-09-28 00:00:00 IST` (weeks 9–16; 56 nights).
- **Clean delivered orders** = UTC→IST converted, city variants normalized, deduplicated, refunds aggregated onto original orders, test & cancelled orders excluded.
- **Net revenue** = `0.22 × (GMV - discount) + delivery_fee`; packaging = `₹7/order`; rider cost by hour from `cost_rider_by_hour.csv`; night store cost = `₹2,300/store-night` across all 16 night-enabled stores × 56 nights (896 store-nights, including zero-order check).

## Summary Table

| # | Question | Answer | Unit | Definition Used |
|---:|---|---|---|---|
| 1 | Delivered orders after cleaning (all 16 weeks) | **316,981** | orders | `status='DELIVERED'`, `is_test=false`, deduped |
| 2 | Net GMV by city since launch (ranked) | **Bengaluru: ₹32,123,771.74 (#1); Mumbai: ₹29,164,027.49 (#2); Gurugram: ₹17,017,372.66 (#3); Hyderabad: ₹16,815,852.52 (#4)** | INR | `SUM(gmv - refund_amount)` since 2026-09-28 IST |
| 3 | Share of orders since launch that are night | **16.89%** (29,343 / 173,726) | % | Night orders / total delivered orders since launch |
| 4 | Average order value (GMV), night vs day since launch | **Night: ₹475.08 · Day: ₹575.30** | INR/order | `AVG(gmv)` on delivered orders since launch |
| 5 | On-time %, night vs day since launch | **Night: 80.31% · Day: 66.58%** | % | `delivered_minutes <= promised_minutes` |
| 6 | Contribution margin per order, night vs day since launch | **Night: ₹-21.52 · Day: ₹97.17** | INR/order | `(net_rev - rider - ₹7 - ₹2,300/store-night) / orders` |
| 7 | City with most negative night margin per order | **Hyderabad (₹-52.14/order)** | INR/order | Lowest `(contrib_before_store - store_cost) / night_orders` |
| 8 | Night repeat rate (≥2 night orders since launch) | **85.72%** (7,687 / 8,968) | % | Customers with ≥2 night orders / ≥1 night order |
| 9 | Refund rate (refunded GMV % of GMV), night vs day since launch | **Night: 2.72% · Day: 1.81%** | % | `SUM(refund_amount) / SUM(gmv)` (original order time) |
| 10 | Duplicate order rows removed | **3,702** (1,133 exact + 2,569 near/cross-source) | rows | Total raw rows minus unique `order_id` rows |
| 11 | Raw rows with timestamps stamped in UTC | **102,224** | rows | Raw rows ending in `Z` (100% `legacy_pos`) |
| 12 | Night orders/user: free_delivery vs control & % lift | **Treatment: 0.7467 · Control: 0.6501 · Lift: +14.86%** | orders/user (%) | All assigned users incl. 0-order (`n=42,000`) |

## Plain Answer on Night Unit Economics (M2)

**No — night delivery is NOT margin-positive overall.** Since launch, night orders generated **₹-21.52 per order** (total contribution **₹-631,513.43** across 29,343 orders after ₹2,060,800 in fixed night store costs), compared with **+₹97.17 per order** during the day.

### Night vs Day P&L Waterfall (Since Launch)

| Metric | Night (00–04 IST) | Day (06–24 IST) |
|---|---:|---:|
| Delivered orders | 29,343 | 144,383 |
| Gross GMV (₹) | 13,940,154.26 | 83,063,651.18 |
| Discounts (₹) | 318,078.94 | 1,693,106.82 |
| Refunds (₹, anchored to order time) | 378,998.28 | 1,503,782.75 |
| Delivery fees (₹) | 339,725.00 | 2,165,745.00 |
| Net revenue (₹, `0.22*(GMV-disc)+fee`) | 3,336,581.57 | 20,067,264.76 |
| Rider cost (₹) | 1,701,894.00 | 5,026,270.00 |
| Packaging cost (₹) | 205,401.00 | 1,010,681.00 |
| Contribution before store cost (₹) | 1,429,286.57 | 14,030,313.76 |
| Night store cost (₹, 896 store-nights) | 2,060,800.00 | 0.00 |
| Total contribution after store cost (₹) | -631,513.43 | 14,030,313.76 |
| Contribution margin / order — Primary (₹) | -21.52 | 97.17 |
| Sensitivity: 22% margin after refunds (₹/order) | -24.36 | 94.88 |
| Sensitivity: full refund deducted (₹/order) | -34.44 | 86.76 |

### Margin per Order by Hour Band (Since Launch)

| Hour Band | Orders | AOV (₹) | Rider Cost (₹) | Store Cost Alloc (₹) | Margin / Order (₹) | Total Contrib (₹) | On-Time % |
|---|---:|---:|---:|---:|---:|---:|---:|
| Night (00-04) | 29,343 | 475.08 | 58.00 | 70.23 | **-21.52** | -631,513.43 | 80.31% |
| Morning (04-10) | 14,529 | 573.72 | 34.00 | 0.00 | **97.65** | 1,418,762.30 | 66.56% |
| Midday (10-16) | 46,520 | 577.36 | 34.00 | 0.00 | **98.43** | 4,579,045.25 | 66.98% |
| Evening (16-22) | 68,678 | 574.20 | 34.00 | 0.00 | **97.75** | 6,713,133.70 | 66.16% |
| Late Evening (22-24) | 14,656 | 575.48 | 42.00 | 0.00 | **90.02** | 1,319,372.51 | 67.34% |

### Margin per Night Order by City (Since Launch — Q7)

| City | Night Orders | Store-Nights | Total Night Contrib (₹) | Margin / Night Order (₹) |
|---|---:|---:|---:|---:|
| Hyderabad | 5,061 | 224 | -263,896.17 | **-52.14** |
| Gurugram | 5,239 | 224 | -265,379.95 | **-50.65** |
| Mumbai | 8,973 | 224 | -84,421.58 | **-9.41** |
| Bengaluru | 10,070 | 224 | -17,815.72 | **-1.77** |

## Exact DuckDB SQL Queries (Q1–Q12)

### Q1
```sql
SELECT COUNT(*) AS delivered_orders
FROM clean_delivered_orders;
```

### Q2
```sql
SELECT
    city,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(gmv - refund_amount), 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS city_rank
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY city
ORDER BY city_rank;
```

### Q3
```sql
SELECT
    COUNT(*) AS total_orders,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM clean_delivered_orders
WHERE is_since_launch = true;
```

### Q4
```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
```

### Q5
```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*), 4) AS on_time_pct
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
```

### Q6
```sql
WITH orders_agg AS (
    SELECT
        CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
        COUNT(*) AS orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(contribution_before_store) AS contrib_before_store
    FROM clean_delivered_orders
    WHERE is_since_launch = true
    GROUP BY 1
),
store_cost AS (
    SELECT
        'night' AS period,
        SUM(night_store_cost) AS night_store_cost
    FROM store_night_calendar
)
SELECT
    o.period,
    o.orders,
    ROUND(o.net_revenue, 2) AS net_revenue,
    ROUND(o.rider_cost, 2) AS rider_cost,
    ROUND(o.packaging_cost, 2) AS packaging_cost,
    ROUND(COALESCE(s.night_store_cost, 0.0), 2) AS night_store_cost,
    ROUND(o.contrib_before_store - COALESCE(s.night_store_cost, 0.0), 2) AS total_contribution,
    ROUND((o.contrib_before_store - COALESCE(s.night_store_cost, 0.0)) / o.orders, 4) AS margin_per_order
FROM orders_agg o
LEFT JOIN store_cost s ON o.period = s.period
ORDER BY o.period;
```

### Q7
```sql
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(contribution_before_store) AS contrib_before_store
    FROM clean_delivered_orders
    WHERE is_since_launch = true AND is_night = true
    GROUP BY city
),
city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(night_store_cost) AS night_store_cost
    FROM store_night_calendar
    GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    s.store_nights,
    ROUND(o.contrib_before_store - s.night_store_cost, 2) AS total_night_contribution,
    ROUND((o.contrib_before_store - s.night_store_cost) / o.night_orders, 4) AS margin_per_night_order
FROM city_orders o
JOIN city_store_cost s ON o.city = s.city
ORDER BY margin_per_night_order ASC;
```

### Q8
```sql
WITH cust_nights AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE is_since_launch = true AND is_night = true
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_repeat_rate_pct
FROM cust_nights;
```

### Q9
```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS refund_rate_pct
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
```

### Q10
```sql
SELECT
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM deduped_rows) AS total_duplicates_removed,
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) AS exact_duplicates_raw;
```

### Q11
```sql
SELECT
    SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS raw_utc_rows,
    SUM(CASE WHEN NOT is_utc_raw THEN 1 ELSE 0 END) AS raw_ist_rows
FROM staged_orders;
```

### Q12
```sql
WITH night_by_user AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE is_since_launch = true AND is_night = true
    GROUP BY customer_id
),
arm_stats AS (
    SELECT
        e.experiment_group,
        COUNT(*) AS assigned_users,
        SUM(COALESCE(n.night_orders, 0)) AS night_orders,
        AVG(COALESCE(n.night_orders, 0)::DOUBLE) AS night_orders_per_user
    FROM dim_experiment e
    LEFT JOIN night_by_user n ON e.customer_id = n.customer_id
    GROUP BY e.experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    night_orders,
    ROUND(night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(100.0 * (
        night_orders_per_user / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER () - 1.0
    ), 4) AS pct_lift_vs_control
FROM arm_stats
ORDER BY experiment_group;
```
