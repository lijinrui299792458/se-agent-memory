#!/usr/bin/env python3
"""Render non-pass/fail supplementary results from summary.csv as LaTeX.

The input is ``exports/supplementary_experiment_data/summary.csv``, generated
by ``export_supplementary_experiment_data.py``.  Only ``memory_selection``
rows for Baseline, Post-hoc, In-Traj, and Raw-Traj are selected; cross-task
and every pass/fail row are omitted.  Raw-Traj is excluded from multi-source
subsets.  This renderer also preserves the source export's other exclusions.

Outputs include one combined fragment for direct insertion, three individual
model-table fragments, and one standalone document for compilation/visual
checks.  The tables report subset size/coverage, pass count, resolution rate,
mean rounds, mean rounds among passed tasks, memories >= 1, and mean memory
count.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent
DEFAULT_SUMMARY = (
    ROOT / "exports" / "supplementary_experiment_data" / "summary.csv"
)
DEFAULT_OUTPUT_DIR = (
    ROOT / "exports" / "supplementary_experiment_data" / "latex"
)

MODEL_ORDER = ("gpt5", "gemini", "glm47")
MODEL_LABELS = {
    "gpt5": "GPT-5",
    "gemini": "Gemini-3-Pro",
    "glm47": "GLM-4.7",
}
MEMORY_SUBSET_ORDER = (
    "exact_195",
    "sim66_146",
    "multi_74",
    "random_300",
    "multirnd_300",
)
SUBSET_LABELS = {
    "exact_195": "Full-Coverage",
    "sim66_146": "High-Coverage",
    "multi_74": "Multi-Coverage",
    "random_300": "Random",
    "multirnd_300": "Multi-Random",
}
MEMORY_METHOD_ORDER = (
    "baseline",
    "post_hoc",
    "in_traj",
    "raw_traj",
)
METHOD_LABELS = {
    "baseline": "Baseline",
    "post_hoc": "Post-hoc",
    "in_traj": "In-Traj",
    "raw_traj": "Raw-Traj",
}
EXCLUDED_TOKENS = (
    "deepseek",
    "ds32",
    "self_proqa",
    "self_repoqa",
    "glm47clean",
    "fromgpt",
    "fromgemini",
    "fromglm",
    "cross_model_memory",
)

REQUIRED_COLUMNS = {
    "study",
    "model",
    "model_label",
    "subset",
    "method",
    "run",
    "subset_size",
    "evaluated_n",
    "missing_n",
    "outcome_observed_n",
    "pass_n",
    "resolution_rate_pct",
    "mean_rounds",
    "mean_rounds_passed",
    "memory_observed_n",
    "mem_ge_1_n",
    "mem_ge_1_pct",
    "mean_memories",
}


def read_summary(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames or ())
        if missing_columns:
            raise ValueError(
                "Summary CSV is missing columns: "
                + ", ".join(sorted(missing_columns))
            )
        rows = list(reader)
    if not rows:
        raise ValueError(f"Summary CSV is empty: {path}")
    return rows


def select_memory_rows(rows: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    """Select and relabel the non-pass/fail methods used in the LaTeX tables."""
    selected: list[dict[str, str]] = []
    for row in rows:
        if row["study"] != "memory_selection":
            continue
        if row["method"] not in METHOD_LABELS:
            continue
        if row["subset"] not in SUBSET_LABELS:
            continue
        selected.append(
            {
                **row,
                "subset_label": SUBSET_LABELS[row["subset"]],
                "method_label": METHOD_LABELS[row["method"]],
            }
        )
    return selected


def integer(row: dict[str, str], column: str) -> int:
    value = row.get(column, "")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Expected an integer in {column}, got {value!r}"
        ) from exc
    if not number.is_integer():
        raise ValueError(f"Expected an integer in {column}, got {value!r}")
    return int(number)


def optional_integer(row: dict[str, str], column: str) -> int | None:
    value = row.get(column, "")
    return None if value in ("", None) else integer(row, column)


def number(row: dict[str, str], column: str) -> float | None:
    value = row.get(column, "")
    if value in ("", None):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Expected a number in {column}, got {value!r}"
        ) from exc
    if not math.isfinite(result):
        raise ValueError(f"Expected a finite number in {column}, got {value!r}")
    return result


def validate_rows(rows: list[dict[str, str]]) -> None:
    serialized = repr(rows).lower()
    found_exclusions = sorted(
        token for token in EXCLUDED_TOKENS if token in serialized
    )
    if found_exclusions:
        raise AssertionError(
            "Excluded experiments found in LaTeX input: "
            + ", ".join(found_exclusions)
        )

    models = {row["model"] for row in rows}
    if models != set(MODEL_ORDER):
        raise AssertionError(f"Unexpected model set: {sorted(models)}")

    studies = {row["study"] for row in rows}
    if studies != {"memory_selection"}:
        raise AssertionError(f"Unexpected study set: {sorted(studies)}")

    keys: set[tuple[str, str, str, str]] = set()
    for row in rows:
        key = (
            row["study"],
            row["model"],
            row["subset"],
            row["method"],
        )
        if key in keys:
            raise AssertionError(f"Duplicate summary row: {key}")
        keys.add(key)

        expected = integer(row, "subset_size")
        evaluated = integer(row, "evaluated_n")
        missing = integer(row, "missing_n")
        outcome_observed = integer(row, "outcome_observed_n")
        passed = optional_integer(row, "pass_n")
        if evaluated + missing != expected:
            raise AssertionError(
                f"Coverage counts do not add up for {key}: "
                f"{evaluated} + {missing} != {expected}"
            )
        if missing:
            raise AssertionError(f"Incomplete result group {key}: {missing} missing")
        rate = number(row, "resolution_rate_pct")
        memory_only = row["model"] == "gemini" and row["method"] == "in_traj"
        if memory_only:
            if (
                row["run"] != "gemini/pro_baseline_inline_gen"
                or outcome_observed != 0
                or passed is not None
                or rate is not None
                or number(row, "mean_rounds") is not None
                or number(row, "mean_rounds_passed") is not None
            ):
                raise AssertionError(
                    f"Gemini In-Traj outcome fields must be unavailable: {key}"
                )
        else:
            if passed is None or not 0 <= passed <= outcome_observed:
                raise AssertionError(
                    f"Invalid pass count for {key}: "
                    f"{passed}/{outcome_observed}"
                )
            expected_rate = (
                100.0 * passed / outcome_observed
                if outcome_observed
                else None
            )
            if (
                rate is None
                or expected_rate is None
                or not math.isclose(rate, expected_rate, rel_tol=1e-12)
            ):
                raise AssertionError(
                    f"Resolution-rate mismatch for {key}: "
                    f"{rate} != {expected_rate}"
                )

    if len(rows) != 54:
        raise AssertionError(
            f"Expected 54 selected memory-result rows, found {len(rows)}"
        )
    if {row["subset"] for row in rows} != set(MEMORY_SUBSET_ORDER):
        raise AssertionError("The selected memory subsets are incomplete.")
    if {row["method"] for row in rows} != set(MEMORY_METHOD_ORDER):
        raise AssertionError("The selected memory methods are incomplete.")
    if any(
        row["method"] == "raw_traj"
        and row["subset"] in {"multi_74", "multirnd_300"}
        for row in rows
    ):
        raise AssertionError("Raw-Traj must not be paired with a multi subset.")
    if any(
        row["subset_label"] != SUBSET_LABELS[row["subset"]]
        or row["method_label"] != METHOD_LABELS[row["method"]]
        for row in rows
    ):
        raise AssertionError("A selected row does not use the normalized labels.")


def latex_escape(value: Any) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(character, character) for character in str(value))


def format_decimal(value: float | None, digits: int) -> str:
    return "--" if value is None else f"{value:.{digits}f}"


def format_pass_total(row: dict[str, str]) -> str:
    passed = optional_integer(row, "pass_n")
    numerator = "--" if passed is None else str(passed)
    return f"{numerator}/{integer(row, 'subset_size')}"


def format_mem_ge_1(row: dict[str, str]) -> str:
    observed = integer(row, "memory_observed_n")
    if not observed:
        return "--"
    return (
        f"{integer(row, 'mem_ge_1_n')} "
        f"({format_decimal(number(row, 'mem_ge_1_pct'), 1)}\\%)"
    )


def order_index(value: str, order: tuple[str, ...]) -> int:
    try:
        return order.index(value)
    except ValueError:
        return len(order)


def sort_rows(
    rows: Iterable[dict[str, str]],
    subset_order: tuple[str, ...],
    method_order: tuple[str, ...],
) -> list[dict[str, str]]:
    return sorted(
        rows,
        key=lambda row: (
            order_index(row["subset"], subset_order),
            order_index(row["method"], method_order),
        ),
    )


def render_longtable(
    rows: list[dict[str, str]],
    caption: str,
    label: str,
) -> str:
    if not rows:
        raise ValueError(f"Cannot render an empty table: {label}")

    column_spec = r"@{}llrrrrrr@{}"
    headers = [
        "Subset",
        "Method",
        "Passed/Total",
        r"Resol. (\%)",
        "Rounds",
        "Pass rounds",
        r"Mem $\geq 1$",
        "Mean mem.",
    ]
    header = " & ".join(headers) + r" \\"
    lines = [
        r"\begingroup",
        r"\scriptsize",
        r"\setlength{\tabcolsep}{2.5pt}",
        rf"\begin{{longtable}}{{{column_spec}}}",
        rf"\caption{{{latex_escape(caption)}}}\label{{{label}}}\\",
        r"\toprule",
        header,
        r"\midrule",
        r"\endfirsthead",
        r"\toprule",
        header,
        r"\midrule",
        r"\endhead",
        r"\midrule",
        (
            rf"\multicolumn{{{len(headers)}}}{{r}}{{"
            r"\footnotesize Continued on next page"
            r"} \\"
        ),
        r"\endfoot",
        r"\bottomrule",
        r"\endlastfoot",
    ]

    for row in rows:
        cells = [
            latex_escape(row["subset_label"]),
            latex_escape(row["method_label"]),
            format_pass_total(row),
            format_decimal(number(row, "resolution_rate_pct"), 1),
            format_decimal(number(row, "mean_rounds"), 2),
            format_decimal(number(row, "mean_rounds_passed"), 2),
            format_mem_ge_1(row),
            format_decimal(number(row, "mean_memories"), 2),
        ]
        lines.append(" & ".join(cells) + r" \\")

    lines.extend((r"\end{longtable}", r"\endgroup"))
    return "\n".join(lines) + "\n"


def table_groups(
    rows: list[dict[str, str]],
) -> dict[str, str]:
    memory_tables: dict[str, str] = {}
    for model in MODEL_ORDER:
        model_rows = sort_rows(
            (
                row
                for row in rows
                if row["study"] == "memory_selection"
                and row["model"] == model
            ),
            MEMORY_SUBSET_ORDER,
            MEMORY_METHOD_ORDER,
        )
        memory_tables[model] = render_longtable(
            model_rows,
            f"Memory-selection experiment results for {MODEL_LABELS[model]}.",
            f"tab:supp-memory-selection-{model}",
        )
    return memory_tables


def combined_fragment(
    memory_tables: dict[str, str],
) -> str:
    parts = [
        "% Generated by export_supplementary_experiment_latex.py.",
        "% Requires: \\usepackage{booktabs,longtable}",
        r"\begingroup",
        r"\subsection{Memory-selection experiments}",
    ]
    for model in MODEL_ORDER:
        parts.append(memory_tables[model].rstrip())
    parts.extend(
        (
            r"\begin{flushleft}",
            r"\footnotesize",
            (
                r"\textit{Notes.} Passed/Total is the number of resolved "
                r"tasks over the subset size, and resolution rate is "
                r"Passed/observed outcomes. Mean rounds use all "
                r"observed numeric round counts; passed rounds use passed "
                r"tasks only. Mem $\geq 1$ gives count and percentage among "
                r"logs with an observed memory array. Gemini In-Traj uses "
                r"source-task inline-generation logs for memory statistics; "
                r"its outcome and round fields are unavailable."
            ),
            r"\end{flushleft}",
            r"\endgroup",
        )
    )
    return "\n\n".join(parts) + "\n"


def standalone_document(fragment: str) -> str:
    return "\n".join(
        (
            r"\documentclass[10pt]{article}",
            r"\usepackage[letterpaper,margin=1.4cm]{geometry}",
            r"\usepackage{booktabs}",
            r"\usepackage{longtable}",
            r"\begin{document}",
            fragment.rstrip(),
            r"\end{document}",
            "",
        )
    )


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_outputs(rows: list[dict[str, str]], output_dir: Path) -> list[Path]:
    memory_tables = table_groups(rows)
    fragment = combined_fragment(memory_tables)

    outputs: dict[str, str] = {
        **{
            f"memory_selection_{model}.tex": table
            for model, table in memory_tables.items()
        },
        "supplementary_experiment_results.tex": fragment,
        "supplementary_experiment_results_standalone.tex": (
            standalone_document(fragment)
        ),
    }
    written: list[Path] = []
    for filename, content in outputs.items():
        path = output_dir / filename
        write_text(path, content)
        written.append(path)
    return written


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--summary",
        type=Path,
        default=DEFAULT_SUMMARY,
        help="Input summary.csv from the supplementary data exporter.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated LaTeX files.",
    )
    return parser.parse_args()


def resolve_from_root(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


def main() -> None:
    args = parse_args()
    summary_path = resolve_from_root(args.summary)
    output_dir = resolve_from_root(args.output_dir)

    rows = select_memory_rows(read_summary(summary_path))
    validate_rows(rows)
    written = write_outputs(rows, output_dir)

    print(
        f"Rendered {len(rows)} non-pass/fail memory-selection rows "
        f"to {len(written)} LaTeX files in {output_dir}"
    )


if __name__ == "__main__":
    main()
