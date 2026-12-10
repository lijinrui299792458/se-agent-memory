import tempfile
import unittest
from pathlib import Path

import export_supplementary_all_latex as exporter
import export_supplementary_experiment_latex as common


class SupplementaryAllLatexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = exporter.select_rows(
            common.read_summary(exporter.DEFAULT_SUMMARY)
        )

    def test_selection_and_integrity(self):
        exporter.validate_rows(self.rows)
        serialized = repr(self.rows).lower()
        self.assertNotIn("ds32", serialized)
        self.assertNotIn("multi_74", serialized)
        self.assertEqual(
            {row["setting_label"] for row in self.rows},
            {"Full-Coverage", "High-Coverage", "Random", "Pass", "Fail"},
        )
        self.assertEqual(
            {row["display_method"] for row in self.rows},
            {"Baseline", "Post-hoc", "In-Traj", "Raw-Traj"},
        )

    def test_tables_cover_same_cross_and_pass_fail(self):
        tables = exporter.table_groups(self.rows)
        self.assertEqual(len(tables), 8)
        self.assertIn(
            "Full-Coverage & Post-hoc",
            tables["same_task_selection_gpt5"],
        )
        self.assertIn(
            "High-Coverage & Raw-Traj",
            tables["same_task_selection_glm47"],
        )
        self.assertIn(
            "Pass & Post-hoc",
            tables["same_task_pass_fail_gpt5"],
        )
        self.assertIn(
            "Fail & In-Traj",
            tables["same_task_pass_fail_glm47"],
        )
        self.assertIn(
            "Full-Coverage & Baseline",
            tables["cross_task_selection_glm47"],
        )
        self.assertIn(
            "Full-Coverage & Post-hoc",
            tables["cross_task_selection_glm47"],
        )
        self.assertIn(
            "Fail & Post-hoc",
            tables["cross_task_pass_fail_glm47"],
        )

    def test_write_outputs_and_standalone_format(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = exporter.write_outputs(self.rows, Path(directory))
            self.assertEqual(len(paths), 10)
            self.assertTrue(all(path.is_file() for path in paths))

            fragment = (
                Path(directory) / "supplementary_all_results.tex"
            ).read_text(encoding="utf-8")
            standalone = (
                Path(directory) / "supplementary_all_results_standalone.tex"
            ).read_text(encoding="utf-8")

            self.assertIn("Same-task pass/fail subset results", fragment)
            self.assertIn("Cross-task pass/fail subset results", fragment)
            self.assertIn(r"\documentclass[10pt,letterpaper]{article}", standalone)
            self.assertIn(
                r"\fontsize{9pt}{10.5pt}\selectfont",
                standalone,
            )
            self.assertIn(
                r"\usepackage[letterpaper,margin=0.55in]{geometry}",
                standalone,
            )
            self.assertNotIn("a4paper", standalone)


if __name__ == "__main__":
    unittest.main()
