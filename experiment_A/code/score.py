"""PROTOCOL_A_v1 §5–§7: score copy returns and persistence, arms, sensitivities, verdicts.

Usage: python score.py fold1 | python score.py holdout   (holdout needs expA/out/HOLDOUT_UNLOCK, created only after the
fold-1 code is frozen and committed; the holdout is run once).
Output: expA/out/<fold>/results.json
"""
import sys, json, pathlib, duckdb, numpy as np, pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).parent))

FOLD = sys.argv[1]
BASE = pathlib.Path("experiment_A/out")
OUT = BASE / FOLD
if FOLD.startswith("holdout"):
    assert (BASE / "HOLDOUT_UNLOCK").exists(), "holdout locked"
    assert not (OUT / "results.json").exists(), "holdout already scored once"
if FOLD == "holdout_r1":  # logged-bug rerun (protocol §7): only after the frozen holdout run exists
    assert (BASE / "holdout/results.json").exists()
D = "data/users_v1.3"
rng = np.random.default_rng(20261122)

con = duckdb.connect()
con.sql("SET threads=4; SET memory_limit='3GB'")
res_mk = set(r[0] for r in con.sql(f"""
  SELECT CAST(market_id AS VARCHAR) FROM '{D}/predictions.parquet'
  WHERE n_outcomes = 2 AND negative_token IS NOT NULL
  GROUP BY market_id HAVING count(*) = 2 AND sum(CASE WHEN winner THEN 1 ELSE 0 END) = 1
     AND sum(CASE WHEN winner = false THEN 1 ELSE 0 END) = 1""").fetchall())
win = con.sql(f"SELECT prediction_id kappa, winner::INT W FROM '{D}/predictions.parquet' WHERE n_outcomes = 2").df()

W = pd.read_parquet(OUT / "wallets.parquet")
B = pd.read_parquet(OUT / "evalbets_exec.parquet")
B["scored"] = B.market_id.isin(res_mk)
B = B.merge(win, on="kappa", how="left")
B.loc[~B.scored, "W"] = np.nan

FEES = {"PRIMARY": {"Sports": .05, "Finance": .05, "Tech": .05, "Politics": .05, "Crypto": .05, "Culture": .01,
                    "Weather": .01, None: .05},
        "SENS1111": {"Sports": .05, "Finance": .05, "Tech": .05, "Politics": .04, "Crypto": .07, "Culture": .01,
                     "Weather": .01, None: .05},
        "LOW": {"Sports": .05, "Finance": .05, "Tech": .05, "Politics": .01, "Crypto": .01, "Culture": .01,
                "Weather": .01, None: .05},
        "NOFEE": {}}
def phi(sched):
    f = FEES[sched]
    return B.category.map(lambda c: f.get(c if isinstance(c, str) else None, f.get(None, 0.0)) if f else 0.0)

LAGS = ["l0", "l1m", "l1h", "l1d"]

def cell(lag, sched="PRIMARY", slip=0.0, unit="ret", worst_case=False):
    """per-bet return frame for a cell: columns wallet, event_id, day, r, crypto."""
    if lag == "l0":
        p = B.c; ex = pd.Series(True, index=B.index); f = 0.0; day = B.ts.dt.floor("D")
    else:
        p = B["p_" + lag] + slip
        ex = B["p_" + lag].notna() & (B["p_" + lag] >= 0.05) & (B["p_" + lag] <= 0.95)
        f = phi(sched); day = B["ts_" + lag].dt.floor("D")
    if unit == "ret":
        r = B.W / p - 1 - f * (1 - p)
    else:
        r = (B.W - p) - f * p * (1 - p)
    keep = ex & (B.scored | worst_case)
    r = r.where(B.scored, -1.0)
    return pd.DataFrame({"wallet": B.wallet, "event_id": B.event_id, "day": day, "r": r,
                         "crypto": B.category == "Crypto", "c": B.c})[keep]

def clustered(df, w=None):
    if len(df) == 0:
        return {"n": 0, "mean": None, "se": None, "lo": None, "hi": None}
    w = np.ones(len(df)) if w is None else w
    sw = w.sum(); rbar = float((w * df.r).sum() / sw)
    out = {"n": int(len(df)), "mean": rbar, "events": int(df.event_id.nunique()), "days": int(df.day.nunique()),
           "wallets": int(df.wallet.nunique())}
    V = []
    for g in ("event_id", "day"):
        u = pd.Series(w * (df.r.to_numpy() - rbar) / sw).groupby(df[g].to_numpy()).sum()
        G = len(u); V.append(G / (G - 1) * float((u ** 2).sum()) if G > 1 else np.nan)
    se = float(np.sqrt(np.nanmax(V))); out.update(se=se, lo=rbar - 1.96 * se, hi=rbar + 1.96 * se,
                                                   V_event=V[0], V_day=V[1])
    return out

