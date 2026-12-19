import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--summary", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    with args.summary.open(newline="", encoding="utf-8") as f:
        rows = {row["metric"]: row for row in csv.DictReader(f)}
    def stats(key):
        row = rows[key]
        if int(row["n"]) != 5:
            raise ValueError("expected five measured trials")
        return tuple(float(row[x]) for x in ("median", "minimum", "maximum"))
    fig, ax = plt.subplots(figsize=(5.2, 3.2), layout="constrained")
    for offset, method, label, color in [
            (-.18, "pointer", "Pointer only", "#527cb1"),
            (.18, "combined", "Combined", "#d69b44")]:
        values = [stats(f"{phase}_{method}_recovery_rate") for phase in ("before", "after")]
        med = [v[0] for v in values]
        errors = [[v[0]-v[1] for v in values], [v[2]-v[0] for v in values]]
        ax.bar([offset, 1+offset], med, .32, yerr=errors, capsize=3, color=color, label=label)
    ax.set(xticks=[0, 1], xticklabels=["Before VACUUM", "After VACUUM"],
           ylabel="Deleted records recovered (%)", ylim=(0, 110))
    ax.legend(frameon=False, loc="upper center", ncol=2)
    ax.grid(axis="y", alpha=.2)
    ax.set_axisbelow(True)
    fig.savefig(args.out, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
