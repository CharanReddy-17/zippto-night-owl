"""Zippto Night Owl — Executive Decision Dashboard (Streamlit).

Reads exclusively small precomputed Parquet & JSON files from data/app/
so the app loads fast and deploys cleanly to Streamlit Community Cloud
with zero raw data required.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

APP_DIR = Path("data/app")

st.set_page_config(
    page_title="Zippto Night Owl — Decision Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Palette: colorblind-safe high-contrast blues / oranges / grays
COL_PRIMARY = "#0F4C81"
COL_ACCENT = "#D97706"
COL_NEG = "#B91C1C"
COL_POS = "#047857"
COL_MUTED = "#64748B"

st.markdown("""
<style>
.decision-box {
    background-color: #F0F5FA;
    border-left: 5px solid #0F4C81;
    padding: 1rem 1.25rem;
    border-radius: 6px;
    margin-bottom: 1rem;
}
.decision-box h2 {
    margin: 0 0 0.35rem 0;
    color: #0F4C81;
    font-size: 1.35rem;
}
.decision-box p {
    margin: 0;
    color: #1A202C;
    font-size: 1.0rem;
}
.warn-box {
    background-color: #FFFBEB;
    border-left: 4px solid #D97706;
    padding: 0.65rem 1rem;
    border-radius: 4px;
    font-size: 0.9rem;
    color: #1A202C;
    margin: 0.5rem 0;
}
.metric-card {
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 0.75rem 0.9rem;
}
</style>
""", unsafe_allow_html=True)


@st.cache_data
def load_data():
    cube = pd.read_parquet(APP_DIR / "orders_cube.parquet")
    sn_cal = pd.read_parquet(APP_DIR / "store_night_calendar.parquet")
    ue_wf = pd.read_parquet(APP_DIR / "ue_waterfall.parquet")
    ue_hb = pd.read_parquet(APP_DIR / "ue_hour_band.parquet")
    ue_hr = pd.read_parquet(APP_DIR / "ue_by_hour.parquet")
    ue_cp = pd.read_parquet(APP_DIR / "ue_city_period.parquet")
    ue_sn = pd.read_parquet(APP_DIR / "ue_store_night.parquet")
    city_ctrl = pd.read_parquet(APP_DIR / "city_ctrl_counterfactual.parquet")
    kfc = pd.read_parquet(APP_DIR / "kfc_store.parquet")
    city_hr = pd.read_parquet(APP_DIR / "city_hour.parquet")
    habit = pd.read_parquet(APP_DIR / "habit_test.parquet")
    exp_bal = pd.read_parquet(APP_DIR / "exp_balance.parquet")
    exp_met = pd.read_parquet(APP_DIR / "exp_metrics.parquet")
    exp_nov = pd.read_parquet(APP_DIR / "exp_novelty_weekly.parquet")
    exp_city = pd.read_parquet(APP_DIR / "exp_city_het.parquet")
    exp_comp = pd.read_parquet(APP_DIR / "exp_compliance.parquet")
    city_rep = pd.read_parquet(APP_DIR / "city_repeat.parquet")

    answers = json.loads((APP_DIR / "answers_duckdb.json").read_text(encoding="utf-8"))
    exp_res = json.loads((APP_DIR / "experiment_results.json").read_text(encoding="utf-8"))
    ue_json = json.loads((APP_DIR / "unit_economics.json").read_text(encoding="utf-8"))
    dq = json.loads((APP_DIR / "dq_summary.json").read_text(encoding="utf-8"))
    sim_base = json.loads((APP_DIR / "sim_baseline.json").read_text(encoding="utf-8"))
    diff_sum = json.loads((APP_DIR / "differentiators_summary.json").read_text(encoding="utf-8"))

    return {
        "cube": cube, "sn_cal": sn_cal, "ue_wf": ue_wf, "ue_hb": ue_hb,
        "ue_hr": ue_hr, "ue_cp": ue_cp, "ue_sn": ue_sn, "city_ctrl": city_ctrl,
        "kfc": kfc, "city_hr": city_hr, "habit": habit, "exp_bal": exp_bal,
        "exp_met": exp_met, "exp_nov": exp_nov, "exp_city": exp_city,
        "exp_comp": exp_comp, "city_rep": city_rep, "answers": answers,
        "exp_res": exp_res, "ue_json": ue_json, "dq": dq,
        "sim_base": sim_base, "diff_sum": diff_sum,
    }


def fmt_inr(v, decimals=0):
    sign = "-" if v < 0 else ""
    if decimals == 0:
        return f"{sign}₹{abs(v):,.0f}"
    return f"{sign}₹{abs(v):,.{decimals}f}"


def main():
    d = load_data()
    cube = d["cube"]
    answers = d["answers"]
    exp_res = d["exp_res"]
    diff_sum = d["diff_sum"]
    dq = d["dq"]
    sim_base = d["sim_base"]

    # Sidebar filters
    st.sidebar.title("🦉 Zippto Night Owl")
    st.sidebar.caption("AccioJob India AI Open · Round 2")
    st.sidebar.markdown("---")
    st.sidebar.subheader("Global Filters")

    period_opt = st.sidebar.radio(
        "Time Period",
        ["Since Launch (W9–W16)", "All 16 Weeks (W1–W16)", "Pre-Launch (W1–W8)"],
        index=0,
    )
    all_cities = sorted(cube["city"].unique().tolist())
    sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)

    hb_order = ["Night (00-04)", "Morning (04-10)", "Midday (10-16)", "Evening (16-22)", "Late Evening (22-24)"]
    sel_hb = st.sidebar.multiselect("Hour Band (IST)", hb_order, default=hb_order)

    if period_opt == "Since Launch (W9–W16)":
        avail_weeks = list(range(9, 17))
    elif period_opt == "Pre-Launch (W1–W8)":
        avail_weeks = list(range(1, 9))
    else:
        avail_weeks = list(range(1, 17))
    sel_weeks = st.sidebar.multiselect("Week #", avail_weeks, default=avail_weeks)

    all_groups = ["control", "free_delivery"]
    sel_groups = st.sidebar.multiselect("Experiment Group", all_groups, default=all_groups)

    st.sidebar.markdown("---")
    st.sidebar.caption(
        "Night = 00:00–03:59 IST · Launch = 28 Sep 2026 · "
        "Data: 316,981 clean delivered orders (16 weeks). "
        "Stores closed 04:00–05:59 IST."
    )

    # Apply filters to cube
    f = cube[
        cube["city"].isin(sel_cities)
        & cube["hour_band"].isin(sel_hb)
        & cube["week_num"].isin(sel_weeks)
        & cube["experiment_group"].isin(sel_groups)
    ].copy()

    # Check if filters narrow night store-cost allocation in a way that isn't causally separable
    partial_exp = set(sel_groups) != set(all_groups)
    partial_night_hours = "Night (00-04)" in sel_hb and len(sel_hb) == 1
    full_post_default = (
        period_opt == "Since Launch (W9–W16)"
        and set(sel_cities) == set(all_cities)
        and set(sel_hb) == set(hb_order)
        and set(sel_weeks) == set(range(9, 17))
        and not partial_exp
    )

    # Header & Executive Decision Banner (FIRST SCREEN)
    st.title("Zippto Night Owl — Does Night Delivery Build a Habit or Burn Cash?")

    q6 = {r["period"]: r for r in answers["Q6"]}
    tot_c_pre = next(r for r in exp_res["metrics"] if r["metric"] == "Total contrib/user (before store cost)")
    nov_ols = exp_res["novelty"]["clustered_ols_interaction"]
    nov_w = exp_res["novelty"]["weekly"]
    beng_ctrl = d["city_ctrl"][d["city_ctrl"]["city"] == "Bengaluru"].iloc[0]
    oos = diff_sum["kfc_oos_summary"]

    st.markdown(f"""
    <div class="decision-box">
      <h2>DECISION: End free night delivery, close Hyderabad & Gurugram nights, and run a 4-week paid-delivery (₹25+) pilot in Bengaluru & Mumbai.</h2>
      <p>
        Night delivery (00:00–04:00 IST) is <strong>not margin-positive overall</strong> ({fmt_inr(q6['night']['margin_per_order'], 2)}/order),
        and free delivery was a <strong>novelty subsidy that destroyed contribution</strong> ({fmt_inr(tot_c_pre['diff'], 2)}/user, p={tot_c_pre['p_value']:.3f})
        without lifting day orders (p=0.275). Yet Bengaluru at full ₹25 fee is profitable ({fmt_inr(beng_ctrl['est_contrib_per_sn_at_25'])}/store-night).
      </p>
    </div>
    """, unsafe_allow_html=True)

    # 4 Headline Decision Numbers
    hc1, hc2, hc3, hc4 = st.columns(4)
    hc1.metric(
        "Night Margin / Order (Since Launch)",
        fmt_inr(q6["night"]["margin_per_order"], 2),
        f"vs Day +{fmt_inr(q6['day']['margin_per_order'], 2)}/order",
        delta_color="normal",
    )
    hc2.metric(
        "Free Delivery: Total Contrib / User",
        f"{fmt_inr(tot_c_pre['diff'], 2)}",
        f"95% CI [{fmt_inr(tot_c_pre['ci_low'], 2)}, {fmt_inr(tot_c_pre['ci_high'], 2)}]",
        delta_color="normal",
    )
    hc3.metric(
        "Novelty Decay (W9 → W16 Lift)",
        f"{nov_w[0]['rel_lift_pct']:+.2f}% → {nov_w[-1]['rel_lift_pct']:+.2f}%",
        f"OLS slope p = {nov_ols['p_value']:.1e} (decays)",
        delta_color="off",
    )
    hc4.metric(
        "OOS W13–16 Net (Paid ₹25, KEEP 4)",
        fmt_inr(oos["ctrl25_keep_only_w13_16_net"]),
        f"vs {fmt_inr(oos['ctrl25_all_stores_w13_16_net'])} (all 16 stores)",
        delta_color="normal",
    )

    tabs = st.tabs([
        "1. Overview & Drill-Down",
        "2. Unit Economics (M2)",
        "3. Experiment & Habit (M4)",
        "4. Keep/Fix/Close & Simulator",
        "5. Data Quality (M1)",
        "6. The 12 Answers (M3)",
    ])

    # =========================================================================
    # TAB 1: Overview & Drill-Down
    # =========================================================================
    with tabs[0]:
        st.subheader("Filtered Performance Snapshot")
        if f.empty:
            st.warning("No orders match the current filter selection. Please select at least one option in each sidebar filter.")
        else:
            tot_orders = int(f["orders"].sum())
            tot_gmv = float(f["gmv"].sum())
            aov = tot_gmv / tot_orders if tot_orders else 0.0
            on_time_pct = 100.0 * float(f["on_time_orders"].sum()) / tot_orders if tot_orders else 0.0
            tot_margin = float(f["contribution_margin"].sum())
            tot_cbs = float(f["contribution_before_store"].sum())
            margin_po = tot_margin / tot_orders if tot_orders else 0.0
            cbs_po = tot_cbs / tot_orders if tot_orders else 0.0

            # Honest repeat rate handling
            city_rep_sel = d["city_rep"][d["city_rep"]["city"].isin(sel_cities)]
            if full_post_default:
                rep_label = "Night Repeat Rate (≥2)"
                rep_val = f"{answers['Q8'][0]['night_repeat_rate_pct']:.2f}%"
                rep_help = f"{int(answers['Q8'][0]['repeat_customers']):,} / {int(answers['Q8'][0]['night_customers']):,} night customers since launch"
            elif period_opt == "Since Launch (W9–W16)" and set(sel_weeks) == set(range(9, 17)) and not partial_exp and set(sel_hb) == set(hb_order):
                nc = int(city_rep_sel["night_customers"].sum())
                nr = int(city_rep_sel["night_repeat_customers"].sum())
                rep_label = "Night Repeat Rate (≥2)"
                rep_val = f"{100.0 * nr / nc:.2f}%" if nc else "N/A"
                rep_help = f"Exact city-level night repeat rate ({nr:,} / {nc:,})"
            else:
                rep_label = "Night Repeat Rate"
                rep_val = "See note"
                rep_help = "Exact customer repeat rate cannot be deduplicated across arbitrary week/hour/group cube slices; unfiltered post-launch night repeat is 85.72%."

            k1, k2, k3, k4, k5, k6 = st.columns(6)
            k1.metric("Orders", f"{tot_orders:,}")
            k2.metric("Gross GMV", f"₹{tot_gmv / 1e6:,.2f}M")
            k3.metric("AOV (GMV)", fmt_inr(aov, 2))
            k4.metric("Margin / Order", fmt_inr(margin_po, 2), f"Before store: {fmt_inr(cbs_po, 2)}", delta_color="off")
            k5.metric("On-Time %", f"{on_time_pct:.2f}%")
            k6.metric(rep_label, rep_val, help=rep_help)

            if partial_exp or (len(sel_hb) < len(hb_order) and "Night (00-04)" in sel_hb):
                st.markdown(
                    '<div class="warn-box">⚠️ <strong>Store-cost allocation caveat:</strong> '
                    'Fixed night store cost (₹2,300/store-night) is shared across all delivered night orders of that store-night. '
                    'Under an <strong>experiment-group</strong> filter, store cost shown is a <em>pro-rata per-order allocation</em> — '
                    'it does not imply fixed store cost drops if one group disappears. Use <strong>Before store</strong> margin for causal comparisons.</div>',
                    unsafe_allow_html=True,
                )

            st.markdown("---")
            st.subheader("Drill-Down: City → Store → Hour → Order Cells")
            dc1, dc2, dc3 = st.columns(3)
            avail_c_dd = sorted(f["city"].unique().tolist())
            dd_city = dc1.selectbox("1. City", ["All Filtered Cities"] + avail_c_dd, index=0)
            f_dd = f if dd_city == "All Filtered Cities" else f[f["city"] == dd_city]

            avail_s_dd = sorted(f_dd["store_id"].unique().tolist())
            dd_store = dc2.selectbox("2. Store", ["All Stores in Selection"] + avail_s_dd, index=0)
            f_dd2 = f_dd if dd_store == "All Stores in Selection" else f_dd[f_dd["store_id"] == dd_store]

            avail_h_dd = sorted(f_dd2["hour_ist"].unique().tolist())
            dd_hour = dc3.selectbox("3. Hour (IST)", ["All Hours in Selection"] + [int(h) for h in avail_h_dd], index=0)
            f_dd3 = f_dd2 if dd_hour == "All Hours in Selection" else f_dd2[f_dd2["hour_ist"] == dd_hour]

            # Dynamic chart level based on drill-down depth
            if dd_city == "All Filtered Cities":
                grp_col, title = "city", "Margin per Order & Orders by City"
            elif dd_store == "All Stores in Selection":
                grp_col, title = "store_id", f"Stores in {dd_city}"
            elif dd_hour == "All Hours in Selection":
                grp_col, title = "hour_ist", f"Hourly Profile — {dd_store}"
            else:
                grp_col, title = "week_num", f"Weekly Trend — {dd_store} at Hour {dd_hour:02d}:00 IST"

            agg_dd = f_dd3.groupby(grp_col, as_index=False).agg(
                orders=("orders", "sum"),
                gmv=("gmv", "sum"),
                contrib_before_store=("contribution_before_store", "sum"),
                store_cost_alloc=("allocated_night_store_cost", "sum"),
                contrib_margin=("contribution_margin", "sum"),
                on_time_orders=("on_time_orders", "sum"),
            )
            agg_dd["margin_per_order"] = agg_dd["contrib_margin"] / agg_dd["orders"]
            agg_dd["on_time_pct"] = 100.0 * agg_dd["on_time_orders"] / agg_dd["orders"]
            agg_dd["label"] = np.where(agg_dd["margin_per_order"] >= 0, "Positive (+)", "Negative (−)")

            cl, cr = st.columns([1.3, 1.0])
            with cl:
                fig_dd = px.bar(
                    agg_dd,
                    x=grp_col,
                    y="margin_per_order",
                    color="label",
                    color_discrete_map={"Positive (+)": COL_POS, "Negative (−)": COL_NEG},
                    text=agg_dd["margin_per_order"].map(lambda x: f"₹{x:,.1f}"),
                    title=title,
                    labels={grp_col: grp_col.replace("_", " ").title(), "margin_per_order": "Margin / Order (₹)", "label": "Sign"},
                )
                fig_dd.add_hline(y=0, line_dash="dash", line_color="#334155")
                fig_dd.update_traces(textposition="outside")
                fig_dd.update_layout(height=360, xaxis_type="category" if grp_col != "week_num" else "linear")
                st.plotly_chart(fig_dd, width="stretch")
            with cr:
                fig_ord = px.bar(
                    agg_dd,
                    x=grp_col,
                    y="orders",
                    title="Order Volume",
                    color_discrete_sequence=[COL_PRIMARY],
                    labels={grp_col: grp_col.replace("_", " ").title(), "orders": "Delivered Orders"},
                )
                fig_ord.update_layout(height=360, xaxis_type="category" if grp_col != "week_num" else "linear")
                st.plotly_chart(fig_ord, width="stretch")

            st.caption("Underlying aggregated order cells (top 100 rows matching drill-down):")
            st.dataframe(
                f_dd3[["city", "store_id", "week_num", "hour_ist", "experiment_group", "orders", "gmv", "contribution_before_store", "allocated_night_store_cost", "contribution_margin"]]
                .sort_values(["week_num", "hour_ist", "store_id"])
                .head(100),
                width="stretch",
                hide_index=True,
            )

    # =========================================================================
    # TAB 2: Unit Economics (M2)
    # =========================================================================
    with tabs[1]:
        st.subheader("Night vs Day Unit Economics (Since Launch, 28 Sep – 22 Nov 2026)")
        st.markdown(
            "**Plain answer: No — night delivery is NOT margin-positive overall.** "
            f"Night orders lose **{fmt_inr(q6['night']['margin_per_order'], 2)}/order** "
            f"({fmt_inr(q6['night']['total_contribution'])} total across {int(q6['night']['orders']):,} orders after ₹2,060,800 fixed night store cost), "
            f"versus **+{fmt_inr(q6['day']['margin_per_order'], 2)}/order** during the day."
        )

        wf_rows = {r["period"]: r for r in d["ue_json"]["waterfall"]}
        nw = wf_rows["night"]
        dw = wf_rows["day"]
        no = nw["orders"]

        # Clean waterfall: additive revenue components -> total Net Revenue -> costs -> final margin
        fig_wf = go.Figure(go.Waterfall(
            orientation="v",
            measure=["relative", "relative", "total", "relative", "relative", "relative", "total"],
            x=["22% × (GMV−Disc)", "+ Delivery Fee", "= Net Revenue", "− Rider Cost", "− Packaging", "− Night Store Cost", "= Margin / Order"],
            y=[
                round(0.22 * (nw["gmv"] - nw["discount"]) / no, 2),
                round(nw["delivery_fee"] / no, 2),
                0,
                round(-nw["rider_cost"] / no, 2),
                round(-nw["packaging_cost"] / no, 2),
                round(-nw["night_store_cost"] / no, 2),
                0,
            ],
            text=[
                f"+₹{0.22*(nw['gmv']-nw['discount'])/no:.2f}",
                f"+₹{nw['delivery_fee']/no:.2f}",
                f"₹{nw['net_revenue']/no:.2f}",
                f"−₹{nw['rider_cost']/no:.2f}",
                f"−₹{nw['packaging_cost']/no:.2f}",
                f"−₹{nw['night_store_cost']/no:.2f}",
                f"₹{nw['margin_per_order']:.2f}",
            ],
            textposition="outside",
            increasing={"marker": {"color": COL_POS}},
            decreasing={"marker": {"color": COL_NEG}},
            totals={"marker": {"color": COL_PRIMARY}},
            connector={"line": {"color": "#94A3B8"}},
        ))
        fig_wf.update_layout(title="Per-Order Economics Waterfall — Night (00:00–04:00 IST)", yaxis_title="₹ per Delivered Night Order", height=400)
        st.plotly_chart(fig_wf, width="stretch")

        c1, c2 = st.columns(2)
        with c1:
            ue_hb = d["ue_hb"].copy()
            ue_hb["sign"] = np.where(ue_hb["margin_per_order"] >= 0, "Profitable (+)", "Loss (−)")
            fig_hb = px.bar(
                ue_hb,
                x="hour_band",
                y="margin_per_order",
                color="sign",
                color_discrete_map={"Profitable (+)": COL_POS, "Loss (−)": COL_NEG},
                text=ue_hb["margin_per_order"].map(lambda v: f"₹{v:.2f}"),
                title="Contribution Margin per Order by Hour Band (Since Launch)",
                labels={"hour_band": "Hour Band (IST)", "margin_per_order": "Margin / Order (₹)", "sign": "Status"},
            )
            fig_hb.add_hline(y=0, line_dash="dash", line_color="#334155")
            fig_hb.update_traces(textposition="outside")
            fig_hb.update_layout(height=360)
            st.plotly_chart(fig_hb, width="stretch")
        with c2:
            ue_cp = d["ue_cp"].copy()
            ue_cp_n = ue_cp[ue_cp["period"] == "night"].sort_values("margin_per_order")
            fig_city = px.bar(
                ue_cp_n,
                x="city",
                y="margin_per_order",
                text=ue_cp_n["margin_per_order"].map(lambda v: f"₹{v:.2f}"),
                color_discrete_sequence=[COL_NEG],
                title="Night Margin per Order by City (Blended, incl. Free Delivery)",
                labels={"city": "City", "margin_per_order": "Margin / Night Order (₹)"},
            )
            fig_city.add_hline(y=0, line_dash="dash", line_color="#334155")
            fig_city.update_traces(textposition="outside")
            fig_city.update_layout(height=360)
            st.plotly_chart(fig_city, width="stretch")

        st.markdown("#### Hourly Margin Profile (00–23 IST, Since Launch)")
        fig_hr = go.Figure()
        ue_hr = d["ue_hr"]
        fig_hr.add_trace(go.Bar(x=ue_hr["hour_ist"], y=ue_hr["orders"], name="Delivered Orders", marker_color="#CBD5E1", yaxis="y1"))
        fig_hr.add_trace(go.Scatter(x=ue_hr["hour_ist"], y=ue_hr["margin_per_order"], name="Margin / Order (₹)", mode="lines+markers", line={"color": COL_PRIMARY, "width": 3}, yaxis="y2"))
        fig_hr.add_vrect(x0=-0.5, x1=3.5, fillcolor="#FEE2E2", opacity=0.35, line_width=0, annotation_text="Night (00–04)", annotation_position="top left")
        fig_hr.add_vrect(x0=3.5, x1=5.5, fillcolor="#E2E8F0", opacity=0.5, line_width=0, annotation_text="Closed", annotation_position="top left")
        fig_hr.update_layout(
            title="Hourly Orders vs Margin per Order (IST)",
            xaxis=dict(title="Hour of Day (IST)", dtick=1),
            yaxis=dict(title="Orders"),
            yaxis2=dict(title="Margin / Order (₹)", overlaying="y", side="right", zeroline=True),
            height=360,
            legend=dict(orientation="h", y=1.12),
        )
        st.plotly_chart(fig_hr, width="stretch")

        st.markdown("#### Refund Accounting Sensitivity (Full Table)")
        sens_df = pd.DataFrame([
            {"Formula": "Primary (cost_sheet.json exact): 0.22×(GMV−disc)+fee", "Night ₹/order": nw["margin_per_order"], "Day ₹/order": dw["margin_per_order"], "Verdict": "Night NEGATIVE"},
            {"Formula": "Alt A: 0.22×(GMV−disc−refund)+fee", "Night ₹/order": nw["margin_per_order_sens_gm_after_refund"], "Day ₹/order": dw["margin_per_order_sens_gm_after_refund"], "Verdict": "Night NEGATIVE"},
            {"Formula": "Alt B: Primary minus full refund amount", "Night ₹/order": nw["margin_per_order_sens_full_refund"], "Day ₹/order": dw["margin_per_order_sens_full_refund"], "Verdict": "Night NEGATIVE"},
        ])
        st.dataframe(sens_df, width="stretch", hide_index=True)

    # =========================================================================
    # TAB 3: Experiment & Habit Test (M4)
    # =========================================================================
    with tabs[2]:
        st.subheader("Free Night Delivery Experiment (n = 42,000 Assigned Users)")
        srm = exp_res["srm"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("SRM Check (50/50)", f"p = {srm['p_value']:.3f}", f"{srm['n_treatment']:,} vs {srm['n_control']:,} [PASS]")
        m2.metric("Max |SMD| (Balance)", f"{max(abs(r['smd']) for r in d['exp_bal'].to_dict('records')):.4f}", "All < 0.05 threshold")
        m3.metric("Fee Contamination", "0 orders", "100% clean assignment")
        m4.metric("Marginal Cost / Incr. Order", fmt_inr(exp_res["marginal_economics"]["marginal_contrib_per_incremental_night_order"], 2), "Free delivery burns cash")

        # Weekly Novelty Chart
        st.markdown("#### Novelty Effect: Weekly Lift in Night Orders / User (W9–W16)")
        nov_df = d["exp_nov"].copy()
        fig_nov = go.Figure()
        fig_nov.add_trace(go.Scatter(
            x=nov_df["week_num"],
            y=nov_df["rel_lift_pct"],
            error_y=dict(
                type="data",
                symmetric=False,
                array=nov_df["rel_ci_high_pct"] - nov_df["rel_lift_pct"],
                arrayminus=nov_df["rel_lift_pct"] - nov_df["rel_ci_low_pct"],
            ),
            mode="lines+markers",
            name="Relative % Lift (95% CI)",
            line={"color": COL_PRIMARY, "width": 3},
            marker={"size": 9},
        ))
        fig_nov.add_hline(y=0, line_dash="dash", line_color=COL_NEG, annotation_text="0% lift (no effect)")
        fig_nov.update_layout(
            title=f"Weekly Free-Delivery Lift Decays to Zero (Clustered OLS trend: {nov_ols['coef_orders_per_user_per_week']:+.5f} ord/user/wk, p = {nov_ols['p_value']:.2e})",
            xaxis=dict(title="Week Number (Launch = Week 9)", dtick=1),
            yaxis_title="Relative Lift vs Control (%)",
            height=380,
        )
        st.plotly_chart(fig_nov, width="stretch")

        # Forest plot of key causal metrics
        st.markdown("#### Treatment Effects & 95% Confidence Intervals (All Assigned Users + Conditional Ratios)")
        em = d["exp_met"].copy()
        em["label"] = em.apply(lambda r: ("[COND] " if r["conditional_on_ordering"] else "") + r["metric"], axis=1)
        em_show = em[["label", "control", "treatment", "diff", "ci_low", "ci_high", "lift_pct", "p_value", "method"]].copy()
        st.dataframe(em_show, width="stretch", hide_index=True)

        st.markdown("---")
        st.subheader("Habit Test: Causal RCT vs Naive Observational Comparison")
        hm = diff_sum["habit_meta"]
        st.markdown(
            "Growth asks whether night delivery builds a **daytime habit**. "
            "Comparing *night users* against *day-only active users* makes night users look **+₹107.54/user** more valuable in total contribution — "
            "purely because they placed night orders *in addition to* baseline day orders (`corr(night, day) = 0.0007`). "
            "The **randomized experiment** settles the causal question: free night delivery produced **no significant day-order lift** "
            "(+0.0326 ord/user, p=0.275; CUPED p=0.112) and **destroyed total contribution** (−₹7.47/user before store cost, p=0.020)."
        )
        st.dataframe(d["habit"], width="stretch", hide_index=True)

        ec1, ec2 = st.columns(2)
        with ec1:
            st.markdown("#### Pre-Launch Covariate Balance")
            st.dataframe(d["exp_bal"], width="stretch", hide_index=True)
        with ec2:
            st.markdown("#### City-Level Experiment Heterogeneity")
            st.dataframe(d["exp_city"], width="stretch", hide_index=True)

        with st.expander("What Could Make This Experiment Result Wrong? (Threats to Validity)"):
            st.markdown("""
            - **Tenure imbalance (minor):** Account tenure at launch differed by 3.0 days (256.6 vs 253.6 days, SMD = −0.0256, p = 0.0088). Magnitude is tiny (<1.2%) and below `|SMD| = 0.05`; all other 9 covariates (including pre-launch orders, GMV, contribution, and city mix) have `p ≥ 0.14`.
            - **SUTVA / shared capacity:** Treatment and control users share the same 16 stores and 240 riders. Surge in treatment demand didn't degrade night on-time % (80.36% vs 80.26%, p=0.82), suggesting little congestion spillover.
            - **8-week horizon:** Long-run habit formation beyond 8 weeks is unobserved, though the *decay* from +36.6% (W9) to −0.03% (W16) argues against delayed habit growth.
            - **Fixed store cost assumption:** Comparing post-store-cost contribution per user allocates fixed ₹2,300/store-night pro-rata; **before-store contribution (−₹12.48 night, −₹7.47 total)** is the clean marginal causal metric.
            - **Compliance & contamination:** Verified **0** violations (all control night orders paid ₹25, all treatment night orders paid ₹0, all day orders paid ₹15).
            - **Conditional metrics:** AOV and margin/order condition on ordering and are labeled `[COND]`; they are estimated via 2,000-resample user-level cluster bootstraps.
            """)

    # =========================================================================
    # TAB 4: Keep/Fix/Close & Simulator (Original Differentiators)
    # =========================================================================
    with tabs[3]:
        st.subheader("Keep / Fix / Close Map — Trained on W9–W12, Tested Out-of-Sample on W13–W16")
        st.markdown(
            "Because half of users received free delivery, raw blended margins understate steady-state **paid-₹25** performance by ~₹13/order. "
            "Scaling the **control arm (₹25 fee)** to 100% of users isolates true demand & profitability without promo distortion."
        )

        cc = d["city_ctrl"].copy()
        cc["status"] = np.where(cc["est_contrib_per_sn_at_25"] >= 0, "PROFITABLE (+)", "LOSS (−)")
        fig_cc = px.bar(
            cc,
            x="city",
            y="est_contrib_per_sn_at_25",
            color="status",
            color_discrete_map={"PROFITABLE (+)": COL_POS, "LOSS (−)": COL_NEG},
            text=cc["est_contrib_per_sn_at_25"].map(lambda v: f"₹{v:,.0f}"),
            title="Estimated Contribution per Store-Night at Full ₹25 Fee (Control Scaled to 100% Users)",
            labels={"city": "City", "est_contrib_per_sn_at_25": "₹ / Store-Night"},
        )
        fig_cc.add_hline(y=0, line_dash="dash", line_color="#334155")
        fig_cc.update_traces(textposition="outside")
        fig_cc.update_layout(height=360)
        st.plotly_chart(fig_cc, width="stretch")

        sc1, sc2, sc3 = st.columns(3)
        sc1.metric("OOS W13–16: All 16 Stores (₹25)", fmt_inr(oos["ctrl25_all_stores_w13_16_net"]))
        sc2.metric("OOS W13–16: Keep 4 Only (₹25)", fmt_inr(oos["ctrl25_keep_only_w13_16_net"]), f"Swing: +{fmt_inr(oos['ctrl25_keep_only_w13_16_net'] - oos['ctrl25_all_stores_w13_16_net'])}")
        sc3.metric("OOS Sign Accuracy (Paid ₹25)", oos["ctrl25_sign_accuracy"], "Mumbai hovers near ₹0")

        kfc = d["kfc"][["store_id", "city", "train_opn_25", "train_be_opn_25", "train_contrib_sn_25", "policy_ctrl_25", "test_opn_25", "test_contrib_sn_25"]].copy()
        kfc.columns = ["Store", "City", "Train Ord/Night (₹25)", "Break-Even Ord/Night", "Train ₹/SN (₹25)", "Policy (W9–12)", "Test Ord/Night (W13–16)", "Test ₹/SN (W13–16)"]
        st.dataframe(kfc, width="stretch", hide_index=True)

        st.markdown("#### City × Hour Heatmap (00:00–04:00 IST, Paid ₹25 Fee, Pro-Rata ₹575/Store-Hour)")
        ch = d["city_hr"]
        piv = ch.pivot(index="city", columns="hour_ist", values="net_per_store_hour_ctrl25")
        piv.columns = [f"{int(h):02d}:00–{int(h)+1:02d}:00" for h in piv.columns]
        fig_hm = px.imshow(
            piv,
            text_auto=".0f",
            color_continuous_scale="RdYlGn",
            color_continuous_midpoint=0,
            aspect="auto",
            title="₹ Contribution / Store-Hour (Positive = Profitable if Fixed Cost Scales Hourly)",
        )
        fig_hm.update_layout(height=300)
        st.plotly_chart(fig_hm, width="stretch")
        st.markdown(
            '<div class="warn-box">⚠️ <strong>Shift-cost caveat:</strong> Trimming 02:00–04:00 IST only saves the pro-rata ₹575/store-hour '
            'if Zippto can schedule half-shifts or cut fixed store cost. While a store is already open, marginal orders still generate ~+₹62 contribution before fixed cost.</div>',
            unsafe_allow_html=True,
        )

        st.markdown("---")
        st.subheader("Interactive Scenario Simulator")
        st.markdown(
            '<div class="warn-box"><strong>Assumption-based sensitivity tool — NOT a forecast of customer behavior.</strong> '
            'Changing delivery fee or AOV holds other parameters fixed unless you manually adjust Demand Multiplier.</div>',
            unsafe_allow_html=True,
        )
        mode = st.radio("Starting Baseline", ["Paid ₹25 Control (Recommended Reference)", "Blended Observed (Mix of ₹0 & ₹25)"], horizontal=True)
        if mode.startswith("Paid"):
            b_opn = sim_base["paid25_est_opn"]
            b_gmv = sim_base["paid25_avg_gmv"]
            b_disc = sim_base["paid25_avg_discount"]
            b_fee = 25.0
            b_rider = sim_base["paid25_avg_rider_cost"]
            b_pkg = sim_base["paid25_avg_packaging"]
            b_sc = sim_base["night_store_cost"]
        else:
            b_opn = sim_base["orders_per_store_night"]
            b_gmv = sim_base["avg_gmv"]
            b_disc = sim_base["avg_discount"]
            b_fee = sim_base["avg_fee"]
            b_rider = sim_base["avg_rider_cost"]
            b_pkg = sim_base["avg_packaging"]
            b_sc = sim_base["night_store_cost"]

        sl1, sl2, sl3, sl4 = st.columns(4)
        sim_fee = sl1.slider("Delivery Fee (₹)", 0.0, 50.0, float(round(b_fee, 1)), 1.0)
        sim_rider = sl2.slider("Rider Cost / Order (₹)", 30.0, 80.0, float(round(b_rider, 1)), 1.0)
        sim_sc = sl3.slider("Night Store Cost / Store-Night (₹)", 0.0, 4000.0, float(b_sc), 100.0)
        sim_dem = sl4.slider("Demand Multiplier (×)", 0.5, 2.5, 1.0, 0.05)

        sim_opn = b_opn * sim_dem
        sim_cbs = 0.22 * (b_gmv - b_disc) + sim_fee - sim_rider - b_pkg
        sim_sn_net = sim_cbs * sim_opn - sim_sc
        sim_mpo = sim_sn_net / sim_opn if sim_opn > 0 else 0.0
        sim_8wk = sim_sn_net * sim_base["store_nights_8wk"]
        sim_be = (sim_sc / sim_cbs) if sim_cbs > 0 else float("inf")

        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Simulated Margin / Order", fmt_inr(sim_mpo, 2), "PROFITABLE" if sim_mpo >= 0 else "LOSS")
        r2.metric("Contrib / Store-Night", fmt_inr(sim_sn_net, 0))
        r3.metric("8-Week Network Contrib (16 stores)", fmt_inr(sim_8wk, 0))
        r4.metric("Break-Even Orders / Store-Night", f"{sim_be:.1f}" if np.isfinite(sim_be) else "Impossible (CBS ≤ 0)", f"Simulated: {sim_opn:.1f}")

        st.markdown("#### What Would Change the Decision? (Break-Even Thresholds)")
        tb = diff_sum["thresholds"]["blended_current"]
        tp = diff_sum["thresholds"]["paid_25_no_promo"]
        th_df = pd.DataFrame([
            {"Lever (holding others constant)": "Orders / store-night", "Blended Current": f"{tb['orders_per_store_night']} → {tb['breakeven_orders_per_store_night']} (+{tb['opn_lift_needed_pct']}%)", "Paid ₹25 Baseline": f"{tp['est_orders_per_store_night_100pct']} → {tp['breakeven_orders_per_store_night']} (+{tp['opn_gap_pct']}%)"},
            {"Lever (holding others constant)": "Delivery fee (₹/order)", "Blended Current": f"₹{tb['current_avg_fee']:.2f} → ₹{tb['breakeven_fee_inr']:.2f}", "Paid ₹25 Baseline": f"₹25.00 → ₹{tp['breakeven_fee_inr']:.2f}"},
            {"Lever (holding others constant)": "Rider cost (₹/order)", "Blended Current": f"₹{tb['current_rider_cost']:.2f} → ₹{tb['breakeven_rider_cost_inr']:.2f}", "Paid ₹25 Baseline": f"₹58.00 → ₹{tp['breakeven_rider_cost_inr']:.2f}"},
            {"Lever (holding others constant)": "Night store cost (₹/store-night)", "Blended Current": f"₹{tb['current_store_cost_per_night']:,.0f} → ₹{tb['breakeven_store_cost_per_night_inr']:,.0f}", "Paid ₹25 Baseline": f"₹2,300 → ₹{tp['breakeven_store_cost_per_night_inr']:,.0f}"},
        ])
        st.dataframe(th_df, width="stretch", hide_index=True)

        st.markdown("#### 4-Week Pilot & Numeric Kill Rules")
        st.info(diff_sum["pilot"]["scope"])
        for rule in diff_sum["pilot"]["kill_rules"]:
            st.markdown(f"- {rule}")

    # =========================================================================
    # TAB 5: Data Quality (M1)
    # =========================================================================
    with tabs[4]:
        st.subheader("Data Quality Audit & Reconciliation (M1)")
        wf_dq = pd.DataFrame(dq["waterfall"])
        st.dataframe(wf_dq, width="stretch", hide_index=True)

        qc1, qc2, qc3 = st.columns(3)
        qc1.metric("Raw UTC Rows (Q11)", f"{dq['utc_raw_rows']:,}", "100% legacy_pos (ending 'Z')")
        qc2.metric("Duplicates Removed (Q10)", f"{dq['dups_removed']:,}", f"{dq['exact_dups']:,} exact + {dq['near_dups']:,} cross-src")
        qc3.metric("Clean Delivered Orders (Q1)", f"{dq['clean_delivered']:,}", "Exact waterfall reconciled")

        st.markdown("#### UTC → IST Timestamp Alignment Proof (Non-Refund Rows)")
        ha = pd.DataFrame(dq["hour_alignment"])
        hc_l, hc_r = st.columns(2)
        with hc_l:
            fig_raw = go.Figure()
            fig_raw.add_trace(go.Bar(x=ha["hour"], y=ha["app_raw"], name="app (IST)", marker_color=COL_PRIMARY))
            fig_raw.add_trace(go.Bar(x=ha["hour"], y=ha["pos_raw"], name="legacy_pos (RAW UTC)", marker_color=COL_ACCENT))
            fig_raw.update_layout(title="BEFORE Conversion (Misaligned by 5h 30m)", barmode="group", xaxis=dict(title="Raw Hour", dtick=2), yaxis_title="Rows", height=320)
            st.plotly_chart(fig_raw, width="stretch")
        with hc_r:
            fig_ist = go.Figure()
            fig_ist.add_trace(go.Bar(x=ha["hour"], y=ha["app_ist"], name="app (IST)", marker_color=COL_PRIMARY))
            fig_ist.add_trace(go.Bar(x=ha["hour"], y=ha["pos_ist"], name="legacy_pos (+05:30 IST)", marker_color=COL_POS))
            fig_ist.update_layout(title="AFTER Conversion (0 Rows at Closed Hours 04–05 IST)", barmode="group", xaxis=dict(title="IST Hour", dtick=2), yaxis_title="Rows", height=320)
            st.plotly_chart(fig_ist, width="stretch")

        st.markdown("""
        **Additional traps caught & resolved:**
        - **Exact +6.0 hour refund lag:** Treating refund rows by their own timestamp misclassifies 2,946 day refunds as night, 1,357 night refunds as day, 33 pre-launch as post-launch, and 36 Nov 22 refunds into a fake Week 17 (Nov 23). Fixed by aggregating refunds onto original `order_id`.
        - **13 city spelling variants:** Mapped via `lower(trim(city))` + alias table (`bangalore`/`blr`, `bombay`, `gurgaon`, `hyd`, trailing spaces) with 0 mismatches against dimension tables.
        - **Test orders masking `discount > gmv` & orphan keys:** All 900 unique test orders (`T*`, `C_TE*`, GMV=₹1.00) excluded; 0 real anomalies remain.
        """)

    # =========================================================================
    # TAB 6: The 12 Answers (M3)
    # =========================================================================
    with tabs[5]:
        st.subheader("The 12 Business Questions — DuckDB Verified == Pure Pandas (22/22 PASS)")
        q2_str = "; ".join(f"{r['city']}: ₹{r['net_gmv']:,.2f} (#{int(r['city_rank'])})" for r in answers["Q2"])
        q3_r = answers["Q3"][0]
        q4 = {r["period"]: r["aov_gmv"] for r in answers["Q4"]}
        q5 = {r["period"]: r["on_time_pct"] for r in answers["Q5"]}
        q7_r = answers["Q7"][0]
        q8_r = answers["Q8"][0]
        q9 = {r["period"]: r["refund_rate_pct"] for r in answers["Q9"]}
        q10_r = answers["Q10"][0]
        q11_r = answers["Q11"][0]
        q12 = {r["experiment_group"]: r for r in answers["Q12"]}

        ans_df = pd.DataFrame([
            ("Q1", "Delivered orders after cleaning (all 16 weeks)", f"{answers['Q1'][0]['delivered_orders']:,}", "orders"),
            ("Q2", "Net GMV by city since launch (ranked)", q2_str, "INR"),
            ("Q3", "Share of orders since launch that are night", f"{q3_r['night_share_pct']:.2f}%", "%"),
            ("Q4", "Average order value (GMV), night vs day since launch", f"Night: ₹{q4['night']:,.2f} | Day: ₹{q4['day']:,.2f}", "INR/order"),
            ("Q5", "On-time %, night vs day since launch", f"Night: {q5['night']:.2f}% | Day: {q5['day']:.2f}%", "%"),
            ("Q6", "Contribution margin / order, night vs day", f"Night: ₹{q6['night']['margin_per_order']:,.2f} | Day: ₹{q6['day']['margin_per_order']:,.2f}", "INR/order"),
            ("Q7", "City with most negative night margin / order", f"{q7_r['city']} (₹{q7_r['margin_per_night_order']:,.2f})", "INR/order"),
            ("Q8", "Night repeat rate (≥2 night orders since launch)", f"{q8_r['night_repeat_rate_pct']:.2f}% ({int(q8_r['repeat_customers']):,}/{int(q8_r['night_customers']):,})", "%"),
            ("Q9", "Refund rate (% of GMV), night vs day since launch", f"Night: {q9['night']:.2f}% | Day: {q9['day']:.2f}%", "%"),
            ("Q10", "Duplicate order rows removed", f"{int(q10_r['total_duplicates_removed']):,} ({int(q10_r['exact_duplicates_raw']):,} exact)", "rows"),
            ("Q11", "Raw rows stamped in UTC", f"{int(q11_r['raw_utc_rows']):,}", "rows"),
            ("Q12", "Night orders/user: free_delivery vs control & lift", f"{q12['free_delivery']['night_orders_per_user']:.4f} vs {q12['control']['night_orders_per_user']:.4f} (+{q12['free_delivery']['pct_lift_vs_control']:.2f}%)", "orders/user (%)"),
        ], columns=["#", "Question", "Answer", "Unit"])
        st.dataframe(ans_df, width="stretch", hide_index=True)

        ans_md = Path("ANSWERS.md")
        if ans_md.exists():
            with st.expander("View Full Exact DuckDB SQL Queries (ANSWERS.md)"):
                st.markdown(ans_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
