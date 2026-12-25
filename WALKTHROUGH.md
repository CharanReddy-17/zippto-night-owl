# Walkthrough & Interview Prep Guide — Zippto Night Owl

This guide is for **you (Charan)** ahead of the 20-minute judge Q&A. It explains every file, every non-obvious line of logic, why each cleaning/margin decision was made, and 25 likely tough questions with sharp, data-backed answers.

---

## 1. File-by-File Map
- **[`src/profile_raw.py`](src/profile_raw.py):** Read-only inspection of all 6 raw files before touching a single row. Produced `data/processed/raw_profile.txt`.
- **[`sql/clean.sql`](sql/clean.sql):** All cleaning rules in readable DuckDB SQL:
  1. `staged_orders`: casts types, flags `is_utc_raw` (`created_at LIKE '%Z'`), converts UTC→IST (`+ INTERVAL 330 MINUTE`), normalizes 13 city spelling variants via `lower(trim(city))` + alias map.
  2. `deduped_rows`: `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY app_first)` keeps 1 row per `order_id`.
  3. `refunds_by_order`: strips `-R` from `REFUNDED` IDs and sums `-gmv` per base `order_id`. Never counts refunds as orders!
  4. `orders_all_deduped`: joins refunds, stores, customers, experiment, and hourly rider cost onto non-refund orders; computes `net_revenue`, `rider_cost`, `packaging_cost`, and `contribution_before_store`.
  5. `clean_delivered_orders`: filters to `status = 'DELIVERED' AND is_test = false` (`316,981` orders).
  6. `store_night_calendar`: `CROSS JOIN` of 16 night-enabled stores × 56 dates (`2026-09-28` to `2026-11-22` = `896` store-nights), `LEFT JOIN` delivered night orders, assigns `₹2,300` fixed cost per store-night regardless of order count.
  7. `clean_orders_with_store_cost`: allocates `2300 / orders_in_store_night` to each night order so sums reconcile exactly.
- **[`src/clean_data.py`](src/clean_data.py):** Runs `sql/clean.sql`, asserts zero remaining conflicts/nulls/orphans/range errors, exports Parquet files, writes `DATA_QUALITY.md`.
- **[`src/generate_answers.py`](src/generate_answers.py):** Executes Q1–Q12 and P&L unit economics SQL, outputs `ANSWERS.md` with exact queries, saves `data/app/*.parquet`.
- **[`src/verify_pandas.py`](src/verify_pandas.py):** Reads `data/raw/*` directly (completely independent of DuckDB!), re-cleans in pandas, recomputes Q1–Q12, exits non-zero on ANY mismatch. **22/22 checks PASS.**
- **[`src/experiment.py`](src/experiment.py):** User-level RCT analysis (`n = 42,000` assigned users including zeros): SRM, covariate SMDs, compliance, Welch tests, CUPED, 2,000-resample user-cluster bootstraps for conditional ratios, weekly lift with delta-method CIs, **full-rank** user-clustered OLS novelty trend test, city heterogeneity.
- **[`src/differentiators.py`](src/differentiators.py):** Paid-₹25 city counterfactual (control scaled to 100%), out-of-sample Keep/Fix/Close policy (trained W9–W12 → tested W13–W16), city × hour profitability (`₹575/store-hour`), naive vs causal habit test, algebraic break-even thresholds, 4-week pilot & kill rules.
- **[`src/build_app_assets.py`](src/build_app_assets.py):** Exports `dq_summary.json`, `city_repeat.parquet`, and copies compact JSONs into `data/app/` (~1.1 MB total).
- **[`src/generate_memo_pdf.py`](src/generate_memo_pdf.py):** Builds strictly 1-page `CFO_MEMO.pdf` using ReportLab and asserts `pages == 1`.
- **[`app.py`](app.py):** Streamlit dashboard reading exclusively from `data/app/`.
- **[`src/run_all.py`](src/run_all.py):** Runs the entire pipeline end-to-end in one command.

