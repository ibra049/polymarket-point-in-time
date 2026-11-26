"""Paper v2 figures 1-3 (figure 4 = expA/code/fig_copy_by_delay.py, copied here).
Inputs: public repo v1.0 (refs/polymarket-point-in-time @ a39adf8) and expA/results/*.json. Nothing else."""
import json, shutil, matplotlib
import pandas as pd
matplotlib.use("Agg"); import matplotlib.pyplot as plt

P = "."; REPO = f"{P}/refs/polymarket-point-in-time"; OUT = f"{P}/paper_v2"
BLUE, ORANGE, GREEN, GREY, INK, GRID = "#2a78d6", "#eb6834", "#1baf7a", "#8a8a85", "#55554f", "#e6e5e0"
plt.rcParams.update({"font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False})

def style(ax, grid="y"):
    ax.grid(axis=grid, color=GRID, lw=0.6); ax.set_axisbelow(True)
    ax.tick_params(colors=INK); [s.set_color(GREY) for s in ax.spines.values()]

def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(f"{OUT}/{name}.{ext}", dpi=200)

# Figure 1: the 38 material deadline edits, shift in days, grouped by event
d = pd.read_csv(f"{REPO}/deadline_edits/deadline_edits.csv")
m = d[d["class"].str.startswith("MATERIAL")].copy()
size = m.groupby("event_id").market_id.transform("size")
m["big"] = size >= 3
m = m.sort_values(["delta_days"]).reset_index(drop=True)
fig, ax = plt.subplots(figsize=(7.0, 2.4))
for big, mk, lab in [(False, "o", "event with 1-2 edited markets"), (True, "D", "event with 3+ edited markets (3 events)")]:
    s = m[m.big == big]
    col = [BLUE if v > 0 else ORANGE for v in s.delta_days]
    ax.scatter(s.index, s.delta_days, c=col, marker=mk, s=22, edgecolors="white", linewidths=0.6, zorder=3, label=lab)
ax.axhline(0, color=GREY, lw=0.8)
ax.set_yscale("symlog", linthresh=10); ax.set_ylim(-700, 700); ax.set_xlim(-1, 38)
ax.set_xticks([]); ax.set_xlabel("38 markets, sorted by shift (blue: later, 31; orange: earlier, 7)")
ax.set_ylabel("Deadline shift (days)")
style(ax)
h = [plt.Line2D([], [], marker="o", ls="", color=GREY, markeredgecolor="white", label="event with 1-2 edited markets"),
     plt.Line2D([], [], marker="D", ls="", color=GREY, markeredgecolor="white", label="event with 3+ edited markets (3 events)")]
ax.legend(handles=h, frameon=False, loc="upper left", fontsize=7.5)
fig.tight_layout(); save(fig, "fig1_deadline_edits")
assert len(m) == 38 and (m.delta_days > 0).sum() == 31 and m.event_id.nunique() == 20

# Figure 2: YES rate when a date field is >3 days early minus when it matches, with event-cluster CIs
r = json.load(open(f"{REPO}/date_fields/pn3b/PN-3b_result.json"))
rows = [("expiration_time\n(scheduled)", r["H1_expiration_time"]["D_EARLIER_minus_MATCH"], BLUE),
        ("close_time\n(realized)", r["H2_close_time"]["D_EARLIER_minus_MATCH"], ORANGE)]
fig, ax = plt.subplots(figsize=(4.2, 2.3))
for i, (lab, v, col) in enumerate(rows):
    D, (lo, hi) = 100 * v["D"], [100 * x for x in v["ci95"]]
    ax.errorbar([D], [i], xerr=[[D - lo], [hi - D]], fmt="o", color=col, ms=5, elinewidth=1.4, capsize=0,
                markeredgecolor="white")
    ax.text(hi + 1.5, i, f"{D:+.1f} pts", va="center", color=INK, fontsize=8)
ax.axvline(20, color=GREY, lw=0.9, ls="--"); ax.text(20.5, 1.42, "frozen 20-pt bar", color=INK, fontsize=7.5)
ax.axvline(0, color=GREY, lw=0.8)
ax.set_yticks([0, 1]); ax.set_yticklabels([x[0] for x in rows]); ax.set_ylim(-0.6, 1.7); ax.set_xlim(-2, 68)
ax.set_xlabel("YES-rate gap: field >3 days early vs. matching\n(points, 95% event-cluster CI)")
style(ax, "x"); fig.tight_layout(); save(fig, "fig2_date_fields")

# Figure 3: persistence, out-of-sample win rate minus price, by selection, both folds
R = {"fold1": json.load(open(f"{P}/experiment_A/results/fold1_results.json")),
     "holdout": json.load(open(f"{P}/experiment_A/results/holdout_r1_results.json"))}  # corrected run
fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.3), sharey=True)
arms = [("ebar_oos_SKILL", "Skill-selected", BLUE, "o"), ("ebar_oos_PNL", "Top past profit", ORANGE, "s"),
        ("ebar_oos_ALL", "All eligible", GREEN, "^")]
