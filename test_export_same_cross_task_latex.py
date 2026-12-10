import tempfile
import unittest
from pathlib import Path

import export_same_cross_task_latex as exporter


class SameCrossTaskLatexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cross_rows = exporter.build_cross_rows(
            exporter.read_csv(exporter.DEFAULT_CROSS_SUMMARY)
        )
        cls.same_rows = exporter.build_same_rows(
            exporter.read_csv(exporter.DEFAULT_SAME_SUMMARY)
        )
        cls.base_rows = cls.same_rows + cls.cross_rows
        cls.same_recording_rows = exporter.build_same_recording_rows()
        cls.rows = exporter.structure_rows(
            cls.base_rows, cls.same_recording_rows
        )

    def test_scope_and_integrity(self):
        exporter.validate_normalized_rows(self.base_rows)
        exporter.validate_structured_rows(self.rows)
        self.assertEqual(len(self.same_rows), 36)
        self.assertEqual(len(self.cross_rows), 108)
        self.assertEqual(
            len([row for row in self.rows if row["scope"] == "same_task"]),
            30,
        )
        self.assertEqual(
            len([row for row in self.rows if row["scope"] == "cross_task"]),
            90,
        )
        self.assertEqual(
            {row["model"] for row in self.rows},
            {"gpt5", "gemini", "glm47"},
        )
        self.assertEqual(
            {row["basis_label"] for row in self.rows},
            {"Standard", "Recording"},
        )
        self.assertEqual(
            {row["configuration_label"] for row in self.rows},
            {"Baseline", "Post-hoc", "In-Traj", "Raw-Traj"},
        )
        self.assertTrue(
            all(
                legacy not in row
                for row in self.rows
                for legacy in ("method", "method_label", "arm", "arm_label")
            )
        )
        serialized = repr(self.rows).lower()
        for forbidden in exporter.FORBIDDEN_TEXT:
            self.assertNotIn(forbidden, serialized)

    def test_cross_rows_match_previous_ipynb(self):
        exporter.validate_cross_against_ipynb_tables(
            self.base_rows, exporter.DEFAULT_LEGACY_TABLE_DIR
        )

    def test_same_recording_rows_match_previous_ipynb(self):
        exporter.validate_same_recording_against_ipynb(
            self.rows, exporter.DEFAULT_SAME_RECORDING_SUMMARY
        )

    def test_names_and_unavailable_gemini_in_traj(self):
        self.assertEqual(
            {
                row["setting_label"]
                for row in self.cross_rows
            },
            {"Full-Coverage", "High-Coverage", "Random"},
        )
        unavailable = [
            row for row in self.rows
            if row["model"] == "gemini"
            and row["basis"] == "recording"
            and row["configuration"] == "in_traj"
        ]
        self.assertEqual(len(unavailable), 8)
        self.assertTrue(
            all(row["resolution_rate_pct"] is None for row in unavailable)
        )

    def test_independent_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = exporter.write_outputs(self.rows, Path(directory))
            self.assertEqual(len(paths), 9)
            self.assertTrue(all(path.is_file() for path in paths))
            combined = (
                Path(directory) / "same_cross_task_tables.tex"
            ).read_text(encoding="utf-8")
            standalone = (
                Path(directory) / "same_cross_task_tables_standalone.tex"
            ).read_text(encoding="utf-8")
            csv_header = (
                Path(directory) / "same_cross_task_summary.csv"
            ).read_text(encoding="utf-8-sig").splitlines()[0]
            self.assertIn("Same-task pass/fail results", combined)
            self.assertIn(
                "Cross-task source-pass/source-fail results", combined
            )
            self.assertIn("Full-Coverage", combined)
            self.assertIn("High-Coverage", combined)
            self.assertIn("Random", combined)
            self.assertIn("Pass/Total", combined)
            self.assertIn("Classification basis", combined)
            self.assertIn("Configuration", combined)
            self.assertNotIn("Method & Arm", combined)
            self.assertNotIn("Eval./Total", combined)
            self.assertNotIn("Not-pass", combined)
            self.assertNotIn(r"Mem $\geq 1$", combined)
            self.assertNotIn("Mean mem.", combined)
            self.assertNotIn(r"\begin{landscape}", standalone)
            self.assertNotIn("pdflscape", standalone)
            for removed_column in (
                "method",
                "arm",
                "evaluated_n",
                "not_pass_n",
                "memory_observed_n",
                "mem_ge_1_n",
                "mean_memories",
            ):
                self.assertNotIn(removed_column, csv_header.split(","))
            self.assertIn("letterpaper", standalone)
            self.assertIn(r"\fontsize{9pt}{10.5pt}\selectfont", standalone)


if __name__ == "__main__":
    unittest.main()
