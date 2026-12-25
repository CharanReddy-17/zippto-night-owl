"""Build tiny self-contained JSON summaries in data/app/ so Streamlit runs fast with zero raw data."""
import json
import shutil
from pathlib import Path
import duckdb

DB_PATH = Path("data/processed/zippto.duckdb")
APP_DIR = Path("data/app")


def main():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    raw_total = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    deduped = con.execute("SELECT COUNT(*) FROM deduped_rows").fetchone()[0]
    exact_dups = con.execute(
        "SELECT COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw_orders)) FROM raw_orders"
    ).fetchone()[0]
    utc_raw = con.execute(
        "SELECT SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) FROM staged_orders"
    ).fetchone()[0]
    refunds = con.execute("SELECT COUNT(*) FROM deduped_rows WHERE status = 'REFUNDED'").fetchone()[0]
    test_nr = con.execute(
        "SELECT COUNT(*) FROM deduped_rows WHERE status != 'REFUNDED' AND is_test = true"
    ).fetchone()[0]
    canc = con.execute(
        "SELECT COUNT(*) FROM deduped_rows WHERE status = 'CANCELLED' AND is_test = false"
    ).fetchone()[0]
    clean = con.execute("SELECT COUNT(*) FROM clean_delivered_orders").fetchone()[0]

    hour_ev = con.execute("""
        WITH r AS (
            SELECT CAST(substring(created_at_raw, 12, 2) AS INT) AS hour,
                   SUM(CASE WHEN source_system = 'app' THEN 1 ELSE 0 END) AS app_raw,
                   SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS pos_raw
            FROM staged_orders WHERE status != 'REFUNDED' GROUP BY 1
        ),
        p AS (
            SELECT EXTRACT(hour FROM created_at_ist)::INT AS hour,
                   SUM(CASE WHEN source_system = 'app' THEN 1 ELSE 0 END) AS app_ist,
                   SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS pos_ist
            FROM staged_orders WHERE status != 'REFUNDED' GROUP BY 1
        )
        SELECT COALESCE(r.hour, p.hour)::INT AS hour,
               COALESCE(r.app_raw, 0)::INT AS app_raw,
               COALESCE(r.pos_raw, 0)::INT AS pos_raw,
               COALESCE(p.app_ist, 0)::INT AS app_ist,
               COALESCE(p.pos_ist, 0)::INT AS pos_ist
        FROM r FULL OUTER JOIN p ON r.hour = p.hour
        ORDER BY 1
    """).df().to_dict(orient="records")

    dq_out = {
        "waterfall": [
            {"step": "Raw orders.csv", "delta": int(raw_total), "remaining": int(raw_total)},
            {"step": "Exact duplicates", "delta": -int(exact_dups), "remaining": int(raw_total - exact_dups)},
            {"step": "Cross-source / city dups", "delta": -int(raw_total - deduped - exact_dups), "remaining": int(deduped)},
            {"step": "Refund rows aggregated", "delta": -int(refunds), "remaining": int(deduped - refunds)},
            {"step": "Test orders excluded", "delta": -int(test_nr), "remaining": int(deduped - refunds - test_nr)},
            {"step": "Cancelled orders excluded", "delta": -int(canc), "remaining": int(clean)},
        ],
        "utc_raw_rows": int(utc_raw),
        "dups_removed": int(raw_total - deduped),
        "exact_dups": int(exact_dups),
        "near_dups": int(raw_total - deduped - exact_dups),
        "clean_delivered": int(clean),
        "hour_alignment": hour_ev,
    }
    (APP_DIR / "dq_summary.json").write_text(json.dumps(dq_out, indent=2), encoding="utf-8")

    # Copy compact JSON summaries so app.py reads exclusively from data/app/
    for fname in ["answers_duckdb.json", "experiment_results.json", "unit_economics.json"]:
        shutil.copy(Path("data/processed") / fname, APP_DIR / fname)

    # Also build precomputed city-level exact repeat rate (for honest filter display in dashboard)
    rep_df = con.execute("""
        WITH c AS (
            SELECT city, customer_id,
                   SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS n_ord,
                   COUNT(*) AS tot_ord
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true
            GROUP BY 1, 2
        )
        SELECT city,
               COUNT(*) AS active_customers,
               SUM(CASE WHEN tot_ord >= 2 THEN 1 ELSE 0 END) AS repeat_any,
               SUM(CASE WHEN n_ord >= 1 THEN 1 ELSE 0 END) AS night_customers,
               SUM(CASE WHEN n_ord >= 2 THEN 1 ELSE 0 END) AS night_repeat_customers
        FROM c GROUP BY 1 ORDER BY 1
    """).df()
    rep_df.to_parquet(APP_DIR / "city_repeat.parquet", index=False)
    print("Built data/app/dq_summary.json, city_repeat.parquet, and copied summary JSONs.")


if __name__ == "__main__":
    main()
