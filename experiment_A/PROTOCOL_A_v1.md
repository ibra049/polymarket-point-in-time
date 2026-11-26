> Public copy. The frozen original (sha256 9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6) differs only in local file paths, which were replaced with
> relative ones (`data/users_v1.3/`, `experiment_A/`).

# PROTOCOL A v1: skill persistence and copyability of Polymarket wallets

**Status: FROZEN 2026-11-22.** Author: Ibrahim El Makhtoum. Methods design: Claude, from the captain's draft.
Independent recompute: Codex, from this text and the raw parquet only (not the captain's code or intermediates).
The designer read schemas, metadata and row counts only; no `winner`/`outcome_yes` value and no P&L.
Amendments: dated entries appended after §10, allowed only before the holdout run.

## 1. Question and hypotheses
- **Q1 (anchor).** Does a paper-like classifier give roughly the 44% persistence of Gómez-Cram et al. (2026) under
  random event halves? A pipeline sanity check, not a replication claim (their PDF was not readable).
- **Q2 (persistence).** Does skill survive a chronological split and a test that is valid under fair prices?
  H1: wallets selected up to date S win more often than their prices imply after S.
- **Q3 (copyability).** Does copying FDR-selected wallets' entries one hour later, at an executable price and current
  taker fees, earn a positive return in a holdout scored once? H2: net return > 0. Comparators: wallets ranked by
  past P&L, activity-matched random wallets, all eligible wallets.

Historical simulation only; nothing here is a trading claim.

## 2. Data and definitions
**2.1 Data.** `data/users_v1.3/`, read-only: `trades/**`, `markets.parquet`,
`predictions.parquet` (source of `winner` and `negative_token`). Forbidden: `user_features`, `user_pnl_summary`, all
`pnl_*` panels (full-sample). Times are UTC; date ranges run to 23:59:59. Measured on metadata and three sample days:
`trades.market_id` is VARCHAR (BIGINT in `markets`); `trade_id` is a transaction hash, not a row key; timestamps have
1 s resolution; `taker_bought` is true in only 17–31% of rows (mint convention), so §2.4 is mandatory; no self-fills;
19–33% of fills are priced outside [0.05, 0.95]; `close_time` is the end of trading (12 of 131,203 fills came
later); 729,025 markets are binary.

**2.2 Filters (everywhere).** Binary markets only (`n_outcomes = 2`, `negative_token` non-null); `maker_address <>
taker_address`; `0 < price < 1`; `quantity > 0`; `event_id` non-null. A market is *resolved* iff exactly one of its two
tokens has `winner = true` and the other `false`; anything else is excluded and counted.

**2.3 Fill-side P&L** (anchor and PNL arm only). Taker side: `y = d·q·(w − p)`, `d = +1` if `taker_bought` else `−1`,
`w = winner ∈ {0,1}`. Maker side: `−y`. Gross of fees.

**2.4 Taker normalisation.** Every taker fill is a purchase of one token κ at price c: κ = `prediction_id`, c = p if
`taker_bought`; otherwise κ = `negative_token`, c = 1 − p. W = winner(κ).

**2.5 Entry bet** (unit of the skill test and of copying). For wallet i and event e, `t_ie` = earliest timestamp of
any taker fill of i in e over the whole dataset. Among i's taker fills in e at `t_ie`, group by κ, keep the κ with
the largest Σq (tie: smallest κ as string), and set `c_ie = Σqc/Σq` of that group. The bet is *valid* iff
0.05 ≤ c ≤ 0.95. One bet per wallet×event, ever; later fills in the event are never used.

**2.6 Skill test (FAIR).** For a wallet's valid bets b = 1..n in a window: K = ΣW_b, μ = Σc_b. H0: bets are independent
across events with P(W_b = 1) ≤ c_b (entries win no more often than the prices paid imply). p⁺ = P(X ≥ K) with
X ~ Poisson-binomial(c_1..c_n); p⁻ = P(X ≤ K); p₂ = min(1, 2·min(p⁺, p⁻)). Exact pmf by sequential convolution for
n ≤ 2,000 (sum the tail from its far end). For n > 2,000: σ² = Σc(1−c), γ = Σc(1−c)(1−2c)/σ³,
G(x) = Φ(x) + γ(1−x²)φ(x)/6 clipped to [0,1], p⁺ = 1 − G((K − 0.5 − μ)/σ), p⁻ = G((K + 0.5 − μ)/σ). No simulation,
so the test is deterministic. Excess win rate: ē = (K − μ)/n.

**2.7 Why not sign flips as the primary test.**
- *Per-fill flips* treat many fills on one view as independent, so variance is understated.
- *Per-wallet×event flips* fix that, but any flip null needs P&L symmetric around zero. A wallet buying 20
  favourites at 0.95 wins all 20 with probability 0.36 under fair prices and then gets a flip p-value of 2⁻²⁰: the
  test rewards selling tail risk until the tail arrives.
- *Maker spread capture* flips sign with direction, so a pure market maker rejects a flip null with no directional
  information.
- FAIR uses the variance the price implies, one independent unit per wallet×event, and taker fills only (spread
  paid, never earned, so H0 is slightly conservative). Flips are kept for the anchor only.

**2.8 Market makers and wash traders, without look-ahead.** No maker-share threshold: wallets that mostly make have
few taker entries and drop out through eligibility. Self-fills are removed (§2.2). For SKILL and PNL wallets only,
compute the top-counterparty share of taker notional inside the selection window; flag if > 50%; report the count and
the primary cell without flagged wallets. The flag never enters the verdict: a follower trades against the market,
so wash wallets can only dilute the SKILL arm.

**2.9 Compute (8 GB; DuckDB, `memory_limit` 5 GB, temp directory, month or day chunks).** (i) Wallet×market P&L
sums, both sides, trade months 2023-01..2025-12: anchor and PNL arm. (ii) Entry bets: per month, the
earliest-timestamp taker group per wallet×event, then the earliest across months; stored without W. Taker×event
pairs per day were 34k (2025-06-15), 183k (2025-11-12), 550k (2026-02-10): order 10⁸ rows before filters.
(iii) Exact tests in numpy. (iv) Execution prices: per UTC day, join that day's bets to the long-κ prints of the
days its lag window touches.

## 3. Anchor
- **Sample.** Fills dated 2023-01-01..2025-12-31, §2.2 filters, resolved at data end, both sides, all prices.
- **Aggregate** to wallet×event: Y = Σy, Q = Σy², n = fill-sides, f = first timestamp.
- **Split R (random halves).** Half 1 if the first hex digit of `md5(wallet || '|' || event_id)` (strings as stored) is
  0–7, else half 2. **Split C (calendar).** Part 1 if f ≤ 2025-06-30, else part 2.
- **Classifier** (per-fill flips, normal approximation): `z = Σ_e Y / sqrt(Σ_e Q)` within a part; skilled iff
  z ≥ Φ⁻¹(1 − α). α = 0.05 primary (1.6449); also 0.025 and 0.01.
- **Eligible** (per split): in each part ≥ 10 events, ≥ 30 fill-sides and `(ΣQ)²/ΣQ² ≥ 5` (keeps the normal
  approximation away from wallets whose variance sits in a few events).
- **Persistence** = #{skilled in both parts} / #{skilled in part 1}. Report with it the base rate
  #{skilled in part 2}/#{eligible}, and N eligible.
- **Sensitivities (reported, not decisive):** per-event flips `z = ΣY/sqrt(ΣY²)`; excluding wallets whose maker share
  of fill-sides in the sample exceeds 0.5. Context only: share of all wallets with z ≥ 1.6449 on the full sample
  (paper: 3.14%).
- **Band (pre-set).** ANCHOR-PASS if split-R persistence at α = 0.05 is in [29%, 59%]. ANCHOR-PARTIAL if only another
  α or a listed sensitivity is in the band. Otherwise ANCHOR-FAIL: check definitions once, report as is. The anchor
  never changes §4–§7.
- Split C with the same classifier is the bridge number: paper-style persistence when the split is by time.

## 4. Walk-forward and selection
| | Selection bets (valid, entry in) | usable only if | Evaluation entries | market scheduled by X |
|---|---|---|---|---|
| Fold 1 (development) | 2024-01-01..S1 = 2025-06-30 | `expiration_time` ≤ S1 and `close_time` ≤ S1 | 2025-07-01..2025-12-31 | `expiration_time` ≤ 2026-01-07 |
| Fold 2 (HOLDOUT) | 2024-01-01..S2 = 2025-12-31 | `expiration_time` ≤ S2 and `close_time` ≤ S2 | 2026-01-01..2026-03-15 | `expiration_time` ≤ 2026-03-22 |

- **`close_time` rule.** `close_time` is used for one thing only: deciding that a market was resolved by the selection
  date S (selection bets, PNL arm). Nothing else selects, filters or scores on it.
- **Why the schedule filter.** "Resolved by the date" alone conditions on the outcome: long-dated markets that close
  early are disproportionately YES. Requiring the *scheduled* expiration before the cut is an ex-ante rule and removes
  the short-market bias the draft only disclosed. Selection bets must also be resolved (§2.2). Evaluation bets on
  markets scheduled by X are *scored* iff the market is resolved at data end (2026-03-29); the rest are excluded and
  counted, and the primary cell is also reported with them set to r = −1 (worst case).
- **Eligible wallet:** ≥ 30 usable selection bets. (At 30 even-odds bets a true 60% hit rate clears a BH-level
  threshold about 4% of the time; smaller wallets only add to the multiple-testing burden.)
- **SKILL arm:** Benjamini–Hochberg at q = 0.10 on p⁺ over all m eligible wallets.
- **PNL arm:** the |SKILL| eligible wallets with the largest Σy (§2.3, all fills dated 2024-01-01..S in markets with
  `close_time` ≤ S); ties by smaller address.
- **RANDOM arm (matched placebo):** 500 draws. Each draw replaces every SKILL wallet with an eligible non-SKILL
  wallet from the same activity bin (selection bets 30–49, 50–99, 100–299, 300–999, 1000+), without replacement
  within a draw (with, if the bin is short). Report mean, P2.5, P97.5.
- **ALL arm:** every eligible wallet. It is also the negative control (§7). If it exceeds the compute budget, use
  wallets whose `md5(wallet)` starts with 0, 1 or 2 for ALL and as the RANDOM pool, and say so.
- **BSW-style description** (per fold, not decisive): π̂₀ = min(1, #{p₂ > 0.5}/(0.5·m)). With S⁺(γ), S⁻(γ) the
  shares of wallets with p₂ ≤ γ and K above/below μ: skilled share = S⁺(0.20) − 0.10·π̂₀, unskilled share =
  S⁻(0.20) − 0.10·π̂₀, floored at 0. Estimated FDR among {p⁺ ≤ γ} = π̂₀·γ·m/#{p⁺ ≤ γ} for γ = 0.01, 0.05. Also
  |SKILL ∩ PNL|/|PNL| (paper: 12%). Robustness: |SKILL| and π̂₀ with at most one bet per wallet per (category, UTC
  day), because same-time bets on different events (BTC and ETH windows) are not independent.
- **Hygiene.** Selection uses only what was known at S. No query may read `winner` for any fill or bet dated
  2026-01-01 or later before the holdout run. Wallet×market P&L aggregates are needed for trade months up to 2025-12
  only; any 2026 partition stays unopened.

## 5. Copy simulation
- **What is copied:** each evaluation entry bet (§2.5) of a followed wallet, i.e. buy κ, hold to resolution.
- **Lags L:** 0, 1 min, **1 h (primary)**, 1 day.
- **Executable price proxy** (trade prints only). A *long-κ print* is a fill with (`prediction_id` = κ and
  `taker_bought`) or (`prediction_id` = `negative_token`(κ) and not `taker_bought`), priced as in §2.4, with
  notional q·c ≥ $5. In both cases resting liquidity offering κ at c was consumed, so this is an ask-side price and
  already contains the spread. Take the first timestamp in [t + L, t + L + 60 min] that has a long-κ print;
  p′ = the highest such price at that timestamp.
- **Skips:** no such print, or p′ outside [0.05, 0.95]. The band is two-sided on purpose: the draft's one-sided
  "skip if ≥ 0.99" would drop bets that had already won and keep bets that had already lost. Report coverage =
  executed/total per arm and lag.
- **Return per $1 staked:** r = W/p′ − 1 − φ·(1 − p′). L = 0 uses p′ = c, φ = 0, no skips (gross signal).
- **Fees φ by dataset category** (taker fee = shares·φ·p(1 − p), so φ·(1 − p′) per $1). Sub-categories cannot be
  recovered (`category_original` is 99.4% NULL), so an ambiguous category takes its higher rate.

  | Schedule | Sports | Finance | Tech | Politics | Crypto | Culture | Weather | NULL |
  |---|---|---|---|---|---|---|---|---|
  | **PRIMARY** (docs page read 2026-11-22) | 0.05 | 0.05 | 0.05 | 0.05 (elections rate) | 0.05 (BTC 5/15-min rate) | 0.01 | 0.01 | 0.05 |
  | SENS-1111 (project file read 2026-11-11) | 0.05 | 0.05 | 0.05 | 0.04 | 0.07 | 0.01 | 0.01 | 0.05 |
  | LOW (lower reading of 2026-11-22) | 0.05 | 0.05 | 0.05 | 0.01 | 0.01 | 0.01 | 0.01 | 0.05 |

- **Sensitivities (frozen rows, same cell as the primary):** SENS-1111 fees; LOW fees; no fees; p′ + 0.01 (one tick
  of slippage). Secondary unit: cents per share, (W − p′) − φ·p′(1 − p′).
- **Weighting:** pooled, $1 per executed bet (primary). Wallet-equal: mean of wallet means over wallets with ≥ 5
  executed bets. Mandatory breakdown: Crypto vs non-Crypto.

## 6. Statistics
- **Mean and clustered SE.** r̄ = Σω_b r_b/Σω_b (ω = 1 pooled; 1/n_wallet for wallet-equal). For clusters g:
  u_g = Σ_{b∈g} ω_b(r_b − r̄)/Σω, V = G/(G − 1)·Σ_g u_g². Compute V by event and by UTC day of execution (day of
  entry for L = 0); **SE = sqrt(max(V_event, V_day))**; CI = r̄ ± 1.96·SE.
- **Arm differences** (arms may share bets): u_g = u_g^A − u_g^B over the union of clusters, same formula.
- **Persistence out of sample** (own entries, L = 0). ē_OOS = pooled mean of (W − c) over all scored evaluation bets of
  SKILL wallets, CI as above. ρ = among SKILL wallets with ≥ 20 scored evaluation bets, the share whose
  evaluation-window p⁺ ≤ 0.05 (chance level about 5%); report that coverage and the in-sample ē of the same wallets.
  The RANDOM draws give the placebo distribution of ρ and of r̄.
- **Multiplicity.** One primary cell: SKILL, L = 1 h, PRIMARY fees, pooled, holdout. Everything else is descriptive.

## 7. Stop and adoption rule (frozen)
**Order.** (1) Anchor. (2) Fold 1: build and debug only; no threshold, band, lag or arm may change. (3) Freeze: commit
hash and sha256 of this file in the run log. (4) Holdout: one run. (5) Codex recompute. A rerun is allowed only for
a logged bug, with both results shown. If not verified by 2026-11-24, the result is reported as unfinished.

**Copy verdict** (primary cell, holdout unless stated; always suffixed "historical simulation"):
- *Evidence floor E:* ≥ 30 SKILL wallets with an executed bet, ≥ 2,000 executed bets, ≥ 300 events, ≥ 30 days.
- **COPYABLE** iff E and all of: (a) CI lower bound of r̄ > 0; (b) r̄ > 0 in the same cell of fold 1;
  (c) wallet-equal r̄ > 0; (d) r̄ > 0 with p′ + 0.01; (e) r̄ above the P97.5 of the RANDOM draws; (f) negative
  control holds: the ALL arm's CI lower bound in the same cell is ≤ 0.
- **NOT COPYABLE** iff E, (f), and the CI upper bound of r̄ < 0.
- **INCONCLUSIVE** otherwise, including whenever E or (f) fails.
- **Which costs decide:** the PRIMARY fee schedule (§5) alone. SENS-1111 and LOW never change the label; if either
  would, the label carries the suffix "fee-schedule-sensitive" and both values are shown.
- Always state beside the label: the L = 1 min result and the PNL arm's label under the same rule. SKILL-vs-PNL is
  reported as a difference with its CI; it is not part of the verdict.

**Persistence verdict** (holdout, checked in this order; needs ≥ 30 SKILL wallets with ≥ 20 scored bets, else
INCONCLUSIVE): **PERSISTENT** iff CI lower bound of ē_OOS > 0 and ρ above the P97.5 of the RANDOM draws.
**NOT PERSISTENT** iff CI upper bound of ē_OOS < 0.01 (under one tick per share). **INCONCLUSIVE** otherwise.
Reported alongside: anchor split R, anchor split C, ρ, and the fold-1 values.

Thin data is never a negative. Nulls are reported as nulls.

## 8. Headline numbers for independent recompute
| # | Number | Tolerance |
|---|---|---|
| H1 | Anchor split R: N eligible; persistence at α = 0.05 | N ± 0.5%; ± 1.0 pp |
| H2 | Anchor split C: persistence at α = 0.05 | ± 1.0 pp |
| H3 | Holdout: m eligible; \|SKILL\| | m ± 0.5%; \|SKILL\| ± 2% (min ± 3) |
| H4 | Holdout primary cell: executed N; r̄; SE | N ± 1%; ± 0.15 pp; SE ± 10% relative |
| H5 | Holdout ē_OOS; ρ | ± 0.10 pp; ± 1.5 pp |

Both verdict labels and the anchor label must match exactly. H1–H5 are deterministic, so a miss is a definitional
difference: reconcile down the ladder (valid entry bets dated 2024-01-01..S2; usable ones; m; SKILL evaluation bets;
executed at 1 h). Random draws are the only stochastic step; if condition (e) or ρ sits within 0.1 pp of the P97.5,
both sides rerun with 5,000 draws.

## 9. Known limitations
1. The anchor imitates a method known only from secondary sources (cut-off, filters, market-maker rule unknown),
   with a normal approximation to per-fill flips.
2. FAIR takes the price paid as the fair probability; favourite–longshot miscalibration can still look like skill.
   Report the entry-price mix of SKILL wallets.
3. Entry-bet skill ignores sizing, exits and maker-side skill by design (a taker cannot copy those).
4. Selection treats events as independent; cross-event dependence can inflate |SKILL| and distort π̂₀. Evaluation
   inference does not rely on it (day clusters, matched placebo).
5. No order book: the next aggressive buy print is not the ask at t + L; no depth, impact or capacity; $1 stakes.
6. Current fees are applied to a past in which most markets had none. The published schedule moved between
   2026-11-11 and 2026-11-22; PRIMARY overstates costs for non-election Politics and most Crypto.
7. `expiration_time` is as recorded at dataset build; deadlines are occasionally rewritten (own note: 0.16% moved
   ≥ 1 h), and 21–25% of Sports, Politics and Culture markets close over a day before it.
8. One holdout quarter, about 77% Crypto by fill count; at L = 1 h most short-window markets drop out.
9. Wallets are not people; cross-wallet wash trading is only flagged; results are conditional on wallets staying active.

## 10. Changes from the captain's draft
- Primary test: cluster sign flip → exact Poisson-binomial test. Flip nulls need symmetric P&L.
- Unit: all fills → first taker fill per wallet×event. Independent units, no spread capture, same object as copied.
- Entry price band [0.05, 0.95]. 19–33% of fills sit at the extremes (post-outcome sweeps), not copyable bets.
- Walk-forward eligibility 10 → 30 bets. Below that the test has almost no power.
- Scheduled expiration must precede each cut; holdout entries end 2026-03-15. Fixes outcome-conditioned inclusion
  instead of disclosing it.
- `close_time` only for "resolved by the selection date"; not in scoring or execution (captain's note).
- Execution price: any next print + 0.5c → next ask-side print ≥ $5 within 60 min. Side-aware, no double count.
- Skip rule two-sided. The one-sided rule biased returns downward.
- SE: event clusters → max(event, day). Same-day events share shocks.
- RANDOM arm matched on activity. BH favours active wallets, so unmatched random wallets are not a control.
- ALL arm doubles as a negative control that can void the run.
- Maker-share > 50% arm dropped. The taker-only unit covers it.
- Anchor: α not calibrated to 3.14% (the paper's base is all accounts, full sample); fixed α grid, 2023 included,
  calendar-split bridge added.
- Verdict: "beats PNL" removed from COPYABLE (a comparison, not profitability); NOT COPYABLE needs a CI below
  zero, not two non-positive point estimates; evidence floor and persistence verdict added.
- Fees: explicit 7-category mapping of the 2026-11-22 schedule decides (higher rate where ambiguous); frozen
  sensitivity rows at the 2026-11-11 rates and at the lower reading (captain's note).