---

## 2. Non-Obvious Code Blocks Explained
1. **Why convert UTC→IST *and* normalize cities *before* deduplicating?**
   - Exact raw dedup (`SELECT DISTINCT *`) only finds **1,133** duplicates. The other **2,569** are cross-source (`app` IST vs `legacy_pos` UTC differing by 5h 30m) or spelling variants (`Bombay` vs `Mumbai`, `'bengaluru '` vs `Bengaluru`). Normalizing first makes all 3,702 duplicates collapse identically (`0` conflicting rows remain).
2. **Why `store_night_calendar` with `CROSS JOIN` + `LEFT JOIN`?**
   - If you just `GROUP BY store_id, date` on `orders`, any store-night with **zero** orders silently vanishes — understating fixed ₹2,300 store cost! Even though this dataset happens to have 0 empty store-nights (min 10 orders/night), building the calendar guarantees exact accounting.
3. **Why user-level cluster bootstrap for AOV & margin/order?**
   - Because one customer places *multiple* orders, orders from the same customer are correlated. Naive order-level standard errors are too narrow. Resampling **customers** (2,000 times) preserves within-user correlation.
4. **Why `is_trt + C(week_num) + is_trt:week_since_launch` (not `is_trt * week_since_launch + C(week_num)`)?**
   - Adding both linear `week_since_launch` and categorical `C(week_num)` creates exact multicollinearity (rank 10 for 11 columns), blowing up the cluster-robust sandwich covariance matrix. Dropping the redundant linear main effect keeps week fixed effects flexible while testing the exact treatment trend slope cleanly (`p = 5.37e-14`). We even added a `matrix_rank` assertion! (Real catch logged in `AI_LOG.md`!)
5. **Why scale the `control` arm by `1 / (20,902 / 42,000)` for the paid-₹25 city counterfactual?**
   - Because half of users were assigned free delivery (₹0). Raw blended margins mix ₹0 and ₹25 fees, depressing order margin by ~₹13. Scaling `control` (`49.77%` of users) back to 100% approximates full-price steady-state demand *and* revenue per city — which immediately reveals Bengaluru is **+₹324/store-night** at ₹25!

---

## 3. 25 Likely Interviewer Questions & Answers

### Data Quality & Cleaning
1. **How did you prove `legacy_pos` timestamps are UTC?**
   Three independent proofs: (a) 100% of `legacy_pos` rows (102,224) end in ISO-8601 `Z` while 0 `app` rows do; (b) raw `app` has 0 orders during closed hours `04:00–05:59`, while `legacy_pos` has 0 orders at `23:00` and aligns to `04:00–05:59 = 0` only after adding `+05:30`; (c) cross-source duplicate pairs for the same `order_id` differ by exactly 5h 30m.
2. **What happens if you forget to convert UTC before filtering night orders?**
   Evening IST orders (`18:30–22:29 IST`) appear as `13:00–16:59 UTC`, and genuine night orders (`00:00–03:59 IST`) wrap to `18:30–22:29 UTC` the *previous* day — corrupting both night share, launch cutoff, and store-night counts.
3. **Why did you remove 3,702 duplicates instead of 1,133?**
   1,133 are byte-exact duplicates across all 15 columns. The other 2,569 are cross-source (`app` vs `legacy_pos`) or city-variant near-duplicates. After normalizing timestamps and city names, all 3,702 collapse cleanly with zero field conflicts.
4. **How did you handle refunds, and what trap did you catch?**
   Refunds are separate `-R` rows with negative GMV. We stripped `-R`, summed `-gmv`, and left-joined onto the original `order_id`, anchoring to the original order's timestamp. Trap caught: every refund row is stamped **exactly +6.0 hours** later, which would push 2,946 day refunds into night, 1,357 night refunds into day, 33 pre-launch into post-launch, and 36 Nov 22 refunds into a fake Week 17 (Nov 23).
