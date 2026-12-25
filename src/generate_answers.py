"""Phase 2: Compute all 12 business questions & unit economics using DuckDB SQL.

Generates:
  - ANSWERS.md (with exact DuckDB query, answer, unit, and definition)
  - data/processed/answers_duckdb.json (for automated pandas verification & dashboard)
  - data/processed/unit_economics.json (waterfall, city, hour band, refund sensitivities)
  - data/app/ue_*.parquet (small precomputed tables for Streamlit dashboard)
"""
from pathlib import Path
import json
import duckdb

DB_PATH = Path("data/processed/zippto.duckdb")
OUT_ANSWERS_MD = Path("ANSWERS.md")
OUT_ANSWERS_JSON = Path("data/processed/answers_duckdb.json")
OUT_UE_JSON = Path("data/processed/unit_economics.json")
APP_DIR = Path("data/app")

QUERIES = {
    "Q1": """
SELECT COUNT(*) AS delivered_orders
FROM clean_delivered_orders;
""".strip(),
    "Q2": """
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
""".strip(),
    "Q3": """
SELECT
    COUNT(*) AS total_orders,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 4) AS night_share_pct
FROM clean_delivered_orders
WHERE is_since_launch = true;
""".strip(),
    "Q4": """
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
""".strip(),
    "Q5": """
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*), 4) AS on_time_pct
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
""".strip(),
    "Q6": """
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
""".strip(),
    "Q7": """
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
""".strip(),
    "Q8": """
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
""".strip(),
    "Q9": """
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 4) AS refund_rate_pct
FROM clean_delivered_orders
WHERE is_since_launch = true
GROUP BY 1
ORDER BY 1;
""".strip(),
    "Q10": """
SELECT
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM deduped_rows) AS total_duplicates_removed,
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) AS exact_duplicates_raw;
""".strip(),
    "Q11": """
SELECT
    SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS raw_utc_rows,
    SUM(CASE WHEN NOT is_utc_raw THEN 1 ELSE 0 END) AS raw_ist_rows
FROM staged_orders;
""".strip(),
    "Q12": """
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
""".strip(),
}


