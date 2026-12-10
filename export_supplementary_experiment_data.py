#!/usr/bin/env python3
"""Export experiment statistics for the paper's supplementary material.

The export is deliberately normalized: every row in ``details.csv`` is one
expected task/method result, and every row in ``summary.csv`` aggregates one
model/study/subset/method combination.

Reported statistics include:

* subset size and log coverage;
* pass/fail/error counts and resolution rate;
* mean rounds (all evaluated tasks and passed tasks);
* ``memories >= 1`` count/rate and mean memory counts.

DeepSeek, ``self_repoqa``, ``glm47clean``, and memories extracted by a
different model are intentionally absent.  GLM pass/fail subsets use the
original GLM-4.7 baseline (282 passed, 449 failed).  GLM cross-task memory is
not a cross-model extraction, so it is retained and its pass/fail results are
also written to a focused ``glm_cross_task_pass_fail.csv`` export.

Gemini has no target-solving In-Traj run.  Its In-Traj rows therefore read
memory counts only from ``gemini/pro_baseline_inline_gen`` using the source
task IDs; outcome and round fields are deliberately left empty.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = ROOT / "exports" / "supplementary_experiment_data"
ALLOWED_MODELS = ("gpt5", "gemini", "glm47")

MODEL_LABELS = {
    "gpt5": "GPT-5",
    "gemini": "Gemini-3-Pro",
    "glm47": "GLM-4.7",
}

SELECTION_VARIANTS = (
    ("exact_195", "Exact match", True, "composite"),
    ("sim66_146", "High similarity", True, "composite"),
    ("random_300", "Random", True, "composite"),
    ("multi_74", "Multi-source coverage", False, "composite"),
    ("multirnd_300", "Multi-source random", False, "composite"),
)

OUTCOME_SUBSETS = {
    "gpt5": (
        ("passed", "Baseline-pass", "passed_301"),
        ("failed", "Baseline-fail", "failed_430"),
    ),
    "gemini": (
        ("passed", "Baseline-pass", "gemini_passed_305"),
        ("failed", "Baseline-fail", "gemini_failed_426"),
    ),
    # These must match the original glm47/pro_baseline version.  The
    # glm47clean 113/618 split belongs to an excluded model variant.
    "glm47": (
        ("passed", "Baseline-pass", "glm47_passed_282"),
        ("failed", "Baseline-fail", "glm47_failed_449"),
    ),
}

SERIAL_RE = re.compile(r"^(?P<run_id>.*)_(?P<serial>\d+)\.json$")
JSON_SCALAR = r'("(?:\\.|[^"\\])*"|true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
TOP_LEVEL_MEMORIES_MARKER = b'\n    "memories"'


@dataclass(frozen=True)
class MethodSpec:
    key: str
    label: str
    run: str
    id_kind: str
    outcome_available: bool = True


@dataclass(frozen=True)
class DatasetSpec:
    study: str
    study_label: str
    model: str
    subset: str
    subset_label: str
    subject_stem: str
    split_basis: str
    defining_run: str | None
    methods: tuple[MethodSpec, ...]


@dataclass(frozen=True)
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
    def status(self) -> str:
        if not self.found:
            return "missing"
        if self.parse_error:
            return "error"
        if str(self.result_gen or "").startswith("err"):
            return "error"
        if str(self.result_val or "").startswith("err"):
            return "error"
        if self.result_val == "pass":
            return "pass"
        if self.result_val == "fail":
            return "fail"
        return "unknown"


def method(
    key: str,
    label: str,
    run: str,
    id_kind: str,
    *,
    outcome_available: bool = True,
) -> MethodSpec:
    return MethodSpec(
        key=key,
        label=label,
        run=run,
        id_kind=id_kind,
        outcome_available=outcome_available,
    )


def selection_methods(
    model: str,
    variant: str,
    has_raw_traj: bool,
    memory_id_kind: str,
) -> tuple[MethodSpec, ...]:
    methods: list[MethodSpec]

    if model == "gpt5":
        methods = [
            method(
                "baseline",
                "Baseline",
                "play/pro_baseline_again",
                "target",
            ),
            method(
                "post_hoc",
                "Post-hoc memory",
                f"play/pro_{variant}",
                memory_id_kind,
            ),
            method(
                "in_traj",
                "In-trajectory memory",
                f"play/pro_{variant}_inline_use",
                memory_id_kind,
            ),
        ]
        if has_raw_traj:
            methods.append(
                method(
                    "raw_traj",
                    "Raw trajectory",
                    f"play/pro_{variant}_std",
                    memory_id_kind,
                )
            )
        return tuple(methods)

    if model == "gemini":
        methods = [
            method(
                "baseline",
                "Baseline",
                "gemini/pro_baseline",
                "target",
            ),
            method(
                "post_hoc",
                "Post-hoc memory",
                f"gemini/pro_{variant}",
                memory_id_kind,
            ),
            method(
                "in_traj",
                "In-trajectory memory generation",
                "gemini/pro_baseline_inline_gen",
                "sources",
                outcome_available=False,
            ),
        ]
        if has_raw_traj:
            methods.append(
                method(
                    "raw_traj",
                    "Raw trajectory",
                    f"gemini/pro_{variant}_std",
                    memory_id_kind,
                )
            )
        return tuple(methods)

    if model == "glm47":
        methods = [
            method(
                "baseline",
                "Baseline",
                "glm47/pro_baseline",
                "target",
            ),
            method(
                "post_hoc",
                "Post-hoc memory",
                f"glm47/pro_{variant}",
                memory_id_kind,
            ),
            method(
                "in_traj",
                "In-trajectory memory",
                f"glm47/pro_{variant}_inline_use",
                memory_id_kind,
            ),
            method(
                "cross_task_memory",
                "Cross-task memory",
                f"glm47cross/pro_{variant}",
                memory_id_kind,
            ),
        ]
        if has_raw_traj:
            methods.append(
                method(
                    "raw_traj",
                    "Raw trajectory",
                    f"glm47/pro_{variant}_std",
                    memory_id_kind,
                )
            )
        return tuple(methods)

    raise KeyError(model)


def outcome_methods(model: str, stem: str) -> tuple[MethodSpec, ...]:
    if model == "gpt5":
        return (
            method("split_reference", "Split-defining run", "play/pro_baseline", "target"),
            method("rerun_baseline", "Baseline rerun", "play/pro_baseline_again", "target"),
            method("post_hoc", "Post-hoc memory", f"play/pro_{stem}_mem", "composite"),
            method(
                "in_traj",
                "In-trajectory memory",
                f"play/pro_{stem}_inline_use",
                "composite",
            ),
            method("raw_traj", "Raw trajectory", f"play/pro_{stem}_std", "composite"),
        )

    if model == "gemini":
        return (
            method(
                "split_reference",
                "Split-defining run",
                "gemini/pro_baseline",
                "target",
            ),
            method(
                "rerun_baseline",
                "Baseline rerun",
                "gemini/pro_baseline_again",
                "target",
            ),
            method(
                "post_hoc",
                "Post-hoc memory",
                f"gemini/pro_{stem}_mem",
                "composite",
            ),
            method(
                "raw_traj",
                "Raw trajectory",
                f"gemini/pro_{stem}_std",
                "composite",
            ),
        )

    if model == "glm47":
        return (
            method(
                "split_reference",
                "Split-defining run",
                "glm47/pro_baseline",
                "target",
            ),
            method(
                "rerun_baseline",
                "Baseline rerun",
                "glm47/pro_baseline_again",
                "target",
            ),
            method(
                "post_hoc",
                "Post-hoc memory",
                f"glm47/pro_{stem}_mem",
                "composite",
            ),
            method(
                "in_traj",
                "In-trajectory memory",
                f"glm47/pro_{stem}_inline_use",
                "composite",
            ),
            method(
                "raw_traj",
                "Raw trajectory",
                f"glm47/pro_{stem}_std",
                "composite",
            ),
            method(
                "cross_task_memory",
                "Cross-task memory",
                "glm47cross/pro_baseline_mem",
                "target",
            ),
        )

    raise KeyError(model)


def build_dataset_specs() -> list[DatasetSpec]:
    specs: list[DatasetSpec] = []
    for model in ALLOWED_MODELS:
        for variant, label, has_raw_traj, id_kind in SELECTION_VARIANTS:
            specs.append(
                DatasetSpec(
                    study="memory_selection",
                    study_label="Memory-selection subsets",
                    model=model,
                    subset=variant,
                    subset_label=label,
                    subject_stem=variant,
                    split_basis="memory-selection link file",
                    defining_run=None,
                    methods=selection_methods(
                        model,
                        variant,
                        has_raw_traj,
                        id_kind,
                    ),
                )
            )

        for subset, label, stem in OUTCOME_SUBSETS[model]:
            run_stem = stem.removeprefix(f"{model}_")
            defining_run = {
                "gpt5": "play/pro_baseline",
                "gemini": "gemini/pro_baseline",
                "glm47": "glm47/pro_baseline",
            }[model]
            specs.append(
                DatasetSpec(
                    study="pass_fail_split",
                    study_label="Pass/fail subsets",
                    model=model,
                    subset=subset,
                    subset_label=label,
                    subject_stem=stem,
                    split_basis="split-defining baseline result",
                    defining_run=defining_run,
                    methods=outcome_methods(model, run_stem),
                )
            )

    return specs


def long_path(path: Path) -> str:
    """Return an absolute path that supports Windows paths over 260 chars."""
    absolute = os.path.abspath(os.fspath(path))
    if os.name != "nt" or absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def extract_scalar(text: str, key: str) -> Any:
    match = re.search(rf'"{re.escape(key)}"\s*:\s*{JSON_SCALAR}', text)
    return json.loads(match.group(1), strict=False) if match else None


def numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def count_json_array_items(payload: bytes) -> int:
    """Count items in the first JSON array without materializing its values."""
    start = payload.find(b"[")
    if start < 0:
        raise ValueError("memories field has no opening array bracket")

    depth = 0
    commas = 0
    has_item = False
    in_string = False
    escaped = False
    for byte in payload[start:]:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # double quote
                in_string = False
            continue

        if byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):  # [ {
            depth += 1
            if depth == 2:
                has_item = True
        elif byte in (0x5D, 0x7D):  # ] }
            if byte == 0x5D and depth == 1:
                return commas + 1 if has_item else 0
            depth -= 1
        elif byte == 0x2C and depth == 1:  # comma
            commas += 1
        elif depth == 1 and byte not in b" \t\r\n":
            has_item = True

    raise ValueError("memories array has no closing bracket")


def read_memories_len(handle: Any, file_size: int) -> int:
    """Count the top-level memories array near the end of a log."""
    window = min(file_size, 64 * 1024)

    while window:
        handle.seek(file_size - window)
        tail = handle.read(window)
        marker_index = tail.rfind(TOP_LEVEL_MEMORIES_MARKER)
        if marker_index >= 0:
            colon_index = tail.find(b":", marker_index)
            if colon_index < 0:
                raise ValueError("memories field has no colon")
            return count_json_array_items(tail[colon_index + 1 :])
        if window == file_size:
            return 0
        window = min(file_size, window * 4)

    return 0


def read_log(path: Path) -> LogResult:
    try:
        with open(long_path(path), "rb") as handle:
            file_size = os.fstat(handle.fileno()).st_size
            header = handle.read(min(file_size, 128 * 1024)).decode(
                "utf-8",
                errors="replace",
            )

            result_match = re.search(
                r'"result"\s*:\s*\{(?P<body>.*?)\}\s*,\s*"metrics"\s*:',
                header,
                flags=re.DOTALL,
            )
            metrics_match = re.search(
                r'"metrics"\s*:\s*\{(?P<body>.*)\}\s*,\s*"input"\s*:',
                header,
                flags=re.DOTALL,
            )
            if not result_match or not metrics_match:
                raise ValueError("result/metrics header is not in the first 128 KiB")

            result_text = result_match.group("body")
            metrics_text = metrics_match.group("body")
            memories_len = read_memories_len(handle, file_size)

        relative_path = str(path.relative_to(ROOT))
        return LogResult(
            found=True,
            path=relative_path,
            result_gen=extract_scalar(result_text, "gen"),
            result_val=extract_scalar(result_text, "val"),
            tot_step=numeric(extract_scalar(metrics_text, "tot_step")),
            cost_tokens=numeric(extract_scalar(metrics_text, "cost_tokens")),
            prompt_tokens=numeric(extract_scalar(metrics_text, "prompt_tokens")),
            completion_tokens=numeric(
                extract_scalar(metrics_text, "completion_tokens")
            ),
            memories_len=memories_len,
        )
    except Exception as exc:
        # OSError messages repr() the filename, so match both the raw and the
        # backslash-escaped form of the root before the text reaches an export.
        message = str(exc)
        for prefix in (long_path(ROOT), str(ROOT)):
            for form in (prefix, prefix.replace("\\", "\\\\")):
                message = message.replace(form, ".")
        return LogResult(
            found=True,
            path=str(path.relative_to(ROOT)),
            parse_error=f"{type(exc).__name__}: {message}",
        )


class LogStore:
    """Index a run once, retaining the highest serial for every run id."""

    def __init__(self, run: str):
        self.run = run
        self.log_dir = ROOT / f"out_{run}" / "log"
        self.files: dict[str, tuple[int, Path]] = {}
        if not self.log_dir.is_dir():
            return

        for entry in self.log_dir.iterdir():
            match = SERIAL_RE.match(entry.name)
            if not match:
                continue
            run_id = match.group("run_id")
            serial = int(match.group("serial"))
            previous = self.files.get(run_id)
            if previous is None or serial > previous[0]:
                self.files[run_id] = (serial, entry)

    @lru_cache(maxsize=None)
    def get(self, run_id: str) -> LogResult:
        for candidate in dict.fromkeys((run_id, run_id[:220])):
            indexed = self.files.get(candidate)
            if indexed:
                return read_log(indexed[1])
        return LogResult()


@lru_cache(maxsize=None)
def log_store(run: str) -> LogStore:
    return LogStore(run)


@lru_cache(maxsize=None)
def load_subjects(stem: str) -> tuple[tuple[Any, str], ...]:
    path = ROOT / "subjects" / f"memory_link_{stem}.json"
    with open(path, encoding="utf-8") as handle:
        links = json.load(handle)

    rows: list[tuple[Any, str]] = []
    for item in links:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError(f"Invalid link in {path}: {item!r}")
        source, target = item
        if not isinstance(target, str):
            raise ValueError(f"Non-string target in {path}: {target!r}")
        rows.append((source, target))
    return tuple(rows)


def experiment_id(index: int, source: Any, target: str, id_kind: str) -> str:
    if id_kind == "target":
        return target
    if id_kind != "composite":
        raise ValueError(f"Unknown id kind: {id_kind}")
    if isinstance(source, list):
        return f"{index}--{target}"
    return f"{index}--{target}--{source}"


def experiment_ids(
    index: int,
    source: Any,
    target: str,
    id_kind: str,
) -> tuple[str, ...]:
    if id_kind != "sources":
        return (experiment_id(index, source, target, id_kind),)

    source_items = source if isinstance(source, list) else [source]
    sources: list[str] = []
    for item in source_items:
        if isinstance(item, str):
            sources.append(item)
        elif (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[1], str)
        ):
            # Multi-source links store [source_type, source_task_id].
            sources.append(item[1])
        else:
            raise ValueError(f"Invalid source task entry: {item!r}")

    if not sources:
        raise ValueError(f"Invalid source task list: {source!r}")
    if len(set(sources)) != len(sources):
        raise ValueError(f"Duplicate source task in link: {source!r}")
    return tuple(sources)


def validate_configuration(specs: list[DatasetSpec]) -> None:
    if {spec.model for spec in specs} != set(ALLOWED_MODELS):
        raise AssertionError("The configured model set is incomplete.")

    serialized = json.dumps(
        [
            {
                "model": spec.model,
                "subject": spec.subject_stem,
                "runs": [item.run for item in spec.methods],
            }
            for spec in specs
        ],
        sort_keys=True,
    ).lower()
    excluded_tokens = {
        "deepseek": "DeepSeek",
        "ds32": "DeepSeek",
        "self_proqa": "self_proqa",
        "self_repoqa": "self_repoqa",
        "glm47clean": "glm47clean",
        "fromgpt": "cross-model memory",
        "fromgemini": "cross-model memory",
        "fromglm": "cross-model memory",
        "cross_model_memory": "cross-model memory",
    }
    found_exclusions = sorted(
        {label for token, label in excluded_tokens.items() if token in serialized}
    )
    if found_exclusions:
        raise AssertionError(
            "Excluded experiments found in configuration: "
            + ", ".join(found_exclusions)
        )

    selection_specs = [
        spec for spec in specs if spec.study == "memory_selection"
    ]
    for spec in selection_specs:
        methods = {item.key: item for item in spec.methods}
        if spec.subset in {"multi_74", "multirnd_300"} and "raw_traj" in methods:
            raise AssertionError(
                f"Raw-Traj is not meaningful for {spec.subset}."
            )
        if spec.model == "gemini":
            in_traj = methods.get("in_traj")
            if (
                in_traj is None
                or in_traj.run != "gemini/pro_baseline_inline_gen"
                or in_traj.id_kind != "sources"
                or in_traj.outcome_available
            ):
                raise AssertionError(
                    f"Gemini In-Traj memory-only configuration is invalid "
                    f"for {spec.subset}."
                )

    glm_stems = {
        spec.subject_stem
        for spec in specs
        if spec.model == "glm47" and spec.study == "pass_fail_split"
    }
    expected_glm_stems = {
        "glm47_passed_282",
        "glm47_failed_449",
    }
    if glm_stems != expected_glm_stems:
        raise AssertionError(
            "GLM pass/fail must use the original GLM-4.7 282/449 subject files."
        )

    for model in ALLOWED_MODELS:
        outcome_specs = [
            spec
            for spec in specs
            if spec.model == model and spec.study == "pass_fail_split"
        ]
        passed = {
            target
            for _, target in load_subjects(outcome_specs[0].subject_stem)
        }
        failed = {
            target
            for _, target in load_subjects(outcome_specs[1].subject_stem)
        }
        if passed & failed:
            raise AssertionError(f"{model} pass/fail subsets overlap.")
        if len(passed | failed) != 731:
            raise AssertionError(f"{model} pass/fail subsets do not cover 731 tasks.")

    glm_cross = [
        item
        for spec in specs
        if spec.model == "glm47" and spec.study == "pass_fail_split"
        for item in spec.methods
        if item.key == "cross_task_memory"
    ]
    if len(glm_cross) != 2 or any(
        item.run != "glm47cross/pro_baseline_mem" for item in glm_cross
    ):
        raise AssertionError("GLM cross-task pass/fail configuration is incomplete.")


def planned_rows(specs: list[DatasetSpec]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in specs:
        links = load_subjects(spec.subject_stem)
        for link_index, (source, target) in enumerate(links):
            for item in spec.methods:
                run_ids = experiment_ids(
                    link_index,
                    source,
                    target,
                    item.id_kind,
                )
                run_id = (
                    run_ids[0]
                    if len(run_ids) == 1
                    else json.dumps(run_ids, ensure_ascii=False)
                )
                rows.append(
                    {
                        "study": spec.study,
                        "study_label": spec.study_label,
                        "model": spec.model,
                        "model_label": MODEL_LABELS[spec.model],
                        "subset": spec.subset,
                        "subset_label": spec.subset_label,
                        "subset_size": len(links),
                        "subject_file": f"subjects/memory_link_{spec.subject_stem}.json",
                        "split_basis": spec.split_basis,
                        "defining_run": spec.defining_run,
                        "link_index": link_index,
                        "source": json.dumps(source, ensure_ascii=False),
                        "target_instance_id": target,
                        "method": item.key,
                        "method_label": item.label,
                        "run": item.run,
                        "run_id": run_id,
                        "_run_ids": run_ids,
                        "_outcome_available": item.outcome_available,
                    }
                )
    return rows


def read_results(
    rows: list[dict[str, Any]],
    workers: int,
) -> dict[tuple[str, str], LogResult]:
    keys = list(
        dict.fromkeys(
            (row["run"], run_id)
            for row in rows
            for run_id in row["_run_ids"]
        )
    )
    for run in dict.fromkeys(run for run, _ in keys):
        log_store(run)

    def read_one(key: tuple[str, str]) -> tuple[tuple[str, str], LogResult]:
        run, run_id = key
        return key, log_store(run).get(run_id)

    if workers == 1:
        return dict(read_one(key) for key in keys)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return dict(executor.map(read_one, keys))


def build_details(
    rows: list[dict[str, Any]],
    results: dict[tuple[str, str], LogResult],
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for row in rows:
        source_results = [
            results[(row["run"], run_id)] for run_id in row["_run_ids"]
        ]
        outcome_available = bool(row["_outcome_available"])
        if outcome_available:
            if len(source_results) != 1:
                raise AssertionError(
                    f"Outcome row unexpectedly maps to multiple logs: {row}"
                )
            result = source_results[0]
        else:
            found = all(result.found for result in source_results)
            parse_errors = [
                result.parse_error
                for result in source_results
                if result.parse_error
            ]
            memory_counts = [
                result.memories_len for result in source_results
            ]
            memories_len = (
                sum(int(value) for value in memory_counts)
                if found
                and not parse_errors
                and all(value is not None for value in memory_counts)
                else None
            )
            result = LogResult(
                found=found,
                path=json.dumps(
                    [item.path for item in source_results],
                    ensure_ascii=False,
                ),
                parse_error=(
                    "; ".join(str(error) for error in parse_errors)
                    if parse_errors
                    else None
                ),
                memories_len=memories_len,
            )

        public_row = {
            key: value for key, value in row.items() if not key.startswith("_")
        }
        details.append(
            {
                **public_row,
                "log_found": result.found,
                "outcome_available": outcome_available,
                "source_log_n": len(source_results),
                "source_log_found_n": sum(
                    item.found for item in source_results
                ),
                "status": result.status,
                "result_gen": result.result_gen,
                "result_val": result.result_val,
                "is_error": result.status == "error",
                "tot_step": result.tot_step,
                "memories_len": result.memories_len,
                "cost_tokens": result.cost_tokens,
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "log_path": result.path,
                "parse_error": result.parse_error,
            }
        )
    return details


def mean(values: Iterable[Any]) -> float | None:
    numbers = [number for value in values if (number := numeric(value)) is not None]
    return sum(numbers) / len(numbers) if numbers else None


def percent(numerator: int, denominator: int) -> float | None:
    return 100.0 * numerator / denominator if denominator else None


def summarize(details: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    key_columns = (
        "study",
        "study_label",
        "model",
        "model_label",
        "subset",
        "subset_label",
        "subject_file",
        "split_basis",
        "defining_run",
        "method",
        "method_label",
        "run",
    )
    for row in details:
        key = tuple(row[column] for column in key_columns)
        grouped.setdefault(key, []).append(row)

    rows: list[dict[str, Any]] = []
    for key, group in grouped.items():
        identifiers = dict(zip(key_columns, key))
        expected = len(group)
        found_rows = [row for row in group if row["log_found"]]
        outcome_rows = [
            row
            for row in found_rows
            if row.get("outcome_available", True)
        ]
        passed_rows = [row for row in outcome_rows if row["status"] == "pass"]
        status_counts = {
            status: sum(row["status"] == status for row in outcome_rows)
            for status in ("pass", "fail", "error", "unknown", "missing")
        }
        outcomes_available = bool(outcome_rows)
        missing = expected - len(found_rows)
        memory_rows = [
            row for row in found_rows if numeric(row["memories_len"]) is not None
        ]
        memory_positive = [
            row for row in memory_rows if float(row["memories_len"]) >= 1
        ]
        rounds_observed = sum(
            numeric(row["tot_step"]) is not None for row in found_rows
        )

        rows.append(
            {
                **identifiers,
                "subset_size": expected,
                "evaluated_n": len(found_rows),
                "missing_n": missing,
                "outcome_observed_n": len(outcome_rows),
                "pass_n": status_counts["pass"] if outcomes_available else None,
                "not_pass_n": (
                    len(outcome_rows) - status_counts["pass"]
                    if outcomes_available
                    else None
                ),
                "fail_n": status_counts["fail"] if outcomes_available else None,
                "error_n": status_counts["error"] if outcomes_available else None,
                "unknown_n": (
                    status_counts["unknown"] if outcomes_available else None
                ),
                "coverage_pct": percent(len(found_rows), expected),
                # Primary paper metric: pass / logs with an outcome.
                "resolution_rate_pct": (
                    percent(status_counts["pass"], len(outcome_rows))
                    if outcomes_available
                    else None
                ),
                # Also expose the expected-subset denominator for auditability.
                "resolution_rate_expected_pct": (
                    percent(status_counts["pass"], expected)
                    if outcomes_available
                    else None
                ),
                "rounds_observed_n": rounds_observed,
                "mean_rounds": mean(row["tot_step"] for row in found_rows),
                "mean_rounds_passed": mean(
                    row["tot_step"] for row in passed_rows
                ),
                "memory_observed_n": len(memory_rows),
                "mem_ge_1_n": len(memory_positive),
                "mem_ge_1_pct": percent(
                    len(memory_positive),
                    len(memory_rows),
                ),
                "mean_memories": mean(
                    row["memories_len"] for row in memory_rows
                ),
                "mean_memories_when_ge_1": mean(
                    row["memories_len"] for row in memory_positive
                ),
            }
        )

    model_order = {name: index for index, name in enumerate(ALLOWED_MODELS)}
    study_order = {"memory_selection": 0, "pass_fail_split": 1}
    rows.sort(
        key=lambda row: (
            study_order[row["study"]],
            model_order[row["model"]],
            row["subset"],
            row["method"],
        )
    )
    return rows


def build_subset_sizes(specs: list[DatasetSpec]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for spec in specs:
        key = (spec.study, spec.model, spec.subset)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "study": spec.study,
                "study_label": spec.study_label,
                "model": spec.model,
                "model_label": MODEL_LABELS[spec.model],
                "subset": spec.subset,
                "subset_label": spec.subset_label,
                "subset_size": len(load_subjects(spec.subject_stem)),
                "subject_file": f"subjects/memory_link_{spec.subject_stem}.json",
                "split_basis": spec.split_basis,
                "defining_run": spec.defining_run,
            }
        )
    return rows


def validate_results(summary: list[dict[str, Any]], strict: bool) -> list[str]:
    warnings: list[str] = []

    for row in summary:
        if row["missing_n"]:
            warnings.append(
                f"{row['model']}/{row['subset']}/{row['method']}: "
                f"{row['missing_n']} missing of {row['subset_size']}"
            )

    defining = [
        row
        for row in summary
        if row["study"] == "pass_fail_split"
        and row["method"] == "split_reference"
    ]
    for row in defining:
        expected_rate = 100.0 if row["subset"] == "passed" else 0.0
        actual = row["resolution_rate_pct"]
        if actual is None or not math.isclose(actual, expected_rate):
            raise AssertionError(
                f"Pass/fail split mismatch for {row['model']}/{row['subset']}: "
                f"{actual} != {expected_rate}"
            )

    glm_cross = [
        row
        for row in summary
        if row["model"] == "glm47"
        and row["study"] == "pass_fail_split"
        and row["method"] == "cross_task_memory"
    ]
    if {row["subset"] for row in glm_cross} != {"passed", "failed"}:
        raise AssertionError("GLM cross-task pass/fail rows were not exported.")
    if any(row["evaluated_n"] == 0 for row in glm_cross):
        raise AssertionError("GLM cross-task pass/fail runs contain no results.")

    if strict and warnings:
        raise AssertionError("\n".join(warnings))
    return warnings


def full_json_projection(path: Path) -> dict[str, Any]:
    with open(long_path(path), encoding="utf-8") as handle:
        data = json.loads(handle.read(), strict=False)
    result = data.get("result") or {}
    metrics = data.get("metrics") or {}
    return {
        "result_gen": result.get("gen"),
        "result_val": result.get("val"),
        "tot_step": numeric(metrics.get("tot_step")),
        "cost_tokens": numeric(metrics.get("cost_tokens")),
        "prompt_tokens": numeric(metrics.get("prompt_tokens")),
        "completion_tokens": numeric(metrics.get("completion_tokens")),
        "memories_len": len(data.get("memories") or []),
    }


def verify_parser(results: dict[tuple[str, str], LogResult], samples: int) -> None:
    candidates = [
        result
        for result in results.values()
        if result.found and result.path and not result.parse_error
    ]
    if not candidates or samples <= 0:
        return

    count = min(samples, len(candidates))
    if count == 1:
        selected = [candidates[0]]
    else:
        selected = [
            candidates[round(index * (len(candidates) - 1) / (count - 1))]
            for index in range(count)
        ]

    fields = (
        "result_gen",
        "result_val",
        "tot_step",
        "cost_tokens",
        "prompt_tokens",
        "completion_tokens",
        "memories_len",
    )
    for fast in selected:
        path = ROOT / str(fast.path)
        full = full_json_projection(path)
        for field in fields:
            if getattr(fast, field) != full[field]:
                raise AssertionError(
                    f"Fast parser mismatch at {path}, field {field}: "
                    f"{getattr(fast, field)!r} != {full[field]!r}"
                )


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"Refusing to write an empty CSV: {path}")
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def data_dictionary() -> list[dict[str, str]]:
    descriptions = {
        "subset_size": "Number of expected tasks in the subject/link file.",
        "evaluated_n": "Number of expected tasks with a result log.",
        "missing_n": "Expected tasks without a result log.",
        "outcome_observed_n": "Logs with an applicable pass/fail outcome.",
        "pass_n": (
            "Logs whose result.val equals pass; blank for memory-only rows."
        ),
        "not_pass_n": "Evaluated logs not resolved as pass (fail + error + unknown).",
        "fail_n": "Logs whose result.val equals fail.",
        "error_n": "Logs with parse errors or err-prefixed result fields.",
        "unknown_n": "Found logs that are neither pass, fail, nor error.",
        "coverage_pct": "100 * evaluated_n / subset_size.",
        "resolution_rate_pct": (
            "100 * pass_n / outcome_observed_n; blank for memory-only rows."
        ),
        "resolution_rate_expected_pct": "100 * pass_n / subset_size.",
        "rounds_observed_n": "Evaluated logs with a numeric metrics.tot_step.",
        "mean_rounds": "Mean metrics.tot_step over evaluated logs with a value.",
        "mean_rounds_passed": "Mean metrics.tot_step over passed logs with a value.",
        "memory_observed_n": "Evaluated logs with an observed memories count.",
        "mem_ge_1_n": "Logs whose top-level memories array has at least one item.",
        "mem_ge_1_pct": "100 * mem_ge_1_n / memory_observed_n.",
        "mean_memories": "Mean top-level memories-array length over observed logs.",
        "mean_memories_when_ge_1": "Mean memories length among logs with memories >= 1.",
        "status": "One of pass, fail, error, unknown, or missing.",
        "outcome_available": (
            "Whether pass/fail and round metrics apply to this detail row."
        ),
        "source_log_n": "Number of source logs aggregated for this detail row.",
        "source_log_found_n": "Number of required source logs found.",
        "tot_step": "Raw metrics.tot_step for one experiment log.",
        "memories_len": "Length of the raw log's top-level memories array.",
        "source": "JSON-encoded source task id or source-task id list.",
        "target_instance_id": "Target benchmark task id.",
        "run_id": "Identifier used to locate the raw result log.",
        "run": "Run directory stem; raw logs live under out_<run>/log.",
        "defining_run": "Run whose result defines a pass/fail subset, when applicable.",
    }
    rows: list[dict[str, str]] = []
    file_columns = {
        "summary.csv": [
            "subset_size",
            "evaluated_n",
            "missing_n",
            "outcome_observed_n",
            "pass_n",
            "not_pass_n",
            "fail_n",
            "error_n",
            "unknown_n",
            "coverage_pct",
            "resolution_rate_pct",
            "resolution_rate_expected_pct",
            "rounds_observed_n",
            "mean_rounds",
            "mean_rounds_passed",
            "memory_observed_n",
            "mem_ge_1_n",
            "mem_ge_1_pct",
            "mean_memories",
            "mean_memories_when_ge_1",
            "run",
            "defining_run",
        ],
        "details.csv": [
            "status",
            "outcome_available",
            "source_log_n",
            "source_log_found_n",
            "tot_step",
            "memories_len",
            "source",
            "target_instance_id",
            "run_id",
            "run",
            "defining_run",
        ],
        "subset_sizes.csv": ["subset_size", "defining_run"],
        "glm_cross_task_pass_fail.csv": [
            "subset_size",
            "pass_n",
            "not_pass_n",
            "fail_n",
            "resolution_rate_pct",
            "mean_rounds",
            "mem_ge_1_n",
            "mem_ge_1_pct",
        ],
    }
    for filename, columns in file_columns.items():
        for column in columns:
            rows.append(
                {
                    "file": filename,
                    "column": column,
                    "description": descriptions[column],
                }
            )
    return rows


def write_manifest(
    output: Path,
    specs: list[DatasetSpec],
    warnings: list[str],
) -> None:
    manifest = {
        "models": [
            {"key": key, "label": MODEL_LABELS[key]} for key in ALLOWED_MODELS
        ],
        "deepseek_exported": False,
        "excluded_experiments": [
            "DeepSeek",
            "self_proqa/self_repoqa",
            "glm47clean",
            "memory extracted by a different model",
        ],
        "primary_resolution_rate_denominator": "outcome_observed_n",
        "gemini_in_traj": {
            "run": "gemini/pro_baseline_inline_gen",
            "lookup": "source task ids; multi-source memory counts are summed",
            "available_metrics": ["memory"],
            "unavailable_metrics": ["outcome", "resolution_rate", "rounds"],
        },
        "glm_pass_fail": {
            "version": "glm47",
            "passed_subject": "subjects/memory_link_glm47_passed_282.json",
            "failed_subject": "subjects/memory_link_glm47_failed_449.json",
            "defining_run": "glm47/pro_baseline",
            "cross_task_run": "glm47cross/pro_baseline_mem",
        },
        "configured_dataset_count": len(specs),
        "warnings": warnings,
    }
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for CSV and manifest outputs.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=min(12, os.cpu_count() or 1),
        help="Concurrent raw-log readers.",
    )
    parser.add_argument(
        "--verify-parser-samples",
        type=int,
        default=24,
        help="Number of fast-parser results to compare with full JSON decoding.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail after writing if any configured result log is missing.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("--workers must be at least 1.")
    if args.verify_parser_samples < 0:
        raise ValueError("--verify-parser-samples cannot be negative.")

    output_dir = (
        args.output_dir
        if args.output_dir.is_absolute()
        else ROOT / args.output_dir
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    specs = build_dataset_specs()
    validate_configuration(specs)
    plan = planned_rows(specs)
    results = read_results(plan, args.workers)
    verify_parser(results, args.verify_parser_samples)
    details = build_details(plan, results)
    summary = summarize(details)
    subset_sizes = build_subset_sizes(specs)

    warnings = validate_results(summary, strict=False)
    glm_cross_task = [
        row
        for row in summary
        if row["model"] == "glm47"
        and row["study"] == "pass_fail_split"
        and row["method"] == "cross_task_memory"
    ]

    write_csv(output_dir / "summary.csv", summary)
    write_csv(output_dir / "details.csv", details)
    write_csv(output_dir / "subset_sizes.csv", subset_sizes)
    write_csv(
        output_dir / "glm_cross_task_pass_fail.csv",
        glm_cross_task,
    )
    write_csv(output_dir / "data_dictionary.csv", data_dictionary())
    write_manifest(output_dir / "manifest.json", specs, warnings)

    print(
        f"Exported {len(details):,} detail rows and "
        f"{len(summary):,} summary rows to {output_dir}"
    )
    print(
        "Models: "
        + ", ".join(MODEL_LABELS[model] for model in ALLOWED_MODELS)
        + " (DeepSeek excluded)"
    )
    print(
        "GLM pass/fail: glm47 282/449; "
        "cross-task run glm47cross/pro_baseline_mem"
    )
    if warnings:
        print(f"Warnings ({len(warnings)}):")
        for warning in warnings:
            print(f"  - {warning}")

    if args.strict:
        validate_results(summary, strict=True)


if __name__ == "__main__":
    main()