for ax, (f, title) in zip(axs, [("fold1", "Development: entries 2025-H2"), ("holdout", "Holdout (corrected run)")]):
    rd = R[f]["RANDOM_ebar_oos"]
    ax.axhspan(100 * rd["p2.5"], 100 * rd["p97.5"], color=GRID, zorder=0)
    for i, (k, lab, col, mk) in enumerate(arms):
        v = R[f][k]
        ax.errorbar([i], [100 * v["mean"]], yerr=[[100 * (v["mean"] - v["lo"])], [100 * (v["hi"] - v["mean"])]],
                    fmt=mk, color=col, ms=5, elinewidth=1.4, capsize=0, markeredgecolor="white")
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xticks(range(3)); ax.set_xticklabels([a[1] for a in arms]); ax.set_xlim(-0.5, 2.5)
    ax.set_title(title, fontsize=8.5, loc="left"); style(ax)
axs[0].set_ylabel("Win rate minus price paid\n(pts, own entries, 95% CI)")
axs[1].text(0.5, 100 * R["holdout"]["RANDOM_ebar_oos"]["p97.5"] - 0.12, "random draws,\n95% range", va="top",
            ha="center", fontsize=7.5, color=INK)
fig.tight_layout(); save(fig, "fig3_persistence")

# Figure 4: copy return by delay (same design as the v1.1 figure; holdout panel = corrected run)
lags = ["l0", "l1m", "l1h", "l1d"]; xt = ["own price,\nno fee", "1 min", "1 hour\n(primary)", "1 day"]
arms4 = [("SKILL", "Skill-selected", BLUE, "o"), ("PNL", "Top past profit", ORANGE, "s"), ("ALL", "All eligible", GREEN, "^")]
fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.9), sharey=True)
for ax, (f, title) in zip(axs, [("fold1", "Development: entries 2025-H2"), ("holdout", "Holdout: 2026-01-01 to 03-15")]):
    for k, (a, lab, col, mk) in enumerate(arms4):
        c = [R[f]["cells"][f"{a}|{l}|PRIMARY"] for l in lags]
        x = [i + (k - 1) * 0.12 for i in range(4)]
        y = [100 * v["mean"] for v in c]
        e = [[100 * (v["mean"] - v["lo"]) for v in c], [100 * (v["hi"] - v["mean"]) for v in c]]
        ax.errorbar(x, y, yerr=e, color=col, marker=mk, ms=4.5, lw=1.5, capsize=0, elinewidth=1.2,
                    markeredgecolor="white", markeredgewidth=0.8, label=lab)
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xticks(range(4)); ax.set_xticklabels(xt); ax.set_title(title, fontsize=8.5, loc="left"); style(ax)
axs[0].set_ylabel("Return per \\$1 after fees (%), 95% CI")
axs[1].legend(frameon=False, loc="lower left", fontsize=7.5)
fig.tight_layout(); save(fig, "fig4_copy_by_delay")
print("ok")
