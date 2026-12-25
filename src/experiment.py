"""Phase 3: Rigorous experiment analysis (M4) for Zippto Night Owl.

Unit of analysis: assigned user (n = 42,000), including users with zero orders.
Uses DuckDB to assemble the user-level table cleanly, then scipy / numpy /
statsmodels for SRM, covariate balance, Welch tests, CUPED, user-level
bootstrap CIs for ratio metrics, weekly novelty trend tests, and threats.
"""
from pathlib import Path
import json
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.formula.api as smf

DB_PATH = Path("data/processed/zippto.duckdb")
OUT_JSON = Path("data/processed/experiment_results.json")
APP_DIR = Path("data/app")

RNG_SEED = 42
N_BOOT = 2000


def smd(t: np.ndarray, c: np.ndarray) -> float:
    mt, mc = np.mean(t), np.mean(c)
    vt, vc = np.var(t, ddof=1), np.var(c, ddof=1)
    denom = np.sqrt(0.5 * (vt + vc))
    return float((mt - mc) / denom) if denom > 0 else 0.0


def welch_diff(t: np.ndarray, c: np.ndarray, name: str, unit: str = "", conditional: bool = False):
    mt, mc = float(np.mean(t)), float(np.mean(c))
    diff = mt - mc
    res = stats.ttest_ind(t, c, equal_var=False)
    se = float(np.sqrt(np.var(t, ddof=1) / len(t) + np.var(c, ddof=1) / len(c)))
    ci_low = diff - 1.96 * se
    ci_high = diff + 1.96 * se
    lift_pct = (100.0 * diff / mc) if abs(mc) > 1e-12 else None
    return {
        "metric": name,
        "unit": unit,
        "conditional_on_ordering": conditional,
        "method": "Welch t-test (user-level)",
        "n_control": int(len(c)),
        "n_treatment": int(len(t)),
        "control": round(mc, 6),
        "treatment": round(mt, 6),
        "diff": round(diff, 6),
        "ci_low": round(ci_low, 6),
        "ci_high": round(ci_high, 6),
        "lift_pct": round(lift_pct, 4) if lift_pct is not None else None,
        "p_value": float(res.pvalue),
    }


def cuped_adjust(y: np.ndarray, x: np.ndarray, trt_mask: np.ndarray):
    """CUPED using pooled pre-experiment covariate x (uncorrelated with assignment)."""
    cov = np.cov(y, x, ddof=1)[0, 1]
    var_x = np.var(x, ddof=1)
    theta = cov / var_x if var_x > 0 else 0.0
    y_cuped = y - theta * (x - np.mean(x))
    var_orig = np.var(y[trt_mask], ddof=1) + np.var(y[~trt_mask], ddof=1)
    var_adj = np.var(y_cuped[trt_mask], ddof=1) + np.var(y_cuped[~trt_mask], ddof=1)
    var_red_pct = 100.0 * (1.0 - var_adj / var_orig) if var_orig > 0 else 0.0
    return y_cuped, float(theta), float(var_red_pct)


def user_cluster_ratio_bootstrap(num_t, den_t, num_c, den_c, name, unit="", n_boot=N_BOOT, seed=RNG_SEED):
    """User-level nonparametric bootstrap for ratio metrics SUM(num)/SUM(den)."""
    rng = np.random.default_rng(seed)
    nt, nc = len(num_t), len(num_c)
    obs_t = float(np.sum(num_t) / np.sum(den_t))
    obs_c = float(np.sum(num_c) / np.sum(den_c))
    obs_diff = obs_t - obs_c

    # Vectorized bootstrap in chunks to keep memory small
    diffs = np.empty(n_boot, dtype=np.float64)
    ratios_t = np.empty(n_boot, dtype=np.float64)
    ratios_c = np.empty(n_boot, dtype=np.float64)
    chunk = 200
    for start in range(0, n_boot, chunk):
        end = min(start + chunk, n_boot)
        b = end - start
        idx_t = rng.integers(0, nt, size=(b, nt))
        idx_c = rng.integers(0, nc, size=(b, nc))
        rt = num_t[idx_t].sum(axis=1) / den_t[idx_t].sum(axis=1)
        rc = num_c[idx_c].sum(axis=1) / den_c[idx_c].sum(axis=1)
        ratios_t[start:end] = rt
        ratios_c[start:end] = rc
        diffs[start:end] = rt - rc

    ci_low, ci_high = np.percentile(diffs, [2.5, 97.5])
    se = float(np.std(diffs, ddof=1))
    z = obs_diff / se if se > 0 else 0.0
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z))))
    lift_pct = (100.0 * obs_diff / obs_c) if abs(obs_c) > 1e-12 else None
    return {
        "metric": name,
        "unit": unit,
        "conditional_on_ordering": True,
        "method": f"User-level cluster bootstrap ({n_boot} resamples)",
        "n_control": int(nc),
        "n_treatment": int(nt),
        "control": round(obs_c, 6),
        "treatment": round(obs_t, 6),
        "diff": round(obs_diff, 6),
        "ci_low": round(float(ci_low), 6),
        "ci_high": round(float(ci_high), 6),
        "lift_pct": round(lift_pct, 4) if lift_pct is not None else None,
        "p_value": p_val,
    }


