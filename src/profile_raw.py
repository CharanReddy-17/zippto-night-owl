"""Phase 1 raw data profiler for Zippto Night Owl (read-only; never modifies raw files)."""
from pathlib import Path
import json
import duckdb

RAW_DIR = Path("data/raw")
OUT_PATH = Path("data/processed/raw_profile.txt")


def section(lines, title):
    lines.append("\n" + "=" * 80)
    lines.append(title)
    lines.append("=" * 80)


def run_and_log(con, lines, title, sql):
    section(lines, title)
    lines.append(sql.strip())
    lines.append("-" * 40)
    df = con.execute(sql).df()
    lines.append(df.to_string(index=False))
    return df


def main():
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    lines = ["ZIPPTO NIGHT OWL — RAW DATA PROFILE"]

    # Register raw files reading orders as ALL VARCHAR first to catch type/format anomalies
    con.execute(f"""
        CREATE VIEW raw_orders_str AS
        SELECT * FROM read_csv('{RAW_DIR / "orders.csv"}', all_varchar=true, header=true, ignore_errors=false);
        CREATE VIEW raw_orders AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "orders.csv"}', header=true);
        CREATE VIEW raw_customers AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "customers.csv"}', header=true);
        CREATE VIEW raw_stores AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "stores.csv"}', header=true);
        CREATE VIEW raw_riders AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "riders.csv"}', header=true);
        CREATE VIEW raw_exp AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "experiment_assignment.csv"}', header=true);
        CREATE VIEW raw_rider_cost AS
        SELECT * FROM read_csv_auto('{RAW_DIR / "cost_rider_by_hour.csv"}', header=true);
    """)

    run_and_log(con, lines, "1. ROW COUNTS", """
        SELECT 'orders' AS tbl, COUNT(*) AS rows FROM raw_orders_str
        UNION ALL SELECT 'customers', COUNT(*) FROM raw_customers
        UNION ALL SELECT 'stores', COUNT(*) FROM raw_stores
        UNION ALL SELECT 'riders', COUNT(*) FROM raw_riders
        UNION ALL SELECT 'experiment_assignment', COUNT(*) FROM raw_exp
        UNION ALL SELECT 'cost_rider_by_hour', COUNT(*) FROM raw_rider_cost
    """)

    run_and_log(con, lines, "2. ORDERS SCHEMA (INFERRED)", "DESCRIBE raw_orders")

    run_and_log(con, lines, "3. NULL / BLANK COUNTS IN ORDERS (AS VARCHAR)", """
        SELECT
            COUNT(*) AS total_rows,
            SUM(CASE WHEN order_id IS NULL OR trim(order_id)='' THEN 1 ELSE 0 END) AS null_order_id,
            SUM(CASE WHEN customer_id IS NULL OR trim(customer_id)='' THEN 1 ELSE 0 END) AS null_customer_id,
            SUM(CASE WHEN store_id IS NULL OR trim(store_id)='' THEN 1 ELSE 0 END) AS null_store_id,
            SUM(CASE WHEN rider_id IS NULL OR trim(rider_id)='' THEN 1 ELSE 0 END) AS null_rider_id,
            SUM(CASE WHEN city IS NULL OR trim(city)='' THEN 1 ELSE 0 END) AS null_city,
            SUM(CASE WHEN created_at IS NULL OR trim(created_at)='' THEN 1 ELSE 0 END) AS null_created_at,
            SUM(CASE WHEN source_system IS NULL OR trim(source_system)='' THEN 1 ELSE 0 END) AS null_source_system,
            SUM(CASE WHEN status IS NULL OR trim(status)='' THEN 1 ELSE 0 END) AS null_status,
            SUM(CASE WHEN gmv IS NULL OR trim(gmv)='' THEN 1 ELSE 0 END) AS null_gmv,
            SUM(CASE WHEN discount IS NULL OR trim(discount)='' THEN 1 ELSE 0 END) AS null_discount,
            SUM(CASE WHEN delivery_fee IS NULL OR trim(delivery_fee)='' THEN 1 ELSE 0 END) AS null_delivery_fee,
            SUM(CASE WHEN promo_code IS NULL OR trim(promo_code)='' THEN 1 ELSE 0 END) AS null_promo_code,
            SUM(CASE WHEN promised_minutes IS NULL OR trim(promised_minutes)='' THEN 1 ELSE 0 END) AS null_promised,
            SUM(CASE WHEN delivered_minutes IS NULL OR trim(delivered_minutes)='' THEN 1 ELSE 0 END) AS null_delivered,
            SUM(CASE WHEN is_test IS NULL OR trim(is_test)='' THEN 1 ELSE 0 END) AS null_is_test
        FROM raw_orders_str
    """)

    run_and_log(con, lines, "4. DISTINCT CITIES (WITH LENGTH & REPR)", """
        SELECT city, length(city) AS len, COUNT(*) AS rows
        FROM raw_orders_str
        GROUP BY 1, 2
        ORDER BY 3 DESC
    """)

    run_and_log(con, lines, "5. STATUS, IS_TEST, SOURCE_SYSTEM COMBINATIONS", """
        SELECT status, is_test, source_system, COUNT(*) AS rows
        FROM raw_orders_str
        GROUP BY 1, 2, 3
        ORDER BY 4 DESC
    """)

    run_and_log(con, lines, "6. TIMESTAMP FORMATS BY SOURCE_SYSTEM", """
        SELECT
            source_system,
            CASE
                WHEN created_at LIKE '%Z' THEN 'ISO_Z'
                WHEN created_at LIKE '%+%' THEN 'ISO_OFFSET'
                WHEN regexp_matches(created_at, '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$') THEN 'YYYY-MM-DD HH:MM:SS'
                WHEN regexp_matches(created_at, '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$') THEN 'ISO_NO_TZ'
                ELSE 'OTHER: ' || created_at
            END AS ts_format,
            COUNT(*) AS rows,
            MIN(created_at) AS min_ts,
            MAX(created_at) AS max_ts
        FROM raw_orders_str
        GROUP BY 1, 2
        ORDER BY 3 DESC
    """)

    run_and_log(con, lines, "7. RAW HOUR DISTRIBUTION BY SOURCE_SYSTEM (PRE-CONVERSION, NON-REFUND)", """
        SELECT
            CAST(substring(created_at, 12, 2) AS INT) AS raw_hour,
            SUM(CASE WHEN source_system='app' THEN 1 ELSE 0 END) AS app_rows,
            SUM(CASE WHEN source_system='legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_rows,
            SUM(CASE WHEN source_system NOT IN ('app','legacy_pos') OR source_system IS NULL THEN 1 ELSE 0 END) AS other_rows
        FROM raw_orders_str
        WHERE status != 'REFUNDED'
        GROUP BY 1
        ORDER BY 1
    """)

    run_and_log(con, lines, "8. EXACT DUPLICATES & ORDER_ID DUPLICATES", """
        WITH grp_exact AS (
            SELECT COUNT(*) AS c FROM raw_orders_str GROUP BY ALL HAVING COUNT(*) > 1
        ),
        grp_id AS (
            SELECT order_id, COUNT(*) AS c FROM raw_orders_str GROUP BY order_id HAVING COUNT(*) > 1
        )
        SELECT
            (SELECT COUNT(*) FROM raw_orders_str) AS total_rows,
            (SELECT COUNT(DISTINCT order_id) FROM raw_orders_str) AS distinct_order_ids,
            (SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM raw_orders_str) AS extra_rows_by_order_id,
            (SELECT COALESCE(SUM(c - 1), 0) FROM grp_exact) AS extra_exact_dup_rows,
            (SELECT COUNT(*) FROM grp_exact) AS exact_dup_groups,
            (SELECT COUNT(*) FROM grp_id) AS order_id_dup_groups
    """)

    run_and_log(con, lines, "9. NON-EXACT DUPLICATES ON SAME ORDER_ID (SAMPLE)", """
        WITH dup_ids AS (
            SELECT order_id
            FROM raw_orders_str
            GROUP BY order_id
            HAVING COUNT(*) > 1
        ),
        distinct_per_id AS (
            SELECT order_id, COUNT(*) AS n_distinct_rows
            FROM (SELECT DISTINCT * FROM raw_orders_str)
            WHERE order_id IN (SELECT order_id FROM dup_ids)
            GROUP BY order_id
            HAVING COUNT(*) > 1
        )
        SELECT
            COUNT(*) AS order_ids_with_conflicting_rows,
            (SELECT COALESCE(SUM(n_distinct_rows - 1), 0) FROM distinct_per_id) AS conflicting_extra_rows
        FROM distinct_per_id
    """)

    run_and_log(con, lines, "10. SAMPLE CONFLICTING SAME-ORDER_ID ROWS", """
        WITH conflicting AS (
            SELECT order_id
            FROM (SELECT DISTINCT * FROM raw_orders_str)
            GROUP BY order_id
            HAVING COUNT(*) > 1
            LIMIT 10
        )
        SELECT * FROM raw_orders_str
        WHERE order_id IN (SELECT order_id FROM conflicting)
        ORDER BY order_id, created_at
    """)

    run_and_log(con, lines, "11. NEAR DUPLICATES (SAME CUSTOMER, STORE, GMV, DIFFERENT ORDER_ID?)", """
        SELECT
            COUNT(*) AS near_dup_pairs
        FROM (
            SELECT customer_id, store_id, gmv, discount, delivery_fee, status, substring(created_at, 1, 16) AS ts_min,
                   COUNT(DISTINCT order_id) AS n_ids
            FROM raw_orders_str
            GROUP BY ALL
            HAVING COUNT(DISTINCT order_id) > 1
        )
    """)

    run_and_log(con, lines, "12. NUMERIC RANGES BY STATUS", """
        SELECT
            status,
            COUNT(*) AS rows,
            MIN(TRY_CAST(gmv AS DOUBLE)) AS min_gmv,
            MAX(TRY_CAST(gmv AS DOUBLE)) AS max_gmv,
            QUANTILE_CONT(TRY_CAST(gmv AS DOUBLE), 0.5) AS med_gmv,
            QUANTILE_CONT(TRY_CAST(gmv AS DOUBLE), 0.999) AS p999_gmv,
            MIN(TRY_CAST(discount AS DOUBLE)) AS min_disc,
            MAX(TRY_CAST(discount AS DOUBLE)) AS max_disc,
            MIN(TRY_CAST(delivery_fee AS DOUBLE)) AS min_fee,
            MAX(TRY_CAST(delivery_fee AS DOUBLE)) AS max_fee,
            MIN(TRY_CAST(promised_minutes AS DOUBLE)) AS min_prom,
            MAX(TRY_CAST(promised_minutes AS DOUBLE)) AS max_prom,
            MIN(TRY_CAST(delivered_minutes AS DOUBLE)) AS min_deliv,
            MAX(TRY_CAST(delivered_minutes AS DOUBLE)) AS max_deliv
        FROM raw_orders_str
        GROUP BY 1
    """)

    run_and_log(con, lines, "13. ORDER_ID PATTERNS & TEST ORDER SIGNALS", """
        SELECT
            CASE
                WHEN upper(order_id) LIKE '%TEST%' OR upper(order_id) LIKE 'TST%' THEN 'ID_HAS_TEST'
                WHEN order_id LIKE '%-R' THEN 'REFUND_SUFFIX_-R'
                WHEN regexp_matches(order_id, '^O[0-9]{7}$') THEN 'STANDARD_O7'
                ELSE 'OTHER'
            END AS id_pattern,
            status,
            is_test,
            COUNT(*) AS rows
        FROM raw_orders_str
        GROUP BY 1, 2, 3
        ORDER BY 4 DESC
    """)

    run_and_log(con, lines, "14. REFERENTIAL INTEGRITY / ORPHAN KEYS", """
        SELECT
            SUM(CASE WHEN c.customer_id IS NULL THEN 1 ELSE 0 END) AS orphan_customers,
            SUM(CASE WHEN s.store_id IS NULL THEN 1 ELSE 0 END) AS orphan_stores,
            SUM(CASE WHEN r.rider_id IS NULL THEN 1 ELSE 0 END) AS orphan_riders,
            SUM(CASE WHEN e.customer_id IS NULL THEN 1 ELSE 0 END) AS orphan_exp_customers
        FROM raw_orders_str o
        LEFT JOIN raw_customers c ON o.customer_id = c.customer_id
        LEFT JOIN raw_stores s ON o.store_id = s.store_id
        LEFT JOIN raw_riders r ON o.rider_id = r.rider_id
        LEFT JOIN raw_exp e ON o.customer_id = e.customer_id
    """)

    run_and_log(con, lines, "15. CITY MISMATCH BETWEEN ORDERS, STORES, RIDERS, CUSTOMERS", """
        WITH norm AS (
            SELECT
                o.*,
                CASE
                    WHEN lower(trim(o.city)) IN ('bengaluru','bangalore','blr') THEN 'Bengaluru'
                    WHEN lower(trim(o.city)) IN ('mumbai','bombay','bom') THEN 'Mumbai'
                    WHEN lower(trim(o.city)) IN ('gurugram','gurgaon','ggn') THEN 'Gurugram'
                    WHEN lower(trim(o.city)) IN ('hyderabad','hyd') THEN 'Hyderabad'
                    ELSE o.city
                END AS norm_city
            FROM raw_orders_str o
        )
        SELECT
            SUM(CASE WHEN n.norm_city != s.city THEN 1 ELSE 0 END) AS mismatch_store_city,
            SUM(CASE WHEN n.norm_city != r.city THEN 1 ELSE 0 END) AS mismatch_rider_city,
            SUM(CASE WHEN n.norm_city != c.city THEN 1 ELSE 0 END) AS mismatch_customer_city
        FROM norm n
        LEFT JOIN raw_stores s ON n.store_id = s.store_id
        LEFT JOIN raw_riders r ON n.rider_id = r.rider_id
        LEFT JOIN raw_customers c ON n.customer_id = c.customer_id
    """)

    run_and_log(con, lines, "16. PROMO CODES, DELIVERY FEES, DISCOUNTS", """
        SELECT
            promo_code,
            delivery_fee,
            COUNT(*) AS rows,
            MIN(TRY_CAST(discount AS DOUBLE)) AS min_disc,
            MAX(TRY_CAST(discount AS DOUBLE)) AS max_disc
        FROM raw_orders_str
        WHERE status != 'REFUNDED'
        GROUP BY 1, 2
        ORDER BY 3 DESC
        LIMIT 30
    """)

    run_and_log(con, lines, "17. REFUND ROW LINKAGE & ANOMALIES", """
        WITH refunds AS (
            SELECT
                order_id,
                regexp_replace(order_id, '-R$', '') AS base_order_id,
                customer_id, store_id, created_at, source_system,
                TRY_CAST(gmv AS DOUBLE) AS r_gmv,
                TRY_CAST(discount AS DOUBLE) AS r_disc,
                TRY_CAST(delivery_fee AS DOUBLE) AS r_fee,
                is_test
            FROM raw_orders_str
            WHERE status = 'REFUNDED'
        ),
        orig AS (
            SELECT DISTINCT order_id, status, customer_id, store_id, created_at,
                   TRY_CAST(gmv AS DOUBLE) AS o_gmv,
                   TRY_CAST(discount AS DOUBLE) AS o_disc,
                   TRY_CAST(delivery_fee AS DOUBLE) AS o_fee,
                   is_test
            FROM raw_orders_str
            WHERE status != 'REFUNDED'
        )
        SELECT
            COUNT(*) AS refund_rows,
            COUNT(DISTINCT r.order_id) AS distinct_refund_ids,
            COUNT(DISTINCT r.base_order_id) AS distinct_base_ids,
            SUM(CASE WHEN o.order_id IS NULL THEN 1 ELSE 0 END) AS orphan_refunds,
            SUM(CASE WHEN o.order_id IS NOT NULL AND o.status != 'DELIVERED' THEN 1 ELSE 0 END) AS refund_on_non_delivered,
            SUM(CASE WHEN o.order_id IS NOT NULL AND abs(r.r_gmv) > o.o_gmv + 0.01 THEN 1 ELSE 0 END) AS refund_gt_gmv,
            SUM(CASE WHEN o.order_id IS NOT NULL AND abs(abs(r.r_gmv) - o.o_gmv) < 0.02 THEN 1 ELSE 0 END) AS full_gmv_refund,
            SUM(CASE WHEN o.order_id IS NOT NULL AND abs(abs(r.r_gmv) - o.o_gmv) >= 0.02 THEN 1 ELSE 0 END) AS partial_gmv_refund,
            SUM(CASE WHEN r.r_disc != 0 OR r.r_fee != 0 THEN 1 ELSE 0 END) AS refund_with_disc_or_fee,
            SUM(CASE WHEN r.is_test = 'True' THEN 1 ELSE 0 END) AS test_refund_rows
        FROM refunds r
        LEFT JOIN orig o ON r.base_order_id = o.order_id
    """)

    run_and_log(con, lines, "18. DIMENSION TABLES CHECK (DUPLICATES, RANGES, VALUES)", """
        SELECT 'customers_dup' AS chk, COUNT(*) - COUNT(DISTINCT customer_id) AS val FROM raw_customers
        UNION ALL SELECT 'customers_null_city', SUM(CASE WHEN city IS NULL THEN 1 ELSE 0 END) FROM raw_customers
        UNION ALL SELECT 'stores_dup', COUNT(*) - COUNT(DISTINCT store_id) FROM raw_stores
        UNION ALL SELECT 'riders_dup', COUNT(*) - COUNT(DISTINCT rider_id) FROM raw_riders
        UNION ALL SELECT 'exp_dup', COUNT(*) - COUNT(DISTINCT customer_id) FROM raw_exp
        UNION ALL SELECT 'exp_not_in_cust', COUNT(*) FROM raw_exp e LEFT JOIN raw_customers c ON e.customer_id=c.customer_id WHERE c.customer_id IS NULL
        UNION ALL SELECT 'cust_not_in_exp', COUNT(*) FROM raw_customers c LEFT JOIN raw_exp e ON c.customer_id=e.customer_id WHERE e.customer_id IS NULL
    """)

    run_and_log(con, lines, "19. EXPERIMENT ASSIGNMENT SUMMARY", """
        SELECT experiment_group, assigned_at, COUNT(*) AS users
        FROM raw_exp
        GROUP BY 1, 2
        ORDER BY 1, 2
    """)

    run_and_log(con, lines, "20. CUSTOMERS SIGNUP DATE RANGE & CITIES", """
        SELECT city, COUNT(*) AS customers, MIN(signup_date) AS min_signup, MAX(signup_date) AS max_signup
        FROM raw_customers
        GROUP BY 1
        ORDER BY 2 DESC
    """)

    run_and_log(con, lines, "21. EXTREME VALUES / OUTLIERS CHECK (TOP 15 GMV & DELIVERED_MINUTES)", """
        SELECT order_id, status, city, created_at, gmv, discount, delivery_fee, promised_minutes, delivered_minutes, is_test
        FROM raw_orders_str
        ORDER BY TRY_CAST(gmv AS DOUBLE) DESC NULLS LAST
        LIMIT 15
    """)

    run_and_log(con, lines, "22. NEGATIVE OR ZERO NON-REFUND GMV / ANOMALOUS VALUES", """
        SELECT
            SUM(CASE WHEN TRY_CAST(gmv AS DOUBLE) <= 0 THEN 1 ELSE 0 END) AS non_refund_gmv_le_0,
            SUM(CASE WHEN TRY_CAST(gmv AS DOUBLE) > 5000 THEN 1 ELSE 0 END) AS non_refund_gmv_gt_5000,
            SUM(CASE WHEN TRY_CAST(gmv AS DOUBLE) > 10000 THEN 1 ELSE 0 END) AS non_refund_gmv_gt_10000,
            SUM(CASE WHEN TRY_CAST(discount AS DOUBLE) < 0 THEN 1 ELSE 0 END) AS disc_lt_0,
            SUM(CASE WHEN TRY_CAST(discount AS DOUBLE) > TRY_CAST(gmv AS DOUBLE) THEN 1 ELSE 0 END) AS disc_gt_gmv,
            SUM(CASE WHEN TRY_CAST(delivery_fee AS DOUBLE) < 0 THEN 1 ELSE 0 END) AS fee_lt_0,
            SUM(CASE WHEN TRY_CAST(delivered_minutes AS DOUBLE) <= 0 THEN 1 ELSE 0 END) AS deliv_min_le_0,
            SUM(CASE WHEN TRY_CAST(delivered_minutes AS DOUBLE) > 60 THEN 1 ELSE 0 END) AS deliv_min_gt_60,
            SUM(CASE WHEN TRY_CAST(promised_minutes AS DOUBLE) <= 0 THEN 1 ELSE 0 END) AS prom_min_le_0
        FROM raw_orders_str
        WHERE status != 'REFUNDED'
    """)

    run_and_log(con, lines, "23. CHECK DELIVERED_MINUTES BY STATUS & TEST FLAG", """
        SELECT status, is_test,
            COUNT(*) AS rows,
            SUM(CASE WHEN delivered_minutes IS NULL OR trim(delivered_minutes)='' THEN 1 ELSE 0 END) AS null_deliv_min
        FROM raw_orders_str
        GROUP BY 1, 2
    """)

    run_and_log(con, lines, "24. CHECK ANY IMPOSSIBLE / OUT-OF-RANGE DATES (AFTER IST CONVERSION)", """
        WITH ts AS (
            SELECT
                order_id, status, source_system, created_at,
                CASE
                    WHEN created_at LIKE '%Z' THEN CAST(strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') AS TIMESTAMP) + INTERVAL 330 MINUTE
                    ELSE CAST(strptime(created_at, '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
                END AS created_at_ist
            FROM raw_orders_str
        )
        SELECT
            MIN(created_at_ist) AS min_ist,
            MAX(created_at_ist) AS max_ist,
            COUNT(DISTINCT CAST(created_at_ist AS DATE)) AS distinct_dates,
            SUM(CASE WHEN created_at_ist < TIMESTAMP '2026-08-03 00:00:00' THEN 1 ELSE 0 END) AS before_aug3,
            SUM(CASE WHEN created_at_ist >= TIMESTAMP '2026-11-23 00:00:00' THEN 1 ELSE 0 END) AS on_or_after_nov23
        FROM ts
    """)

    run_and_log(con, lines, "25. CHECK NIGHT-ENABLED STORES VS ACTUAL NIGHT ORDERS (POST-IST)", """
        WITH ts AS (
            SELECT
                o.store_id, s.night_enabled, o.status,
                CASE
                    WHEN o.created_at LIKE '%Z' THEN CAST(strptime(o.created_at, '%Y-%m-%dT%H:%M:%SZ') AS TIMESTAMP) + INTERVAL 330 MINUTE
                    ELSE CAST(strptime(o.created_at, '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
                END AS created_at_ist
            FROM raw_orders_str o
            LEFT JOIN raw_stores s ON o.store_id = s.store_id
            WHERE o.status = 'DELIVERED' AND o.is_test = 'False'
        )
        SELECT
            night_enabled,
            SUM(CASE WHEN created_at_ist < TIMESTAMP '2026-09-28 00:00:00' AND hour(created_at_ist) < 4 THEN 1 ELSE 0 END) AS pre_launch_night,
            SUM(CASE WHEN created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AND hour(created_at_ist) < 4 THEN 1 ELSE 0 END) AS post_launch_night,
            SUM(CASE WHEN created_at_ist < TIMESTAMP '2026-09-28 00:00:00' AND hour(created_at_ist) >= 4 THEN 1 ELSE 0 END) AS pre_launch_day,
            SUM(CASE WHEN created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AND hour(created_at_ist) >= 4 THEN 1 ELSE 0 END) AS post_launch_day
        FROM ts
        GROUP BY 1
    """)

    run_and_log(con, lines, "26. STORES WITH POST-LAUNCH NIGHT ORDERS (COUNT, MIN/MAX DATE)", """
        WITH ts AS (
            SELECT
                o.store_id, s.city, s.night_enabled,
                CASE
                    WHEN o.created_at LIKE '%Z' THEN CAST(strptime(o.created_at, '%Y-%m-%dT%H:%M:%SZ') AS TIMESTAMP) + INTERVAL 330 MINUTE
                    ELSE CAST(strptime(o.created_at, '%Y-%m-%d %H:%M:%S') AS TIMESTAMP)
                END AS created_at_ist
            FROM raw_orders_str o
            LEFT JOIN raw_stores s ON o.store_id = s.store_id
            WHERE o.status = 'DELIVERED' AND o.is_test = 'False'
        )
        SELECT
            store_id, city, night_enabled,
            COUNT(*) AS post_night_orders,
            MIN(CAST(created_at_ist AS DATE)) AS first_night_date,
            MAX(CAST(created_at_ist AS DATE)) AS last_night_date
        FROM ts
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AND hour(created_at_ist) < 4
        GROUP BY 1, 2, 3
        ORDER BY 2, 1
    """)

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Profile written to {OUT_PATH} ({len(lines)} lines)")


if __name__ == "__main__":
    main()
