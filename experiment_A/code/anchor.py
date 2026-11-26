"""PROTOCOL_A_v1 §3: anchor (paper-like persistence under random event halves) + calendar bridge.

Input: expA/out/agg (wallet x market fill-side P&L sums by trade month), months 2023-01..2025-12.
Output: expA/out/anchor.json
"""
import json, glob, duckdb, math, pathlib

D = "data/users_v1.3"
A = "experiment_A/out/agg"
OUT = pathlib.Path("experiment_A/out/anchor.json")
files = sorted(f for f in glob.glob(f"{A}/ym=*.parquet")
               if "202301" <= f.split("ym=")[1][:6] <= "202512")

con = duckdb.connect()
con.sql("SET threads=4; SET memory_limit='3GB'; SET preserve_insertion_order=false")
con.sql("SET temp_directory='experiment_A/out/duck_tmp'")
# §2.2 resolved: exactly one of the two tokens winner=true and the other false
con.sql(f"""CREATE TEMP TABLE resolved AS
  SELECT CAST(market_id AS VARCHAR) market_id FROM '{D}/predictions.parquet'
  WHERE n_outcomes = 2 AND negative_token IS NOT NULL
  GROUP BY market_id HAVING count(*) = 2 AND sum(CASE WHEN winner THEN 1 ELSE 0 END) = 1
     AND sum(CASE WHEN winner = false THEN 1 ELSE 0 END) = 1""")
con.sql(f"""CREATE TEMP TABLE we AS
  SELECT wallet, event_id, sum(pnl) Y, sum(sum_y2_fill) Q, sum(n_fills) n, sum(n_maker_fills) nm, min(first_ts) f
  FROM read_parquet({files!r}) a JOIN resolved USING (market_id)
  GROUP BY wallet, event_id""")
n_we = con.sql("SELECT count(*), count(DISTINCT wallet) FROM we").fetchall()[0]
con.sql("""CREATE TEMP TABLE we2 AS SELECT *,
  CASE WHEN substr(md5(wallet || '|' || event_id), 1, 1) IN ('0','1','2','3','4','5','6','7') THEN 1 ELSE 2 END AS pr,
  CASE WHEN f <= TIMESTAMPTZ '2025-06-30 23:59:59+00' THEN 1 ELSE 2 END AS pc
  FROM we""")
wm = con.sql("SELECT wallet, sum(nm)::DOUBLE/sum(n) maker_share FROM we GROUP BY wallet")
con.sql("CREATE TEMP TABLE wm AS SELECT * FROM wm")

ZC = {"0.05": 1.6448536269514722, "0.025": 1.959963984540054, "0.01": 2.3263478740408408}

def split_stats(part_col, excl_maker=False, per_event=False):
    zq = "Y*Y" if per_event else "Q"
    t = con.sql(f"""
      WITH p AS (
        SELECT wallet, {part_col} part, count(*) ne, sum(n) nf, sum(Y) sy, sum({zq}) szq, sum(Q) sq, sum(power(Q, 2)) sq2
        FROM we2 GROUP BY wallet, {part_col}
      ), w AS (
        SELECT wallet,
          max(CASE WHEN part=1 AND szq > 0 THEN sy / sqrt(szq) END) z1, max(CASE WHEN part=2 AND szq > 0 THEN sy / sqrt(szq) END) z2,
          bool_and(ne >= 10 AND nf >= 30 AND sq > 0 AND sq*sq/sq2 >= 5) ok, count(*) np
        FROM p GROUP BY wallet
      )
      SELECT w.* FROM w {'JOIN wm USING (wallet) WHERE wm.maker_share <= 0.5 AND' if excl_maker else 'WHERE'} ok AND np = 2
    """).fetchall()
    N = len(t)
    res = {"N_eligible": N}
    for a, zc in ZC.items():
        s1 = sum(1 for r in t if r[1] is not None and r[1] >= zc)
        s2 = sum(1 for r in t if r[2] is not None and r[2] >= zc)
        both = sum(1 for r in t if r[1] is not None and r[2] is not None and r[1] >= zc and r[2] >= zc)
        res[a] = {"skilled_part1": s1, "skilled_part2": s2, "both": both,
                  "persistence": both / s1 if s1 else None, "base_rate_part2": s2 / N if N else None}
    return res

out = {"protocol_sha256": "9b79a162f54ea47335ec93ecebe773bb3525aa3ab87fdc3e9c52c7241e3bc0d6",
       "n_wallet_event": n_we[0], "n_wallets": n_we[1], "agg_files": len(files)}
out["split_R"] = split_stats("pr")
out["split_C"] = split_stats("pc")
out["sens_R_per_event_flip"] = split_stats("pr", per_event=True)
out["sens_R_excl_maker_gt_0.5"] = split_stats("pr", excl_maker=True)
full = con.sql("""SELECT count(*) nw, sum(CASE WHEN sq > 0 AND sy/sqrt(sq) >= 1.6448536269514722 THEN 1 ELSE 0 END) ns
                  FROM (SELECT wallet, sum(Y) sy, sum(Q) sq FROM we GROUP BY wallet)""").fetchall()[0]
out["context_full_sample_share_z_ge_1.645"] = {"n_wallets": full[0], "n": full[1], "share": full[1] / full[0]}
p = out["split_R"]["0.05"]["persistence"]
alt = [out["split_R"][a]["persistence"] for a in ("0.025", "0.01")] + \
      [out[k]["0.05"]["persistence"] for k in ("sens_R_per_event_flip", "sens_R_excl_maker_gt_0.5")]
inb = lambda x: x is not None and 0.29 <= x <= 0.59
out["anchor_label"] = "ANCHOR-PASS" if inb(p) else ("ANCHOR-PARTIAL" if any(inb(x) for x in alt) else "ANCHOR-FAIL")
OUT.write_text(json.dumps(out, indent=1, default=str))
print(json.dumps(out, indent=1, default=str))