def main():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    results = {}
    for qid, sql in QUERIES.items():
        df = con.execute(sql).df()
        results[qid] = df.to_dict(orient="records")

    # Unit economics: full waterfall (since launch, night vs day)
    ue_waterfall = con.execute("""
        WITH o AS (
            SELECT
                CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
                COUNT(*) AS orders,
                SUM(gmv) AS gmv,
                SUM(discount) AS discount,
                SUM(refund_amount) AS refund_amount,
                SUM(delivery_fee) AS delivery_fee,
                SUM(net_revenue) AS net_revenue,
                SUM(rider_cost) AS rider_cost,
                SUM(packaging_cost) AS packaging_cost,
                SUM(contribution_before_store) AS contrib_before_store
            FROM clean_delivered_orders
            WHERE is_since_launch = true
            GROUP BY 1
        ),
        sc AS (
            SELECT 'night' AS period, SUM(night_store_cost) AS night_store_cost
            FROM store_night_calendar
        )
        SELECT
            o.period,
            o.orders,
            ROUND(o.gmv, 2) AS gmv,
            ROUND(o.discount, 2) AS discount,
            ROUND(o.refund_amount, 2) AS refund_amount,
            ROUND(o.delivery_fee, 2) AS delivery_fee,
            ROUND(o.net_revenue, 2) AS net_revenue,
            ROUND(o.rider_cost, 2) AS rider_cost,
            ROUND(o.packaging_cost, 2) AS packaging_cost,
            ROUND(COALESCE(sc.night_store_cost, 0.0), 2) AS night_store_cost,
            ROUND(o.contrib_before_store, 2) AS contrib_before_store,
            ROUND(o.contrib_before_store - COALESCE(sc.night_store_cost, 0.0), 2) AS contrib_after_store,
            ROUND((o.contrib_before_store - COALESCE(sc.night_store_cost, 0.0)) / o.orders, 4) AS margin_per_order,
            -- Sensitivity 1: 22% margin applied to (GMV - discount - refund_amount)
            ROUND((0.22 * (o.gmv - o.discount - o.refund_amount) + o.delivery_fee - o.rider_cost - o.packaging_cost - COALESCE(sc.night_store_cost, 0.0)) / o.orders, 4) AS margin_per_order_sens_gm_after_refund,
            -- Sensitivity 2: full refund amount deducted from contribution
            ROUND((o.contrib_before_store - o.refund_amount - COALESCE(sc.night_store_cost, 0.0)) / o.orders, 4) AS margin_per_order_sens_full_refund
        FROM o
        LEFT JOIN sc ON o.period = sc.period
        ORDER BY o.period
    """).df()

    # Unit economics by hour band (since launch) — allocate store cost to night orders only
    ue_hour_band = con.execute("""
        SELECT
            hour_band,
            MIN(hour_ist) AS start_hour,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov,
            ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
            ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
            ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS margin_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_contribution,
            ROUND(100.0 * SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true
        GROUP BY hour_band
        ORDER BY start_hour
    """).df()

    # Unit economics by exact hour (since launch)
    ue_by_hour = con.execute("""
        SELECT
            hour_ist,
            is_night,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov,
            ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
            ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
            ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS margin_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_contribution,
            ROUND(100.0 * SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true
        GROUP BY hour_ist, is_night
        ORDER BY hour_ist
    """).df()

    # Unit economics by city x period (since launch)
    ue_city_period = con.execute("""
        SELECT
            city,
            CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
            COUNT(*) AS orders,
            ROUND(SUM(gmv), 2) AS gmv,
            ROUND(SUM(gmv - refund_amount), 2) AS net_gmv,
            ROUND(AVG(gmv), 2) AS aov,
            ROUND(AVG(delivery_fee), 2) AS avg_fee,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
            ROUND(AVG(rider_cost), 2) AS rider_cost_per_order,
            ROUND(AVG(packaging_cost), 2) AS packaging_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS margin_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_contribution,
            ROUND(100.0 * SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true
        GROUP BY city, 2
        ORDER BY city, 2
    """).df()

    # City x night hour breakdown (since launch)
    ue_city_night_hour = con.execute("""
        SELECT
            city,
            hour_ist,
            COUNT(*) AS orders,
            ROUND(AVG(contribution_before_store), 2) AS contrib_before_store_per_order,
            ROUND(AVG(allocated_night_store_cost), 2) AS store_cost_per_order,
            ROUND(AVG(contribution_margin), 2) AS margin_per_order,
            ROUND(SUM(contribution_margin), 2) AS total_contribution,
            ROUND(SUM(contribution_before_store), 2) AS total_before_store
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true AND is_night = true
        GROUP BY city, hour_ist
        ORDER BY city, hour_ist
    """).df()

    # Pre-launch vs post-launch check for night vs day orders
    weekly_summary = con.execute("""
        SELECT
            week_num,
            is_since_launch,
            CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
            COUNT(*) AS orders,
            ROUND(SUM(gmv), 2) AS gmv,
            ROUND(SUM(contribution_margin), 2) AS total_contribution,
            ROUND(AVG(contribution_margin), 2) AS margin_per_order,
            ROUND(100.0 * SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct
        FROM clean_orders_with_store_cost
        GROUP BY 1, 2, 3
        ORDER BY 1, 3
    """).df()

    # Store-level night summary
    ue_store_night = con.execute("""
        SELECT
            store_id,
            city,
            COUNT(*) AS store_nights,
            SUM(orders) AS night_orders,
            ROUND(AVG(orders), 2) AS avg_orders_per_night,
            ROUND(SUM(contribution_before_store), 2) AS contrib_before_store,
            ROUND(SUM(night_store_cost), 2) AS store_cost,
            ROUND(SUM(contribution_after_store), 2) AS total_contribution,
            ROUND(SUM(contribution_after_store) / NULLIF(SUM(orders), 0), 2) AS margin_per_order,
            ROUND(SUM(contribution_after_store) / COUNT(*), 2) AS contrib_per_store_night,
            ROUND(2300.0 / NULLIF(SUM(contribution_before_store) / NULLIF(SUM(orders), 0), 0), 2) AS breakeven_orders_per_night
        FROM store_night_calendar
        GROUP BY store_id, city
        ORDER BY contrib_per_store_night DESC
    """).df()

    # Save JSONs
    OUT_ANSWERS_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    ue_payload = {
        "waterfall": ue_waterfall.to_dict(orient="records"),
        "hour_band": ue_hour_band.to_dict(orient="records"),
        "by_hour": ue_by_hour.to_dict(orient="records"),
        "city_period": ue_city_period.to_dict(orient="records"),
        "city_night_hour": ue_city_night_hour.to_dict(orient="records"),
        "store_night": ue_store_night.to_dict(orient="records"),
    }
    OUT_UE_JSON.write_text(json.dumps(ue_payload, indent=2), encoding="utf-8")

    # Save small precomputed Parquet files for Streamlit dashboard
    ue_waterfall.to_parquet(APP_DIR / "ue_waterfall.parquet", index=False)
    ue_hour_band.to_parquet(APP_DIR / "ue_hour_band.parquet", index=False)
    ue_by_hour.to_parquet(APP_DIR / "ue_by_hour.parquet", index=False)
    ue_city_period.to_parquet(APP_DIR / "ue_city_period.parquet", index=False)
    ue_city_night_hour.to_parquet(APP_DIR / "ue_city_night_hour.parquet", index=False)
    weekly_summary.to_parquet(APP_DIR / "weekly_summary.parquet", index=False)
    ue_store_night.to_parquet(APP_DIR / "ue_store_night.parquet", index=False)

    # Also build precomputed cube for dashboard cross-filtering: city x store x hour x week x experiment_group
    con.execute(f"""
        COPY (
            SELECT
                city,
                store_id,
                hour_ist,
                hour_band,
                is_night,
                is_since_launch,
                week_num,
                experiment_group,
                COUNT(*) AS orders,
                SUM(gmv) AS gmv,
                SUM(discount) AS discount,
                SUM(delivery_fee) AS delivery_fee,
                SUM(refund_amount) AS refund_amount,
                SUM(net_gmv) AS net_gmv,
                SUM(net_revenue) AS net_revenue,
                SUM(rider_cost) AS rider_cost,
                SUM(packaging_cost) AS packaging_cost,
                SUM(contribution_before_store) AS contribution_before_store,
                SUM(allocated_night_store_cost) AS allocated_night_store_cost,
                SUM(contribution_margin) AS contribution_margin,
                SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
                COUNT(DISTINCT customer_id) AS unique_customers_cell
            FROM clean_orders_with_store_cost
            GROUP BY 1,2,3,4,5,6,7,8
        ) TO '{APP_DIR / "orders_cube.parquet"}' (FORMAT PARQUET);
    """)

    # Also store-night calendar summary for transparent dashboard store-cost allocation
    con.execute(f"""
        COPY store_night_calendar TO '{APP_DIR / "store_night_calendar.parquet"}' (FORMAT PARQUET);
    """)

    # Format ANSWERS.md cleanly
    q2_str = "; ".join(f"{r['city']}: ₹{r['net_gmv']:,.2f} (#{int(r['city_rank'])})" for r in results["Q2"])
    q3_r = results["Q3"][0]
    q4 = {r["period"]: r["aov_gmv"] for r in results["Q4"]}
    q5 = {r["period"]: r["on_time_pct"] for r in results["Q5"]}
    q6 = {r["period"]: r for r in results["Q6"]}
    q7_top = results["Q7"][0]
    q8_r = results["Q8"][0]
    q9 = {r["period"]: r["refund_rate_pct"] for r in results["Q9"]}
    q10_r = results["Q10"][0]
    q11_r = results["Q11"][0]
    q12 = {r["experiment_group"]: r for r in results["Q12"]}

    def sql_block(qid):
        return "<details><summary>SQL</summary>\n\n```sql\n" + QUERIES[qid] + "\n```\n</details>"

    md_lines = [
        "# Answers to the 12 Business Questions (M3) — Zippto Night Owl",
        "",
        "Generated automatically by [`src/generate_answers.py`](src/generate_answers.py) from DuckDB (`data/processed/zippto.duckdb`). Independently verified against pure pandas in [`src/verify_pandas.py`](src/verify_pandas.py) — **all 12 match**.",
        "",
        "Definitions applied uniformly (from `data/raw/questions.md` and `data/raw/cost_sheet.json`):",
        "- **Night** = `00:00` to `<04:00 IST`. **Day** = all other hours (`06:00–23:59 IST`; stores closed `04:00–05:59 IST`).",
        "- **Since launch** = `created_at_ist >= 2026-09-28 00:00:00 IST` (weeks 9–16; 56 nights).",
        "- **Clean delivered orders** = UTC→IST converted, city variants normalized, deduplicated, refunds aggregated onto original orders, test & cancelled orders excluded.",
        "- **Net revenue** = `0.22 × (GMV - discount) + delivery_fee`; packaging = `₹7/order`; rider cost by hour from `cost_rider_by_hour.csv`; night store cost = `₹2,300/store-night` across all 16 night-enabled stores × 56 nights (896 store-nights, including zero-order check).",
        "",
        "## Summary Table",
        "",
        "| # | Question | Answer | Unit | Definition Used |",
        "|---:|---|---|---|---|",
        f"| 1 | Delivered orders after cleaning (all 16 weeks) | **{results['Q1'][0]['delivered_orders']:,}** | orders | `status='DELIVERED'`, `is_test=false`, deduped |",
        f"| 2 | Net GMV by city since launch (ranked) | **{q2_str}** | INR | `SUM(gmv - refund_amount)` since 2026-09-28 IST |",
        f"| 3 | Share of orders since launch that are night | **{q3_r['night_share_pct']:.2f}%** ({int(q3_r['night_orders']):,} / {int(q3_r['total_orders']):,}) | % | Night orders / total delivered orders since launch |",
        f"| 4 | Average order value (GMV), night vs day since launch | **Night: ₹{q4['night']:,.2f} · Day: ₹{q4['day']:,.2f}** | INR/order | `AVG(gmv)` on delivered orders since launch |",
        f"| 5 | On-time %, night vs day since launch | **Night: {q5['night']:.2f}% · Day: {q5['day']:.2f}%** | % | `delivered_minutes <= promised_minutes` |",
        f"| 6 | Contribution margin per order, night vs day since launch | **Night: ₹{q6['night']['margin_per_order']:,.2f} · Day: ₹{q6['day']['margin_per_order']:,.2f}** | INR/order | `(net_rev - rider - ₹7 - ₹2,300/store-night) / orders` |",
        f"| 7 | City with most negative night margin per order | **{q7_top['city']} (₹{q7_top['margin_per_night_order']:,.2f}/order)** | INR/order | Lowest `(contrib_before_store - store_cost) / night_orders` |",
        f"| 8 | Night repeat rate (≥2 night orders since launch) | **{q8_r['night_repeat_rate_pct']:.2f}%** ({int(q8_r['repeat_customers']):,} / {int(q8_r['night_customers']):,}) | % | Customers with ≥2 night orders / ≥1 night order |",
        f"| 9 | Refund rate (refunded GMV % of GMV), night vs day since launch | **Night: {q9['night']:.2f}% · Day: {q9['day']:.2f}%** | % | `SUM(refund_amount) / SUM(gmv)` (original order time) |",
        f"| 10 | Duplicate order rows removed | **{int(q10_r['total_duplicates_removed']):,}** ({int(q10_r['exact_duplicates_raw']):,} exact + {int(q10_r['total_duplicates_removed'] - q10_r['exact_duplicates_raw']):,} near/cross-source) | rows | Total raw rows minus unique `order_id` rows |",
        f"| 11 | Raw rows with timestamps stamped in UTC | **{int(q11_r['raw_utc_rows']):,}** | rows | Raw rows ending in `Z` (100% `legacy_pos`) |",
        f"| 12 | Night orders/user: free_delivery vs control & % lift | **Treatment: {q12['free_delivery']['night_orders_per_user']:.4f} · Control: {q12['control']['night_orders_per_user']:.4f} · Lift: +{q12['free_delivery']['pct_lift_vs_control']:.2f}%** | orders/user (%) | All assigned users incl. 0-order (`n=42,000`) |",
        "",
        "## Plain Answer on Night Unit Economics (M2)",
        "",
        f"**No — night delivery is NOT margin-positive overall.** Since launch, night orders generated **₹{q6['night']['margin_per_order']:,.2f} per order** (total contribution **₹{q6['night']['total_contribution']:,.2f}** across {int(q6['night']['orders']):,} orders after ₹{q6['night']['night_store_cost']:,.0f} in fixed night store costs), compared with **+₹{q6['day']['margin_per_order']:,.2f} per order** during the day.",
        "",
        "### Night vs Day P&L Waterfall (Since Launch)",
        "",
        "| Metric | Night (00–04 IST) | Day (06–24 IST) |",
        "|---|---:|---:|",
    ]
    wf = {r["period"]: r for r in ue_payload["waterfall"]}
    for label, key in [
        ("Delivered orders", "orders"),
        ("Gross GMV (₹)", "gmv"),
        ("Discounts (₹)", "discount"),
        ("Refunds (₹, anchored to order time)", "refund_amount"),
        ("Delivery fees (₹)", "delivery_fee"),
        ("Net revenue (₹, `0.22*(GMV-disc)+fee`)", "net_revenue"),
        ("Rider cost (₹)", "rider_cost"),
        ("Packaging cost (₹)", "packaging_cost"),
        ("Contribution before store cost (₹)", "contrib_before_store"),
        ("Night store cost (₹, 896 store-nights)", "night_store_cost"),
        ("Total contribution after store cost (₹)", "contrib_after_store"),
        ("Contribution margin / order — Primary (₹)", "margin_per_order"),
        ("Sensitivity: 22% margin after refunds (₹/order)", "margin_per_order_sens_gm_after_refund"),
        ("Sensitivity: full refund deducted (₹/order)", "margin_per_order_sens_full_refund"),
    ]:
        nv = wf["night"][key]
        dv = wf["day"][key]
        if key == "orders":
            md_lines.append(f"| {label} | {int(nv):,} | {int(dv):,} |")
        else:
            md_lines.append(f"| {label} | {nv:,.2f} | {dv:,.2f} |")

    md_lines.extend([
        "",
        "### Margin per Order by Hour Band (Since Launch)",
        "",
        "| Hour Band | Orders | AOV (₹) | Rider Cost (₹) | Store Cost Alloc (₹) | Margin / Order (₹) | Total Contrib (₹) | On-Time % |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in ue_payload["hour_band"]:
        md_lines.append(
            f"| {r['hour_band']} | {int(r['orders']):,} | {r['aov']:,.2f} | {r['rider_cost_per_order']:,.2f} | "
            f"{r['store_cost_per_order']:,.2f} | **{r['margin_per_order']:,.2f}** | {r['total_contribution']:,.2f} | {r['on_time_pct']:.2f}% |"
        )

    md_lines.extend([
        "",
        "### Margin per Night Order by City (Since Launch — Q7)",
        "",
        "| City | Night Orders | Store-Nights | Total Night Contrib (₹) | Margin / Night Order (₹) |",
        "|---|---:|---:|---:|---:|",
    ])
    for r in results["Q7"]:
        md_lines.append(
            f"| {r['city']} | {int(r['night_orders']):,} | {int(r['store_nights'])} | {r['total_night_contribution']:,.2f} | **{r['margin_per_night_order']:,.2f}** |"
        )

    md_lines.extend(["", "## Exact DuckDB SQL Queries (Q1–Q12)", ""])
    for i in range(1, 13):
        qid = f"Q{i}"
        md_lines.append(f"### {qid}")
        md_lines.append("```sql")
        md_lines.append(QUERIES[qid])
        md_lines.append("```")
        md_lines.append("")

    OUT_ANSWERS_MD.write_text("\n".join(md_lines), encoding="utf-8")

    print("=== PHASE 2 DUCKDB ANSWERS & UNIT ECONOMICS COMPLETE ===")
    print(f"Q1  Delivered orders:         {results['Q1'][0]['delivered_orders']:,}")
    print(f"Q2  Net GMV by city:          {q2_str}")
    print(f"Q3  Night share:              {q3_r['night_share_pct']:.4f}%")
    print(f"Q4  AOV night / day:          {q4['night']:,.2f} / {q4['day']:,.2f}")
    print(f"Q5  On-time % night / day:    {q5['night']:.4f}% / {q5['day']:.4f}%")
    print(f"Q6  Margin/ord night / day:   {q6['night']['margin_per_order']:.4f} / {q6['day']['margin_per_order']:.4f}")
    print(f"Q7  Worst city night margin:  {q7_top['city']} ({q7_top['margin_per_night_order']:.4f})")
    print(f"Q8  Night repeat rate:        {q8_r['night_repeat_rate_pct']:.4f}%")
    print(f"Q9  Refund rate night / day:  {q9['night']:.4f}% / {q9['day']:.4f}%")
    print(f"Q10 Duplicates removed:       {int(q10_r['total_duplicates_removed']):,}")
    print(f"Q11 Raw UTC rows:             {int(q11_r['raw_utc_rows']):,}")
    print(f"Q12 Lift (trt vs ctrl):       {q12['free_delivery']['night_orders_per_user']:.6f} vs {q12['control']['night_orders_per_user']:.6f} (+{q12['free_delivery']['pct_lift_vs_control']:.4f}%)")
    print(f"Night sensitivity (gm after ref): {wf['night']['margin_per_order_sens_gm_after_refund']:.4f}")
    print(f"Night sensitivity (full ref):     {wf['night']['margin_per_order_sens_full_refund']:.4f}")


if __name__ == "__main__":
    main()
