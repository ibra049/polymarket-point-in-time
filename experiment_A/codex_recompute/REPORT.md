Independent expA recompute — 2026-11-23

The test finds persistent excess wins on own entries and a negative one-hour copy return under PRIMARY fees. [Raw results](results.json) were committed at **c083754** before this report. Development was frozen at **59a7555**; final analysis code is **8c206fa**. The [frozen protocol](../PROTOCOL_A_v1.md) SHA-256 remains `9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6`.

Anchor: **ANCHOR-PASS**. H1: **43,240** eligible wallets, random-half persistence **34.4135%** (754/2,191). H2: calendar persistence **36.7615%** (168/457).

| Quantity | Fold 1 | Holdout |
|---|---:|---:|
| Eligible m | 29,359 | 86,344 |
| SKILL wallets | 19 | 69 |
| Scored executions, 1 h | 2,936 | 13,231 |
| Net mean return | −3.4450% | −2.4016% |
| Clustered SE | 2.3852 pp | 1.2190 pp |
| OOS excess win rate | +4.8476 pp | +2.3381 pp |
| ρ | 58.3333% (7/12) | 47.6190% (20/42) |

Holdout copy verdict: **NOT COPYABLE historical simulation fee-schedule-sensitive**. PRIMARY 95% CI: **[−4.7909%, −0.0123%]**. The evidence floor passes (41 wallets, 9,026 events, 75 execution days), as does the ALL negative control. One-minute mean: **−2.6175%**. PNL: **−3.1496%, NOT COPYABLE historical simulation**. SKILL−PNL: +0.7480 pp, CI [−1.2036, +2.6996] pp.

Fee sensitivities: SENS-1111 **−2.4657%, NOT COPYABLE historical simulation**; LOW **−2.2395%, INCONCLUSIVE historical simulation**, with CI [−4.6287%, +0.1497%]. PRIMARY alone decides. Persistence: **PERSISTENT**; excess CI [+1.9775, +2.6986] pp and ρ exceeds RANDOM P97.5=16.2492%. Descriptive Fold-1 verdicts: **INCONCLUSIVE historical simulation** for copying and **INCONCLUSIVE** for persistence, with insufficient wallet coverage.

Implementation: permitted parquet read-only; C1–C4 applied. PNL follows its explicit close-time rule; category/day ties keep the earliest bet. RANDOM uses 500 draws, seed 20261122; ALL/RANDOM use md5 prefixes 0/1/2. DuckDB was unavailable offline: PyArrow/Pandas, three threads and a 2 GiB RSS guard were used. Pre-result interpretations are in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).

Eight memory interruptions and their fixes are preserved in [MEMORY_REVIEW.md](MEMORY_REVIEW.md) and logs. Price/summary stages required logged recovery; holdout selection and outcome assembly ran once, with original hashes unchanged. **28 offline tests passed**; 1,206 partition timestamp audits found no mismatch. Observed compute span: **106m08s**, including recoveries; derived disk **5.15 GB**. JSON `runtime_seconds` measures the summary process only.

Comparison status: **INCONCLUSIVE**. Captain code/results stayed unopened; H1–H5 tolerance agreement and exact author-label agreement remain unverified. Full sensitivities, unresolved counts, breakdowns and provenance are in results.json and [RUN_AUDIT.json](RUN_AUDIT.json).
