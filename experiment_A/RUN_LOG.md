# Experiment A run log

## 2026-11-22 — freeze
- PROTOCOL_A_v1.md sha256 9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6 (frozen before any
  skill, P&L or copy statistic was computed or viewed). Commit: see `git log -- expA/PROTOCOL_A_v1.md`.
- Hygiene incident (disclosed): before the protocol existed, a draft aggregation computed wallet x market P&L sums for
  trade month 2026-02 (holdout). Only row counts and file sizes were printed; the files were deleted unopened
  (2026-11-22 ~18:00 ET). No 2026 outcome was viewed.
- Clarification C1 (before any result): §2.5 entry bets are defined on all §2.2-filtered taker fills in binary
  markets regardless of resolution status; resolution is used only when a bet is scored (§4). Reason: defining
  "first entry" by resolution status would condition the unit on outcome-related information.

## 2026-11-22 ~18:05 ET — anchor (protocol step 1)
- `results/anchor.json` (code commit 2bf62f4 + null-safety fix): **ANCHOR-PASS**. Split R, alpha 0.05: 754 / 2,191 =
  34.4% persistence, N eligible 43,240, part-2 base rate 5.2%. Split C (calendar bridge): 168 / 457 = 36.8%.
  Context: 1,772,178 wallets with resolved fills 2023–2025 (paper: 1.72M accounts); 3.42% have full-sample
  z >= 1.645 (paper: 3.14% skilled). Not yet independently recomputed (Codex job running).
- Clarification C2 (before any fold result): evaluation bets are *valid* entry bets (§2.5 band 0.05 ≤ c ≤ 0.95),
  as §2.5 defines validity for the unit; copy skips (§5) then apply to p′.
- Clarification C3: in fold 1, COPYABLE condition (b) ("r̄ > 0 in the same cell of fold 1") is self-referential, so the
  fold-1 label is descriptive only; the decisive label is the holdout's.

## 2026-11-23 01:55 ET — clarification C4 (before any fold-1 result; raised by Codex's guard)
- §4 hygiene forbids reading `winner` for fills or bets dated 2026-01-01 or later before the holdout run, and says
  2026 *P&L aggregates* stay unopened. Reading 2026 trade partitions for **price prints only** (columns needed for
  §5 execution: token, side, price, quantity, timestamp; never `winner`) is permitted, e.g. fold-1 lag windows that
  end on 2026-01-01/02, and outcome-blind holdout execution prices. Reading `winner` for 2026 stays forbidden until
  the holdout run. Reading by captain (frozen-rule reading, captain role); the owner may veto.

## 2026-11-23 ~02:10 ET — fold 1 (development) + freeze (protocol steps 2–3)
- Entry bets: 89,147,780 wallet x event entries (stage 2, 8 buckets). Fold 1: m = 29,358 eligible, |SKILL| = 19 (BH q=0.10,
  p+ cutoff 6.2e-5), pi0_hat = 1.0. 1,370,899 evaluation bets of eligible wallets (1,368,429 scored).
- Fold-1 labels (descriptive, C3): copy INCONCLUSIVE (evidence floor E fails: 16 SKILL wallets with executed bets);
  persistence INCONCLUSIVE (12 SKILL wallets with >= 20 scored bets < 30). Results: results/fold1_results.json.
- No code, threshold, band, lag or arm changed during fold 1 (code at commit a3627a2, unchanged since 45e0b4a except
  logging). FREEZE: holdout code = commit a3627a2; protocol sha256 9b79a162...e3bc0d6. Holdout runs once next.
- Not implemented (descriptive only, outside every verdict): §2.8 wash-trading counterparty flag. Reported as a gap.

## 2026-11-23 ~02:40 ET — holdout (protocol step 4), run once with frozen code 2ec0d13
- Selection to 2025-12-31: m = 86,266 eligible, |SKILL| = 69 (BH q=0.10), pi0_hat = 1.0; |SKILL ∩ PNL|/|PNL| = 11.6%.
- 7,150,458 evaluation bets of eligible wallets (7,134,975 scored).
- **Copy verdict: NOT COPYABLE (historical simulation), fee-schedule-sensitive.** Primary cell (SKILL, 1 h, PRIMARY fees,
  pooled): r̄ = −2.41% per $1, 95% CI [−4.81%, −0.01%], 13,236 executed bets, 41 wallets, 9,025 events, 75 days.
  SENS-1111 → NOT COPYABLE; LOW → INCONCLUSIVE (CI upper +0.15%). Negative control holds (ALL 1 h: −4.59% [−5.86, −3.32]).
- **Persistence verdict: PERSISTENT.** ē_OOS (SKILL, own entries) = +2.33 pts [1.97, 2.69]; ρ = 45.2% of 42 wallets
  (RANDOM P97.5 = 15.4%).
- Results: results/holdout_results.json. Not yet independently recomputed (the Codex recompute was still running; its outputs were not opened).

## 2026-11-23 ~04:10 ET — independent recompute compared (protocol §8)
- Codex's independent recompute finished (separate workspace; its code and outputs are in `codex_recompute/`). Codex never opened
  `phase1/`; I opened its outputs only after my holdout was scored and committed (6e747ca). Full table:
  `results/codex_comparison.json`.
- **Labels: all three match exactly** (ANCHOR-PASS; NOT COPYABLE historical simulation, fee-schedule-sensitive;
  PERSISTENT). LOW-fee label INCONCLUSIVE and SENS-1111 NOT COPYABLE also match.
- **Fold 1: identical** to floating point (m 29,358 vs 29,359; |SKILL| 19; N 2,936; r̄ −3.4450%; SE 2.3852 pp;
  ē +4.8476 pp; ρ 7/12).