def diff(dfa, dfb):
    ra, rb = dfa.r.mean(), dfb.r.mean(); na, nb = len(dfa), len(dfb)
    V = []
    for g in ("event_id", "day"):
        ua = ((dfa.r - ra) / na).groupby(dfa[g]).sum(); ub = ((dfb.r - rb) / nb).groupby(dfb[g]).sum()
        u = ua.sub(ub, fill_value=0.0); G = len(u)
        V.append(G / (G - 1) * float((u ** 2).sum()))
    se = float(np.sqrt(max(V))); d = float(ra - rb)
    return {"diff": d, "se": se, "lo": d - 1.96 * se, "hi": d + 1.96 * se}

arms = {"SKILL": set(W.wallet[W.skill]), "PNL": set(W.wallet[W.pnl_arm]), "ALL": set(W.wallet)}
def arm(df, a): return df[df.wallet.isin(arms[a])]
def wallet_equal(df):
    n = df.groupby("wallet").r.transform("size"); d = df[n >= 5]
    return clustered(d, 1.0 / d.groupby("wallet").r.transform("size").to_numpy())

res = {"fold": FOLD, "m_eligible": len(W), "n_skill": len(arms["SKILL"]), "n_pnl": len(arms["PNL"]),
       "eval_bets_all_eligible": int(len(B)), "eval_bets_scored": int(B.scored.sum()),
       "eval_bets_unscored": int((~B.scored).sum()), "cells": {}}
for a in ("SKILL", "PNL", "ALL"):
    nb = int(B.wallet.isin(arms[a]).sum())
    for lag in LAGS:
        df = arm(cell(lag), a)
        k = f"{a}|{lag}|PRIMARY"
        res["cells"][k] = clustered(df)
        res["cells"][k]["coverage"] = len(df) / max(1, int((B.wallet.isin(arms[a]) & B.scored).sum()))
        res["cells"][k]["crypto"] = clustered(df[df.crypto]); res["cells"][k]["non_crypto"] = clustered(df[~df.crypto])
    for s in ("SENS1111", "LOW", "NOFEE"):
        res["cells"][f"{a}|l1h|{s}"] = clustered(arm(cell("l1h", s), a))
        res["cells"][f"{a}|l1m|{s}"] = clustered(arm(cell("l1m", s), a))
    res["cells"][f"{a}|l1h|PRIMARY|slip1c"] = clustered(arm(cell("l1h", slip=0.01), a))
    res["cells"][f"{a}|l1h|PRIMARY|wallet_equal"] = wallet_equal(arm(cell("l1h"), a))
    res["cells"][f"{a}|l1h|PRIMARY|worst_case_unscored"] = clustered(arm(cell("l1h", worst_case=True), a))
    res["cells"][f"{a}|l1h|PRIMARY|cents_per_share"] = clustered(arm(cell("l1h", unit="cents"), a))
res["SKILL_minus_PNL|l1h"] = diff(arm(cell("l1h"), "SKILL"), arm(cell("l1h"), "PNL"))
res["SKILL_minus_PNL|l0"] = diff(arm(cell("l0"), "SKILL"), arm(cell("l0"), "PNL"))

# persistence (own entries, L=0): ebar_OOS = mean (W - c), rho
from select_wallets_lib import pb_tail
own = B[B.scored].assign(r=lambda x: x.W - x.c, day=lambda x: x.ts.dt.floor("D"))
res["ebar_oos_SKILL"] = clustered(arm(own, "SKILL"))
res["ebar_oos_PNL"] = clustered(arm(own, "PNL"))
res["ebar_oos_ALL"] = clustered(arm(own, "ALL"))
def rho_of(wallets):
    g = own[own.wallet.isin(wallets)].groupby("wallet")
    ps = [pb_tail(x.c.to_numpy(), int(x.W.sum()))[0] for _, x in g if len(x) >= 20]
    return (float(np.mean(np.array(ps) <= 0.05)) if ps else None), len(ps)
rho, nrho = rho_of(arms["SKILL"])
res["rho_SKILL"] = rho; res["rho_SKILL_n_wallets_ge20"] = nrho
res["ebar_in_of_rho_wallets"] = float(W[W.wallet.isin(set(own[own.wallet.isin(arms['SKILL'])].groupby('wallet').filter(lambda x: len(x) >= 20).wallet))].ebar_in.mean()) if nrho else None
res["rho_PNL"] = rho_of(arms["PNL"])[0]

