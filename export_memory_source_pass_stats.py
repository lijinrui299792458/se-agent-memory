#!/usr/bin/env python3
"""Export exact/similar/random memory experiments by source-task outcome.

Only the methods used by ``exporter_memory_source_pass.ipynb`` are read:
baseline (no memory), mem, inline_use and std. Ordinary source-task failures
and source-task errors are both classified as ``source_not_pass``.
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parent
DEFAULT_VARIANTS = ("exact_195", "sim66_146", "random_300")

# (analysis/cache input, ordinary input, output), dollars per million tokens.
PRICES = {
    "gpt5": (0.13, 1.25, 10.0),
    "ds32": (0.028, 0.28, 0.42),
    "glm47": (0.11, 0.60, 2.20),
    "gemini": (0.20, 2.00, 12.0),
}


def relative_path(path: Path) -> str:
    """Repo-relative, '.'-prefixed path so exports never carry absolute locations."""
    return "." + os.sep + os.path.relpath(path, ROOT)


def method(label: str, run: str, id_kind: str = "memory") -> dict[str, str]:
    return {"label": label, "run": run, "id_kind": id_kind}


def variant_methods(root: str, baseline: str) -> dict[str, list[dict[str, str]]]:
    return {
        variant: [
            method("baseline", baseline, "target"),
            method("mem", f"{root}/pro_{variant}"),
            method("inline_use", f"{root}/pro_{variant}_inline_use"),
            method("std", f"{root}/pro_{variant}_std"),
        ]
        for variant in DEFAULT_VARIANTS
    }


MODEL_CONFIG: dict[str, dict[str, Any]] = {
    "gpt5": {
        "source_baseline": "play/pro_baseline_again",
        "inline_source_run": "play/pro_baseline_inline_gen",
        "variants": variant_methods("play", "play/pro_baseline_again"),
    },
    "ds32": {
        "source_baseline": "ds32/pro_baseline",
        "inline_source_run": "ds32/pro_baseline_inline_gen",
        "variants": variant_methods("ds32", "ds32/pro_baseline"),
    },
    "glm47": {
        "source_baseline": "glm47/pro_baseline",
        "inline_source_run": "glm47/pro_baseline_inline_gen",
        "variants": variant_methods("glm47", "glm47/pro_baseline"),
    },
    "gemini": {
        "source_baseline": "gemini/pro_baseline",
        "inline_source_run": "gemini/pro_baseline_inline_gen",
        "variants": variant_methods("gemini", "gemini/pro_baseline"),
    },
}


def long_path(path: Path) -> str:
    """Return an absolute path supporting Windows paths longer than 260 chars."""
    absolute = os.path.abspath(os.fspath(path))
    if os.name != "nt" or absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def read_json(path: Path) -> dict[str, Any]:
    with open(long_path(path), encoding="utf-8") as handle:
        return json.loads(handle.read(), strict=False)


@dataclass
class LogResult:
    found: bool = False
    path: str | None = None
    parse_error: str | None = None
    result_gen: str | None = None
    result_val: str | None = None
    tot_step: float | None = None
    cost_tokens: float | None = None
    prompt_tokens: float | None = None
    completion_tokens: float | None = None
    memories_len: int | None = None

    @property
    def is_error(self) -> bool:
        return bool(
            self.parse_error
            or str(self.result_gen or "").startswith("err")
            or str(self.result_val or "").startswith("err")
        )


class LogStore:
    """Index one log directory and read its potentially long filenames."""

    def __init__(self, run_name: str):
        self.run_name = run_name
        self.log_dir = ROOT / f"out_{run_name}" / "log"
        self.files: dict[str, Path] = {}
        if self.log_dir.is_dir():
            self.files = {
                entry.name: entry
                for entry in self.log_dir.iterdir()
                # entry.is_file() can fail on Windows for long filenames.
                if entry.suffix == ".json"
            }

    @lru_cache(maxsize=None)
    def get(self, run_id: str) -> LogResult:
        path = None
        for candidate in dict.fromkeys((run_id, run_id[:220])):
            for serial in range(9, 0, -1):
                path = self.files.get(f"{candidate}_{serial}.json")
                if path is not None:
                    break
            if path is not None:
                break

        if path is None:
            return LogResult()

        try:
            data = read_json(path)
        except Exception as exc:
            return LogResult(found=True, path=relative_path(path), parse_error=repr(exc))

        metrics = data.get("metrics") or {}
        result = data.get("result") or {}
        return LogResult(
            found=True,
            path=relative_path(path),
            result_gen=result.get("gen"),
            result_val=result.get("val"),
            tot_step=metrics.get("tot_step"),
            cost_tokens=metrics.get("cost_tokens"),
            prompt_tokens=metrics.get("prompt_tokens"),
            completion_tokens=metrics.get("completion_tokens"),
            memories_len=len(data.get("memories") or []),
        )


@lru_cache(maxsize=None)
def log_store(run_name: str) -> LogStore:
    return LogStore(run_name)


def load_links(variant: str) -> list[tuple[str, str]]:
    path = ROOT / "subjects" / f"memory_link_{variant}.json"
    with open(path, encoding="utf-8") as handle:
        links = json.load(handle)

    normalized: list[tuple[str, str]] = []
    for source, target in links:
        if not isinstance(source, str) or not isinstance(target, str):
            raise ValueError(f"{variant} contains a non-single-source memory link")
        normalized.append((source, target))
    return normalized


def memory_run_id(index: int, source: str, target: str) -> str:
    return f"{index}--{target}--{source}"


def source_status(run: str, source_id: str) -> tuple[str, dict[str, Any]]:
    result = log_store(run).get(source_id)
    if not result.found:
        status = "missing"
    elif result.is_error:
        status = "error"
    else:
        status = result.result_val or "unknown"

    if status == "pass":
        group = "source_pass"
    elif status in {"missing", "unknown"}:
        group = "source_unknown"
    else:
        # Ordinary fail and error are deliberately merged.
        group = "source_not_pass"
    return group, {"run": run, "instance_id": source_id, "status": status}


def safe_number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def build_details(models: list[str], variants: list[str]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []

    for model_name in models:
        config = MODEL_CONFIG[model_name]
        price = PRICES[model_name]

        for variant in variants:
            methods = config["variants"].get(variant)
            if methods is None:
                continue

            for link_index, (source, target) in enumerate(load_links(variant)):
                mem_group, mem_result = source_status(
                    config["source_baseline"], source
                )
                inline_group, inline_result = source_status(
                    config["inline_source_run"], source
                )
                composite_id = memory_run_id(link_index, source, target)

                for spec in methods:
                    partition = "inline" if spec["label"] == "inline_use" else "mem"
                    group = inline_group if partition == "inline" else mem_group
                    source_result = inline_result if partition == "inline" else mem_result
                    run_id = target if spec["id_kind"] == "target" else composite_id
                    result = log_store(spec["run"]).get(run_id)
                    prompt = safe_number(result.prompt_tokens)
                    completion = safe_number(result.completion_tokens)
                    estimated_cost = None
                    if prompt is not None and completion is not None:
                        estimated_cost = (
                            prompt * price[0]
                            + prompt * 0.02 * price[1]
                            + completion * price[2]
                        ) / 1_000_000

                    rows.append(
                        {
                            "model": model_name,
                            "variant": variant,
                            "source_group": group,
                            "source_partition": partition,
                            "source_group_mem": mem_group,
                            "source_group_inline": inline_group,
                            "link_index": link_index,
                            "source_count": 1,
                            "source_instance_ids": json.dumps([source]),
                            "source_results": json.dumps([source_result]),
                            "source_results_mem": json.dumps([mem_result]),
                            "source_results_inline": json.dumps([inline_result]),
                            "target_instance_id": target,
                            "method": spec["label"],
                            "run": spec["run"],
                            "run_id": run_id,
                            "log_found": result.found,
                            "log_path": result.path,
                            "parse_error": result.parse_error,
                            "result_gen": result.result_gen,
                            "result_val": result.result_val,
                            "is_error": result.is_error,
                            "tot_step": result.tot_step,
                            "cost_tokens": result.cost_tokens,
                            "prompt_tokens": result.prompt_tokens,
                            "completion_tokens": result.completion_tokens,
                            "memories_len": result.memories_len,
                            "estimated_cost_usd": estimated_cost,
                        }
                    )

    return pd.DataFrame(rows)


def percent(numerator: int, denominator: int) -> float | None:
    return numerator * 100.0 / denominator if denominator else None


def mean_numeric(frame: pd.DataFrame, column: str) -> float | None:
    values = pd.to_numeric(frame[column], errors="coerce").dropna()
    return float(values.mean()) if len(values) else None


def summarize(details: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    keys = ["model", "variant", "source_group", "method", "run"]
    for key, group in details.groupby(keys, sort=False, dropna=False):
        model, variant, source_group, method_name, run = key
        expected = len(group)
        found_group = group[group["log_found"]]
        valid_group = found_group[~found_group["is_error"]]
        passed_group = found_group[found_group["result_val"].eq("pass")]
        found = len(found_group)
        passed = len(passed_group)

        prompt_mean = mean_numeric(valid_group, "prompt_tokens")
        completion_mean = mean_numeric(valid_group, "completion_tokens")
        rows.append(
            {
                "model": model,
                "variant": variant,
                "source_group": source_group,
                "method": method_name,
                "run": run,
                "expected": expected,
                "found": found,
                "missing": expected - found,
                "pass": passed,
                "failed_or_error": found - passed,
                "pass_pct_found": percent(passed, found),
                "avg_step": mean_numeric(found_group, "tot_step"),
                "avg_pass_step": mean_numeric(passed_group, "tot_step"),
                "memory_nonzero": int(
                    (pd.to_numeric(found_group["memories_len"], errors="coerce") > 0).sum()
                ),
                "avg_memories": mean_numeric(found_group, "memories_len"),
                "avg_prompt_tokens_m": (
                    prompt_mean / 1_000_000 if prompt_mean is not None else None
                ),
                "avg_completion_tokens_m": (
                    completion_mean / 1_000_000
                    if completion_mean is not None
                    else None
                ),
                "avg_cost_usd": mean_numeric(valid_group, "estimated_cost_usd"),
            }
        )

    return pd.DataFrame(rows).sort_values(keys).reset_index(drop=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        nargs="+",
        choices=tuple(MODEL_CONFIG),
        default=list(MODEL_CONFIG),
    )
    parser.add_argument(
        "--variants",
        nargs="+",
        choices=DEFAULT_VARIANTS,
        default=list(DEFAULT_VARIANTS),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "exports" / "memory_source_pass",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_dir = args.output_dir
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    details = build_details(args.models, args.variants)
    summary = summarize(details)
    missing = details[~details["log_found"]].copy()
    details.to_csv(
        output_dir / "memory_source_pass_details.csv",
        index=False,
        encoding="utf-8-sig",
    )
    summary.to_csv(
        output_dir / "memory_source_pass_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )
    missing.to_csv(
        output_dir / "memory_source_pass_missing.csv",
        index=False,
        encoding="utf-8-sig",
    )
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
