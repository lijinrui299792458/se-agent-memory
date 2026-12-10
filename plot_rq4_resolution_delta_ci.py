#!/usr/bin/env python3
"""Recreate the two RQ4 resolution-delta figures with 95% confidence intervals.

For each experiment link, the paired observation is

    100 * (method_pass - baseline_pass)

where pass/fail is binary. Point estimates are the mean paired difference in
percentage points. Confidence intervals use a paired percentile bootstrap over
the experiment links, preserving the method/baseline pairing.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "exports" / ".matplotlib"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator

import export_inline_delta_resolution_latex as source


AAAI_COLUMN_WIDTH_IN = (7.0 - 0.375) / 2.0
FIGURE_HEIGHT_IN = 2.48

MODELS = {
    "gpt5": {
        "label": "GPT-5",
        "run_root": "play",
        "baseline": "play/pro_baseline_again",
    },
    "gemini": {
        "label": "Gemini 3 Pro",
        "run_root": "gemini",
        "baseline": "gemini/pro_baseline",
    },
    "glm47": {
        "label": "GLM-4.7",
        "run_root": "glm47",
        "baseline": "glm47/pro_baseline",
    },
    "ds32": {
        "label": "DeepSeek-3.2",
        "run_root": "ds32",
        "baseline": "ds32/pro_baseline",
    },
}

METHODS = {
    "memory": {
        "label": "Post-hoc",
        "run_suffix": "",
        "color": "#0072B2",
        "marker": "o",
        "linestyle": "-",
    },
    "inline": {
        "label": "In-Traj",
        "run_suffix": "_inline_use",
        "color": "#D55E00",
        "marker": "s",
        "linestyle": "--",
    },
    "std": {
        "label": "Raw-Traj",
        "run_suffix": "_std",
        "color": "#009E73",
        "marker": "^",
        "linestyle": ":",
    },
}

FIGURE_SPECS = {
    "rq4-1": {
        "variants": (
            ("random_300", "Random"),
            ("sim66_146", "High"),
            ("exact_195", "Full"),
        ),
        "methods": ("memory", "inline", "std"),
        "excluded": {("ds32", "std")},
    },
    "rq4-2": {
        "variants": (
            ("multirnd_300", "Multi-\nRandom"),
            ("multi_74", "Multi-\nCoverage"),
        ),
        "methods": ("memory", "inline"),
        "excluded": set(),
    },
}

_JSON_SCALAR = r'("(?:\\.|[^"\\])*"|null|-?\d+(?:\.\d+)?)'


@dataclass(frozen=True)
class Result:
    found: bool
    value: str | None = None


def extract_scalar(text: str, key: str) -> Any:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*{_JSON_SCALAR}', text)
    return json.loads(match.group(1)) if match else None


class DirectLogStore:
    """Open only requested result files instead of indexing large directories."""

    def __init__(self, run: str):
        self.log_dir = ROOT / f"out_{run}" / "log"

    @lru_cache(maxsize=None)
    def get(self, run_id: str) -> Result:
        for candidate in dict.fromkeys((run_id, run_id[:220])):
            for serial in range(9, 0, -1):
                path = self.log_dir / f"{candidate}_{serial}.json"
                long_path = source.long_path(path)
                if not os.path.isfile(long_path):
                    continue
                with open(
                    long_path,
                    encoding="utf-8",
                    errors="replace",
                ) as handle:
                    header = handle.read(16_384)
                result_text = header.split('"metrics"', 1)[0]
                return Result(
                    found=True,
                    value=extract_scalar(result_text, "val"),
                )
        return Result(found=False)


@lru_cache(maxsize=None)
def direct_log_store(run: str) -> DirectLogStore:
    return DirectLogStore(run)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bootstrap-samples",
        type=int,
        default=10_000,
        help="Number of paired bootstrap resamples used for each 95%% CI.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=2027,
        help="Random seed for reproducible confidence intervals.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "output" / "pdf",
        help="Directory for final PDF and PNG figures.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "exports",
        help="Directory for the plotted statistics as CSV files.",
    )
    parser.add_argument(
        "--reuse-data",
        action="store_true",
        help="Redraw from existing CSV files without rereading experiment logs.",
    )
    return parser.parse_args()


def configure_style() -> None:
    matplotlib.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "Nimbus Roman", "DejaVu Serif"],
            "font.size": 7.5,
            "axes.titlesize": 9.5,
            "axes.labelsize": 8.5,
            "xtick.labelsize": 7.5,
            "ytick.labelsize": 7.5,
            "legend.fontsize": 7.5,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.linewidth": 0.65,
            "lines.linewidth": 1.15,
            "lines.markersize": 4.4,
            "savefig.transparent": False,
        }
    )


def load_links(variant: str) -> list[tuple[Any, str]]:
    path = ROOT / "subjects" / f"memory_link_{variant}.json"
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return [(memory, target) for memory, target in data]


def experiment_id(index: int, memory: Any, target: str) -> str:
    # Multi-source runs omit the source list from the composite identifier.
    if isinstance(memory, list):
        return f"{index}--{target}"
    return f"{index}--{target}--{memory}"


def is_pass(result: Result) -> float:
    return float(result.value == "pass")


def paired_bootstrap_ci(
    differences: np.ndarray,
    samples: int,
    seed: int,
) -> tuple[float, float]:
    if len(differences) == 0:
        return math.nan, math.nan
    if samples <= 0 or len(differences) == 1:
        estimate = float(differences.mean() * 100.0)
        return estimate, estimate

    rng = np.random.default_rng(seed)
    bootstrap = np.empty(samples, dtype=float)
    chunk_size = 1000
    for start in range(0, samples, chunk_size):
        stop = min(start + chunk_size, samples)
        indices = rng.integers(
            0,
            len(differences),
            size=(stop - start, len(differences)),
        )
        bootstrap[start:stop] = differences[indices].mean(axis=1) * 100.0
    low, high = np.percentile(bootstrap, [2.5, 97.5])
    return float(low), float(high)


def summarize_figure(
    figure_key: str,
    bootstrap_samples: int,
    seed: int,
) -> pd.DataFrame:
    spec = FIGURE_SPECS[figure_key]
    rows: list[dict[str, Any]] = []
    point_seed = seed

    for model_key, model in MODELS.items():
        baseline_store = direct_log_store(model["baseline"])
        for variant, variant_label in spec["variants"]:
            links = load_links(variant)
            for method_key in spec["methods"]:
                method = METHODS[method_key]
                excluded = (model_key, method_key) in spec["excluded"]
                run = (
                    f"{model['run_root']}/pro_{variant}"
                    f"{method['run_suffix']}"
                )
                method_store = direct_log_store(run)
                paired_values: list[float] = []
                method_found = 0
                baseline_found = 0

                for index, (memory, target) in enumerate(links):
                    current = method_store.get(
                        experiment_id(index, memory, target)
                    )
                    baseline = baseline_store.get(target)
                    method_found += int(current.found)
                    baseline_found += int(baseline.found)
                    if current.found and baseline.found:
                        paired_values.append(is_pass(current) - is_pass(baseline))

                values = np.asarray(paired_values, dtype=float)
                estimate = (
                    float(values.mean() * 100.0)
                    if len(values) and not excluded
                    else math.nan
                )
                if len(values) and not excluded:
                    ci_low, ci_high = paired_bootstrap_ci(
                        values,
                        bootstrap_samples,
                        point_seed,
                    )
                else:
                    ci_low, ci_high = math.nan, math.nan
                point_seed += 1

                rows.append(
                    {
                        "figure": figure_key,
                        "model": model_key,
                        "model_label": model["label"],
                        "method": method_key,
                        "method_label": method["label"],
                        "variant": variant,
                        "variant_label": variant_label.replace("\n", " "),
                        "run": run,
                        "expected_n": len(links),
                        "method_found_n": method_found,
                        "baseline_found_n": baseline_found,
                        "paired_n": len(values),
                        "delta_percentage_points": estimate,
                        "ci95_low": ci_low,
                        "ci95_high": ci_high,
                        "ci_method": (
                            f"paired percentile bootstrap "
                            f"({bootstrap_samples} resamples)"
                        ),
                        "excluded_from_figure": excluded,
                    }
                )

    return pd.DataFrame(rows)


def y_axis_limit(data: pd.DataFrame) -> float:
    interval_values = pd.concat(
        [
            pd.to_numeric(data["ci95_low"], errors="coerce"),
            pd.to_numeric(data["ci95_high"], errors="coerce"),
        ]
    ).dropna()
    maximum = float(interval_values.abs().max()) if len(interval_values) else 10.0
    return max(10.0, math.ceil((maximum + 1.0) / 10.0) * 10.0)


def plot_figure(
    figure_key: str,
    data: pd.DataFrame,
    output_pdf: Path,
) -> None:
    configure_style()
    spec = FIGURE_SPECS[figure_key]
    x = np.arange(len(spec["variants"]), dtype=float)
    x_labels = [label for _, label in spec["variants"]]
    y_limit = y_axis_limit(data)

    figure, axes = plt.subplots(
        2,
        2,
        figsize=(AAAI_COLUMN_WIDTH_IN, FIGURE_HEIGHT_IN),
        sharex=True,
        sharey=True,
    )

    for axis, (model_key, model) in zip(axes.flat, MODELS.items()):
        model_data = data[data["model"].eq(model_key)]
        axis.axhline(0, color="#555555", linewidth=0.7, zorder=0)
        axis.grid(
            axis="y",
            color="#D7D7D7",
            linewidth=0.45,
            zorder=0,
        )

        for method_key in spec["methods"]:
            method = METHODS[method_key]
            method_data = (
                model_data[model_data["method"].eq(method_key)]
                .set_index("variant")
                .reindex([variant for variant, _ in spec["variants"]])
            )
            values = pd.to_numeric(
                method_data["delta_percentage_points"], errors="coerce"
            ).to_numpy(dtype=float)
            lows = pd.to_numeric(
                method_data["ci95_low"], errors="coerce"
            ).to_numpy(dtype=float)
            highs = pd.to_numeric(
                method_data["ci95_high"], errors="coerce"
            ).to_numpy(dtype=float)
            valid = np.isfinite(values) & np.isfinite(lows) & np.isfinite(highs)
            if not valid.any():
                continue

            axis.plot(
                x[valid],
                values[valid],
                color=method["color"],
                marker=method["marker"],
                linestyle=method["linestyle"],
                markeredgecolor="white",
                markeredgewidth=0.35,
                zorder=3,
            )
            axis.errorbar(
                x[valid],
                values[valid],
                yerr=np.vstack(
                    [
                        values[valid] - lows[valid],
                        highs[valid] - values[valid],
                    ]
                ),
                fmt="none",
                ecolor=method["color"],
                elinewidth=0.75,
                capsize=1.8,
                capthick=0.75,
                zorder=2,
            )

        axis.set_title(model["label"], pad=1.5, fontweight="bold")
        edge_padding = 0.18 if figure_key == "rq4-2" else 0.08
        axis.set_xlim(-edge_padding, len(x) - 1 + edge_padding)
        axis.set_ylim(-y_limit, y_limit)
        axis.yaxis.set_major_locator(MultipleLocator(10))
        axis.yaxis.set_major_formatter(
            FuncFormatter(lambda value, _: f"{value:.0f}%")
        )
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(axis="both", length=2.5, width=0.65, pad=1.5)
        if figure_key == "rq4-2":
            axis.tick_params(axis="x", labelsize=7.0)
        axis.set_xticks(x, labels=x_labels)

    handles = [
        Line2D(
            [0],
            [0],
            color=METHODS[key]["color"],
            marker=METHODS[key]["marker"],
            linestyle=METHODS[key]["linestyle"],
            markeredgecolor="white",
            markeredgewidth=0.35,
            label=METHODS[key]["label"],
        )
        for key in spec["methods"]
    ]
    figure.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.58, 0.998),
        ncol=len(handles),
        frameon=False,
        columnspacing=0.9,
        handlelength=1.7,
        handletextpad=0.35,
        borderaxespad=0,
    )
    figure.supylabel(
        r"$\Delta$ resolution rate (pp)",
        x=0.018,
        y=0.49,
    )
    figure.supxlabel(
        "Experience-Transfer Settings",
        x=0.58,
        y=0.015,
    )
    figure.subplots_adjust(
        left=0.20,
        right=0.985,
        bottom=0.21,
        top=0.82,
        wspace=0.29 if figure_key == "rq4-2" else 0.24,
        hspace=0.30,
    )

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(
        output_pdf,
        format="pdf",
        metadata={
            "Title": f"{figure_key} resolution-rate delta with 95% CI",
            "Creator": "Matplotlib",
        },
    )
    figure.savefig(output_pdf.with_suffix(".png"), dpi=300)
    plt.close(figure)


def main() -> None:
    args = parse_args()
    if args.bootstrap_samples < 0:
        raise ValueError("--bootstrap-samples must be non-negative.")

    output_dir = (
        args.output_dir
        if args.output_dir.is_absolute()
        else ROOT / args.output_dir
    )
    data_dir = (
        args.data_dir if args.data_dir.is_absolute() else ROOT / args.data_dir
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    for figure_index, figure_key in enumerate(FIGURE_SPECS):
        csv_path = data_dir / f"{figure_key}-resolution-delta-ci.csv"
        pdf_path = output_dir / f"{figure_key}-resolution-delta-ci.pdf"
        if args.reuse_data:
            if not csv_path.is_file():
                raise FileNotFoundError(
                    f"Cannot reuse missing statistics file: {csv_path}"
                )
            summary = pd.read_csv(csv_path)
        else:
            summary = summarize_figure(
                figure_key,
                args.bootstrap_samples,
                args.seed + figure_index * 10_000,
            )
            summary.to_csv(csv_path, index=False, encoding="utf-8-sig")
        plot_figure(figure_key, summary, pdf_path)

        printable = summary.loc[
            ~summary["excluded_from_figure"],
            [
                "model_label",
                "method_label",
                "variant_label",
                "paired_n",
                "delta_percentage_points",
                "ci95_low",
                "ci95_high",
            ],
        ]
        print(f"\n{figure_key}")
        print(printable.to_string(index=False, float_format=lambda v: f"{v:.2f}"))
        print(f"PDF: {pdf_path}")
        print(f"PNG: {pdf_path.with_suffix('.png')}")
        print(f"CSV: {csv_path}")


if __name__ == "__main__":
    main()
