#!/usr/bin/env python3
"""Plot the saved resolution-rate deltas as an AAAI single-column figure.

This script only reads the CSV produced by ``plot_resolution_delta_dumbbell.py``.
It does not scan or recompute any experiment logs.
"""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent
# Use a writable Matplotlib cache in restricted/runtime environments.
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "exports" / ".matplotlib"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, FixedLocator
import pandas as pd


# aaai2027.sty: textwidth=7.0in.
AAAI_TEXT_WIDTH_IN = 7.0
FIGURE_HEIGHT_IN = 2.35

MODEL_NAMES = {
    "gpt5": "GPT-5",
    "glm47": "GLM-4.7",
    "gemini": "Gemini-3-Pro",
}

METHODS = {
    "mem": "Post-hoc",
    "inline_use": "In-Traj",
    "std": "Raw-Traj",
}

VARIANTS = {
    "exact_195": "Full",
    "sim66_146": "High",
    "random_300": "Random",
}

# Keep color and shape redundant so the figure remains readable in grayscale.
GROUPS = {
    "source_pass": {
        "label": "Passed-Source",
        "color": "#0072B2",
        "marker": "o",
    },
    "source_not_pass": {
        "label": "Failed-Source",
        "color": "#D55E00",
        "marker": "D",
    },
}


def configure_style() -> None:
    """Use AAAI-compatible serif text and embedded vector fonts."""
    matplotlib.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            "font.size": 9,
            "axes.titlesize": 9,
            "axes.labelsize": 9,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "legend.fontsize": 9,
            "text.usetex": True,
            "text.latex.preamble": r"\usepackage[T1]{fontenc}\usepackage{newtxtext}",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.linewidth": 0.6,
            "lines.linewidth": 0.8,
        }
    )


def load_saved_data(csv_path: Path) -> pd.DataFrame:
    data = pd.read_csv(csv_path)
    required = {
        "model",
        "method",
        "variant",
        "source_group",
        "delta_percentage_points",
    }
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
    return data


def symmetric_limit(values: pd.Series) -> float:
    finite = pd.to_numeric(values, errors="coerce").dropna().abs()
    maximum = float(finite.max()) if len(finite) else 10.0
    return max(10.0, math.ceil(maximum / 10.0) * 10.0)


