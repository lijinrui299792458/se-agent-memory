#!/usr/bin/env python3
"""Draw faceted dumbbell plots of resolution-rate change vs. baseline.

Each method/selection combination contains two paired values:

* source task failed or errored;
* source task passed.

The plotted value is ``method resolution rate - matched baseline resolution
rate`` in percentage points. Missing experiment results are left blank.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator
import pandas as pd

import export_memory_source_pass_stats as exporter


ROOT = Path(__file__).resolve().parent

MODEL_NAMES = {
    "gpt5": "GPT-5",
    "ds32": "DeepSeek-V3.2",
    "glm47": "GLM-4.7",
    "gemini": "Gemini-3-Pro",
}

MODEL_RUN_ROOTS = {
    "gpt5": "play",
    "ds32": "ds32",
    "glm47": "glm47",
    "gemini": "gemini",
}

# Match the exporter notebooks' baseline convention. GPT-5 uses the rerun
# baseline; the other models use their ordinary baseline.
BASELINE_RUNS = {
    "gpt5": "play/pro_baseline_again",
    "ds32": "ds32/pro_baseline",
    "glm47": "glm47/pro_baseline",
    "gemini": "gemini/pro_baseline",
}

METHODS = {
    "mem": {
        "label": "Post-hoc",
        "baseline": "baseline_mem",
        "partition": "mem",
    },
    "inline_use": {
        "label": "In-Traj",
        "baseline": "baseline_inline",
        "partition": "inline",
    },
    "std": {
        "label": "Raw-Traj",
        "baseline": "baseline_std",
        "partition": "mem",
    },
}

VARIANTS = {
    "exact_195": "Full",
    "sim66_146": "High",
    "random_300": "Random",
}

GROUPS = {
    "source_not_pass": {
        "label": "Source fail",
        "short": "Fail",
        "color": "#D55E00",
        "marker": "D",
    },
    "source_pass": {
        "label": "Source pass",
        "short": "Pass",
        "color": "#0072B2",
        "marker": "o",
    },
}


@dataclass(frozen=True)
class LiteResult:
    found: bool = False
    result_gen: str | None = None
    result_val: str | None = None

    @property
    def is_error(self) -> bool:
        return bool(
            str(self.result_gen or "").startswith("err")
            or str(self.result_val or "").startswith("err")
        )


_JSON_TOKEN = r'("(?:\\.|[^"\\])*"|null|-?\d+(?:\.\d+)?)'


def extract_scalar(text: str, key: str) -> Any:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*{_JSON_TOKEN}', text)
    if not match:
        return None
    return json.loads(match.group(1))


class LiteLogStore:
    """Read only the result header, avoiding multi-GB trajectory parsing."""

    def __init__(self, run: str):
        self.log_dir = ROOT / f"out_{run}" / "log"
        self.files = (
            {
                entry.name: entry
                for entry in self.log_dir.iterdir()
                if entry.suffix == ".json"
            }
            if self.log_dir.is_dir()
            else {}
        )

    @lru_cache(maxsize=None)
    def get(self, run_id: str) -> LiteResult:
        path = None
        for candidate in dict.fromkeys((run_id, run_id[:220])):
            for serial in range(9, 0, -1):
                path = self.files.get(f"{candidate}_{serial}.json")
                if path is not None:
                    break
            if path is not None:
                break
        if path is None:
            return LiteResult()

        with open(exporter.long_path(path), encoding="utf-8", errors="replace") as handle:
            header = handle.read(131_072)
        # result and metrics precede the large input/messages payload.
        header = header.split('"input"', 1)[0]
        result_part = header.split('"metrics"', 1)[0]
        return LiteResult(
            found=True,
            result_gen=extract_scalar(result_part, "gen"),
            result_val=extract_scalar(result_part, "val"),
        )


@lru_cache(maxsize=None)
def lite_store(run: str) -> LiteLogStore:
    return LiteLogStore(run)


def source_group(result: LiteResult) -> str:
    if not result.found or result.result_val in {None, "unknown"}:
        return "source_unknown"
    if result.result_val == "pass" and not result.is_error:
        return "source_pass"
    return "source_not_pass"


def add_outcome(counter: dict[str, int], result: LiteResult) -> None:
    if not result.found:
        return
    counter["found"] += 1
    if result.result_val == "pass" and not result.is_error:
        counter["pass"] += 1


def rate(counter: dict[str, int]) -> float | None:
    return counter["pass"] * 100.0 / counter["found"] if counter["found"] else None


def method_run(model: str, variant: str, method: str) -> str:
    root = MODEL_RUN_ROOTS[model]
    suffix = {
        "mem": "",
        "inline_use": "_inline_use",
        "std": "_std",
    }[method]
    return f"{root}/pro_{variant}{suffix}"


def inline_source_run(model: str, variant: str) -> str:
    """Return the run that generated the In-Traj source-task partition."""
    root = MODEL_RUN_ROOTS[model]
    if model == "gpt5":
        return f"{root}/pro_{variant}_inline_gen"
    return f"{root}/pro_baseline_inline_gen"


def build_delta_data(models: list[str]) -> pd.DataFrame:
    """Build the 4 × 3 × 3 × 2 paired plotting dataset."""
    records: list[dict[str, Any]] = []

    for model in models:
        for variant_key, variant_label in VARIANTS.items():
            links = exporter.load_links(variant_key)
            counters = {
                (method_key, group_key, side): {"expected": 0, "found": 0, "pass": 0}
                for method_key in METHODS
                for group_key in GROUPS
                for side in ("current", "baseline")
            }

            for index, (source, target) in enumerate(links):
                composite_id = exporter.memory_run_id(index, source, target)
                mem_source = lite_store(BASELINE_RUNS[model]).get(source)
                # GPT-5's variant-specific inline-generation runs use the
                # composite ID. Other models use the plain source-task ID.
                inline_source_id = composite_id if model == "gpt5" else source
                inline_source = lite_store(inline_source_run(model, variant_key)).get(
                    inline_source_id
                )
                groups = {
                    "mem": source_group(mem_source),
                    "inline": source_group(inline_source),
                }
                baseline_result = lite_store(BASELINE_RUNS[model]).get(target)

                for method_key, method_spec in METHODS.items():
                    group_key = groups[method_spec["partition"]]
                    if group_key not in GROUPS:
                        continue
                    current_counter = counters[(method_key, group_key, "current")]
                    baseline_counter = counters[(method_key, group_key, "baseline")]
                    current_counter["expected"] += 1
                    baseline_counter["expected"] += 1
                    current_result = lite_store(
                        method_run(model, variant_key, method_key)
                    ).get(composite_id)
                    add_outcome(current_counter, current_result)
                    add_outcome(baseline_counter, baseline_result)

            for method_key, method_spec in METHODS.items():
                for group_key, group_spec in GROUPS.items():
                    current = counters[(method_key, group_key, "current")]
                    baseline = counters[(method_key, group_key, "baseline")]
                    current_rate = rate(current)
                    baseline_rate = rate(baseline)
                    delta = (
                        current_rate - baseline_rate
                        if current_rate is not None and baseline_rate is not None
                        else None
                    )
                    records.append(
                        {
                            "model": model,
                            "model_label": MODEL_NAMES[model],
                            "method": method_key,
                            "method_label": method_spec["label"],
                            "variant": variant_key,
                            "variant_label": variant_label,
                            "source_group": group_key,
                            "source_label": group_spec["label"],
                            "subset_size": current["expected"],
                            "current_found": current["found"],
                            "baseline_found": baseline["found"],
                            "current_resolution_rate": current_rate,
                            "baseline_resolution_rate": baseline_rate,
                            "delta_percentage_points": delta,
                        }
                    )

    return pd.DataFrame(records)


def symmetric_limit(values: pd.Series) -> float:
    finite = pd.to_numeric(values, errors="coerce").dropna().abs()
    maximum = float(finite.max()) if len(finite) else 5.0
    # Leave annotation/marker space and round to an easy 5-point boundary.
    return max(5.0, math.ceil((maximum + 1.0) / 5.0) * 5.0)


def plot_dumbbells(data: pd.DataFrame, output: Path) -> None:
    models = list(dict.fromkeys(data["model"]))
    ncols = 2
    nrows = math.ceil(len(models) / ncols)
    fig, axes = plt.subplots(
        nrows,
        ncols,
        figsize=(14, 9.5 if nrows == 2 else 5.2),
        sharex=True,
        sharey=True,
        constrained_layout=True,
    )
    axes_list = list(getattr(axes, "flat", [axes]))

    combinations = [
        (method_key, variant_key)
        for method_key in METHODS
        for variant_key in VARIANTS
    ]
    y_positions = {combination: index for index, combination in enumerate(combinations)}
    y_labels = [
        f"{METHODS[method_key]['label']} · {VARIANTS[variant_key]}"
        for method_key, variant_key in combinations
    ]
    limit = symmetric_limit(data["delta_percentage_points"])

    for axis, model in zip(axes_list, models):
        model_data = data[data["model"].eq(model)]
        axis.axvline(0, color="#666666", linewidth=1.1, linestyle="--", zorder=0)

        for method_key, variant_key in combinations:
            y = y_positions[(method_key, variant_key)]
            pair = model_data[
                model_data["method"].eq(method_key)
                & model_data["variant"].eq(variant_key)
            ]
            values: dict[str, float] = {}
            for group_key, group_spec in GROUPS.items():
                row = pair[pair["source_group"].eq(group_key)]
                if row.empty or pd.isna(row.iloc[0]["delta_percentage_points"]):
                    continue
                value = float(row.iloc[0]["delta_percentage_points"])
                values[group_key] = value
                axis.scatter(
                    value,
                    y,
                    s=56,
                    marker=group_spec["marker"],
                    facecolor=group_spec["color"],
                    edgecolor="white",
                    linewidth=0.8,
                    zorder=3,
                )

            if len(values) == 2:
                axis.plot(
                    [values["source_not_pass"], values["source_pass"]],
                    [y, y],
                    color="#9A9A9A",
                    linewidth=1.5,
                    zorder=1,
                )

        axis.set_title(MODEL_NAMES[model], fontsize=12, fontweight="semibold")
        axis.set_xlim(-limit, limit)
        axis.set_yticks(range(len(y_labels)), labels=y_labels)
        axis.xaxis.set_major_locator(MultipleLocator(10))
        axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
        axis.grid(axis="x", color="#D8D8D8", linewidth=0.6, alpha=0.65)
        axis.grid(axis="y", visible=False)
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.tick_params(axis="y", length=0, labelsize=9)
        axis.tick_params(axis="x", labelsize=9)
        # Visually separate the three method blocks.
        axis.axhline(2.5, color="#D8D8D8", linewidth=0.8)
        axis.axhline(5.5, color="#D8D8D8", linewidth=0.8)

    for axis in axes_list[len(models) :]:
        axis.set_visible(False)

    # The y-axis is shared across facets, so invert it exactly once.
    axes_list[0].invert_yaxis()

    fig.supxlabel("Resolution-rate change vs. matched baseline (%)", fontsize=11)
    fig.suptitle(
        "Memory method effect by source-task outcome",
        fontsize=15,
        fontweight="semibold",
    )
    legend = [
        Line2D(
            [0],
            [0],
            marker=spec["marker"],
            color="none",
            markerfacecolor=spec["color"],
            markeredgecolor="white",
            markersize=8,
            label=spec["label"],
        )
        for spec in GROUPS.values()
    ]
    fig.legend(
        handles=legend,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.965),
        ncol=2,
        frameon=False,
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight")
    fig.savefig(output.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        nargs="+",
        choices=tuple(MODEL_NAMES),
        default=list(MODEL_NAMES),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "exports" / "resolution-delta-dumbbell.png",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    data = build_delta_data(args.models)
    plot_dumbbells(data, output)
    data.to_csv(
        output.with_name(f"{output.stem}-data.csv"),
        index=False,
        encoding="utf-8-sig",
    )
    print(f"Figure: {output}")
    print(f"PDF: {output.with_suffix('.pdf')}")
    print(f"Data: {output.with_name(f'{output.stem}-data.csv')}")


if __name__ == "__main__":
    main()
