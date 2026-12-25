# Decisions & Sensitivity Log — Zippto Night Owl

Every dataset conflict or analytical ambiguity encountered, the choice made, the alternative considered, and how much the headline answer changes under it.

## 1. Conflict: `gross_margin_on_goods = 22%` (`cost_sheet.json` vs prompt text)
- **Conflict:** The mission prompt says "assume no commission or cost of goods that is not given." However, `data/raw/cost_sheet.json` explicitly provides `"gross_margin_on_goods": 0.22` and notes `"Net revenue = 22% of (GMV - discount) + delivery fee."` `questions.md` Q6 also references `cost_sheet.json`.
- **Decision:** Dataset files win per instructions. Used `net_revenue = 0.22 * (GMV - discount) + delivery_fee`.
- **Alternative:** Omitting the 22% goods margin (delivery fee only) would yield wildly negative margins on *every* hour (₹15 fee vs ₹34 rider + ₹7 packaging = -₹26/day order), making the comparison meaningless.

## 2. Ambiguity: Refund Treatment in Contribution Margin (Q6 & Q7)
- **Decision (Primary):** Follow `cost_sheet.json` and `questions.md` literally: `net_revenue = 0.22 * (GMV - discount) + delivery_fee` (no refund deduction).
  - Night margin/order = **-₹21.52** | Day margin/order = **+₹97.17**.
- **Alternative A (22% gross margin applied after refunds):** `0.22 * (GMV - discount - refund_amount) + delivery_fee`.
  - Night margin/order = **-₹24.36** (−₹2.84) | Day margin/order = **+₹94.88** (−₹2.29).
- **Alternative B (full refund amount deducted from contribution):** `net_revenue - refund_amount`.
  - Night margin/order = **-₹34.44** (−₹12.92) | Day margin/order = **+₹86.76** (−₹10.41).
- **Decision impact:** None on direction — night delivery is margin-negative overall under **all three** definitions, and refund losses actually widen the night deficit because night refund rate (2.72%) exceeds day (1.81%).

## 3. Ambiguity: Q10 — Duplicate Rows Removed Scope
- **Decision (Primary):** **3,702** total duplicate rows removed across all raw rows (`340,249` raw → `336,547` unique `order_id`s), consisting of **1,133** byte-exact duplicates and **2,569** cross-source / city-variant duplicates.
- **Alternative:** Counting delivered non-test duplicates only = **3,461** (excludes 101 cancelled dups, 123 refund dups, 17 test dups).
- **Impact:** Both numbers are explicitly reported in `DATA_QUALITY.md` and `ANSWERS.md`.

## 4. Ambiguity: Q11 — Raw UTC Rows Scope
- **Decision (Primary):** **102,224** raw rows whose `created_at` ends in `Z` (100% identical to `source_system = 'legacy_pos'`). Matches the literal wording "raw rows".
- **Alternative:** Deduplicated, non-refund, non-test delivered UTC rows = `94,603` (`96,340 - 1,737`).
- **Impact:** Primary matches "raw rows" verbatim; breakdown reported in `DATA_QUALITY.md`.

## 5. Ambiguity: Refund Timestamp Anchoring
- **Finding:** Every refund row is timestamped **exactly +6.0 hours** after its original order.
- **Decision:** Aggregate refund amounts onto the original `order_id` and anchor to the original order's timestamp (`created_at_ist`), never counting refunds as orders.
- **Alternative (incorrect):** Using the refund row's own timestamp would misclassify 2,946 day refunds into night, 1,357 night refunds into day, 33 pre-launch refunds into post-launch, and 36 Nov 22 refunds into a nonexistent Week 17 (Nov 23).

## 6. Ambiguity: Dedup Preference Between `app` and `legacy_pos`
- **Decision:** After UTC→IST conversion and city normalization, all 2,569 cross-source duplicate pairs are 100% identical across all business fields (`conflicts_after_norm = 0`). Keeping `app` over `legacy_pos` affects zero business metrics; only `source_system` metadata changes.

## 7. Ambiguity: Night Store Cost Allocation Under Filters
- **Decision:** Fixed night store cost (`₹2,300/store-night` for all 16 night-enabled stores × 56 nights = ₹20,60,800) is allocated equally across each store-night's delivered night orders (`2300 / n_orders_in_store_night`). Sum of allocated costs matches calendar total to `<1e-4`.
- **Dashboard caveat:** When filtering by **hour** (subset of `00–04`) or **experiment group**, store cost cannot be causally reassigned to a subset of orders — the dashboard explicitly labels allocated figures as *pro-rata per-order allocations* and shows **contribution before store cost** alongside them so users aren't misled.
