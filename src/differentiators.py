"""Phase 4: Original / Differentiator analyses for Zippto Night Owl.

1. Keep / Fix / Close map (store-level & city x hour) with BOTH blended and
   full-price (control-only Rs 25 fee) views, PLUS out-of-sample policy test
   (chosen on W9-W12, evaluated on held-out W13-W16).
2. Habit test: Causal randomized effect (free_delivery vs control) side-by-side
   with the naive night-user vs day-only comparison (quantifying selection bias).
3. Scenario simulator baseline inputs (assumption-based, NOT behavioral forecast).
4. "What would change the decision" exact break-even thresholds + 4-week pilot kill rules.
"""
from pathlib import Path
import json
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

DB_PATH = Path("data/processed/zippto.duckdb")
OUT_JSON = Path("data/processed/differentiators.json")
APP_DIR = Path("data/app")


def classify_policy(contrib_per_store_night: float, breakeven_gap_pct: float) -> str:
    """Simple, transparent rule applied strictly to early window (W9-W12)."""
    if contrib_per_store_night >= 0:
        return "KEEP"
    elif breakeven_gap_pct <= 25.0:
        return "FIX (price / hours)"
    else:
        return "CLOSE"


def main():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    # First print balance table details so we can inspect max |SMD|
    bal_df = pd.read_parquet(APP_DIR / "exp_balance.parquet")
    print("--- COVARIATE BALANCE INSPECTION ---")
    print(bal_df.to_string(index=False))

    # =========================================================================
    # 1. KEEP / FIX / CLOSE MAP — Store-level (Train: W9-W12, Test: W13-W16)
    #    Show BOTH blended (all orders) AND full-price counter-factual (control ₹25 fee)
    # =========================================================================
    store_half = con.execute("""
        WITH dates AS (
            SELECT d::DATE AS night_date,
                   (CAST(datediff('day', DATE '2026-08-03', d::DATE) AS INT) // 7) + 1 AS week_num
            FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) t(d)
        ),
        cal AS (
            SELECT s.store_id, s.city, d.night_date,
                   CASE WHEN d.week_num <= 12 THEN 'train_W9_W12' ELSE 'test_W13_W16' END AS split
            FROM dim_stores s CROSS JOIN dates d
            WHERE s.night_enabled = true
        ),
        ord_all AS (
            SELECT store_id, order_date_ist AS night_date,
                   COUNT(*) AS orders,
                   SUM(contribution_before_store) AS cbs_all,
                   -- Full-price (₹25 fee) counter-factual: add back waived ₹25 on free_delivery orders
                   SUM(contribution_before_store + (25.0 - delivery_fee)) AS cbs_paid25,
                   SUM(gmv) AS gmv,
                   SUM(discount) AS discount,
                   SUM(delivery_fee) AS fee,
                   SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = true
            GROUP BY 1, 2
        )
        SELECT
            c.store_id, c.city, c.split,
            COUNT(*) AS store_nights,
            SUM(COALESCE(o.orders, 0)) AS orders,
            ROUND(SUM(COALESCE(o.orders, 0))::DOUBLE / COUNT(*), 2) AS orders_per_night,
            ROUND(SUM(COALESCE(o.cbs_all, 0.0)), 2) AS cbs_all,
            ROUND(SUM(COALESCE(o.cbs_paid25, 0.0)), 2) AS cbs_paid25,
            ROUND(COUNT(*) * 2300.0, 2) AS store_cost,
            ROUND(SUM(COALESCE(o.cbs_all, 0.0)) - COUNT(*) * 2300.0, 2) AS net_all,
            ROUND(SUM(COALESCE(o.cbs_paid25, 0.0)) - COUNT(*) * 2300.0, 2) AS net_paid25,
            ROUND((SUM(COALESCE(o.cbs_all, 0.0)) - COUNT(*) * 2300.0) / COUNT(*), 2) AS contrib_sn_all,
            ROUND((SUM(COALESCE(o.cbs_paid25, 0.0)) - COUNT(*) * 2300.0) / COUNT(*), 2) AS contrib_sn_paid25,
            ROUND(2300.0 / NULLIF(SUM(COALESCE(o.cbs_all, 0.0)) / NULLIF(SUM(COALESCE(o.orders, 0)), 0), 0), 2) AS be_orders_all,
            ROUND(2300.0 / NULLIF(SUM(COALESCE(o.cbs_paid25, 0.0)) / NULLIF(SUM(COALESCE(o.orders, 0)), 0), 0), 2) AS be_orders_paid25,
            ROUND(100.0 * SUM(COALESCE(o.on_time_orders, 0)) / NULLIF(SUM(COALESCE(o.orders, 0)), 0), 2) AS on_time_pct
        FROM cal c
        LEFT JOIN ord_all o ON c.store_id = o.store_id AND c.night_date = o.night_date
        GROUP BY 1, 2, 3
        ORDER BY 1, 3
    """).df()

    # Check actual CONTROL-only demand & unit economics by city (removes free-delivery demand distortion!)
    # Note: control is 20,902 / 42,000 = 49.7667% of users -> scale orders by 1 / (20902/42000) to represent 100% users at ₹25!
    ctrl_share = con.execute("SELECT COUNT(*)::DOUBLE FROM dim_experiment WHERE experiment_group='control'").fetchone()[0] / 42000.0
    city_ctrl_counterfactual = con.execute(f"""
        WITH store_cnt AS (
            SELECT city, COUNT(*) AS n_stores FROM dim_stores WHERE night_enabled = true GROUP BY 1
        )
        SELECT
            o.city,
            s.n_stores,
            s.n_stores * 56 AS store_nights,
            COUNT(*) AS ctrl_orders_obs,
            ROUND(COUNT(*) / {ctrl_share}, 1) AS est_100pct_orders_at_25,
            ROUND((COUNT(*) / {ctrl_share}) / (s.n_stores * 56), 2) AS est_orders_per_store_night,
            ROUND(AVG(o.contribution_before_store), 2) AS ctrl_cbs_per_order,
            ROUND(2300.0 / AVG(o.contribution_before_store), 2) AS be_orders_per_night_at_25,
            ROUND((AVG(o.contribution_before_store) * (COUNT(*) / {ctrl_share})) - (s.n_stores * 56 * 2300.0), 2) AS est_8wk_contrib_at_25,
            ROUND(((AVG(o.contribution_before_store) * (COUNT(*) / {ctrl_share})) - (s.n_stores * 56 * 2300.0)) / (s.n_stores * 56), 2) AS est_contrib_per_sn_at_25,
            ROUND(((AVG(o.contribution_before_store) * (COUNT(*) / {ctrl_share})) - (s.n_stores * 56 * 2300.0)) / (COUNT(*) / {ctrl_share}), 2) AS est_margin_per_order_at_25
        FROM clean_orders_with_store_cost o
        JOIN store_cnt s ON o.city = s.city
        WHERE o.is_since_launch = true AND o.is_night = true AND o.experiment_group = 'control'
        GROUP BY o.city, s.n_stores
        ORDER BY est_contrib_per_sn_at_25 DESC
    """).df()

    # Exact train (W9-12) -> test (W13-16) store policy evaluation (under BOTH observed blended & control-scaled ₹25)
    tr = store_half[store_half["split"] == "train_W9_W12"].copy()
    te = store_half[store_half["split"] == "test_W13_W16"].copy()
    tr["be_gap_pct_all"] = 100.0 * (tr["be_orders_all"] - tr["orders_per_night"]) / tr["orders_per_night"]
    tr["policy_blended"] = [classify_policy(c, g) for c, g in zip(tr["contrib_sn_all"], tr["be_gap_pct_all"])]
    tr["be_gap_pct_paid25"] = 100.0 * (tr["be_orders_paid25"] - tr["orders_per_night"]) / tr["orders_per_night"]
    tr["policy_paid25"] = [classify_policy(c, g) for c, g in zip(tr["contrib_sn_paid25"], tr["be_gap_pct_paid25"])]

    # Also build policy strictly on CONTROL-scaled (W9-12) -> evaluate on held-out CONTROL-scaled (W13-16)!
    store_ctrl_split = con.execute(f"""
        WITH dates AS (
            SELECT d::DATE AS night_date,
                   (CAST(datediff('day', DATE '2026-08-03', d::DATE) AS INT) // 7) + 1 AS week_num
            FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) t(d)
        ),
        cal AS (
            SELECT s.store_id, s.city, d.night_date,
                   CASE WHEN d.week_num <= 12 THEN 'train_W9_W12' ELSE 'test_W13_W16' END AS split
            FROM dim_stores s CROSS JOIN dates d
            WHERE s.night_enabled = true
        ),
        ord_c AS (
            SELECT store_id, order_date_ist AS night_date,
                   COUNT(*) AS ctrl_orders,
                   SUM(contribution_before_store) AS ctrl_cbs
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = true AND experiment_group = 'control'
            GROUP BY 1, 2
        )
        SELECT
            c.store_id, c.city, c.split,
            COUNT(*) AS store_nights,
            SUM(COALESCE(o.ctrl_orders, 0)) / {ctrl_share} AS est_orders,
            (SUM(COALESCE(o.ctrl_orders, 0)) / {ctrl_share}) / COUNT(*) AS est_opn,
            SUM(COALESCE(o.ctrl_cbs, 0.0)) / {ctrl_share} AS est_cbs,
            COUNT(*) * 2300.0 AS store_cost,
            (SUM(COALESCE(o.ctrl_cbs, 0.0)) / {ctrl_share}) - COUNT(*) * 2300.0 AS est_net,
            ((SUM(COALESCE(o.ctrl_cbs, 0.0)) / {ctrl_share}) - COUNT(*) * 2300.0) / COUNT(*) AS est_contrib_sn,
            2300.0 / NULLIF(SUM(COALESCE(o.ctrl_cbs, 0.0)) / NULLIF(SUM(COALESCE(o.ctrl_orders, 0)), 0), 0) AS be_opn
        FROM cal c LEFT JOIN ord_c o ON c.store_id = o.store_id AND c.night_date = o.night_date
        GROUP BY 1, 2, 3
        ORDER BY 1, 3
    """).df()
    tr_c = store_ctrl_split[store_ctrl_split["split"] == "train_W9_W12"].copy()
    te_c = store_ctrl_split[store_ctrl_split["split"] == "test_W13_W16"].copy()
    tr_c["be_gap_pct"] = 100.0 * (tr_c["be_opn"] - tr_c["est_opn"]) / tr_c["est_opn"]
    tr_c["policy_ctrl_25"] = [classify_policy(c, g) for c, g in zip(tr_c["est_contrib_sn"], tr_c["be_gap_pct"])]

    kfc_ctrl = tr_c[["store_id", "city", "est_opn", "be_opn", "est_contrib_sn", "policy_ctrl_25"]].rename(
        columns={"est_opn": "train_opn_25", "est_contrib_sn": "train_contrib_sn_25", "be_opn": "train_be_opn_25"}
    ).merge(
        te_c[["store_id", "est_opn", "est_contrib_sn", "est_net"]].rename(
            columns={"est_opn": "test_opn_25", "est_contrib_sn": "test_contrib_sn_25", "est_net": "test_net_25"}
        ),
        on="store_id",
    )

    kfc_store = tr[["store_id", "city", "orders_per_night", "be_orders_all", "contrib_sn_all", "policy_blended",
                    "be_orders_paid25", "contrib_sn_paid25", "policy_paid25"]].rename(
        columns={
            "orders_per_night": "train_opn",
            "contrib_sn_all": "train_contrib_sn_all",
            "contrib_sn_paid25": "train_contrib_sn_paid25",
        }
    ).merge(
        te[["store_id", "orders_per_night", "contrib_sn_all", "net_all", "contrib_sn_paid25", "net_paid25"]].rename(
            columns={
                "orders_per_night": "test_opn",
                "contrib_sn_all": "test_contrib_sn_all",
                "net_all": "test_net_all",
                "contrib_sn_paid25": "test_contrib_sn_paid25",
                "net_paid25": "test_net_paid25",
            }
        ),
        on="store_id",
    ).merge(kfc_ctrl[["store_id", "train_opn_25", "train_be_opn_25", "train_contrib_sn_25",
                      "policy_ctrl_25", "test_opn_25", "test_contrib_sn_25", "test_net_25"]], on="store_id")

    # Out-of-sample P&L summary on W13-W16 (comparing Status Quo vs Keep-Only Policy)
    oos_all_stores_blended = float(kfc_store["test_net_all"].sum())
    oos_keep_blended = float(kfc_store.loc[kfc_store["policy_blended"] == "KEEP", "test_net_all"].sum())
    oos_all_stores_ctrl25 = float(kfc_store["test_net_25"].sum())
    oos_keep_ctrl25 = float(kfc_store.loc[kfc_store["policy_ctrl_25"] == "KEEP", "test_net_25"].sum())
    n_keep_blended = int((kfc_store["policy_blended"] == "KEEP").sum())
    n_keep_ctrl25 = int((kfc_store["policy_ctrl_25"] == "KEEP").sum())

    # Check policy stability (how many stores KEEP in train AND positive in test?)
    blended_correct_sign = int(
        ((kfc_store["policy_blended"] == "KEEP") == (kfc_store["test_contrib_sn_all"] >= 0)).sum()
    )
    ctrl25_correct_sign = int(
        ((kfc_store["policy_ctrl_25"] == "KEEP") == (kfc_store["test_contrib_sn_25"] >= 0)).sum()
    )

    # City x Hour (00-03) — allocate store cost proportionally to night-hours (₹575/store-hour!) AND show marginal
    city_hour = con.execute(f"""
        WITH store_cnt AS (
            SELECT city, COUNT(*) AS n_stores FROM dim_stores WHERE night_enabled = true GROUP BY 1
        )
        SELECT
            o.city,
            o.hour_ist,
            COUNT(*) AS orders_all,
            ROUND(COUNT(*)::DOUBLE / (s.n_stores * 56), 2) AS orders_per_store_hour,
            ROUND(AVG(o.contribution_before_store), 2) AS cbs_per_order_all,
            ROUND(AVG(CASE WHEN o.experiment_group='control' THEN o.contribution_before_store END), 2) AS cbs_per_order_ctrl25,
            ROUND(SUM(o.contribution_before_store) / (s.n_stores * 56), 2) AS cbs_per_store_hour_all,
            -- Pro-rata hourly fixed store cost: ₹2,300 / 4 hours = ₹575 per store-hour
            575.0 AS store_cost_per_store_hour,
            ROUND(SUM(o.contribution_before_store) / (s.n_stores * 56) - 575.0, 2) AS net_per_store_hour_all,
            ROUND((SUM(CASE WHEN o.experiment_group='control' THEN o.contribution_before_store ELSE 0 END) / {ctrl_share}) / (s.n_stores * 56) - 575.0, 2) AS net_per_store_hour_ctrl25,
            ROUND(575.0 / AVG(o.contribution_before_store), 2) AS be_orders_per_store_hour_all,
            ROUND(575.0 / AVG(CASE WHEN o.experiment_group='control' THEN o.contribution_before_store END), 2) AS be_orders_per_store_hour_ctrl25
        FROM clean_orders_with_store_cost o
        JOIN store_cnt s ON o.city = s.city
        WHERE o.is_since_launch = true AND o.is_night = true
        GROUP BY o.city, o.hour_ist, s.n_stores
        ORDER BY o.city, o.hour_ist
    """).df()

    # =========================================================================
    # 2. HABIT TEST — Causal Randomized vs Naive Night-User vs Day-Only
    # =========================================================================
    user_habit = con.execute("""
        WITH pre AS (
            SELECT customer_id,
                   COUNT(*) AS pre_orders,
                   SUM(gmv) AS pre_gmv,
                   SUM(contribution_before_store) AS pre_contrib
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = false
            GROUP BY 1
        ),
        pn AS (
            SELECT customer_id,
                   COUNT(*) AS night_orders,
                   SUM(contribution_before_store) AS night_contrib_pre,
                   SUM(contribution_margin) AS night_contrib_post
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = true
            GROUP BY 1
        ),
        pd_ AS (
            SELECT customer_id,
                   COUNT(*) AS day_orders,
                   SUM(gmv) AS day_gmv,
                   SUM(contribution_before_store) AS day_contrib
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = false
            GROUP BY 1
        )
        SELECT
            e.customer_id,
            e.experiment_group,
            COALESCE(p.pre_orders, 0) AS pre_orders,
            COALESCE(p.pre_gmv, 0.0) AS pre_gmv,
            COALESCE(p.pre_contrib, 0.0) AS pre_contrib,
            COALESCE(pn.night_orders, 0) AS night_orders,
            CASE WHEN COALESCE(pn.night_orders, 0) > 0 THEN 1 ELSE 0 END AS is_night_user,
            COALESCE(pd_.day_orders, 0) AS day_orders,
            COALESCE(pd_.day_gmv, 0.0) AS day_gmv,
            COALESCE(pd_.day_contrib, 0.0) AS day_contrib,
            COALESCE(pn.night_orders, 0) + COALESCE(pd_.day_orders, 0) AS total_orders,
            COALESCE(pn.night_contrib_pre, 0.0) + COALESCE(pd_.day_contrib, 0.0) AS total_contrib_pre,
            COALESCE(pn.night_contrib_post, 0.0) + COALESCE(pd_.day_contrib, 0.0) AS total_contrib_post
        FROM dim_experiment e
        LEFT JOIN pre p ON e.customer_id = p.customer_id
        LEFT JOIN pn ON e.customer_id = pn.customer_id
        LEFT JOIN pd_ ON e.customer_id = pd_.customer_id
    """).df()

    # Naive comparison: night users vs day-only users (among post-launch active users)
    night_u = user_habit[user_habit["is_night_user"] == 1]
    day_only_u = user_habit[(user_habit["is_night_user"] == 0) & (user_habit["day_orders"] > 0)]
    non_night_all = user_habit[user_habit["is_night_user"] == 0]

    # Causal comparison: free_delivery vs control (all 42,000 assigned users)
    trt_u = user_habit[user_habit["experiment_group"] == "free_delivery"]
    ctrl_u = user_habit[user_habit["experiment_group"] == "control"]

    def compare_pair(a, b, col, label):
        ma, mb = float(a[col].mean()), float(b[col].mean())
        diff = ma - mb
        se = float(np.sqrt(a[col].var(ddof=1) / len(a) + b[col].var(ddof=1) / len(b)))
        _, pv = stats.ttest_ind(a[col], b[col], equal_var=False)
        return {
            "comparison": label,
            "metric": col,
            "group_a_mean": round(ma, 4),
            "group_b_mean": round(mb, 4),
            "diff": round(diff, 4),
            "ci_low": round(diff - 1.96 * se, 4),
            "ci_high": round(diff + 1.96 * se, 4),
            "p_value": float(pv),
            "lift_pct": round(100.0 * diff / mb, 2) if abs(mb) > 1e-12 else None,
        }

    habit_rows = [
        compare_pair(night_u, day_only_u, "pre_orders", "Naive: Night users vs Day-only (W9-16 active)"),
        compare_pair(night_u, day_only_u, "day_orders", "Naive: Night users vs Day-only (W9-16 active)"),
        compare_pair(night_u, day_only_u, "total_orders", "Naive: Night users vs Day-only (W9-16 active)"),
        compare_pair(night_u, day_only_u, "total_contrib_pre", "Naive: Night users vs Day-only (W9-16 active)"),
        compare_pair(night_u, non_night_all, "day_orders", "Naive: Night users vs All non-night users"),
        compare_pair(night_u, non_night_all, "total_contrib_pre", "Naive: Night users vs All non-night users"),
        compare_pair(trt_u, ctrl_u, "pre_orders", "Causal RCT: Free Delivery vs Control (n=42,000)"),
        compare_pair(trt_u, ctrl_u, "day_orders", "Causal RCT: Free Delivery vs Control (n=42,000)"),
        compare_pair(trt_u, ctrl_u, "total_orders", "Causal RCT: Free Delivery vs Control (n=42,000)"),
        compare_pair(trt_u, ctrl_u, "total_contrib_pre", "Causal RCT: Free Delivery vs Control (n=42,000)"),
        compare_pair(trt_u, ctrl_u, "total_contrib_post", "Causal RCT: Free Delivery vs Control (n=42,000)"),
    ]

    # Check if night users differ in PRE-LAUNCH day behavior (selection test!)
    naive_day_diff = habit_rows[1]["diff"]
    causal_day_diff = habit_rows[7]["diff"]
    # Also check difference-in-differences: (post_day - pre_orders) for night users vs day-only
    night_delta = float((night_u["day_orders"] - night_u["pre_orders"]).mean())
    day_only_delta = float((day_only_u["day_orders"] - day_only_u["pre_orders"]).mean())

    # Check correlation between night_orders and day_orders
    corr_nd = float(user_habit[["night_orders", "day_orders"]].corr().iloc[0, 1])
    corr_npre = float(user_habit[["night_orders", "pre_orders"]].corr().iloc[0, 1])

    # =========================================================================
    # 3. SIMULATOR BASELINE & 4. DECISION THRESHOLDS (WHAT FLIPS THE VERDICT?)
    # =========================================================================
    base_df = con.execute("""
        SELECT
            CASE WHEN experiment_group = 'control' THEN 'paid_25_only' ELSE 'free_0_only' END AS seg,
            COUNT(*) AS orders,
            AVG(gmv) AS avg_gmv,
            AVG(discount) AS avg_discount,
            AVG(delivery_fee) AS avg_fee,
            AVG(rider_cost) AS avg_rider_cost,
            AVG(packaging_cost) AS avg_packaging,
            AVG(net_revenue) AS avg_net_rev,
            AVG(contribution_before_store) AS avg_cbs
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true AND is_night = true
        GROUP BY 1
    """).df()
    all_base = con.execute("""
        SELECT
            COUNT(*) AS orders,
            AVG(gmv) AS avg_gmv,
            AVG(discount) AS avg_discount,
            AVG(delivery_fee) AS avg_fee,
            AVG(rider_cost) AS avg_rider_cost,
            AVG(packaging_cost) AS avg_packaging,
            AVG(net_revenue) AS avg_net_rev,
            AVG(contribution_before_store) AS avg_cbs
        FROM clean_orders_with_store_cost
        WHERE is_since_launch = true AND is_night = true
    """).df().iloc[0].to_dict()

    opn_all = all_base["orders"] / 896.0
    goods_margin_per_order = 0.22 * (all_base["avg_gmv"] - all_base["avg_discount"])
    store_cost_sn = 2300.0
    store_nights = 896

    # Algebraic break-even thresholds (holding all other blended inputs fixed!)
    be_opn_blended = store_cost_sn / all_base["avg_cbs"]
    be_fee_blended = all_base["avg_rider_cost"] + all_base["avg_packaging"] + (store_cost_sn / opn_all) - goods_margin_per_order
    be_rider_blended = goods_margin_per_order + all_base["avg_fee"] - all_base["avg_packaging"] - (store_cost_sn / opn_all)
    be_store_cost_blended = all_base["avg_cbs"] * opn_all
    be_aov_blended = ((all_base["avg_rider_cost"] + all_base["avg_packaging"] + (store_cost_sn / opn_all) - all_base["avg_fee"]) / 0.22) + all_base["avg_discount"]

    # Same thresholds at FULL ₹25 delivery fee (no free delivery promo, control demand scaled to 100%)
    ctrl_row = base_df[base_df["seg"] == "paid_25_only"].iloc[0].to_dict()
    ctrl_opn_100 = (ctrl_row["orders"] / ctrl_share) / store_nights
    ctrl_gm_po = 0.22 * (ctrl_row["avg_gmv"] - ctrl_row["avg_discount"])
    be_opn_paid25 = store_cost_sn / ctrl_row["avg_cbs"]
    be_fee_paid25 = ctrl_row["avg_rider_cost"] + ctrl_row["avg_packaging"] + (store_cost_sn / ctrl_opn_100) - ctrl_gm_po
    be_rider_paid25 = ctrl_gm_po + 25.0 - ctrl_row["avg_packaging"] - (store_cost_sn / ctrl_opn_100)
    be_store_cost_paid25 = ctrl_row["avg_cbs"] * ctrl_opn_100

    thresholds = {
        "blended_current": {
            "orders_per_store_night": round(opn_all, 2),
            "breakeven_orders_per_store_night": round(be_opn_blended, 2),
            "opn_lift_needed_pct": round(100.0 * (be_opn_blended / opn_all - 1.0), 1),
            "current_avg_fee": round(all_base["avg_fee"], 2),
            "breakeven_fee_inr": round(be_fee_blended, 2),
            "current_rider_cost": round(all_base["avg_rider_cost"], 2),
            "breakeven_rider_cost_inr": round(be_rider_blended, 2),
            "current_store_cost_per_night": store_cost_sn,
            "breakeven_store_cost_per_night_inr": round(be_store_cost_blended, 2),
            "current_aov": round(all_base["avg_gmv"], 2),
            "breakeven_aov_inr": round(be_aov_blended, 2),
        },
        "paid_25_no_promo": {
            "est_orders_per_store_night_100pct": round(ctrl_opn_100, 2),
            "contrib_before_store_per_order": round(ctrl_row["avg_cbs"], 2),
            "breakeven_orders_per_store_night": round(be_opn_paid25, 2),
            "opn_gap_pct": round(100.0 * (be_opn_paid25 / ctrl_opn_100 - 1.0), 1),
            "breakeven_fee_inr": round(be_fee_paid25, 2),
            "breakeven_rider_cost_inr": round(be_rider_paid25, 2),
            "breakeven_store_cost_per_night_inr": round(be_store_cost_paid25, 2),
        },
    }

    sim_baseline = {
        "store_nights_8wk": store_nights,
        "orders_8wk": int(all_base["orders"]),
        "orders_per_store_night": round(opn_all, 4),
        "avg_gmv": round(all_base["avg_gmv"], 4),
        "avg_discount": round(all_base["avg_discount"], 4),
        "avg_fee": round(all_base["avg_fee"], 4),
        "avg_rider_cost": round(all_base["avg_rider_cost"], 4),
        "avg_packaging": round(all_base["avg_packaging"], 4),
        "night_store_cost": store_cost_sn,
        "paid25_est_opn": round(ctrl_opn_100, 4),
        "paid25_avg_gmv": round(ctrl_row["avg_gmv"], 4),
        "paid25_avg_discount": round(ctrl_row["avg_discount"], 4),
        "paid25_avg_fee": 25.0,
        "paid25_avg_rider_cost": round(ctrl_row["avg_rider_cost"], 4),
        "paid25_avg_packaging": round(ctrl_row["avg_packaging"], 4),
    }

    # Check Week 16 steady-state lift vs paid25 counterfactual
    pilot_summary = {
        "scope": "End free night delivery immediately. Run a 4-week paid-delivery pilot (₹25+ fee, or ₹29–₹39 test in Gurugram/Hyderabad) focused on Bengaluru & Mumbai night stores (8 stores, 00:00–04:00 IST); pause/close Hyderabad & Gurugram late-night hours (02:00–04:00) or run full ₹39 fee + ₹450 MOV.",
        "duration_weeks": 4,
        "kill_rules": [
            "Close any store whose 2-week rolling contribution per store-night is < -₹200 (after ₹2,300 fixed store cost) OR orders/night < 37.0 (break-even at ₹25 fee).",
            "Pause any city-hour slot with < 6 orders/store-hour AND contribution before store cost < ₹575/store-hour for 2 consecutive weeks.",
            "Halt any promo/fee cut unless incremental contribution per user (total day + night, before store cost) has lower 95% CI > ₹0 after week 4.",
            "Operational guardrail: pause store-night if on-time % drops below 75% or refund rate exceeds 3.5% for 2 consecutive weeks.",
        ],
    }

    payload = {
        "city_ctrl_counterfactual": city_ctrl_counterfactual.to_dict(orient="records"),
        "kfc_store": kfc_store.to_dict(orient="records"),
        "kfc_oos_summary": {
            "blended_all_stores_w13_16_net": round(oos_all_stores_blended, 2),
            "blended_keep_only_w13_16_net": round(oos_keep_blended, 2),
            "blended_keep_count": n_keep_blended,
            "blended_sign_accuracy": f"{blended_correct_sign}/16",
            "ctrl25_all_stores_w13_16_net": round(oos_all_stores_ctrl25, 2),
            "ctrl25_keep_only_w13_16_net": round(oos_keep_ctrl25, 2),
            "ctrl25_keep_count": n_keep_ctrl25,
            "ctrl25_sign_accuracy": f"{ctrl25_correct_sign}/16",
        },
        "city_hour": city_hour.to_dict(orient="records"),
        "habit_test": {
            "comparisons": habit_rows,
            "naive_vs_causal_day_order_gap": round(naive_day_diff - causal_day_diff, 4),
            "night_user_post_minus_pre_orders": round(night_delta, 4),
            "day_only_post_minus_pre_orders": round(day_only_delta, 4),
            "corr_night_day": round(corr_nd, 4),
            "corr_night_pre": round(corr_npre, 4),
            "n_night_users": int(len(night_u)),
            "n_day_only_users": int(len(day_only_u)),
            "n_inactive_users": int(len(user_habit) - len(night_u) - len(day_only_u)),
        },
        "thresholds": thresholds,
        "sim_baseline": sim_baseline,
        "pilot": pilot_summary,
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (APP_DIR / "sim_baseline.json").write_text(json.dumps(sim_baseline, indent=2), encoding="utf-8")
    (APP_DIR / "differentiators_summary.json").write_text(json.dumps({
        "kfc_oos_summary": payload["kfc_oos_summary"],
        "thresholds": thresholds,
        "pilot": pilot_summary,
        "habit_meta": {
            "naive_vs_causal_day_order_gap": payload["habit_test"]["naive_vs_causal_day_order_gap"],
            "night_user_post_minus_pre_orders": payload["habit_test"]["night_user_post_minus_pre_orders"],
            "day_only_post_minus_pre_orders": payload["habit_test"]["day_only_post_minus_pre_orders"],
            "corr_night_day": payload["habit_test"]["corr_night_day"],
            "corr_night_pre": payload["habit_test"]["corr_night_pre"],
            "n_night_users": payload["habit_test"]["n_night_users"],
            "n_day_only_users": payload["habit_test"]["n_day_only_users"],
            "n_inactive_users": payload["habit_test"]["n_inactive_users"],
        },
    }, indent=2), encoding="utf-8")
    city_ctrl_counterfactual.to_parquet(APP_DIR / "city_ctrl_counterfactual.parquet", index=False)
    kfc_store.to_parquet(APP_DIR / "kfc_store.parquet", index=False)
    city_hour.to_parquet(APP_DIR / "city_hour.parquet", index=False)
    pd.DataFrame(habit_rows).to_parquet(APP_DIR / "habit_test.parquet", index=False)

    print("\n=== PHASE 4 DIFFERENTIATORS COMPLETE ===")
    print("\n--- CITY COUNTERFACTUAL AT FULL ₹25 FEE (CONTROL-SCALED TO 100% USERS) ---")
    print(city_ctrl_counterfactual.to_string(index=False))
    print("\n--- STORE KEEP/FIX/CLOSE (OUT-OF-SAMPLE W9-12 -> W13-16) ---")
    print(kfc_store[["store_id", "city", "train_opn", "train_contrib_sn_all", "policy_blended",
                     "test_contrib_sn_all", "policy_ctrl_25", "train_contrib_sn_25", "test_contrib_sn_25"]].to_string(index=False))
    print("OOS Summary:", payload["kfc_oos_summary"])
    print("\n--- CITY x HOUR (00-03 IST) ---")
    print(city_hour[["city", "hour_ist", "orders_per_store_hour", "cbs_per_order_all", "cbs_per_order_ctrl25",
                     "net_per_store_hour_all", "net_per_store_hour_ctrl25"]].to_string(index=False))
    print("\n--- HABIT TEST (NAIVE VS CAUSAL) ---")
    print(pd.DataFrame(habit_rows)[["comparison", "metric", "group_a_mean", "group_b_mean", "diff", "p_value"]].to_string(index=False))
    print(f"Naive vs Causal day-order gap: {naive_day_diff - causal_day_diff:+.4f} orders/user")
    print(f"corr(night, day)={corr_nd:.4f}, corr(night, pre)={corr_npre:.4f}")
    print("\n--- DECISION THRESHOLDS ---")
    print(json.dumps(thresholds, indent=2))


if __name__ == "__main__":
    main()
