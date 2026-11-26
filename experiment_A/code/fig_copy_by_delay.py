"""Figure: copy return per $1 by delay, SKILL / PNL / ALL arms, fold 1 and holdout. Reads expA/results/*_results.json."""
import json, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
R = {f: json.load(open(f"experiment_A/results/{f}_results.json")) for f in ("fold1", "holdout")}
lags = ["l0", "l1m", "l1h", "l1d"]; xt = ["own price,\nno fee", "1 min", "1 hour\n(primary)", "1 day"]
arms = [("SKILL", "Skill-selected (FDR)", "#2a78d6", "o"), ("PNL", "Top past P&L", "#eb6834", "s"),
        ("ALL", "All eligible", "#1baf7a", "^")]
plt.rcParams.update({"font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False})
fig, axs = plt.subplots(1, 2, figsize=(7.0, 2.9), sharey=True)
for ax, (f, title) in zip(axs, [("fold1", "Development: entries 2025-H2"), ("holdout", "Holdout (scored once): 2026-01-01 to 03-15")]):
    for k, (a, lab, col, mk) in enumerate(arms):
        c = [R[f]["cells"][f"{a}|{l}|PRIMARY"] for l in lags]
        x = [i + (k - 1) * 0.12 for i in range(4)]
        y = [100 * v["mean"] for v in c]
        e = [[100 * (v["mean"] - v["lo"]) for v in c], [100 * (v["hi"] - v["mean"]) for v in c]]
        ax.errorbar(x, y, yerr=e, color=col, marker=mk, ms=4.5, lw=1.5, capsize=0, elinewidth=1.2,
                    markeredgecolor="white", markeredgewidth=0.8, label=lab)
    ax.axhline(0, color="#8a8a85", lw=0.8)
    ax.set_xticks(range(4)); ax.set_xticklabels(xt); ax.set_title(title, fontsize=8.5, loc="left")
    ax.grid(axis="y", color="#e6e5e0", lw=0.6); ax.set_axisbelow(True)
    ax.tick_params(colors="#55554f"); [s.set_color("#8a8a85") for s in ax.spines.values()]
axs[0].set_ylabel("Return per \\$1 after fees (%), 95% CI")
axs[1].legend(frameon=False, loc="lower left", fontsize=7.5)
fig.tight_layout(rect=(0, 0, 1, 1))
for ext in ("pdf", "png"):
    fig.savefig(f"note_v2/fig_copy_by_delay.{ext}", dpi=200)
