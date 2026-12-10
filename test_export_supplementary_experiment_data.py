import csv
import math
import unittest

import export_supplementary_experiment_data as exporter


class SupplementaryExportTests(unittest.TestCase):
    def test_configuration_applies_all_exclusions_and_uses_original_glm_split(self):
        specs = exporter.build_dataset_specs()
        exporter.validate_configuration(specs)

        self.assertEqual(
            {spec.model for spec in specs},
            {"gpt5", "gemini", "glm47"},
        )
        glm_outcomes = {
            spec.subject_stem: spec
            for spec in specs
            if spec.model == "glm47" and spec.study == "pass_fail_split"
        }
        self.assertEqual(
            set(glm_outcomes),
            {"glm47_passed_282", "glm47_failed_449"},
        )
        for spec in glm_outcomes.values():
            runs = {item.key: item.run for item in spec.methods}
            self.assertEqual(runs["split_reference"], "glm47/pro_baseline")
            expected_stem = (
                "passed_282"
                if spec.subject_stem == "glm47_passed_282"
                else "failed_449"
            )
            self.assertEqual(
                runs["post_hoc"],
                f"glm47/pro_{expected_stem}_mem",
            )
            self.assertEqual(
                runs["cross_task_memory"],
                "glm47cross/pro_baseline_mem",
            )

        gemini_selection = [
            spec
            for spec in specs
            if spec.model == "gemini" and spec.study == "memory_selection"
        ]
        self.assertEqual(len(gemini_selection), 5)
        for spec in gemini_selection:
            methods = {item.key: item for item in spec.methods}
            in_traj = methods["in_traj"]
            self.assertEqual(in_traj.run, "gemini/pro_baseline_inline_gen")
            self.assertEqual(in_traj.id_kind, "sources")
            self.assertFalse(in_traj.outcome_available)
            if spec.subset in {"multi_74", "multirnd_300"}:
                self.assertNotIn("raw_traj", methods)

        serialized = repr(specs).lower()
        for excluded in (
            "deepseek",
            "ds32",
            "self_proqa",
            "self_repoqa",
            "glm47clean",
            "fromgpt",
            "fromgemini",
            "fromglm",
            "cross_model_memory",
        ):
            self.assertNotIn(excluded, serialized)

    def test_experiment_id_formats(self):
        self.assertEqual(
            exporter.experiment_id(3, "source", "target", "target"),
            "target",
        )
        self.assertEqual(
            exporter.experiment_id(3, "source", "target", "composite"),
            "3--target--source",
        )
        self.assertEqual(
            exporter.experiment_id(3, ["a", "b"], "target", "composite"),
            "3--target",
        )
        self.assertEqual(
            exporter.experiment_ids(
                3,
                [["repoqa", "a"], ["bugfix", "b"]],
                "target",
                "sources",
            ),
            ("a", "b"),
        )

    def test_memory_only_source_logs_are_aggregated(self):
        row = {
            "study": "memory_selection",
            "study_label": "Memory-selection subsets",
            "model": "gemini",
            "model_label": "Gemini-3-Pro",
            "subset": "multi_74",
            "subset_label": "Multi-source coverage",
            "subset_size": 1,
            "subject_file": "subjects/toy.json",
            "split_basis": "test",
            "defining_run": None,
            "link_index": 0,
            "source": '["a", "b"]',
            "target_instance_id": "target",
            "method": "in_traj",
            "method_label": "In-trajectory memory generation",
            "run": "gemini/pro_baseline_inline_gen",
            "run_id": '["a", "b"]',
            "_run_ids": ("a", "b"),
            "_outcome_available": False,
        }
        results = {
            (row["run"], "a"): exporter.LogResult(
                found=True,
                path="a.json",
                memories_len=2,
            ),
            (row["run"], "b"): exporter.LogResult(
                found=True,
                path="b.json",
                memories_len=3,
            ),
        }

        detail = exporter.build_details([row], results)[0]
        self.assertEqual(detail["memories_len"], 5)
        self.assertEqual(detail["source_log_n"], 2)
        self.assertEqual(detail["source_log_found_n"], 2)
        self.assertFalse(detail["outcome_available"])
        self.assertNotIn("_run_ids", detail)

    def test_memory_array_counter_handles_nested_json_and_punctuation(self):
        self.assertEqual(exporter.count_json_array_items(b" [] trailing"), 0)
        self.assertEqual(
            exporter.count_json_array_items(
                b'[{"text": "comma, bracket ] and escape \\\\"}, '
                b'{"nested": [1, 2, {"x": true}]}] trailing'
            ),
            2,
        )

    def test_summary_denominators_rounds_and_memories(self):
        common = {
            "study": "memory_selection",
            "study_label": "Memory-selection subsets",
            "model": "gpt5",
            "model_label": "GPT-5",
            "subset": "toy",
            "subset_label": "Toy",
            "subject_file": "subjects/toy.json",
            "split_basis": "test",
            "defining_run": None,
            "method": "post_hoc",
            "method_label": "Post-hoc memory",
            "run": "play/toy",
        }
        details = [
            {
                **common,
                "log_found": True,
                "outcome_available": True,
                "status": "pass",
                "tot_step": 10,
                "memories_len": 2,
            },
            {
                **common,
                "log_found": True,
                "outcome_available": True,
                "status": "fail",
                "tot_step": 20,
                "memories_len": 0,
            },
            {
                **common,
                "log_found": False,
                "outcome_available": True,
                "status": "missing",
                "tot_step": None,
                "memories_len": None,
            },
        ]

        row = exporter.summarize(details)[0]
        self.assertEqual(row["subset_size"], 3)
        self.assertEqual(row["evaluated_n"], 2)
        self.assertEqual(row["outcome_observed_n"], 2)
        self.assertEqual(row["pass_n"], 1)
        self.assertEqual(row["not_pass_n"], 1)
        self.assertAlmostEqual(row["coverage_pct"], 200 / 3)
        self.assertAlmostEqual(row["resolution_rate_pct"], 50.0)
        self.assertAlmostEqual(row["resolution_rate_expected_pct"], 100 / 3)
        self.assertAlmostEqual(row["mean_rounds"], 15.0)
        self.assertAlmostEqual(row["mean_rounds_passed"], 10.0)
        self.assertEqual(row["mem_ge_1_n"], 1)
        self.assertAlmostEqual(row["mem_ge_1_pct"], 50.0)
        self.assertAlmostEqual(row["mean_memories"], 1.0)
        self.assertAlmostEqual(row["mean_memories_when_ge_1"], 2.0)

    def test_memory_only_summary_leaves_outcome_and_rounds_blank(self):
        common = {
            "study": "memory_selection",
            "study_label": "Memory-selection subsets",
            "model": "gemini",
            "model_label": "Gemini-3-Pro",
            "subset": "toy",
            "subset_label": "Toy",
            "subject_file": "subjects/toy.json",
            "split_basis": "test",
            "defining_run": None,
            "method": "in_traj",
            "method_label": "In-trajectory memory generation",
            "run": "gemini/pro_baseline_inline_gen",
        }
        details = [
            {
                **common,
                "log_found": True,
                "outcome_available": False,
                "status": "unknown",
                "tot_step": None,
                "memories_len": 3,
            },
            {
                **common,
                "log_found": True,
                "outcome_available": False,
                "status": "unknown",
                "tot_step": None,
                "memories_len": 0,
            },
        ]

        row = exporter.summarize(details)[0]
        self.assertEqual(row["evaluated_n"], 2)
        self.assertEqual(row["outcome_observed_n"], 0)
        self.assertIsNone(row["pass_n"])
        self.assertIsNone(row["resolution_rate_pct"])
        self.assertIsNone(row["mean_rounds"])
        self.assertEqual(row["mem_ge_1_n"], 1)
        self.assertEqual(row["mean_memories"], 1.5)

    def test_generated_exports_pass_integrity_checks(self):
        output_dir = exporter.DEFAULT_OUTPUT_DIR
        summary_path = output_dir / "summary.csv"
        details_path = output_dir / "details.csv"
        if not summary_path.is_file() or not details_path.is_file():
            self.skipTest("Run the exporter before checking generated files.")

        with open(summary_path, encoding="utf-8-sig", newline="") as handle:
            summary = list(csv.DictReader(handle))
        with open(details_path, encoding="utf-8-sig", newline="") as handle:
            details = list(csv.DictReader(handle))

        self.assertEqual(len(summary), 89)
        self.assertEqual(len(details), 23_038)
        self.assertEqual({row["model"] for row in summary}, set(exporter.ALLOWED_MODELS))
        serialized = repr(summary).lower()
        for excluded in (
            "deepseek",
            "ds32",
            "self_proqa",
            "self_repoqa",
            "glm47clean",
            "fromgpt",
            "fromgemini",
            "fromglm",
            "cross_model_memory",
        ):
            self.assertNotIn(excluded, serialized)
        self.assertTrue(all(int(row["missing_n"]) == 0 for row in summary))
        for row in summary:
            if int(row["outcome_observed_n"]) == 0:
                self.assertEqual(row["pass_n"], "")
                self.assertEqual(row["resolution_rate_pct"], "")
                self.assertEqual(row["mean_rounds"], "")
            else:
                expected_rate = (
                    100.0
                    * int(row["pass_n"])
                    / int(row["outcome_observed_n"])
                )
                self.assertTrue(
                    math.isclose(
                        float(row["resolution_rate_pct"]),
                        expected_rate,
                        rel_tol=1e-12,
                    )
                )

        gemini_in_traj = [
            row
            for row in summary
            if row["model"] == "gemini"
            and row["study"] == "memory_selection"
            and row["method"] == "in_traj"
        ]
        self.assertEqual(len(gemini_in_traj), 5)
        self.assertTrue(
            all(
                row["run"] == "gemini/pro_baseline_inline_gen"
                and row["pass_n"] == ""
                and row["resolution_rate_pct"] == ""
                and row["mean_rounds"] == ""
                and int(row["memory_observed_n"]) == int(row["subset_size"])
                for row in gemini_in_traj
            )
        )

        glm_cross = [
            row
            for row in summary
            if row["model"] == "glm47"
            and row["study"] == "pass_fail_split"
            and row["method"] == "cross_task_memory"
        ]
        self.assertEqual(
            {(row["subset"], int(row["subset_size"])) for row in glm_cross},
            {("passed", 282), ("failed", 449)},
        )


if __name__ == "__main__":
    unittest.main()