5. **What about the 171 rows where `discount > gmv`?**
   Every single one was a synthetic test order (`is_test = TRUE`, `order_id` starting `T`, orphan `customer_id` starting `C_TE`, `gmv = ₹1.00`). Once all 900 unique test orders are removed, **0** real orders have `discount > gmv`.
6. **Why did your pandas verification check read raw CSVs instead of Parquet?**
   Reading DuckDB's cleaned Parquet would only check arithmetic, missing any cleaning bug. Re-implementing cleaning from raw CSVs guarantees zero SQL logic bugs across all 12 answers (22/22 PASS).
7. **Is there any difference between keeping `app` vs `legacy_pos` on cross-source duplicates?**
   Zero difference on business metrics — after IST conversion and city normalization, `conflicts_after_norm = 0`. Only `source_system` differs.

### Unit Economics
8. **Why include the 22% gross margin on goods when the prompt warned against assuming ungiven commissions?**
   Dataset files override prompt defaults: `cost_sheet.json` explicitly specifies `"gross_margin_on_goods": 0.22` and defines `"Net revenue = 22% of (GMV - discount) + delivery fee"`. I logged the conflict in `DECISIONS.md`.
9. **Are refunds subtracted in your primary margin calculation?**
   No, to match `cost_sheet.json` and `questions.md` Q6 verbatim (`-₹21.52/night order`). I also tested two sensitivities: 22% margin after refunds (`-₹24.36`) and full refund loss (`-₹34.44`). Direction doesn't change.
10. **Why were there zero empty store-nights, and why build the calendar anyway?**
    All 16 night-enabled stores had 10–66 orders every night (896 store-nights). I still built the `CROSS JOIN + LEFT JOIN` calendar because in production, a quiet store-night still burns ₹2,300 fixed cost and must not be dropped.
11. **Why is Bengaluru profitable at ₹25 fee (+₹324/store-night) when Q6 says nights lose −₹21.52/order overall?**
    Two reasons: (a) Q6 averages across all 4 cities, where Hyderabad (−₹934/SN) and Gurugram (−₹993/SN) drag down Bengaluru; (b) Q6 mixes 50% `free_delivery` (₹0 fee) with 50% `control` (₹25 fee), suppressing revenue by ~₹13.42/order.
12. **Should Zippto cut hours 02:00–04:00 IST in Bengaluru and Mumbai?**
    Only if fixed store cost (₹2,300/night) can scale down for half-shifts (saving ~₹1,150/night). While a store is already staffed and open, marginal orders at 02:00–04:00 still contribute **~+₹62/order** before fixed cost (`₹475 × 0.22 + ₹25 − ₹58 − ₹7`).

### Experiment & Causal Inference (Hard Questions!)
13. **Did randomization work?**
    Yes: SRM `χ² = 0.91, p = 0.339` (21,098 vs 20,902), 0 fee contamination, and 9 of 10 pre-launch covariates have `p ≥ 0.14`. One minor exception: account tenure differed by 3.0 days (`SMD = −0.0256, p = 0.0088`), well under the `0.05` practical threshold.
14. **Could that tenure p = 0.0088 invalidate the experiment?**
    Unlikely: the relative difference is only 1.15% (256.6 vs 253.6 days), across 10 covariates checking `p < 0.01` happens ~10% of the time by chance, and pre-launch orders/GMV/contribution (the actual outcome predictors) are virtually identical (`SMD = −0.002 to −0.007`).
15. **Why did CUPED only reduce variance by 0.01% on night orders but 40.06% on day orders?**
    Because pre-launch *day* orders strongly predict post-launch *day* orders (`r ≈ 0.63`), giving 40% variance reduction — whereas `corr(pre_orders, night_orders) = 0.0082`. Night ordering behaves almost independently of daytime volume!