def plot_figure(data: pd.DataFrame, output_pdf: Path) -> None:
    configure_style()

    # Keep the saved CSV unchanged; select only the models shown in the figure.
    data = data.loc[data["model"].isin(MODEL_NAMES)].copy()

    models = [model for model in MODEL_NAMES if model in set(data["model"])]
    combinations = [
        (method, variant)
        for method in METHODS
        for variant in VARIANTS
    ]
    row_step = 0.80
    group_step = 2.80
    y_positions = {
        (method, variant): method_index * group_step + variant_index * row_step
        for method_index, method in enumerate(METHODS)
        for variant_index, variant in enumerate(VARIANTS)
    }
    y_labels = [VARIANTS[variant] for _, variant in combinations]
    group_centers = {
        method: method_index * group_step + row_step
        for method_index, method in enumerate(METHODS)
    }
    separators = [
        (2 * row_step + group_step) / 2,
        (group_step + 2 * row_step + 2 * group_step) / 2,
    ]
    limit = symmetric_limit(data["delta_percentage_points"])

    fig, axes = plt.subplots(
        1,
        len(models),
        figsize=(AAAI_TEXT_WIDTH_IN, FIGURE_HEIGHT_IN),
        sharex=True,
        sharey=True,
    )
    axes_list = list(axes)

    for axis, model in zip(axes_list, models):
        model_data = data[data["model"].eq(model)]

        axis.axvline(
            0,
            color="#555555",
            linewidth=0.8,
            linestyle=(0, (3, 2)),
            zorder=0,
        )

        for method, variant in combinations:
            y = y_positions[(method, variant)]
            pair = model_data[
                model_data["method"].eq(method)
                & model_data["variant"].eq(variant)
            ]
            values: dict[str, float] = {}

            for group, style in GROUPS.items():
                row = pair[pair["source_group"].eq(group)]
                if row.empty or pd.isna(row.iloc[0]["delta_percentage_points"]):
                    continue
                value = float(row.iloc[0]["delta_percentage_points"])
                values[group] = value
                axis.scatter(
                    value,
                    y,
                    s=19,
                    marker=style["marker"],
                    facecolor=style["color"],
                    edgecolor="white",
                    linewidth=0.45,
                    zorder=3,
                )

            if len(values) == 2:
                axis.plot(
                    [values["source_pass"], values["source_not_pass"]],
                    [y, y],
                    color="#8C8C8C",
                    linewidth=0.8,
                    zorder=1,
                )

        axis.set_title(MODEL_NAMES[model], pad=2.0, fontweight="semibold")
        axis.set_xlim(-limit, limit)
        axis.set_yticks(
            [y_positions[combination] for combination in combinations],
            labels=y_labels,
        )
        axis.xaxis.set_major_locator(FixedLocator([-limit, 0, limit]))
        axis.xaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"{value:.0f}")
        )
        axis.grid(axis="x", color="#D7D7D7", linewidth=0.5)
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.tick_params(axis="y", length=0, pad=1.5)
        axis.tick_params(axis="x", length=2.5, width=0.6, pad=1.5)
        for separator in separators:
            axis.axhline(separator, color="#CFCFCF", linewidth=0.6)

    # Shared y-axis: invert exactly once to put Post-hoc at the top.
    axes_list[0].invert_yaxis()

    # Multi-level y labels: variants are row labels; each method is shown once
    # as a vertical group label on the leftmost facet.
    for method, center in group_centers.items():
        axes_list[0].text(
            -0.40,
            center,
            METHODS[method],
            transform=axes_list[0].get_yaxis_transform(),
            rotation=90,
            ha="center",
            va="center",
            fontweight="semibold",
            clip_on=False,
        )

    handles = [
        Line2D(
            [0],
            [0],
            marker=style["marker"],
            linestyle="none",
            markerfacecolor=style["color"],
            markeredgecolor="white",
            markeredgewidth=0.45,
            markersize=5.0,
            label=style["label"],
        )
        for style in GROUPS.values()
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.55, 0.995),
        ncol=2,
        columnspacing=0.9,
        handletextpad=0.35,
        frameon=False,
        borderaxespad=0,
    )
    fig.supxlabel(r"$\Delta$ Resolution rate (\%)", x=0.55, y=0.020)
    fig.subplots_adjust(
        left=0.12,
        right=0.985,
        bottom=0.16,
        top=0.84,
        wspace=0.16,
    )
    # Avoid the adjacent +limit / -limit labels colliding in the narrow gutter.
    for axis in axes_list[:-1]:
        axis.get_xticklabels()[-1].set_visible(False)
    for axis in axes_list[1:]:
        axis.get_xticklabels()[0].set_visible(False)

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    output_png = output_pdf.with_suffix(".png")
    # Do not use bbox_inches="tight": preserve the native double-column width.
    fig.savefig(output_pdf, format="pdf")
    fig.savefig(output_png, format="png", dpi=300)
    plt.close(fig)

    # Matplotlib emits a PDF 1.4 header. Its generated content is valid in
    # PDF 1.5, which is the minimum version required by the AAAI 2027 kit.
    with output_pdf.open("r+b") as handle:
        if handle.read(8) == b"%PDF-1.4":
            handle.seek(0)
            handle.write(b"%PDF-1.5")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=ROOT / "exports" / "resolution-delta-dumbbell-data.csv",
        help="Previously generated plotting CSV.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "exports" / "resolution-delta-dumbbell-paper.pdf",
        help="Output PDF path; a 300-dpi PNG is written alongside it.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    csv_path = args.input if args.input.is_absolute() else ROOT / args.input
    output = args.output if args.output.is_absolute() else ROOT / args.output
    if output.suffix.lower() != ".pdf":
        output = output.with_suffix(".pdf")

    data = load_saved_data(csv_path)
    plot_figure(data, output)
    print(f"Input CSV: {csv_path}")
    print(f"PDF: {output}")
    print(f"PNG: {output.with_suffix('.png')}")


if __name__ == "__main__":
    main()
