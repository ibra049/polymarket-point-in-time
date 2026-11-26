# Independent expA implementation, before results

Inputs: frozen PROTOCOL_A_v1, clarification C1, permitted raw parquet only.
No captain code, intermediates or results are opened. No 2026 trade partition is
opened before the anchor/development output commit. Protocol SHA-256:
`9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6`.

Compute deviation: DuckDB is unavailable in the offline local environments/cache.
Use PyArrow/Pandas day chunks, hash-partitioned aggregates, NumPy/SciPy tests,
three Arrow/BLAS threads and a 2 GiB RSS guard instead. Temporary files only in
this worktree's ignored `out/`; enforce a 10 GB workspace compute ceiling.
No package download or other network activity. Cached packages copied into the
worktree venv: numpy 2.5.5, scipy 1.18.1, pyarrow 26.0.1, pandas 3.1.1, pytest.

Interpretations fixed before results:
- Trade event_id and wallet strings are used verbatim for anchor hashes.
- Selection PNL uses all 2024..S resolved fills with close_time<=S, as its explicit
  arm definition says; the expiration filter applies to selection entry bets.
- RANDOM seed 20261122, 500 draws, NumPy default_rng. The frozen protocol supplies
  no seed. Use the permitted md5 prefix 0/1/2 for ALL and the RANDOM pool to bound
  compute; retain the full eligible universe for m, BH and PNL ranking.
- A category/day sensitivity keeps the earliest valid usable selection bet,
  breaking simultaneous ties by event_id then token string.
- An unscored unresolved evaluation bet is counted separately; its executable
  primary return is set to -1 only in the required worst-case sensitivity.
- Missing quantities/zero denominators remain null. No author comparison can be
  performed because the handoff forbids opening author outputs; report that gap.

Pre-exposure conflict found 2026-11-22: Fold 1 lag windows ending on Jan 1–2,
2026 need price prints from partitions §4 says must stay unopened. Owner
clarification requested asynchronously. An execution guard blocks these reads
unless an explicit, committed owner price-only authorization is supplied.
Without that clarification, retain the anchor and selection outputs and report
DATA-BLOCKED rather than quietly changing the frozen evaluation sample.

Resume implementation correction, 2026-11-23 (before any headline output):
- Rebuild had no surviving intermediates in this worktree. Its first pass stopped
  during December 2025 at the existing 2 GiB RSS guard: 2,452,963,328 bytes.
  The complete-day dataframe plus fill-side/aggregation copies exceeded budget.
- Days above 250,000 raw rows now use eight disjoint, half-open three-hour
  windows. Timestamp ties stay together, so first-entry/token selection is
  preserved. Completed month markers are retained; incomplete month's derived
  shards are discarded before rebuilding so partial daily shards cannot double
  count the same fills. No raw file or frozen statistical rule changes.
- Original failure log is preserved as `out/expa/build_pre.log`; resumed build
  uses `out/expa/build_pre_resume.log`. No anchor or fold result existed at the
  correction, and no holdout trade partition or author output was opened.

Further resume resource correction (2026-11-23, before completed Fold 1):
See MEMORY_REVIEW.md and retained probe logs. All raw consumers use bounded time
windows. Token lookup uses Arrow rather than Pandas' Python-object index cache.
Run `cache-dimensions` in its own process once, then load those derived arrays in
analysis processes; protocol/source signatures are checked. This avoids retaining
metadata initialization overhead beside selection/evaluation working sets. No
statistical setting changes. The resource guard remains 2 GiB.