16. **How could the free-delivery lift be +14.86% overall yet 0% conversion lift?**
    Night conversion was `21.53%` vs `21.17%` (`+0.35 pp, p = 0.377`). Free delivery didn't recruit new night shoppers; it made existing night shoppers order slightly more often — *and* subsidized every single one of their already-planned orders by ₹25.
17. **What is the marginal cost of buying one extra night order with free delivery?**
    **−₹129.20/incremental order** (`−₹12.48` delta night contribution per user ÷ `+0.0966` delta night orders per user). Giving ₹25 off *every* order to gain 15% more volume destroys unit economics via inframarginal subsidy.
18. **Why are you sure the falling weekly lift is a novelty effect and not random noise?**
    Three converging tests: (a) lift falls monotonically from `+36.57%` (W9) to `−0.03%` (W16, `p = 0.994`); (b) early (W9–12) vs late (W13–16) paired user-level change is `p = 5.47e-09`; (c) full-rank user-clustered OLS interaction is `−0.003375 orders/user/week` (`p = 5.37e-14`), corroborated by inverse-variance WLS (`−4.03 pp/wk, p = 0.0027`).
19. **Could SUTVA violations or rider congestion explain the experiment result?**
    Treatment and control share the same 16 stores and 240 riders. If free delivery flooded stores and hurt delivery times, it would degrade *both* arms. However, night on-time % was actually high (**80.3%** vs 66.6% day) and identical across arms (`80.36%` vs `80.26%, p = 0.82`), making major capacity crowding unlikely.
20. **Could the experiment miss a *long-term* (>8 week) habit effect?**
    Yes — that's the main unobservable limit. However, the trajectory points *down* (from `+36.6%` to `−0.03%`), not up, and day orders show no lift even in CUPED (`p = 0.112`). You shouldn't keep burning cash on a subsidy whose lift already vanished at Week 16 hoping it reverses in Week 20.
21. **Why is "Total contribution per user (before store cost)" cleaner than "after allocated store cost"?**
    Fixed ₹2,300/store-night cost does *not* vary per order in the short run. Allocating more fixed cost to the treatment arm just because it has more orders mixes accounting allocation with marginal causality. Still, *both* metrics are significantly negative (`−₹7.47` pre-store `p = 0.020`; `−₹14.16` post-store `p = 8.4e-06`).
22. **Why did the naive comparison say night users generate +₹107.54 more contribution?**
    It compared users who placed ≥1 night order against day-only *active* users on *total* (day + night) contribution — so night orders simply stacked on top of day orders (`6.71` vs `3.97` total orders). Comparing night users' *day* orders against *all* non-night users shows zero difference (`3.439` vs `3.437, p = 0.960`). That's correlation/addition, not a daytime habit.
23. **Could the experiment be underpowered to detect a small day-order habit?**
    With `n = 42,000` and CUPED (40% variance reduction), the 95% CI for day orders/user is `[−0.0086, +0.0822]` (`−0.25%` to `+2.40%`). Even the *upper bound* (+0.082 day orders × ~₹97/order = +₹8.0) barely offsets the −₹12.48 night loss — and the point estimate is half that.

### Differentiators, Strategy & Engineering
24. **Why test your Keep/Fix/Close policy out-of-sample (W9–12 → W13–16)?**
    To avoid cherry-picking noisy store winners after looking at the whole dataset. Selecting the 4 KEEP stores strictly on W9–W12 earned **+₹31,296** in held-out W13–W16 vs **−₹172,811** for keeping all 16 stores — a **+₹204,107** swing in 4 weeks!
25. **Why doesn't the Streamlit dashboard read DuckDB directly?**
    Precomputing small Parquet/JSON files (`~1.1 MB` total in `data/app/`) means (a) sub-second cold starts on Streamlit Community Cloud, (b) zero raw data committed to git, and (c) transparent caveat notes wherever cube aggregation cannot reconstruct non-additive metrics like exact multi-filter repeat rate.
