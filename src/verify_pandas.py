"""Phase 2: Independent pure-pandas verification of ALL 12 business questions.

Reads directly from data/raw/* (NOT from DuckDB outputs), cleans independently,
computes Q1-Q12, and compares against data/processed/answers_duckdb.json.
Exits with status 1 on ANY mismatch.
"""
from pathlib import Path
import json
import sys
import pandas as pd
import numpy as np

RAW_DIR = Path("data/raw")
DUCKDB_JSON = Path("data/processed/answers_duckdb.json")

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bom": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "ggn": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def clean_pandas():
    raw = pd.read_csv(RAW_DIR / "orders.csv", dtype=str)
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    rc = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))

    # Q11: Raw UTC rows
    is_utc_raw = raw["created_at"].str.endswith("Z")
    q11_raw_utc = int(is_utc_raw.sum())

    # Convert UTC -> IST (+5h30m)
    ts_utc = pd.to_datetime(raw.loc[is_utc_raw, "created_at"], format="%Y-%m-%dT%H:%M:%SZ") + pd.Timedelta(hours=5, minutes=30)
    ts_ist = pd.to_datetime(raw.loc[~is_utc_raw, "created_at"], format="%Y-%m-%d %H:%M:%S")
    raw["created_at_ist"] = pd.NaT
    raw.loc[is_utc_raw, "created_at_ist"] = ts_utc
    raw.loc[~is_utc_raw, "created_at_ist"] = ts_ist
    raw["created_at_ist"] = pd.to_datetime(raw["created_at_ist"])

    # Normalize city & types
    raw["city_clean"] = raw["city"].str.strip().str.lower().map(CITY_MAP)
    assert raw["city_clean"].isna().sum() == 0, "Unmapped city variant!"
    raw["gmv"] = raw["gmv"].astype(float)
    raw["discount"] = raw["discount"].astype(float)
    raw["delivery_fee"] = raw["delivery_fee"].astype(float)
    raw["promised_minutes"] = raw["promised_minutes"].astype(int)
    raw["delivered_minutes"] = pd.to_numeric(raw["delivered_minutes"], errors="coerce")
    raw["is_test"] = raw["is_test"].str.lower() == "true"
    raw["status"] = raw["status"].str.strip().str.upper()

    # Exact raw duplicates (for reporting) & dedup after normalization
    raw_count = len(raw)
    raw["_src_rank"] = np.where(raw["source_system"] == "app", 0, 1)
    dedup = (
        raw.sort_values(["order_id", "_src_rank", "created_at_ist", "city"])
        .drop_duplicates(subset=["order_id"], keep="first")
        .drop(columns=["_src_rank"])
        .copy()
    )
    q10_dups = raw_count - len(dedup)

    # Separate refunds & aggregate onto base order_id
    refunds = dedup[dedup["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refund_agg = refunds.groupby("base_order_id", as_index=False)["gmv"].sum()
    refund_agg["refund_amount"] = -refund_agg["gmv"]
    refund_agg = refund_agg.drop(columns=["gmv"])

    # Clean delivered non-test orders
    orders = dedup[(dedup["status"] == "DELIVERED") & (~dedup["is_test"])].copy()
    orders = orders.merge(refund_agg, left_on="order_id", right_on="base_order_id", how="left")
    orders["refund_amount"] = orders["refund_amount"].fillna(0.0)
    orders["hour_ist"] = orders["created_at_ist"].dt.hour
    orders["is_night"] = orders["hour_ist"] < 4
    orders["is_since_launch"] = orders["created_at_ist"] >= pd.Timestamp("2026-09-28 00:00:00")
    orders["order_date"] = orders["created_at_ist"].dt.normalize()
    orders["is_on_time"] = orders["delivered_minutes"] <= orders["promised_minutes"]

    # Costs
    orders = orders.merge(rc, left_on="hour_ist", right_on="hour", how="left")
    orders["net_revenue"] = cost["gross_margin_on_goods"] * (orders["gmv"] - orders["discount"]) + orders["delivery_fee"]
    orders["packaging_cost"] = cost["packaging_cost_per_order"]
    orders["contrib_before_store"] = orders["net_revenue"] - orders["rider_cost_per_order"] - orders["packaging_cost"]

    # Store-night calendar
    night_stores = stores[stores["night_enabled"] == True][["store_id", "city"]].copy()
    dates = pd.date_range("2026-09-28", "2026-11-22", freq="D")
    cal = night_stores.assign(_k=1).merge(pd.DataFrame({"night_date": dates, "_k": 1}), on="_k").drop(columns=["_k"])
    cal["night_store_cost"] = cost["night_store_cost_per_store_per_night_inr"]

    post = orders[orders["is_since_launch"]].copy()
    night_post = post[post["is_night"]].copy()
    day_post = post[~post["is_night"]].copy()

    # Compute Q1-Q12
    pd_res = {}
    pd_res["Q1"] = len(orders)

    q2_df = (
        post.groupby("city_clean", as_index=False)
        .agg(gmv=("gmv", "sum"), refunds=("refund_amount", "sum"))
    )
    q2_df["net_gmv"] = (q2_df["gmv"] - q2_df["refunds"]).round(2)
    q2_df = q2_df.sort_values("net_gmv", ascending=False).reset_index(drop=True)
    pd_res["Q2"] = dict(zip(q2_df["city_clean"], q2_df["net_gmv"]))

    pd_res["Q3"] = round(100.0 * len(night_post) / len(post), 4)
    pd_res["Q4"] = {"night": round(night_post["gmv"].mean(), 2), "day": round(day_post["gmv"].mean(), 2)}
    pd_res["Q5"] = {
        "night": round(100.0 * night_post["is_on_time"].mean(), 4),
        "day": round(100.0 * day_post["is_on_time"].mean(), 4),
    }

    total_night_store_cost = cal["night_store_cost"].sum()
    night_margin = (night_post["contrib_before_store"].sum() - total_night_store_cost) / len(night_post)
    day_margin = day_post["contrib_before_store"].sum() / len(day_post)
    pd_res["Q6"] = {"night": round(night_margin, 4), "day": round(day_margin, 4)}

    city_sc = cal.groupby("city", as_index=False)["night_store_cost"].sum()
    city_no = night_post.groupby("city_clean", as_index=False).agg(
        n=("order_id", "count"), cbs=("contrib_before_store", "sum")
    ).merge(city_sc, left_on="city_clean", right_on="city")
    city_no["mpo"] = (city_no["cbs"] - city_no["night_store_cost"]) / city_no["n"]
    city_no = city_no.sort_values("mpo", ascending=True).reset_index(drop=True)
    pd_res["Q7"] = {
        "city": city_no.loc[0, "city_clean"],
        "margin": round(float(city_no.loc[0, "mpo"]), 4),
    }

    cust_night = night_post.groupby("customer_id")["order_id"].count()
    pd_res["Q8"] = round(100.0 * (cust_night >= 2).mean(), 4)

    pd_res["Q9"] = {
        "night": round(100.0 * night_post["refund_amount"].sum() / night_post["gmv"].sum(), 4),
        "day": round(100.0 * day_post["refund_amount"].sum() / day_post["gmv"].sum(), 4),
    }
    pd_res["Q10"] = q10_dups
    pd_res["Q11"] = q11_raw_utc

    exp_counts = night_post.groupby("customer_id").size().rename("n_night").reset_index()
    exp_m = exp.merge(exp_counts, on="customer_id", how="left")
    exp_m["n_night"] = exp_m["n_night"].fillna(0.0)
    arm = exp_m.groupby("experiment_group")["n_night"].mean()
    ctrl_rate = float(arm["control"])
    trt_rate = float(arm["free_delivery"])
    lift = 100.0 * (trt_rate / ctrl_rate - 1.0)
    pd_res["Q12"] = {
        "control": round(ctrl_rate, 6),
        "free_delivery": round(trt_rate, 6),
        "lift_pct": round(lift, 4),
    }
    return pd_res


def main():
    db = json.loads(DUCKDB_JSON.read_text(encoding="utf-8"))
    pr = clean_pandas()

    checks = []

    def check(label, duck_val, pd_val, tol=1e-4):
        if isinstance(duck_val, (int, float)) and isinstance(pd_val, (int, float)):
            ok = abs(float(duck_val) - float(pd_val)) <= tol
        else:
            ok = duck_val == pd_val
        checks.append((label, duck_val, pd_val, ok))

    check("Q1 delivered_orders", db["Q1"][0]["delivered_orders"], pr["Q1"], tol=0)
    for r in db["Q2"]:
        check(f"Q2 net_gmv {r['city']}", r["net_gmv"], pr["Q2"][r["city"]], tol=0.01)
    check("Q3 night_share_pct", db["Q3"][0]["night_share_pct"], pr["Q3"], tol=1e-4)

    q4d = {r["period"]: r["aov_gmv"] for r in db["Q4"]}
    check("Q4 aov night", q4d["night"], pr["Q4"]["night"], tol=0.01)
    check("Q4 aov day", q4d["day"], pr["Q4"]["day"], tol=0.01)

    q5d = {r["period"]: r["on_time_pct"] for r in db["Q5"]}
    check("Q5 on_time night", q5d["night"], pr["Q5"]["night"], tol=1e-4)
    check("Q5 on_time day", q5d["day"], pr["Q5"]["day"], tol=1e-4)

    q6d = {r["period"]: r["margin_per_order"] for r in db["Q6"]}
    check("Q6 margin night", q6d["night"], pr["Q6"]["night"], tol=1e-3)
    check("Q6 margin day", q6d["day"], pr["Q6"]["day"], tol=1e-3)

    check("Q7 worst_city", db["Q7"][0]["city"], pr["Q7"]["city"])
    check("Q7 worst_city_margin", db["Q7"][0]["margin_per_night_order"], pr["Q7"]["margin"], tol=1e-3)

    check("Q8 night_repeat_rate_pct", db["Q8"][0]["night_repeat_rate_pct"], pr["Q8"], tol=1e-4)

    q9d = {r["period"]: r["refund_rate_pct"] for r in db["Q9"]}
    check("Q9 refund_rate night", q9d["night"], pr["Q9"]["night"], tol=1e-4)
    check("Q9 refund_rate day", q9d["day"], pr["Q9"]["day"], tol=1e-4)

    check("Q10 duplicates_removed", db["Q10"][0]["total_duplicates_removed"], pr["Q10"], tol=0)
    check("Q11 raw_utc_rows", db["Q11"][0]["raw_utc_rows"], pr["Q11"], tol=0)

    q12d = {r["experiment_group"]: r for r in db["Q12"]}
    check("Q12 control night_orders/user", q12d["control"]["night_orders_per_user"], pr["Q12"]["control"], tol=1e-6)
    check("Q12 free_delivery night_orders/user", q12d["free_delivery"]["night_orders_per_user"], pr["Q12"]["free_delivery"], tol=1e-6)
    check("Q12 lift_pct", q12d["free_delivery"]["pct_lift_vs_control"], pr["Q12"]["lift_pct"], tol=1e-4)

    print(f"{'Check':<36} {'DuckDB':>18} {'Pandas':>18} {'Status':>8}")
    print("-" * 84)
    failed = 0
    for label, dv, pv, ok in checks:
        print(f"{label:<36} {str(dv):>18} {str(pv):>18} {'PASS' if ok else 'FAIL':>8}")
        if not ok:
            failed += 1

    print("-" * 84)
    if failed:
        print(f"VERIFICATION FAILED: {failed} mismatch(es)!")
        sys.exit(1)
    print(f"ALL {len(checks)} CHECKS ACROSS Q1-Q12 MATCH EXACTLY (DuckDB == Pandas)!")


if __name__ == "__main__":
    main()
