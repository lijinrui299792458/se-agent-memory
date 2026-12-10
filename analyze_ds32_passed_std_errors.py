#!/usr/bin/env python3
"""Analyze errors in DeepSeek passed-set standard-trajectory runs.

The archived logs only retain the Python exception class (for example,
``openai.BadRequestError``), not the provider's original response body.  This
script therefore reports two levels of evidence separately:

1. observed error/status types;
2. context-pressure signals correlated with those errors.

It supports the long duplicated instance filenames used by these runs on
Windows and exports both per-log details and aggregate tables.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
import tabulate


ROOT = Path(__file__).resolve().parent
DEFAULT_LOG_DIR = ROOT / "out_ds32" / "pro_passed_272_std" / "log"
DEFAULT_OUTPUT_DIR = ROOT / "exports" / "ds32_passed_std_errors"

# These are diagnostic buckets, not claimed provider limits. They make the
# correlation visible and are intentionally included in the exported rows.
HIGH_CONTEXT_PROXY_CHARS = 450_000
LARGE_MEMORY_CHARS = 350_000
LARGE_LAST_TOOL_CHARS = 1_000


def long_path(path: Path) -> str:
    absolute = os.path.abspath(os.fspath(path))
    if os.name != "nt" or absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def relative_path(path: Path) -> str:
    """Repo-relative, '.'-prefixed path so exports never carry absolute locations."""
    return "." + os.sep + os.path.relpath(path, ROOT)


def json_chars(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def read_json(path: Path) -> dict[str, Any]:
    with open(long_path(path), encoding="utf-8") as handle:
        return json.loads(handle.read(), strict=False)


def exception_type(result_gen: str, result_val: str) -> str:
    text = f"{result_gen} {result_val}"
    match = re.search(r"err-<class ['\"]([^'\"]+)['\"]>", text)
    if match:
        return match.group(1)
    if result_gen.startswith("err"):
        return result_gen
    if result_val.startswith("err"):
        return result_val
    return ""


def is_execution_error(result_gen: str, result_val: str) -> bool:
    return result_gen.startswith("err") or result_val.startswith("err")


def inspect_log(path: Path) -> dict[str, Any]:
    try:
        data = read_json(path)
    except Exception as exc:
        return {
            "file": path.name,
            "path": relative_path(path),
            "is_error": True,
            "exception_type": f"json_parse:{type(exc).__name__}",
            "parse_error": repr(exc),
        }

    result = data.get("result") or {}
    metrics = data.get("metrics") or {}
    messages = data.get("messages") or []
    memories = data.get("memories") or []
    model_input = data.get("input") or {}
    result_gen = str(result.get("gen") or "")
    result_val = str(result.get("val") or "")
    error = is_execution_error(result_gen, result_val)

    tool_sizes = [
        json_chars(message.get("content"))
        for message in messages
        if message.get("role") == "tool"
    ]
    memory_chars = json_chars(memories)
    message_chars = json_chars(messages)
    input_chars = json_chars(model_input)
    context_proxy_chars = memory_chars + message_chars + input_chars
    last_tool_chars = tool_sizes[-1] if tool_sizes else 0

    return {
        "file": path.name,
        "path": relative_path(path),
        "result_gen": result_gen,
        "result_val": result_val,
        "is_error": error,
        "exception_type": exception_type(result_gen, result_val),
        "parse_error": "",
        "tot_step": metrics.get("tot_step"),
        "prompt_tokens_cumulative": metrics.get("prompt_tokens"),
        "completion_tokens_cumulative": metrics.get("completion_tokens"),
        "memory_items": len(memories),
        "memory_chars": memory_chars,
        "input_chars": input_chars,
        "message_chars": message_chars,
        "context_proxy_chars": context_proxy_chars,
        "max_tool_chars": max(tool_sizes, default=0),
        "last_tool_chars": last_tool_chars,
        "last_message_role": messages[-1].get("role") if messages else "",
        "signal_high_context_proxy": context_proxy_chars >= HIGH_CONTEXT_PROXY_CHARS,
        "signal_large_memory": memory_chars >= LARGE_MEMORY_CHARS,
        "signal_large_last_tool": last_tool_chars >= LARGE_LAST_TOOL_CHARS,
    }


def scan_logs(log_dir: Path) -> pd.DataFrame:
    rows = []
    # Do not stat each long filename; scandir on the short parent path is safe.
    for entry in os.scandir(log_dir):
        if entry.name.endswith(".json"):
            rows.append(inspect_log(log_dir / entry.name))
    return pd.DataFrame(rows).sort_values("file").reset_index(drop=True)


def error_type_summary(details: pd.DataFrame) -> pd.DataFrame:
    errors = details[details["is_error"]].copy()
    if errors.empty:
        return pd.DataFrame(columns=["exception_type", "result_val", "count", "share_pct"])
    result = (
        errors.groupby(["exception_type", "result_val"], dropna=False)
        .size()
        .rename("count")
        .reset_index()
    )
    result["share_pct"] = result["count"] * 100.0 / len(errors)
    return result.sort_values("count", ascending=False).reset_index(drop=True)


def signal_summary(details: pd.DataFrame) -> pd.DataFrame:
    errors = details[details["is_error"]]
    signals = [
        ("context proxy >= 450k chars", "signal_high_context_proxy"),
        ("injected memories >= 350k chars", "signal_large_memory"),
        ("last tool output >= 1k chars", "signal_large_last_tool"),
    ]
    rows = []
    for label, column in signals:
        count = int(errors[column].fillna(False).sum()) if len(errors) else 0
        rows.append(
            {
                "signal": label,
                "error_count": count,
                "all_errors": len(errors),
                "share_of_errors_pct": count * 100.0 / len(errors) if len(errors) else None,
            }
        )
    return pd.DataFrame(rows)


def group_comparison(details: pd.DataFrame) -> pd.DataFrame:
    metrics = [
        "tot_step",
        "memory_items",
        "memory_chars",
        "message_chars",
        "context_proxy_chars",
        "max_tool_chars",
        "last_tool_chars",
        "prompt_tokens_cumulative",
    ]
    rows = []
    for error, group in details.groupby("is_error"):
        row: dict[str, Any] = {
            "group": "error" if error else "non_error",
            "count": len(group),
        }
        for metric in metrics:
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            row[f"{metric}_mean"] = values.mean() if len(values) else None
            row[f"{metric}_median"] = values.median() if len(values) else None
        rows.append(row)
    return pd.DataFrame(rows)


def binned_error_rates(details: pd.DataFrame) -> pd.DataFrame:
    specs = {
        "memory_chars": [0, 250_000, 300_000, 350_000, 400_000, 450_000, 500_000, float("inf")],
        "context_proxy_chars": [0, 350_000, 400_000, 450_000, 500_000, 550_000, 600_000, float("inf")],
        "last_tool_chars": [0, 100, 1_000, 5_000, 10_000, 20_000, float("inf")],
    }
    rows = []
    for metric, bins in specs.items():
        bucket = pd.cut(details[metric], bins=bins, right=False)
        for interval, group in details.groupby(bucket, observed=True):
            errors = int(group["is_error"].sum())
            rows.append(
                {
                    "metric": metric,
                    "bucket": str(interval),
                    "count": len(group),
                    "error": errors,
                    "error_rate_pct": errors * 100.0 / len(group),
                }
            )
    return pd.DataFrame(rows)


def print_table(title: str, frame: pd.DataFrame) -> None:
    print(f"\n## {title}")
    print(tabulate.tabulate(frame, headers="keys", tablefmt="tsv", showindex=False))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-dir", type=Path, default=DEFAULT_LOG_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    log_dir = args.log_dir if args.log_dir.is_absolute() else ROOT / args.log_dir
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    details = scan_logs(log_dir)
    types = error_type_summary(details)
    signals = signal_summary(details)
    comparison = group_comparison(details)
    bins = binned_error_rates(details)

    details.to_csv(output_dir / "error_details.csv", index=False, encoding="utf-8-sig")
    types.to_csv(output_dir / "error_types.csv", index=False, encoding="utf-8-sig")
    signals.to_csv(output_dir / "error_signals.csv", index=False, encoding="utf-8-sig")
    comparison.to_csv(output_dir / "error_vs_nonerror.csv", index=False, encoding="utf-8-sig")
    bins.to_csv(output_dir / "binned_error_rates.csv", index=False, encoding="utf-8-sig")

    total = len(details)
    error_count = int(details["is_error"].sum())
    print(f"Logs: {total}; errors: {error_count}; error rate: {error_count / total:.1%}")
    print_table("Observed error types", types)
    print_table("Context-pressure signals among errors", signals)
    print_table("Error versus non-error", comparison)
    print_table("Binned error rates", bins)
    print(f"\nCSV output: {output_dir}")


if __name__ == "__main__":
    main()