def main():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=True)

    # 1. Assignment & compliance check
    compliance_df = con.execute("""
        SELECT
            e.experiment_group,
            CASE WHEN o.is_night THEN 'night' ELSE 'day' END AS period,
            o.delivery_fee,
            COUNT(*) AS orders
        FROM clean_orders_with_store_cost o
        JOIN dim_experiment e ON o.customer_id = e.customer_id
        WHERE o.is_since_launch = true
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3
    """).df()

    assign_df = con.execute("""
        SELECT experiment_group, assigned_at::VARCHAR AS assigned_at, COUNT(*) AS users
        FROM dim_experiment
        GROUP BY 1, 2
        ORDER BY 1, 2
    """).df()

    # 2. User-level table (all 42,000 assigned users, incl. 0-order users)
    users = con.execute("""
        WITH pre AS (
            SELECT
                customer_id,
                COUNT(*) AS pre_orders,
                SUM(gmv) AS pre_gmv,
                SUM(discount) AS pre_discount,
                SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS pre_on_time_orders,
                SUM(refund_amount) AS pre_refunds,
                SUM(contribution_before_store) AS pre_contrib
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = false
            GROUP BY 1
        ),
        post_night AS (
            SELECT
                customer_id,
                COUNT(*) AS night_orders,
                SUM(gmv) AS night_gmv,
                SUM(discount) AS night_discount,
                SUM(delivery_fee) AS night_fee,
                SUM(refund_amount) AS night_refunds,
                SUM(contribution_before_store) AS night_contrib_before_store,
                SUM(allocated_night_store_cost) AS night_store_cost_alloc,
                SUM(contribution_margin) AS night_contrib_after_store,
                SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS night_on_time_orders
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = true
            GROUP BY 1
        ),
        post_day AS (
            SELECT
                customer_id,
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
            c.city,
            datediff('day', c.signup_date, DATE '2026-09-28') AS tenure_days,
            COALESCE(p.pre_orders, 0) AS pre_orders,
            COALESCE(p.pre_gmv, 0.0) AS pre_gmv,
            COALESCE(p.pre_discount, 0.0) AS pre_discount,
            COALESCE(p.pre_on_time_orders, 0) AS pre_on_time_orders,
            COALESCE(p.pre_refunds, 0.0) AS pre_refunds,
            COALESCE(p.pre_contrib, 0.0) AS pre_contrib,
            COALESCE(n.night_orders, 0) AS night_orders,
            CASE WHEN COALESCE(n.night_orders, 0) > 0 THEN 1.0 ELSE 0.0 END AS night_converted,
            COALESCE(n.night_gmv, 0.0) AS night_gmv,
            COALESCE(n.night_discount, 0.0) AS night_discount,
            COALESCE(n.night_fee, 0.0) AS night_fee,
            COALESCE(n.night_refunds, 0.0) AS night_refunds,
            COALESCE(n.night_contrib_before_store, 0.0) AS night_contrib_before_store,
            COALESCE(n.night_store_cost_alloc, 0.0) AS night_store_cost_alloc,
            COALESCE(n.night_contrib_after_store, 0.0) AS night_contrib_after_store,
            COALESCE(n.night_on_time_orders, 0) AS night_on_time_orders,
            COALESCE(d.day_orders, 0) AS day_orders,
            COALESCE(d.day_gmv, 0.0) AS day_gmv,
            COALESCE(d.day_contrib, 0.0) AS day_contrib,
            COALESCE(n.night_orders, 0) + COALESCE(d.day_orders, 0) AS total_orders,
            COALESCE(n.night_contrib_before_store, 0.0) + COALESCE(d.day_contrib, 0.0) AS total_contrib_before_store,
            COALESCE(n.night_contrib_after_store, 0.0) + COALESCE(d.day_contrib, 0.0) AS total_contrib_after_store
        FROM dim_experiment e
        JOIN dim_customers c ON e.customer_id = c.customer_id
        LEFT JOIN pre p ON e.customer_id = p.customer_id
        LEFT JOIN post_night n ON e.customer_id = n.customer_id
        LEFT JOIN post_day d ON e.customer_id = d.customer_id
    """).df()

    assert len(users) == 42000, f"Expected 42,000 assigned users, got {len(users)}"
    trt_mask = (users["experiment_group"] == "free_delivery").to_numpy()
    t_df = users[trt_mask]
    c_df = users[~trt_mask]

    # 3. Sample Ratio Mismatch (SRM)
    n_c, n_t = len(c_df), len(t_df)
    chi2_srm, p_srm = stats.chisquare([n_c, n_t], f_exp=[21000, 21000])
    srm = {
        "n_control": int(n_c),
        "n_treatment": int(n_t),
        "share_treatment_pct": round(100.0 * n_t / (n_c + n_t), 4),
        "chi2": round(float(chi2_srm), 4),
        "p_value": round(float(p_srm), 6),
        "srm_detected_alpha_001": bool(p_srm < 0.001),
        "srm_detected_alpha_005": bool(p_srm < 0.05),
    }

    # 4. Pre-launch covariate balance (SMDs)
    balance_rows = []
    for col, label in [
        ("pre_orders", "Pre-launch orders (W1-W8)"),
        ("pre_gmv", "Pre-launch GMV (₹)"),
        ("pre_discount", "Pre-launch discount (₹)"),
        ("pre_refunds", "Pre-launch refunds (₹)"),
        ("pre_contrib", "Pre-launch contribution (₹)"),
        ("tenure_days", "Account tenure at launch (days)"),
    ]:
        vt = t_df[col].to_numpy(dtype=float)
        vc = c_df[col].to_numpy(dtype=float)
        s = smd(vt, vc)
        _, pv = stats.ttest_ind(vt, vc, equal_var=False)
        balance_rows.append({
            "covariate": label,
            "control_mean": round(float(np.mean(vc)), 4),
            "treatment_mean": round(float(np.mean(vt)), 4),
            "smd": round(s, 5),
            "p_value": round(float(pv), 4),
        })

    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        vt = (t_df["city"] == city).astype(float).to_numpy()
        vc = (c_df["city"] == city).astype(float).to_numpy()
        s = smd(vt, vc)
        _, pv = stats.ttest_ind(vt, vc, equal_var=False)
        balance_rows.append({
            "covariate": f"City share: {city}",
            "control_mean": round(float(np.mean(vc)), 4),
            "treatment_mean": round(float(np.mean(vt)), 4),
            "smd": round(s, 5),
            "p_value": round(float(pv), 4),
        })

    # Pre-launch city chi-square
    ct_city = pd.crosstab(users["city"], users["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)

    # 5. Primary & secondary user-level metrics
    metrics = []
    metrics.append(welch_diff(t_df["night_converted"].to_numpy(), c_df["night_converted"].to_numpy(),
                              "Night conversion rate", "prob"))
    metrics.append(welch_diff(t_df["night_orders"].to_numpy(), c_df["night_orders"].to_numpy(),
                              "Night orders per user (raw)", "orders/user"))

    # CUPED on night orders per user using pre_orders
    y_no = users["night_orders"].to_numpy(dtype=float)
    x_pre = users["pre_orders"].to_numpy(dtype=float)
    y_no_cuped, theta_no, vr_no = cuped_adjust(y_no, x_pre, trt_mask)
    m_cuped_no = welch_diff(y_no_cuped[trt_mask], y_no_cuped[~trt_mask],
                            "Night orders per user (CUPED)", "orders/user")
    m_cuped_no["cuped_theta"] = round(theta_no, 5)
    m_cuped_no["variance_reduction_pct"] = round(vr_no, 2)
    m_cuped_no["corr_pre_post"] = round(float(np.corrcoef(y_no, x_pre)[0, 1]), 4)
    metrics.append(m_cuped_no)

    metrics.append(welch_diff(t_df["night_gmv"].to_numpy(), c_df["night_gmv"].to_numpy(),
                              "Night GMV per user", "INR/user"))
    metrics.append(welch_diff(t_df["day_orders"].to_numpy(), c_df["day_orders"].to_numpy(),
                              "Day orders per user", "orders/user"))

    # CUPED on day orders per user
    y_do = users["day_orders"].to_numpy(dtype=float)
    y_do_cuped, theta_do, vr_do = cuped_adjust(y_do, x_pre, trt_mask)
    m_cuped_do = welch_diff(y_do_cuped[trt_mask], y_do_cuped[~trt_mask],
                            "Day orders per user (CUPED)", "orders/user")
    m_cuped_do["cuped_theta"] = round(theta_do, 5)
    m_cuped_do["variance_reduction_pct"] = round(vr_do, 2)
    metrics.append(m_cuped_do)

    metrics.append(welch_diff(t_df["total_orders"].to_numpy(), c_df["total_orders"].to_numpy(),
                              "Total orders per user (day+night)", "orders/user"))
    metrics.append(welch_diff(t_df["night_contrib_before_store"].to_numpy(), c_df["night_contrib_before_store"].to_numpy(),
                              "Night contrib/user (before store cost)", "INR/user"))
    metrics.append(welch_diff(t_df["night_contrib_after_store"].to_numpy(), c_df["night_contrib_after_store"].to_numpy(),
                              "Night contrib/user (after alloc store cost)", "INR/user"))
    metrics.append(welch_diff(t_df["total_contrib_before_store"].to_numpy(), c_df["total_contrib_before_store"].to_numpy(),
                              "Total contrib/user (before store cost)", "INR/user"))
    metrics.append(welch_diff(t_df["total_contrib_after_store"].to_numpy(), c_df["total_contrib_after_store"].to_numpy(),
                              "Total contrib/user (after alloc store cost)", "INR/user"))

    # Conditional ratio metrics (user-level cluster bootstrap across users with >=1 night order)
    tn = t_df[t_df["night_orders"] > 0]
    cn = c_df[c_df["night_orders"] > 0]
    metrics.append(user_cluster_ratio_bootstrap(
        tn["night_gmv"].to_numpy(), tn["night_orders"].to_numpy(),
        cn["night_gmv"].to_numpy(), cn["night_orders"].to_numpy(),
        "Night AOV (CONDITIONAL on ordering)", "INR/order", seed=42
    ))
    metrics.append(user_cluster_ratio_bootstrap(
        tn["night_contrib_before_store"].to_numpy(), tn["night_orders"].to_numpy(),
        cn["night_contrib_before_store"].to_numpy(), cn["night_orders"].to_numpy(),
        "Night margin/order before store (CONDITIONAL)", "INR/order", seed=43
    ))
    metrics.append(user_cluster_ratio_bootstrap(
        tn["night_contrib_after_store"].to_numpy(), tn["night_orders"].to_numpy(),
        cn["night_contrib_after_store"].to_numpy(), cn["night_orders"].to_numpy(),
        "Night margin/order after store (CONDITIONAL)", "INR/order", seed=44
    ))
    metrics.append(user_cluster_ratio_bootstrap(
        tn["night_refunds"].to_numpy(), tn["night_gmv"].to_numpy(),
        cn["night_refunds"].to_numpy(), cn["night_gmv"].to_numpy(),
        "Night refund rate (CONDITIONAL)", "ratio", seed=45
    ))
    metrics.append(user_cluster_ratio_bootstrap(
        tn["night_on_time_orders"].to_numpy(), tn["night_orders"].to_numpy(),
        cn["night_on_time_orders"].to_numpy(), cn["night_orders"].to_numpy(),
        "Night on-time rate (CONDITIONAL)", "ratio", seed=46
    ))

    # 6. Check incremental night unit economics (marginal economics of free delivery!)
    dn_orders = int(t_df["night_orders"].sum() - c_df["night_orders"].sum() * (len(t_df) / len(c_df)))
    dn_per_user = float(t_df["night_orders"].mean() - c_df["night_orders"].mean())
    d_ncontrib_pre_store_per_user = float(t_df["night_contrib_before_store"].mean() - c_df["night_contrib_before_store"].mean())
    d_fee_per_user = float(t_df["night_fee"].mean() - c_df["night_fee"].mean())
    marginal_contrib_per_incr_order = d_ncontrib_pre_store_per_user / dn_per_user if dn_per_user != 0 else None

    # 7. Novelty analysis: lift by week (W9-W16) + formal trend tests
    wk_panel = con.execute("""
        WITH weeks AS (SELECT unnest(range(9, 17)) AS week_num),
        grid AS (
            SELECT e.customer_id, e.experiment_group, w.week_num
            FROM dim_experiment e CROSS JOIN weeks w
        ),
        ord AS (
            SELECT customer_id, week_num, COUNT(*) AS night_orders,
                   SUM(contribution_before_store) AS night_contrib_pre
            FROM clean_orders_with_store_cost
            WHERE is_since_launch = true AND is_night = true
            GROUP BY 1, 2
        )
        SELECT
            g.customer_id,
            CASE WHEN g.experiment_group = 'free_delivery' THEN 1 ELSE 0 END AS is_trt,
            g.experiment_group,
            g.week_num,
            g.week_num - 9 AS week_since_launch,
            COALESCE(o.night_orders, 0) AS night_orders,
            COALESCE(o.night_contrib_pre, 0.0) AS night_contrib_pre
        FROM grid g
        LEFT JOIN ord o ON g.customer_id = o.customer_id AND g.week_num = o.week_num
    """).df()

    weekly_rows = []
    for w in range(9, 17):
        sub = wk_panel[wk_panel["week_num"] == w]
        wt = sub[sub["is_trt"] == 1]["night_orders"].to_numpy(dtype=float)
        wc = sub[sub["is_trt"] == 0]["night_orders"].to_numpy(dtype=float)
        mt, mc = float(wt.mean()), float(wc.mean())
        diff = mt - mc
        se_diff = float(np.sqrt(np.var(wt, ddof=1) / len(wt) + np.var(wc, ddof=1) / len(wc)))
        # Delta method SE for relative % lift = (mt/mc - 1)*100
        rel = mt / mc - 1.0
        var_rel = (mt / mc) ** 2 * ((np.var(wt, ddof=1) / len(wt)) / (mt ** 2) + (np.var(wc, ddof=1) / len(wc)) / (mc ** 2))
        se_rel = float(np.sqrt(var_rel))
        _, pv = stats.ttest_ind(wt, wc, equal_var=False)
        weekly_rows.append({
            "week_num": w,
            "week_since_launch": w - 8,
            "control_orders_per_user": round(mc, 5),
            "treatment_orders_per_user": round(mt, 5),
            "abs_diff": round(diff, 5),
            "abs_ci_low": round(diff - 1.96 * se_diff, 5),
            "abs_ci_high": round(diff + 1.96 * se_diff, 5),
            "abs_se": se_diff,
            "rel_lift_pct": round(100.0 * rel, 2),
            "rel_ci_low_pct": round(100.0 * (rel - 1.96 * se_rel), 2),
            "rel_ci_high_pct": round(100.0 * (rel + 1.96 * se_rel), 2),
            "rel_se_pct": 100.0 * se_rel,
            "p_value": float(pv),
        })

    # Formal Trend Test 1: Full-rank user-clustered OLS with week fixed effects + treatment x linear week
    # Note: Do NOT write `is_trt * week_since_launch + C(week_num)` — that makes `week_since_launch` collinear with C(week_num).
    ols = smf.ols("night_orders ~ is_trt + C(week_num) + is_trt:week_since_launch", data=wk_panel).fit(
        cov_type="cluster", cov_kwds={"groups": wk_panel["customer_id"]}
    )
    assert np.linalg.matrix_rank(ols.model.exog) == ols.model.exog.shape[1], "OLS design matrix is rank-deficient!"
    inter_coef = float(ols.params["is_trt:week_since_launch"])
    inter_se = float(ols.bse["is_trt:week_since_launch"])
    inter_p = float(ols.pvalues["is_trt:week_since_launch"])
    inter_ci = [float(x) for x in ols.conf_int().loc["is_trt:week_since_launch"]]

    # Formal Trend Test 2: Inverse-variance weighted linear regression on weekly % lift
    w_df = pd.DataFrame(weekly_rows)
    w_df["w_rel"] = 1.0 / (w_df["rel_se_pct"] ** 2)
    wls_rel = smf.wls("rel_lift_pct ~ week_since_launch", data=w_df, weights=w_df["w_rel"]).fit()
    rel_slope = float(wls_rel.params["week_since_launch"])
    rel_slope_p = float(wls_rel.pvalues["week_since_launch"])
    rel_slope_ci = [float(x) for x in wls_rel.conf_int().loc["week_since_launch"]]

    # First 4 weeks vs last 4 weeks comparison
    w_early = wk_panel[wk_panel["week_num"] <= 12].groupby(["customer_id", "is_trt"], as_index=False)["night_orders"].mean()
    w_late = wk_panel[wk_panel["week_num"] >= 13].groupby(["customer_id", "is_trt"], as_index=False)["night_orders"].mean()
    early_lift = 100.0 * (w_early[w_early["is_trt"] == 1]["night_orders"].mean() / w_early[w_early["is_trt"] == 0]["night_orders"].mean() - 1.0)
    late_lift = 100.0 * (w_late[w_late["is_trt"] == 1]["night_orders"].mean() / w_late[w_late["is_trt"] == 0]["night_orders"].mean() - 1.0)

    # Also test user-level paired difference (late_lift_diff - early_lift_diff)
    merged_el = w_early.merge(w_late, on=["customer_id", "is_trt"], suffixes=("_e", "_l"))
    merged_el["delta"] = merged_el["night_orders_l"] - merged_el["night_orders_e"]
    _, p_el_abs = stats.ttest_ind(
        merged_el[merged_el["is_trt"] == 1]["delta"],
        merged_el[merged_el["is_trt"] == 0]["delta"],
        equal_var=False,
    )

    # 8. City-level experiment heterogeneity
    city_exp_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        sub = users[users["city"] == city]
        ct = sub[sub["experiment_group"] == "free_delivery"]
        cc = sub[sub["experiment_group"] == "control"]
        no_diff = welch_diff(ct["night_orders"].to_numpy(), cc["night_orders"].to_numpy(),
                             f"{city} night orders/user", "orders/user")
        tc_diff = welch_diff(ct["night_contrib_before_store"].to_numpy(), cc["night_contrib_before_store"].to_numpy(),
                             f"{city} night contrib pre-store/user", "INR/user")
        city_exp_rows.append({
            "city": city,
            "n_control": len(cc),
            "n_treatment": len(ct),
            "ctrl_night_orders_per_user": no_diff["control"],
            "trt_night_orders_per_user": no_diff["treatment"],
            "orders_lift_pct": no_diff["lift_pct"],
            "orders_p_value": no_diff["p_value"],
            "contrib_pre_diff_per_user": tc_diff["diff"],
            "contrib_pre_ci_low": tc_diff["ci_low"],
            "contrib_pre_ci_high": tc_diff["ci_high"],
            "contrib_pre_p_value": tc_diff["p_value"],
        })

    # Cleanup helper columns before saving
    w_save = w_df.drop(columns=["abs_se", "rel_se_pct", "w_rel"])

    payload = {
        "assignment": assign_df.to_dict(orient="records"),
        "compliance": compliance_df.to_dict(orient="records"),
        "srm": srm,
        "city_balance_chi2": {"chi2": round(float(chi2_city), 4), "p_value": round(float(p_city), 4)},
        "balance": balance_rows,
        "metrics": metrics,
        "marginal_economics": {
            "est_incremental_night_orders_in_trt": dn_orders,
            "delta_night_orders_per_user": round(dn_per_user, 6),
            "delta_night_fee_per_user": round(d_fee_per_user, 4),
            "delta_night_contrib_pre_store_per_user": round(d_ncontrib_pre_store_per_user, 4),
            "marginal_contrib_per_incremental_night_order": round(marginal_contrib_per_incr_order, 2) if marginal_contrib_per_incr_order else None,
        },
        "novelty": {
            "weekly": w_save.to_dict(orient="records"),
            "clustered_ols_interaction": {
                "coef_orders_per_user_per_week": round(inter_coef, 6),
                "se": round(inter_se, 6),
                "ci_low": round(inter_ci[0], 6),
                "ci_high": round(inter_ci[1], 6),
                "p_value": float(inter_p),
            },
            "wls_relative_lift_trend": {
                "slope_pct_pts_per_week": round(rel_slope, 4),
                "ci_low": round(rel_slope_ci[0], 4),
                "ci_high": round(rel_slope_ci[1], 4),
                "p_value": float(rel_slope_p),
            },
            "early_w9_w12_rel_lift_pct": round(float(early_lift), 2),
            "late_w13_w16_rel_lift_pct": round(float(late_lift), 2),
            "paired_abs_change_p_value": float(p_el_abs),
        },
        "city_heterogeneity": city_exp_rows,
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    pd.DataFrame(balance_rows).to_parquet(APP_DIR / "exp_balance.parquet", index=False)
    pd.DataFrame(metrics).to_parquet(APP_DIR / "exp_metrics.parquet", index=False)
    w_save.to_parquet(APP_DIR / "exp_novelty_weekly.parquet", index=False)
    pd.DataFrame(city_exp_rows).to_parquet(APP_DIR / "exp_city_het.parquet", index=False)
    compliance_df.to_parquet(APP_DIR / "exp_compliance.parquet", index=False)

    print("=== PHASE 3 EXPERIMENT ANALYSIS COMPLETE ===")
    print(f"SRM: control={n_c:,}, trt={n_t:,} ({srm['share_treatment_pct']:.2f}%), chi2={srm['chi2']}, p={srm['p_value']}")
    print(f"Max |SMD| across covariates: {max(abs(r['smd']) for r in balance_rows):.5f}")
    print("\nMetrics:")
    for m in metrics:
        lp = f"{m['lift_pct']:+.2f}%" if m["lift_pct"] is not None else "n/a"
        cflag = " [COND]" if m["conditional_on_ordering"] else ""
        print(f"  {m['metric']:<46}{cflag} ctrl={m['control']:.4f} trt={m['treatment']:.4f} diff={m['diff']:+.4f} [{m['ci_low']:+.4f}, {m['ci_high']:+.4f}] ({lp}) p={m['p_value']:.4g}")
    print(f"\nCUPED variance reduction (night orders): {vr_no:.2f}% (r={m_cuped_no['corr_pre_post']:.4f})")
    print(f"CUPED variance reduction (day orders):   {vr_do:.2f}%")
    print(f"\nMarginal contrib per incr night order: ₹{marginal_contrib_per_incr_order:,.2f}")
    print(f"Novelty OLS interaction (orders/user/wk): {inter_coef:+.6f} [{inter_ci[0]:+.6f}, {inter_ci[1]:+.6f}], p={inter_p:.4g}")
    print(f"Novelty WLS % lift slope (pp/wk):         {rel_slope:+.4f} [{rel_slope_ci[0]:+.4f}, {rel_slope_ci[1]:+.4f}], p={rel_slope_p:.4g}")
    print(f"Early (W9-12) vs Late (W13-16) lift:      {early_lift:+.2f}% -> {late_lift:+.2f}% (abs change p={p_el_abs:.4g})")
    print("\nWeekly lift:")
    print(w_save[["week_num", "control_orders_per_user", "treatment_orders_per_user", "rel_lift_pct", "rel_ci_low_pct", "rel_ci_high_pct", "p_value"]].to_string(index=False))
    print("\nCity heterogeneity:")
    print(pd.DataFrame(city_exp_rows).to_string(index=False))


if __name__ == "__main__":
    main()
