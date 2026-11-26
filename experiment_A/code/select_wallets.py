"""PROTOCOL_A_v1 §2.6, §4: selection at cut S -> eligible wallets, FAIR p-values, arms (SKILL, PNL, RANDOM pool, ALL).

Usage: python select_wallets.py fold1|holdout
Output: expA/out/<fold>/wallets.parquet, selection.json
Reads winner only for selection bets (entry <= S, close_time <= S, expiration_time <= S): all dated before 2026.
"""
import sys, json, glob, pathlib, duckdb, numpy as np, pandas as pd
from scipy.stats import norm

FOLD = sys.argv[1]
S = {"fold1": "2025-06-30", "holdout": "2025-12-31", "holdout_r1": "2025-12-31"}[FOLD]
SE = S + " 23:59:59.999999+00"  # bug fix 2026-11-23 (RUN_LOG): the whole day S counts; was 23:59:59
D = "data/users_v1.3"
E = "experiment_A/out/entry"
A = "experiment_A/out/agg"
OUT = pathlib.Path(f"experiment_A/out/{FOLD}"); OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
con.sql("SET threads=4; SET memory_limit='3GB'; SET preserve_insertion_order=false")
con.sql("SET temp_directory='experiment_A/out/duck_tmp'")
con.sql(f"""CREATE TEMP TABLE mk AS SELECT CAST(market_id AS VARCHAR) market_id, close_time, expiration_time, category
            FROM '{D}/markets.parquet'""")
con.sql(f"""CREATE TEMP TABLE resolved AS
  SELECT CAST(market_id AS VARCHAR) market_id FROM '{D}/predictions.parquet'
  WHERE n_outcomes = 2 AND negative_token IS NOT NULL
  GROUP BY market_id HAVING count(*) = 2 AND sum(CASE WHEN winner THEN 1 ELSE 0 END) = 1
     AND sum(CASE WHEN winner = false THEN 1 ELSE 0 END) = 1""")
con.sql(f"CREATE TEMP TABLE win AS SELECT prediction_id kappa, winner FROM '{D}/predictions.parquet' WHERE n_outcomes = 2")

# usable selection bets (valid, entry in [2024-01-01, S], scheduled and closed by S, resolved)
bets = con.sql(f"""
  SELECT e.wallet, e.event_id, e.ts, e.c, e.kappa, m.category, w.winner::INT W
  FROM read_parquet('{E}/entry_b*of8.parquet') e
  JOIN mk m ON m.market_id = CAST(e.market_id AS VARCHAR)
  JOIN resolved r ON r.market_id = m.market_id
  JOIN win w ON w.kappa = e.kappa
  WHERE e.ts >= TIMESTAMPTZ '2024-01-01 00:00:00+00' AND e.ts <= TIMESTAMPTZ '{SE}'
    AND e.c >= 0.05 AND e.c <= 0.95
    AND m.expiration_time <= TIMESTAMPTZ '{SE}' AND m.close_time <= TIMESTAMPTZ '{SE}'
""").df()
n_bets_total = len(bets)
cnt = bets.groupby("wallet").size()
elig = cnt[cnt >= 30].index
b = bets[bets.wallet.isin(elig)].sort_values(["wallet", "ts"])


sys.path.insert(0, str(pathlib.Path(__file__).parent))
from select_wallets_lib import pb_tail

rows = []
for w, g in b.groupby("wallet", sort=False):
    cs = g.c.to_numpy(); K = int(g.W.sum())
    pp, pm = pb_tail(cs, K)
    rows.append((w, len(cs), K, cs.sum(), pp, pm, min(1.0, 2 * min(pp, pm)), (K - cs.sum()) / len(cs)))
W = pd.DataFrame(rows, columns=["wallet", "n_sel", "K", "mu", "p_plus", "p_minus", "p2", "ebar_in"])
m = len(W)