# RANDOM arm: 500 activity-matched draws (each SKILL wallet -> eligible non-SKILL wallet in the same bin)
prim = cell("l1h"); pw = prim.groupby("wallet").r.agg(["sum", "size"])
NS = W[~W.skill]; skb = W[W.skill].bin.value_counts()
own_g = {w: x for w, x in own.groupby("wallet")}
draw_r, draw_rho, draw_e = [], [], []
pcache = {}
for i in range(500):
    pick = []
    for bn, k in skb.items():
        pool = NS.wallet[NS.bin == bn].to_numpy()
        if len(pool) == 0: continue
        pick += list(rng.choice(pool, size=k, replace=len(pool) < k))
    s = pw.reindex(pick).dropna()
    draw_r.append(float(s["sum"].sum() / s["size"].sum()) if s["size"].sum() else np.nan)
    ps, es, en = [], 0.0, 0
    for w in pick:
        x = own_g.get(w)
        if x is None: continue
        es += float((x.W - x.c).sum()); en += len(x)
        if len(x) >= 20:
            if w not in pcache: pcache[w] = pb_tail(x.c.to_numpy(), int(x.W.sum()))[0]
            ps.append(pcache[w])
    draw_rho.append(float(np.mean(np.array(ps) <= 0.05)) if ps else np.nan)
    draw_e.append(es / en if en else np.nan)
q = lambda a, p: float(np.nanpercentile(a, p))
res["RANDOM|l1h|PRIMARY"] = {"mean": float(np.nanmean(draw_r)), "p2.5": q(draw_r, 2.5), "p97.5": q(draw_r, 97.5)}
res["RANDOM_rho"] = {"mean": float(np.nanmean(draw_rho)), "p2.5": q(draw_rho, 2.5), "p97.5": q(draw_rho, 97.5)}
res["RANDOM_ebar_oos"] = {"mean": float(np.nanmean(draw_e)), "p2.5": q(draw_e, 2.5), "p97.5": q(draw_e, 97.5)}

# verdict inputs (§7)
P = res["cells"]["SKILL|l1h|PRIMARY"]; A_ = res["cells"]["ALL|l1h|PRIMARY"]
E = (P["n"] > 0 and P["wallets"] >= 30 and P["n"] >= 2000 and P["events"] >= 300 and P["days"] >= 30)
f_ok = A_["n"] > 0 and A_["lo"] <= 0
cond = {"E": bool(E), "a_lo_gt_0": P["n"] > 0 and P["lo"] > 0, "c_wallet_equal_gt_0":
        (res["cells"]["SKILL|l1h|PRIMARY|wallet_equal"]["mean"] or -1) > 0,
        "d_slip_gt_0": (res["cells"]["SKILL|l1h|PRIMARY|slip1c"]["mean"] or -1) > 0,
        "e_above_random_p97.5": P["n"] > 0 and P["mean"] > res["RANDOM|l1h|PRIMARY"]["p97.5"], "f_negative_control": bool(f_ok)}
res["conditions"] = cond
def copy_label(Pc, cnd, fold1_mean):
    if cnd["E"] and cnd["f_negative_control"] and cnd["a_lo_gt_0"] and (fold1_mean is not None and fold1_mean > 0) \
       and cnd["c_wallet_equal_gt_0"] and cnd["d_slip_gt_0"] and cnd["e_above_random_p97.5"]:
        return "COPYABLE"
    if cnd["E"] and cnd["f_negative_control"] and Pc["hi"] < 0:
        return "NOT COPYABLE"
    return "INCONCLUSIVE"
fold1_mean = None
if FOLD.startswith("holdout"):
    fold1_mean = json.loads((BASE / "fold1/results.json").read_text())["cells"]["SKILL|l1h|PRIMARY"]["mean"]
else:
    fold1_mean = P["mean"]  # condition (b) is self-referential in fold 1; label there is descriptive only
res["copy_label"] = copy_label(P, cond, fold1_mean) + " (historical simulation)"
# fee-schedule sensitivity of the label
for s in ("SENS1111", "LOW"):
    Ps = res["cells"][f"SKILL|l1h|{s}"]; As = res["cells"][f"ALL|l1h|{s}"]
    cs = dict(cond, a_lo_gt_0=Ps["n"] > 0 and Ps["lo"] > 0, f_negative_control=As["n"] > 0 and As["lo"] <= 0)
    res[f"copy_label_{s}"] = copy_label(Ps, cs, fold1_mean)
if any(res[f"copy_label_{s}"] != res["copy_label"].split(" (")[0] for s in ("SENS1111", "LOW")):
    res["copy_label"] += " fee-schedule-sensitive"
# persistence verdict
eo = res["ebar_oos_SKILL"]
if nrho < 30: pl = "INCONCLUSIVE"
elif eo["lo"] > 0 and rho is not None and rho > res["RANDOM_rho"]["p97.5"]: pl = "PERSISTENT"
elif eo["hi"] < 0.01: pl = "NOT PERSISTENT"
else: pl = "INCONCLUSIVE"
res["persistence_label"] = pl
(OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
print(json.dumps({k: res[k] for k in ("copy_label", "persistence_label", "conditions", "n_skill", "m_eligible")}, indent=1, default=str))
