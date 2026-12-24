"""
Draws the README charts from reports/model_evaluation.json, in a light and a dark version.

Usage: python scripts/plot_model_charts.py NEW_MODEL OLD_MODEL
"""
import argparse
import json
from pathlib import Path
from typing import Any, Dict

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
THEMES = {
    "light": {"surface": "#ffffff", "ink": "#1f2328", "soft": "#59636e", "grid": "#e4e7eb", "new": "#257de0",
              "old": "#f47230"},
    "dark": {"surface": "#0d1117", "ink": "#f0f6fc", "soft": "#9198a1", "grid": "#262c34", "new": "#338ced",
             "old": "#e76624"},
}


def percent(value: float, _: Any = None) -> str:
    text = f"{100 * value:.4f}".rstrip("0").rstrip(".")
    return f"{text}%"


def frame(theme: Dict[str, str], title: str, subtitle: str) -> Any:
    figure, axes = plt.subplots(figsize=(8.4, 4.6), facecolor=theme["surface"])
    axes.set_facecolor(theme["surface"])
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color(theme["grid"])
    axes.grid(axis="y", color=theme["grid"], linewidth=1)
    axes.set_axisbelow(True)
    axes.tick_params(colors=theme["soft"], length=0, labelsize=11)
    figure.text(0.02, 0.955, title, color=theme["ink"], fontsize=15, fontweight="bold", va="top")
    figure.text(0.02, 0.885, subtitle, color=theme["soft"], fontsize=11, va="top")
    figure.subplots_adjust(left=0.085, right=0.86, top=0.79, bottom=0.14)
    return figure, axes


def fraud_found(theme: Dict[str, str], new: Dict[str, Any], old: Dict[str, Any]) -> Any:
    figure, axes = frame(theme, "Check a few payments, find most of the fraud",
                         "Share of all fraud found when only the riskiest payments are checked. Unseen test period.")
    shares = [row["checked"] for row in new["caught_by_alerts"]]
    axes.plot(shares, shares, color=theme["soft"], linewidth=1.5, dashes=(4, 3))
    axes.text(0.55, 0.36, "Picking at\nrandom", color=theme["soft"], fontsize=10.5)
    for model, key, label in ((old, "old", "Old model"), (new, "new", "New model")):
        found = [row["fraud_found"] for row in model["caught_by_alerts"]]
        axes.plot(shares, found, color=theme[key], linewidth=2, solid_capstyle="round", label=label)
        at = shares.index(0.01)
        axes.plot([0.01], [found[at]], "o", color=theme[key], markersize=9, markeredgecolor=theme["surface"],
                  markeredgewidth=2)
        above = key == "new"
        axes.annotate(f"{found[at]:.0%}", (0.01, found[at]), xytext=(-10, 6) if above else (10, -6), color=theme["ink"],
                      textcoords="offset points", ha="right" if above else "left", va="bottom" if above else "top",
                      fontsize=12, fontweight="bold")
    axes.set_xscale("log")
    axes.set_xlim(shares[0], 1)
    axes.set_ylim(0, 1.02)
    axes.xaxis.set_major_formatter(FuncFormatter(percent))
    axes.xaxis.set_minor_formatter(FuncFormatter(lambda *_: ""))
    axes.yaxis.set_major_formatter(FuncFormatter(percent))
    axes.set_xlabel("Share of all payments checked (each step is ten times more)", color=theme["soft"], fontsize=11)
    axes.legend(loc="upper left", frameon=False, labelcolor=theme["ink"], fontsize=11)
    return figure


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("new")
    parser.add_argument("old")
    parser.add_argument("--report", type=Path, default=PROJECT_ROOT / "reports/model_evaluation.json")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "docs/assets")
    args = parser.parse_args()
    models = json.loads(args.report.read_text(encoding="utf-8"))["models"]
    plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "svg.fonttype": "path", "svg.hashsalt": "sentinel"})
    for name, theme in THEMES.items():
        figure = fraud_found(theme, models[args.new], models[args.old])
        figure.savefig(args.output_dir / f"model_fraud_found_{name}.svg", facecolor=theme["surface"],
                       metadata={"Date": None})
        plt.close(figure)


if __name__ == "__main__":
    main()