- **Holdout: 12 of 13 checks within tolerance.** m 86,266 vs 86,344 (0.09%); |SKILL| 69 vs 69; N 13,236 vs 13,231;
  r̄ −2.412% vs −2.402%; SE 1.224 vs 1.219 pp; ē +2.328 vs +2.338 pp.
- **One miss: ρ 45.2% (19/42) vs 47.6% (20/42), outside ±1.5 pp.** Reconciled down the ladder:
  - Rung: usable selection bets differ (17,566,615 vs 17,570,226). Entry bets for the affected wallets are identical.
  - Cause: **a bug in my code.** `select_wallets.py` cut S at `S 23:59:59+00`. S2 is the date 2025-12-31, so 14
    markets with `expiration_time` 2025-12-31 23:59:59.999 UTC belong in selection. Codex's reading (< 2026-01-01)
    is the protocol-correct one. Fold 1 has no such markets, which is why it matches exactly.
  - Effect: one borderline wallet swaps across the BH cutoff (7.70e-5). My SKILL set had 0xbacd00c9…
    (p⁺ 6.08e-5; not significant out of sample). The corrected set has 0xcdb1f1ef… (p⁺ 6.09e-5; significant out of
    sample, p 0.0013). Hence 19 vs 20 of 42.
  - Check: I reran only my selection with the corrected boundary, into scratch. That reads no 2026 outcomes, and the
    holdout files are untouched. Result: usable 17,570,083, m 86,343, **SKILL set identical to Codex's (69/69)**, PNL
    set identical. My per-wallet out-of-sample test on that set gives ρ = 20/42 = 47.6%.
  - Not tuned: the frozen holdout output `results/holdout_results.json` stays as scored. No verdict changes (ρ is
    ≥ 45% against a RANDOM P97.5 of 15–16% either way).
- **Reporting rule from here:** quote ρ as 48% (20 of 42), the protocol-correct value that both implementations
  agree on, and disclose the bug and the original 45%. Every other holdout number is quoted as scored; the two implementations differ by
  ≤ 0.01 pp at the precision quoted.
- **Verdict: SLOT A FINAL** (verified; one reconciled miss disclosed).
- Same `23:59:59` cut audited elsewhere: `anchor.py` (split C) and `exec_prices.py` (evaluation windows) have
  0 markets and 0 entries in the sub-second gap at their boundaries (trade timestamps are whole seconds). Only the
  selection cut was affected.

## 2026-11-24 ~01:20 ET — logged-bug rerun of the holdout (protocol §7), started before its result is known
- Correction to the 04:10 entry: "No verdict changes" was checked for persistence only. The copy cell was not rerun.
  Helper (c) (`helpers/c_check_A.md`) recomputed it post hoc with the corrected SKILL set and got
  −2.33% [−4.72, +0.07] (INCONCLUSIVE), against Codex's −2.40% [−4.79, −0.01] on the same 69 wallets.
- The bug is now fixed in the code (commit db3e7c0: `select_wallets.py` treats S as a whole day). The full holdout
  pipeline is rerun once into `out/holdout_r1/` (selection, execution prices, scoring) with no other change.
- Reporting rule, set now: both runs are shown side by side. The frozen run (`results/holdout_results.json`) stays as
  scored. The bug-fixed run is the corrected result. If the two labels differ, the paper and the pack say so, and
  they describe the one-hour copy label as borderline.

## 2026-11-24 ~02:40 ET — result of the logged-bug rerun (`out/holdout_r1/`, code db3e7c0)
Both runs, side by side (SKILL arm; return per $1, %, 95% CI; historical simulation):

| | Frozen run (as first scored) | Bug-fixed run (corrected result) | Codex, same 69 wallets |
|---|---|---|---|
| m eligible / SKILL | 86,266 / 69 | 86,343 / 69 | 86,344 / 69 |
| Own price, no fee | +6.04 [5.07, 7.01] | +6.05 [5.09, 7.01] | — |
| 1 min, fees | −2.63 [−3.46, −1.80] | −2.61 [−3.43, −1.80] | −2.62 |
| 1 min, no fee | −0.41 [−1.24, +0.41] | −0.40 [−1.22, +0.42] | — |
| **1 h, fees (primary)** | −2.41 [−4.81, −0.01], N 13,236 | **−2.33 [−4.72, +0.07]**, N 13,232 | −2.40 [−4.79, −0.01], N 13,231 |
| 1 h, LOW / SENS-1111 | upper +0.15 / −0.08 | upper +0.23 / +0.01 | upper +0.15 / below 0 |
| **Copy label** | NOT COPYABLE, fee-schedule-sensitive | **INCONCLUSIVE** | NOT COPYABLE, fee-schedule-sensitive |
| ē_OOS | +2.33 [1.97, 2.69] | +2.34 [1.98, 2.70] | +2.34 [1.98, 2.70] |
| ρ (RANDOM P97.5) | 19/42 (15.4%) | 20/42 (15.0%) | 20/42 (16.2%) |
| **Persistence label** | PERSISTENT | PERSISTENT | PERSISTENT |

- **Reading:** the one-hour copy verdict is borderline. Its CI upper bound sits within 0.07 points of zero in all
  three runs, and one bet decides the side. The corrected result is INCONCLUSIVE. Persistence and the one-minute
  result do not move.
- **My bug-fixed run vs Codex** on the same 69 wallets: N 13,232 vs 13,231; r̄ −2.327 vs −2.402. That is within the
  H4 tolerance (0.15 pp), but the labels differ, because the upper bound crosses zero in one run and not the other.
  The one-bet difference in executed bets was not chased further. Reported as is.
- **Reporting from here:** quote the corrected run. Call the one-hour label "INCONCLUSIVE (borderline)", and say that
  the frozen run and the recompute both give NOT COPYABLE. The one-minute result carries the copy conclusion.
