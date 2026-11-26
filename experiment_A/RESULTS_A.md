# Experiment A: results (captain = a Claude session; updated 2026-11-24 after the logged-bug rerun)

Protocol: `PROTOCOL_A_v1.md` (sha256 9b79a162…, frozen 2026-11-22 before any result was viewed), plus clarifications
C1–C4 in `RUN_LOG.md`, each logged before the results it touches. Code: `code/`.
- Numbers come from `results/anchor.json`, `results/fold1_results.json`, and `results/holdout_r1_results.json`
  (the **corrected** holdout run).
- `results/holdout_results.json` is the frozen first run. It is kept unchanged, and both runs are shown below.
- All copy returns are **historical simulations**, not trading claims.

**Verification status: VERIFIED, with one borderline label.**
- Codex recomputed everything independently from the protocol text (`codex_recompute/`; comparison in
  `results/codex_comparison.json`). The anchor and fold 1 match exactly.
- The holdout comparison exposed a date-boundary bug in our selection code (S was cut at 23:59:59, dropping 14 markets
  that expire at 23:59:59.999 on Dec 31). We fixed it and reran the whole holdout once, as protocol §7 allows for a
  logged bug.
- The corrected run selects Codex's exact 69 wallets. Every number agrees with Codex within tolerance. But the
  one-hour copy label differs, because its interval ends within 0.07 points of zero:
  - corrected run: INCONCLUSIVE;
  - frozen run and Codex: NOT COPYABLE.

## Verdicts
| | Corrected run | Frozen run | Codex |
|---|---|---|---|
| Anchor | **ANCHOR-PASS** 34.4% (band 29–59%) | same | same |
| Persistence | **PERSISTENT** | PERSISTENT | PERSISTENT |
| Copy, 1 h, current fees | **INCONCLUSIVE** (borderline) | NOT COPYABLE, fee-schedule-sensitive | NOT COPYABLE, fee-schedule-sensitive |

## Key numbers (corrected run unless stated)
**Anchor (fills 2023–2025, random event halves, per-fill sign test, α = 0.05).**
- Persistence: 34.4% (754 / 2,191). N eligible: 43,240. Part-2 base rate: 5.2%.
- Calendar split: 36.8%.
- Sample: 1,772,178 wallets (reported: 1.72M). Full-sample z ≥ 1.645: 3.42% (reported: about 3%).
- Without wallets whose fills are mostly maker fills: 25.5%, outside the band (sensitivity row).

**Selection (exact test of win rate against price; BH at 10% FDR).**
- Holdout cut: 69 of 86,343 eligible wallets (0.08%), π̂₀ = 1.0. Frozen run: 69 of 86,266.
- Fold 1: 19 of 29,358.
- Overlap with the 69 top-P&L wallets: 11.6%.
- Keeping one bet per category and day: 9 of 34,529.

**Holdout: entries 2026-01-01 to 03-15; return per $1, %, 95% CI clustered by event and by day (larger).**

| Arm | Own price, no fee | 1 min, fees | 1 min, no fee | **1 h, fees (primary)** | 1 day, fees |
|---|---|---|---|---|---|
| SKILL (69) | +6.05 [5.09, 7.01] | −2.61 [−3.43, −1.80] | −0.40 [−1.22, +0.42] | **−2.33 [−4.72, +0.07]** | −4.43 [−15.79, +6.94] |
| PNL top-69 | +5.83 [4.42, 7.23] | −1.92 [−3.36, −0.48] | +0.31 [−1.13, +1.75] | −3.09 [−5.11, −1.08] | −6.62 [−11.36, −1.88] |
| ALL eligible | −0.72 [−1.04, −0.41] | −4.32 [−4.69, −3.96] | −2.12 [−2.49, −1.76] | −4.59 [−5.86, −3.32] | −6.18 [−9.36, −3.00] |

- Frozen run, SKILL 1 h: −2.41 [−4.81, −0.01]. Codex: −2.40 [−4.79, −0.01].
- The PNL arm's label under the same rule: NOT COPYABLE (historical simulation).
- SKILL minus PNL at 1 h: +0.77 points [−1.18, +2.72]. No difference.
- Execution coverage (SKILL): 88% of entries at 1 min, 14% at 1 h, 0.4% at 1 day.

**Sensitivities at the primary cell (SKILL, 1 h, corrected run).**

| Variant | Return |
|---|---|
| No fees | −0.11% |
| LOW fees | −2.16% [−4.56, +0.23] |
| SENS-1111 fees | −2.39% [−4.79, +0.01] |
| +1¢ slippage | −4.93% [−7.17, −2.69] |
| Wallet-equal weighting | −8.44% [−15.98, −0.90] |
| Executed bets in unresolved markets set to −1 | −2.84% [−5.23, −0.45] |

**Persistence.**
- ē_OOS (own entries; win rate minus price) = +2.34 points [1.98, 2.70]. PNL: +2.17. ALL: −0.24. RANDOM P97.5: +1.11.
- ρ = 20 of 42 SKILL wallets (47.6%) are individually significant again out of sample. RANDOM P97.5: 15.0%. PNL: 21.2%.
- The selected wallets are concentrated: three of them place 49% of the SKILL bets. Intervals are clustered by event
  and day, not by wallet.

**Fold 1 (development; descriptive).** Both labels are INCONCLUSIVE because the evidence floors fail. The pattern is
the same: own price +12.3%, 1 min −2.1% (no fee +0.1%), 1 h −3.4% [−8.1, +1.2]. ē_OOS +4.85 points.

## Plain reading
1. A paper-like classifier gives 34% persistence against a reported 44%. This is a pipeline check, not a replication.
2. Judged against the prices they paid, few wallets can be identified as skilled: 69 of 86,343 (a low-power screen, so this does not show that skill is rare). Those few keep
   beating their prices out of sample, and so do the top past-P&L wallets.
3. The edge does not reach a follower one minute later. At the wallet's own price it is about +6% per $1. A minute
   later it is about zero before fees and about −2.6% after current fees. This result is the same in every run.
4. At one hour the return is about −2.3%, but the interval touches zero, so the verdict is INCONCLUSIVE (borderline).
5. Why the price moves is not tested. Speed, private information and own price impact all fit.

## Limits
- One holdout quarter. At a 1 h delay, 92% of executed bets are non-Crypto.
- Trade prints, not quotes; no depth or capacity. Today's fees are applied to the past.
- The price itself is the null, so favourite–longshot miscalibration could make wallets look skilled.
- Wash-trading flag: not computed by our code. Codex computed it and flagged no SKILL or PNL wallet.
- Anchor source (added 2026-11-26, after the run): the protocol band was set around the 44% in press coverage.
  The paper itself (SSRN 6617059, obtained 2026-11-26) reports 46%, with one random sign per event and at least
  10 events. Our 34.4% is inside a band of the same width around 46%. No verdict changes.
