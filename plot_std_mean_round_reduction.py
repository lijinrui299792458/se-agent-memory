#!/usr/bin/env python3
"""Plot mean-round reductions for Raw-Traj and competing methods.

The statistic is computed on paired tasks:

    reduction (%) = 100 * (mean(baseline) - mean(method)) / mean(baseline)

Positive values therefore mean fewer rounds than the baseline. The script reads
the per-run CSV produced by ``export_memory_source_pass_stats.py`` and writes an
AAAI single-column vector PDF plus a compact CSV containing the plotted values.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "exports" / ".matplotlib"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import MultipleLocator


# aaai2027.sty: textwidth=7.0in and columnsep=0.375in.
AAAI_COLUMN_WIDTH_IN = (7.0 - 0.375) / 2.0
FIGURE_HEIGHT_IN = 1.82

# DeepSeek-V3.2 (``ds32``) is intentionally excluded: its Raw-Traj run is
# invalid because of API-call failures, so neither Raw-Traj nor its competing
# bars should be interpreted as a valid method comparison.
MODEL_NAMES = {
    "gpt5": "GPT-5",
    "glm47": "GLM-4.7",
    "gemini": "Gemini-3-Pro",
}
MODEL_SEED_OFFSETS = {
    "gpt5": 0,
    "glm47": 200,
    "gemini": 300,
}

METHODS = {
    "mem": {
        "label": "Post-hoc",
        "color": "#9A9A9A",
        "edgecolor": "#666666",
        "hatch": "",
    },
    "inline_use": {
        "label": "In-Traj",
        "color": "#D0D0D0",
        "edgecolor": "#777777",
        "hatch": "////",
    },
    "std": {
        "label": "Raw-Traj",
        "color": "#0072B2",
        "edgecolor": "#005A8D",
        "hatch": "",
    },
}

REQUIRED_COLUMNS = {
    "model",
    "variant",
    "link_index",
    "target_instance_id",
    "method",
    "tot_step",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT
        / "exports"
        / "memory_source_pass"
        / "memory_source_pass_details.csv",
        help="Per-run experiment CSV.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "output" / "pdf" / "std_mean_round_reduction.pdf",
        help="Destination vector PDF.",
    )
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=ROOT / "exports" / "std_mean_round_reduction_summary.csv",
        help="Destination CSV for the plotted statistics.",
    )
    parser.add_argument(
        "--bootstrap-samples",
        type=int,
        default=5000,
        help="Number of paired bootstrap resamples for the 95%% CI.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=2027,
        help="Random seed for reproducible confidence intervals.",
    )
    return parser.parse_args()


def configure_style() -> None:
    """Use compact AAAI-compatible typography and embedded TrueType fonts."""
    matplotlib.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "Nimbus Roman", "DejaVu Serif"],
            "font.size": 8,
            "axes.labelsize": 8,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 8,
            "legend.fontsize": 7.5,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.linewidth": 0.6,
            "hatch.linewidth": 0.45,
            "savefig.transparent": False,
        }
    )


def load_paired_rounds(csv_path: Path) -> pd.DataFrame:
    data = pd.read_csv(csv_path)
    missing = REQUIRED_COLUMNS.difference(data.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")

    data = data.loc[data["model"].isin(MODEL_NAMES)].copy()
    data["tot_step"] = pd.to_numeric(data["tot_step"], errors="coerce")
    index = ["model", "variant", "link_index", "target_instance_id"]
    paired = data.pivot_table(
        index=index,
        columns="method",
        values="tot_step",
        aggfunc="first",
    )
    if "baseline" not in paired:
        raise ValueError("The input CSV has no baseline round counts.")
    return paired


def reduction_percent(baseline: np.ndarray, method: np.ndarray) -> float:
    baseline_mean = float(np.mean(baseline))
    if baseline_mean == 0:
        return float("nan")
    return 100.0 * (baseline_mean - float(np.mean(method))) / baseline_mean


def bootstrap_ci(
    baseline: np.ndarray,
    method: np.ndarray,
    samples: int,
    seed: int,
) -> tuple[float, float]:
    if samples <= 0 or len(baseline) < 2:
        return float("nan"), float("nan")

    rng = np.random.default_rng(seed)
    estimates = np.empty(samples, dtype=float)
    # Chunking keeps memory bounded even if the experiment table grows.
    chunk_size = 1000
    for start in range(0, samples, chunk_size):
        stop = min(start + chunk_size, samples)
        indices = rng.integers(
            0,
            len(baseline),
            size=(stop - start, len(baseline)),
        )
        baseline_means = baseline[indices].mean(axis=1)
        method_means = method[indices].mean(axis=1)
        estimates[start:stop] = (
            100.0 * (baseline_means - method_means) / baseline_means
        )

    low, high = np.percentile(estimates, [2.5, 97.5])
    return float(low), float(high)


def summarize(
    paired: pd.DataFrame,
    bootstrap_samples: int,
    seed: int,
) -> pd.DataFrame:
    rows: list[dict[str, float | int | str]] = []

    for model in MODEL_NAMES:
        if model not in paired.index.get_level_values("model"):
            continue
        model_data = paired.xs(model, level="model")

        for method_index, method in enumerate(METHODS):
            if method not in model_data:
                pairs = pd.DataFrame(columns=["baseline", method])
            else:
                pairs = model_data[["baseline", method]].dropna()

            if pairs.empty:
                rows.append(
                    {
                        "model": model,
                        "method": method,
                        "n_pairs": 0,
                        "baseline_mean_rounds": np.nan,
                        "method_mean_rounds": np.nan,
                        "reduction_percent": np.nan,
                        "ci95_low": np.nan,
                        "ci95_high": np.nan,
                    }
                )
                continue

            baseline = pairs["baseline"].to_numpy(dtype=float)
            method_values = pairs[method].to_numpy(dtype=float)
            estimate = reduction_percent(baseline, method_values)
            low, high = bootstrap_ci(
                baseline,
                method_values,
                bootstrap_samples,
                seed + MODEL_SEED_OFFSETS[model] + method_index,
            )
            rows.append(
                {
                    "model": model,
                    "method": method,
                    "n_pairs": len(pairs),
                    "baseline_mean_rounds": float(np.mean(baseline)),
                    "method_mean_rounds": float(np.mean(method_values)),
                    "reduction_percent": estimate,
                    "ci95_low": low,
                    "ci95_high": high,
                }
            )

    return pd.DataFrame(rows)


def plot(summary: pd.DataFrame, output_pdf: Path) -> None:
    configure_style()
    models = [
        model for model in MODEL_NAMES if model in set(summary["model"])
    ]

    figure, axis = plt.subplots(
        figsize=(AAAI_COLUMN_WIDTH_IN, FIGURE_HEIGHT_IN)
    )
    y_centers = np.arange(len(models), dtype=float)
    offsets = {
        "mem": -0.23,
        "inline_use": 0.0,
        "std": 0.23,
    }
    bar_height = 0.18

    finite = pd.to_numeric(
        summary["reduction_percent"], errors="coerce"
    ).dropna()
    minimum = min(-10.0, float(finite.min()) if len(finite) else 0.0)
    maximum = max(10.0, float(finite.max()) if len(finite) else 10.0)
    x_min = 5.0 * np.floor((minimum - 3.0) / 5.0)
    x_max = 10.0 * np.ceil((maximum + 8.0) / 10.0)

    axis.axvline(0, color="#4B4B4B", linewidth=0.75, zorder=1)
    axis.grid(
        axis="x",
        color="#D8D8D8",
        linewidth=0.45,
        zorder=0,
    )

    for method in METHODS:
        style = METHODS[method]
        values: list[float] = []
        lows: list[float] = []
        highs: list[float] = []
        positions: list[float] = []

        for model_index, model in enumerate(models):
            row = summary[
                summary["model"].eq(model) & summary["method"].eq(method)
            ]
            y = y_centers[model_index] + offsets[method]
            if row.empty or pd.isna(row.iloc[0]["reduction_percent"]):
                axis.text(
                    0.7,
                    y,
                    "n/a",
                    color="#777777",
                    fontsize=6.5,
                    fontstyle="italic",
                    va="center",
                    ha="left",
                )
                continue

            value = float(row.iloc[0]["reduction_percent"])
            low = float(row.iloc[0]["ci95_low"])
            high = float(row.iloc[0]["ci95_high"])
            values.append(value)
            lows.append(low)
            highs.append(high)
            positions.append(y)

        if not values:
            continue

        bars = axis.barh(
            positions,
            values,
            height=bar_height,
            color=style["color"],
            edgecolor=style["edgecolor"],
            linewidth=0.55,
            hatch=style["hatch"],
            zorder=2,
        )

        lower_errors = np.array(values) - np.array(lows)
        upper_errors = np.array(highs) - np.array(values)
        if np.isfinite(np.r_[lower_errors, upper_errors]).all():
            axis.errorbar(
                values,
                positions,
                xerr=np.vstack([lower_errors, upper_errors]),
                fmt="none",
                ecolor="#333333",
                elinewidth=0.65,
                capsize=1.7,
                capthick=0.65,
                zorder=3,
            )

        for bar, value, low, high in zip(bars, values, lows, highs):
            if value >= 0:
                x = high + 0.8
                horizontal_alignment = "left"
            else:
                x = low - 0.8
                horizontal_alignment = "right"
            axis.text(
                x,
                bar.get_y() + bar.get_height() / 2,
                f"{value:+.1f}",
                ha=horizontal_alignment,
                va="center",
                fontsize=6.5,
                color="#222222",
            )

    axis.set_xlim(x_min, x_max)
    axis.set_yticks(
        y_centers,
        labels=[MODEL_NAMES[model] for model in models],
    )
    # Tight, explicit vertical bounds minimize empty space around the groups.
    axis.set_ylim(len(models) - 0.43, -0.43)
    axis.xaxis.set_major_locator(MultipleLocator(20))
    axis.set_xlabel("Reduction in mean rounds vs. baseline (%)")
    axis.tick_params(axis="y", length=0, pad=3)
    axis.tick_params(axis="x", length=2.5, width=0.6, pad=2)
    axis.spines[["top", "right", "left"]].set_visible(False)

    legend_handles = [
        Patch(
            facecolor=style["color"],
            edgecolor=style["edgecolor"],
            linewidth=0.55,
            hatch=style["hatch"],
            label=style["label"],
        )
        for style in METHODS.values()
    ]
    axis.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=3,
        frameon=False,
        handlelength=1.25,
        columnspacing=1.0,
        handletextpad=0.4,
        borderaxespad=0,
    )

    figure.subplots_adjust(left=0.30, right=0.985, bottom=0.22, top=0.82)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(
        output_pdf,
        format="pdf",
        dpi=300,
        metadata={
            "Title": "Mean-round reduction of Raw-Traj and competing methods",
            "Creator": "Matplotlib",
        },
    )
    plt.close(figure)


def main() -> None:
    args = parse_args()
    if args.bootstrap_samples < 0:
        raise ValueError("--bootstrap-samples must be non-negative.")

    paired = load_paired_rounds(args.input)
    summary = summarize(paired, args.bootstrap_samples, args.seed)

    args.summary_output.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.summary_output, index=False, float_format="%.6f")
    plot(summary, args.output)

    printable = summary.copy()
    printable["model"] = printable["model"].map(MODEL_NAMES)
    printable["method"] = printable["method"].map(
        {key: value["label"] for key, value in METHODS.items()}
    )
    print(
        printable[
            [
                "model",
                "method",
                "n_pairs",
                "baseline_mean_rounds",
                "method_mean_rounds",
                "reduction_percent",
                "ci95_low",
                "ci95_high",
            ]
        ].to_string(index=False, float_format=lambda value: f"{value:.2f}")
    )
    print(f"\nSaved PDF: {args.output}")
    print(f"Saved CSV: {args.summary_output}")


if __name__ == "__main__":
    main()
