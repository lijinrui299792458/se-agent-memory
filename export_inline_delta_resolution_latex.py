#!/usr/bin/env python3
"""Export In-Traj (inline_use) resolution-rate deltas as CSV and LaTeX.

For every model and memory-selection method, the reported value is

    inline_use resolution rate - matched baseline resolution rate

in percentage points (pp).  The final column is the unweighted arithmetic
mean of the five method-level deltas.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent

# Keep insertion order: it is also the output row order.
MODELS = {
    "gpt": {
        "label": "GPT-5",
        "run_root": "play",
        "baseline": "play/pro_baseline_again",
    },
    "glm": {
        "label": "GLM-4.7",
        "run_root": "glm47",
        "baseline": "glm47/pro_baseline",
    },
    "deepseek": {
        "label": "DeepSeek-V3.2",
        "run_root": "ds32",
        "baseline": "ds32/pro_baseline",
    },
}

# (column label, memory-link filename stem, inline_use run suffix)
METHODS = (
    ("exact", "exact_195", "exact_195"),
    ("sim66", "sim66_146", "sim66_146"),
    ("multi", "multi_74", "multi_74"),
    ("random", "random_300", "random_300"),
    ("multir", "multirnd_300", "multirnd_300"),
)

_JSON_SCALAR = r'("(?:\\.|[^"\\])*"|null|-?\d+(?:\.\d+)?)'


def long_path(path: Path) -> str:
    """Return an absolute path that supports long filenames on Windows."""
    absolute = os.path.abspath(os.fspath(path))
    if os.name != "nt" or absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def extract_scalar(text: str, key: str) -> Any:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*{_JSON_SCALAR}', text)
    return json.loads(match.group(1)) if match else None


@dataclass(frozen=True)
class Result:
    found: bool
    value: str | None = None

    @property
    def passed(self) -> bool:
        return self.value == "pass"


class LogStore:
    """Index a run once and read only the small result header of each log."""

    def __init__(self, run: str):
        log_dir = ROOT / f"out_{run}" / "log"
        self.files = (
            {entry.name: entry for entry in log_dir.iterdir() if entry.suffix == ".json"}
            if log_dir.is_dir()
            else {}
        )

    @lru_cache(maxsize=None)
    def get(self, run_id: str) -> Result:
        path: Path | None = None
        # Composite IDs can be truncated to 220 characters in log filenames.
        for candidate in dict.fromkeys((run_id, run_id[:220])):
            for serial in range(9, 0, -1):
                path = self.files.get(f"{candidate}_{serial}.json")
                if path is not None:
                    break
            if path is not None:
                break

        if path is None:
            return Result(found=False)

        with open(long_path(path), encoding="utf-8", errors="replace") as handle:
            # result/metrics are at the beginning of every experiment log.
            header = handle.read(16_384)
        # The result object appears before metrics and the multi-GB trajectory.
        result_text = header.split('"metrics"', 1)[0]
        return Result(found=True, value=extract_scalar(result_text, "val"))


@lru_cache(maxsize=None)
def log_store(run: str) -> LogStore:
    return LogStore(run)


def load_links(stem: str) -> list[tuple[Any, str]]:
    path = ROOT / "subjects" / f"memory_link_{stem}.json"
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return [(source, target) for source, target in data]


def inline_run_id(index: int, source: Any, target: str) -> str:
    # Multi-source experiments omit the source list from their composite ID.
    if isinstance(source, list):
        return f"{index}--{target}"
    return f"{index}--{target}--{source}"


def resolution_rate(results: list[Result]) -> tuple[float, int, int]:
    found = sum(result.found for result in results)
    passed = sum(result.found and result.passed for result in results)
    if not found:
        raise ValueError("Cannot calculate resolution rate: no result logs found")
    return 100.0 * passed / found, passed, found


def calculate_rows() -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []

    # These are independent small reads from large log files. A modest thread
    # pool substantially reduces long-path filesystem latency on Windows.
    with ThreadPoolExecutor(max_workers=16) as executor:
        for model_key, model in MODELS.items():
            row: dict[str, Any] = {"model": model["label"]}
            deltas: list[float] = []

            for column, link_stem, run_suffix in METHODS:
                links = load_links(link_stem)
                inline_run = f"{model['run_root']}/pro_{run_suffix}_inline_use"
                inline_store = log_store(inline_run)
                baseline_store = log_store(model["baseline"])

                def read_pair(item: tuple[int, tuple[Any, str]]) -> tuple[Result, Result]:
                    index, (source, target) = item
                    return (
                        inline_store.get(inline_run_id(index, source, target)),
                        baseline_store.get(target),
                    )

                pairs = list(executor.map(read_pair, enumerate(links)))
                inline_results = [pair[0] for pair in pairs]
                baseline_results = [pair[1] for pair in pairs]

                inline_rate, inline_pass, inline_found = resolution_rate(inline_results)
                baseline_rate, baseline_pass, baseline_found = resolution_rate(
                    baseline_results
                )
                delta = inline_rate - baseline_rate
                row[column] = delta
                row[f"{column}_inline_rate"] = inline_rate
                row[f"{column}_baseline_rate"] = baseline_rate
                row[f"{column}_inline_n"] = inline_found
                row[f"{column}_baseline_n"] = baseline_found
                deltas.append(delta)

                expected = len(links)
                if inline_found != expected or baseline_found != expected:
                    warnings.append(
                        f"{model_key}/{column}: expected {expected}; "
                        f"inline {inline_pass}/{inline_found}, "
                        f"baseline {baseline_pass}/{baseline_found}"
                    )

            row["mean"] = sum(deltas) / len(deltas)
            rows.append(row)

    return rows, warnings


def write_csv(rows: list[dict[str, Any]], output: Path) -> None:
    columns = ["model", *(method[0] for method in METHODS), "mean"]
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def format_pp(value: float) -> str:
    return rf"${value:+.1f}\,\mathrm{{pp}}$"


def write_latex(rows: list[dict[str, Any]], output: Path) -> None:
    columns = [method[0] for method in METHODS]
    lines = [
        r"\begin{tabular}{c|cccccc}",
        r"\hline",
        "Model & exact & sim66 & multi & random & multir & Mean \\\\",
        r"\hline",
    ]
    for row in rows:
        values = [format_pp(row[column]) for column in (*columns, "mean")]
        lines.append(f"{row['model']} & " + " & ".join(values) + r" \\")
    lines.extend((r"\hline", r"\end{tabular}"))

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        default=ROOT / "exports" / "inline-delta-resolution-rate.csv",
    )
    parser.add_argument(
        "--latex",
        type=Path,
        default=ROOT / "exports" / "inline-delta-resolution-rate.tex",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    csv_output = args.csv if args.csv.is_absolute() else ROOT / args.csv
    latex_output = args.latex if args.latex.is_absolute() else ROOT / args.latex
    rows, warnings = calculate_rows()
    write_csv(rows, csv_output)
    write_latex(rows, latex_output)

    for warning in warnings:
        print(f"WARNING: {warning}")
    print(f"CSV: {csv_output}")
    print(f"LaTeX: {latex_output}")
    print(latex_output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