# Benjamini-Hochberg q = 0.10 on p+
o = W.p_plus.sort_values()
thr = 0.10 * np.arange(1, m + 1) / m
passed = np.nonzero(o.to_numpy() <= thr)[0]
kmax = passed.max() + 1 if len(passed) else 0
W["skill"] = False
if kmax:
    W.loc[o.index[:kmax], "skill"] = True
nS = int(W.skill.sum())

# PNL arm: largest sum y over all fills 2024-01..S (trade months) in markets resolved with close_time <= S
months = [f for f in glob.glob(f"{A}/ym=*.parquet") if "202401" <= f.split("ym=")[1][:6] <= S[:7].replace("-", "")]
pnl = con.sql(f"""SELECT a.wallet, sum(a.pnl) pnl FROM read_parquet({months!r}) a
  JOIN resolved r ON r.market_id = a.market_id JOIN mk m ON m.market_id = a.market_id
  WHERE m.close_time <= TIMESTAMPTZ '{SE}' GROUP BY a.wallet""").df()
W = W.merge(pnl, on="wallet", how="left").fillna({"pnl": 0.0})
W["pnl_arm"] = False
top = W.sort_values(["pnl", "wallet"], ascending=[False, True]).head(nS).index
W.loc[top, "pnl_arm"] = True
bins = [30, 50, 100, 300, 1000, 10**12]
W["bin"] = pd.cut(W.n_sel, bins=bins, right=False, labels=False)

# BSW-style description
pi0 = min(1.0, (W.p2 > 0.5).sum() / (0.5 * m))
up = (W.K > W.mu); dn = (W.K < W.mu)
Splus = ((W.p2 <= 0.20) & up).mean(); Sminus = ((W.p2 <= 0.20) & dn).mean()
fdr = {str(gm): (pi0 * gm * m / max(1, (W.p_plus <= gm).sum())) for gm in (0.01, 0.05)}
# robustness: one bet per wallet per (category, UTC day), earliest
b1 = b.assign(day=b.ts.dt.floor("D")).drop_duplicates(["wallet", "category", "day"], keep="first")
rr = []
for w, g in b1.groupby("wallet", sort=False):
    if len(g) < 30: continue
    pp, pm = pb_tail(g.c.to_numpy(), int(g.W.sum()))
    rr.append((pp, min(1.0, 2 * min(pp, pm))))
R = pd.DataFrame(rr, columns=["pp", "p2"]); mr = len(R)
oo = np.sort(R.pp.to_numpy()); pr = np.nonzero(oo <= 0.10 * np.arange(1, mr + 1) / mr)[0]
rob = {"m": mr, "n_skill": int(pr.max() + 1) if len(pr) else 0,
       "pi0": min(1.0, (R.p2 > 0.5).sum() / (0.5 * mr)) if mr else None}

W.to_parquet(OUT / "wallets.parquet")
sel = {"fold": FOLD, "S": S, "usable_selection_bets_all_wallets": n_bets_total, "wallets_with_bets": int(len(cnt)),
       "m_eligible": m, "n_skill": nS, "bh_cutoff_p": float(o.iloc[kmax - 1]) if kmax else None,
       "pi0_hat": pi0, "skilled_share": max(0.0, Splus - 0.10 * pi0), "unskilled_share": max(0.0, Sminus - 0.10 * pi0),
       "est_fdr_at_gamma": fdr, "skill_and_pnl_over_pnl": float((W.skill & W.pnl_arm).sum() / max(1, nS)),
       "robust_one_bet_per_cat_day": rob,
       "skill_entry_price_mix": b[b.wallet.isin(W.wallet[W.skill])].c.describe().to_dict() if nS else None,
       "bin_counts": W.groupby("bin").size().to_dict(),
       "bin_counts_skill": W[W.skill].groupby("bin").size().to_dict()}
(OUT / "selection.json").write_text(json.dumps(sel, indent=1, default=str))
print(json.dumps(sel, indent=1, default=str))
