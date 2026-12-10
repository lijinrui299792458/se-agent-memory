#!/usr/bin/env python3
"""Render all non-multi supplementary experiment results as LaTeX tables.

The input is ``exports/supplementary_experiment_data/summary.csv``, produced
by ``export_supplementary_experiment_data.py``.  This renderer includes:

* same-task memory-selection results;
* GLM-4.7 cross-task memory-selection results;
* all baseline-defined pass/fail subset results;
* GLM-4.7 cross-task pass/fail results.

DeepSeek and all multi-source subsets are excluded.  Method and setting names
are normalized for the paper: Full-Coverage, High-Coverage, Random, Post-hoc,
In-Traj, and Raw-Traj.  Cross-task memory uses the same Post-hoc method label
and is separated into explicitly captioned cross-task tables.

Outputs include directly ``\\input``-able fragments and a standalone
letterpaper document whose body and tables use 9 pt type.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Iterable

import export_supplementary_experiment_latex as common


ROOT = Path(__file__).resolve().parent
DEFAULT_SUMMARY = (
    ROOT / "exports" / "supplementary_experiment_data" / "summary.csv"
)
DEFAULT_OUTPUT_DIR = (
    ROOT / "exports" / "supplementary_experiment_data" / "latex_all"
)

MODEL_ORDER = ("gpt5", "gemini", "glm47")
MODEL_LABELS = {
    "gpt5": "GPT-5",
    "gemini": "Gemini-3-Pro",
    "glm47": "GLM-4.7",
}

SETTING_ORDER = ("exact_195", "sim66_146", "random_300")
SETTING_LABELS = {
    "exact_195": "Full-Coverage",
    "sim66_146": "High-Coverage",
    "random_300": "Random",
}
OUTCOME_ORDER = ("passed", "failed")
OUTCOME_LABELS = {
    "passed": "Pass",
    "failed": "Fail",
}

SAME_TASK_METHODS = ("baseline", "post_hoc", "in_traj", "raw_traj")
PASS_FAIL_METHODS = ("rerun_baseline", "post_hoc", "in_traj", "raw_traj")
CROSS_TASK_METHOD = "cross_task_memory"
METHOD_LABELS = {
    "baseline": "Baseline",
    "rerun_baseline": "Baseline",
    "post_hoc": "Post-hoc",
    "in_traj": "In-Traj",
    "raw_traj": "Raw-Traj",
    "cross_task_memory": "Post-hoc",
}

EXCLUDED_TOKENS = (
    "deepseek",
    "ds32",
    "multi_74",
    "multirnd_300",
    "multi-coverage",
    "multi-random",
    "self_repoqa",
    "glm47clean",
    "fromgpt",
    "fromgemini",
    "cross_model_memory",
)


def select_rows(rows: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    """Select all requested rows and attach publication labels."""
    selected: list[dict[str, str]] = []
    for row in rows:
        model = row["model"]
        study = row["study"]
        subset = row["subset"]
        method = row["method"]

        if model not in MODEL_ORDER:
            continue

        if study == "memory_selection":
            if subset not in SETTING_LABELS:
                continue
            if method not in (*SAME_TASK_METHODS, CROSS_TASK_METHOD):
                continue
            relation = "cross_task" if method == CROSS_TASK_METHOD else "same_task"
            setting_label = SETTING_LABELS[subset]
        elif study == "pass_fail_split":
            if subset not in OUTCOME_LABELS:
                continue
            if method not in (*PASS_FAIL_METHODS, CROSS_TASK_METHOD):
                continue
            relation = "cross_task" if method == CROSS_TASK_METHOD else "same_task"
            setting_label = OUTCOME_LABELS[subset]
        else:
            continue

        selected.append(
            {
                **row,
                "relation": relation,
                "setting_label": setting_label,
                "display_method": METHOD_LABELS[method],
            }
        )
    return selected


def validate_numeric_row(row: dict[str, str]) -> None:
    key = (row["study"], row["model"], row["subset"], row["method"])
    expected = common.integer(row, "subset_size")
    evaluated = common.integer(row, "evaluated_n")
    missing = common.integer(row, "missing_n")
    observed = common.integer(row, "outcome_observed_n")
    passed = common.optional_integer(row, "pass_n")
    rate = common.number(row, "resolution_rate_pct")

    if evaluated + missing != expected:
        raise AssertionError(
            f"Coverage counts do not add up for {key}: "
            f"{evaluated} + {missing} != {expected}"
        )
    if missing:
        raise AssertionError(f"Incomplete result group {key}: {missing} missing")

    if observed == 0:
        if passed is not None or rate is not None:
            raise AssertionError(
                f"Outcome-unavailable row contains pass statistics: {key}"
            )
        if common.number(row, "mean_rounds") is not None:
            raise AssertionError(
                f"Outcome-unavailable row contains round statistics: {key}"
            )
        return

    if passed is None or not 0 <= passed <= observed:
        raise AssertionError(f"Invalid pass count for {key}: {passed}/{observed}")
    expected_rate = 100.0 * passed / observed
    if rate is None or not math.isclose(rate, expected_rate, rel_tol=1e-12):
        raise AssertionError(
            f"Resolution-rate mismatch for {key}: {rate} != {expected_rate}"
        )


def validate_rows(rows: list[dict[str, str]]) -> None:
    serialized = repr(rows).lower()
    found_exclusions = [
        token for token in EXCLUDED_TOKENS if token in serialized
    ]
    if found_exclusions:
        raise AssertionError(
            "Excluded data found in LaTeX input: "
            + ", ".join(found_exclusions)
        )

    keys: set[tuple[str, str, str, str]] = set()
    for row in rows:
        key = (row["study"], row["model"], row["subset"], row["method"])
        if key in keys:
            raise AssertionError(f"Duplicate summary row: {key}")
        keys.add(key)
        validate_numeric_row(row)

        expected_label = (
            SETTING_LABELS[row["subset"]]
            if row["study"] == "memory_selection"
            else OUTCOME_LABELS[row["subset"]]
        )
        if row["setting_label"] != expected_label:
            raise AssertionError(f"Incorrect setting label for {key}")
        if row["display_method"] != METHOD_LABELS[row["method"]]:
            raise AssertionError(f"Incorrect method label for {key}")

    same_selection = [
        row for row in rows
        if row["study"] == "memory_selection"
        and row["relation"] == "same_task"
    ]
    cross_selection = [
        row for row in rows
        if row["study"] == "memory_selection"
        and row["relation"] == "cross_task"
    ]
    same_pass_fail = [
        row for row in rows
        if row["study"] == "pass_fail_split"
        and row["relation"] == "same_task"
    ]
    cross_pass_fail = [
        row for row in rows
        if row["study"] == "pass_fail_split"
        and row["relation"] == "cross_task"
    ]

    if len(rows) != 63:
        raise AssertionError(f"Expected 63 selected rows, found {len(rows)}")
    if len(same_selection) != 36:
        raise AssertionError("Same-task memory-selection rows are incomplete.")
    if len(cross_selection) != 3:
        raise AssertionError("Cross-task memory-selection rows are incomplete.")
    if len(same_pass_fail) != 22:
        raise AssertionError("Same-task pass/fail rows are incomplete.")
    if len(cross_pass_fail) != 2:
        raise AssertionError("Cross-task pass/fail rows are incomplete.")

    if {row["model"] for row in same_selection} != set(MODEL_ORDER):
        raise AssertionError("The model set is incomplete.")
    if {row["subset"] for row in same_selection} != set(SETTING_ORDER):
        raise AssertionError("The memory-selection settings are incomplete.")
    if {row["subset"] for row in same_pass_fail} != set(OUTCOME_ORDER):
        raise AssertionError("The pass/fail categories are incomplete.")
    if {row["model"] for row in cross_selection + cross_pass_fail} != {"glm47"}:
        raise AssertionError("Only GLM-4.7 should contain cross-task rows.")


def order_index(value: str, order: tuple[str, ...]) -> int:
    try:
        return order.index(value)
    except ValueError:
        return len(order)


def sorted_rows(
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


def format_eval_total(row: dict[str, str]) -> str:
    return (
        f"{common.integer(row, 'evaluated_n')}/"
        f"{common.integer(row, 'subset_size')}"
    )


def format_pass_total(row: dict[str, str]) -> str:
    passed = common.optional_integer(row, "pass_n")
    numerator = "--" if passed is None else str(passed)
    return f"{numerator}/{common.integer(row, 'subset_size')}"


def format_fail_error_unknown(row: dict[str, str]) -> str:
    if common.integer(row, "outcome_observed_n") == 0:
        return "--"
    return (
        f"{common.integer(row, 'fail_n')}/"
        f"{common.integer(row, 'error_n')}/"
        f"{common.integer(row, 'unknown_n')}"
    )


def format_mem_ge_1(row: dict[str, str]) -> str:
    observed = common.integer(row, "memory_observed_n")
    if observed == 0:
        return "--"
    count = common.integer(row, "mem_ge_1_n")
    rate = common.number(row, "mem_ge_1_pct")
    return f"{count} ({common.format_decimal(rate, 1)}\\%)"


def render_longtable(
    rows: list[dict[str, str]],
    caption: str,
    label: str,
) -> str:
    if not rows:
        raise ValueError(f"Cannot render empty table {label}")

    headers = (
        "Setting",
        "Method",
        "Eval./Total",
        "Pass/Total",
        r"Rate (\%)",
        "F/E/U",
        "Rounds",
        "Pass rounds",
        r"Mem $\geq 1$",
        "Mean mem.",
    )
    header = " & ".join(headers) + r" \\"
    lines = [
        r"\begingroup",
        r"\fontsize{9pt}{10.5pt}\selectfont",
        r"\setlength{\tabcolsep}{2.0pt}",
        r"\begin{longtable}{@{}llrrrrrrrr@{}}",
        rf"\caption{{{common.latex_escape(caption)}}}\label{{{label}}}\\",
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
            r"\multicolumn{10}{r}{"
            r"\fontsize{9pt}{10.5pt}\selectfont Continued on next page"
            r"} \\"
        ),
        r"\endfoot",
        r"\bottomrule",
        r"\endlastfoot",
    ]

    previous_subset: str | None = None
    for row in rows:
        if previous_subset is not None and row["subset"] != previous_subset:
            lines.append(r"\addlinespace[2pt]")
        previous_subset = row["subset"]
        cells = (
            common.latex_escape(row["setting_label"]),
            common.latex_escape(row["display_method"]),
            format_eval_total(row),
            format_pass_total(row),
            common.format_decimal(
                common.number(row, "resolution_rate_pct"), 1
            ),
            format_fail_error_unknown(row),
            common.format_decimal(common.number(row, "mean_rounds"), 2),
            common.format_decimal(
                common.number(row, "mean_rounds_passed"), 2
            ),
            format_mem_ge_1(row),
            common.format_decimal(common.number(row, "mean_memories"), 2),
        )
        lines.append(" & ".join(cells) + r" \\")

    lines.extend((r"\end{longtable}", r"\endgroup"))
    return "\n".join(lines) + "\n"


def rows_for(
    rows: list[dict[str, str]],
    *,
    model: str,
    study: str,
    relation: str,
) -> list[dict[str, str]]:
    return [
        row for row in rows
        if row["model"] == model
        and row["study"] == study
        and row["relation"] == relation
    ]


def paired_cross_rows(
    rows: list[dict[str, str]],
    *,
    study: str,
) -> list[dict[str, str]]:
    """Pair each GLM cross-task Post-hoc row with the matching baseline."""
    baseline_method = (
        "baseline" if study == "memory_selection" else "rerun_baseline"
    )
    subset_order = (
        SETTING_ORDER if study == "memory_selection" else OUTCOME_ORDER
    )
    paired: list[dict[str, str]] = []
    for subset in subset_order:
        baseline = [
            row for row in rows
            if row["study"] == study
            and row["model"] == "glm47"
            and row["subset"] == subset
            and row["method"] == baseline_method
        ]
        cross = [
            row for row in rows
            if row["study"] == study
            and row["model"] == "glm47"
            and row["subset"] == subset
            and row["method"] == CROSS_TASK_METHOD
        ]
        if len(baseline) != 1 or len(cross) != 1:
            raise AssertionError(
                f"Missing paired cross-task rows for {study}/{subset}"
            )
        paired.extend((baseline[0], cross[0]))
    return paired


def table_groups(rows: list[dict[str, str]]) -> dict[str, str]:
    tables: dict[str, str] = {}

    for model in MODEL_ORDER:
        selection = sorted_rows(
            rows_for(
                rows,
                model=model,
                study="memory_selection",
                relation="same_task",
            ),
            SETTING_ORDER,
            SAME_TASK_METHODS,
        )
        tables[f"same_task_selection_{model}"] = render_longtable(
            selection,
            (
                "Same-task memory-selection results for "
                f"{MODEL_LABELS[model]}."
            ),
            f"tab:supp-same-task-selection-{model}",
        )

        pass_fail = sorted_rows(
            rows_for(
                rows,
                model=model,
                study="pass_fail_split",
                relation="same_task",
            ),
            OUTCOME_ORDER,
            PASS_FAIL_METHODS,
        )
        tables[f"same_task_pass_fail_{model}"] = render_longtable(
            pass_fail,
            (
                "Same-task results on baseline-defined pass/fail subsets "
                f"for {MODEL_LABELS[model]}."
            ),
            f"tab:supp-same-task-pass-fail-{model}",
        )

    tables["cross_task_selection_glm47"] = render_longtable(
        paired_cross_rows(rows, study="memory_selection"),
        "Cross-task Post-hoc memory-selection results for GLM-4.7.",
        "tab:supp-cross-task-selection-glm47",
    )
    tables["cross_task_pass_fail_glm47"] = render_longtable(
        paired_cross_rows(rows, study="pass_fail_split"),
        (
            "Cross-task Post-hoc results on baseline-defined pass/fail "
            "subsets for GLM-4.7."
        ),
        "tab:supp-cross-task-pass-fail-glm47",
    )
    return tables


def combined_fragment(tables: dict[str, str]) -> str:
    parts = [
        "% Generated by export_supplementary_all_latex.py.",
        "% Requires: \\usepackage{booktabs,longtable}",
        r"\begingroup",
        r"\fontsize{9pt}{10.5pt}\selectfont",
        r"\subsection{Same-task memory-selection results}",
    ]
    for model in MODEL_ORDER:
        parts.append(tables[f"same_task_selection_{model}"].rstrip())

    parts.append(r"\subsection{Cross-task memory-selection results}")
    parts.append(tables["cross_task_selection_glm47"].rstrip())

    parts.append(r"\subsection{Same-task pass/fail subset results}")
    for model in MODEL_ORDER:
        parts.append(tables[f"same_task_pass_fail_{model}"].rstrip())

    parts.append(r"\subsection{Cross-task pass/fail subset results}")
    parts.append(tables["cross_task_pass_fail_glm47"].rstrip())

    parts.extend(
        (
            r"\begin{flushleft}",
            r"\fontsize{9pt}{10.5pt}\selectfont",
            (
                r"\textit{Notes.} Eval./Total is evaluated logs over the "
                r"classification total. Pass/Total is resolved tasks over "
                r"the classification total; Rate is resolved tasks over "
                r"observed outcomes. F/E/U reports ordinary failures, "
                r"execution errors, and unknown outcomes. Rounds averages all "
                r"evaluated tasks, whereas Pass rounds averages resolved "
                r"tasks. Mem $\geq 1$ gives the count and percentage among "
                r"logs with observed memory arrays. Gemini In-Traj records "
                r"memory generation only, so outcome and round entries are "
                r"shown as --. Cross-task data are available for GLM-4.7."
            ),
            r"\end{flushleft}",
            r"\endgroup",
        )
    )
    return "\n\n".join(parts) + "\n"


def standalone_document(fragment: str) -> str:
    return "\n".join(
        (
            r"\documentclass[10pt,letterpaper]{article}",
            r"\usepackage[letterpaper,margin=0.55in]{geometry}",
            r"\usepackage{booktabs}",
            r"\usepackage{longtable}",
            r"\usepackage[T1]{fontenc}",
            r"\setlength{\LTleft}{0pt}",
            r"\setlength{\LTright}{0pt}",
            r"\begin{document}",
            r"\fontsize{9pt}{10.5pt}\selectfont",
            fragment.rstrip(),
            r"\end{document}",
            "",
        )
    )


def write_outputs(rows: list[dict[str, str]], output_dir: Path) -> list[Path]:
    tables = table_groups(rows)
    fragment = combined_fragment(tables)
    outputs = {
        **{f"{name}.tex": table for name, table in tables.items()},
        "supplementary_all_results.tex": fragment,
        "supplementary_all_results_standalone.tex": (
            standalone_document(fragment)
        ),
    }

    written: list[Path] = []
    for filename, content in outputs.items():
        path = output_dir / filename
        common.write_text(path, content)
        written.append(path)
    return written


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def resolve_from_root(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


def main() -> None:
    args = parse_args()
    rows = select_rows(common.read_summary(resolve_from_root(args.summary)))
    validate_rows(rows)
    output_dir = resolve_from_root(args.output_dir)
    written = write_outputs(rows, output_dir)
    print(
        f"Rendered {len(rows)} selected summary rows to "
        f"{len(written)} LaTeX files in {output_dir}"
    )


if __name__ == "__main__":
    main()
