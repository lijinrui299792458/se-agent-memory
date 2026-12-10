import tempfile
import unittest
from pathlib import Path

import export_supplementary_experiment_latex as exporter


class SupplementaryLatexExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all_rows = exporter.read_summary(exporter.DEFAULT_SUMMARY)
        cls.rows = exporter.select_memory_rows(cls.all_rows)

    def test_latex_escape(self):
        self.assertEqual(
            exporter.latex_escape(r"a_b&c%#"),
            r"a\_b\&c\%\#",
        )

    def test_summary_integrity(self):
        self.assertTrue(
            any(row["study"] == "pass_fail_split" for row in self.all_rows)
        )
        exporter.validate_rows(self.rows)
        self.assertEqual(
            {row["study"] for row in self.rows},
            {"memory_selection"},
        )
        self.assertEqual(
            {row["method_label"] for row in self.rows},
            {"Baseline", "Post-hoc", "In-Traj", "Raw-Traj"},
        )
        self.assertEqual(
            {row["subset_label"] for row in self.rows},
            {
                "Full-Coverage",
                "High-Coverage",
                "Multi-Coverage",
                "Random",
                "Multi-Random",
            },
        )

    def test_rendered_tables_cover_all_rows(self):
        memory_tables = exporter.table_groups(self.rows)
        self.assertIn(
            r"\multicolumn{8}{r}{\footnotesize Continued on next page} \\",
            memory_tables["gpt5"],
        )
        self.assertIn("Passed/Total", memory_tables["gpt5"])
        self.assertEqual(
            {
                model: table.count(r" \\") - 3
                for model, table in memory_tables.items()
            },
            {"gpt5": 18, "gemini": 18, "glm47": 18},
        )
        self.assertNotIn("Multi-Coverage & Raw-Traj", memory_tables["gpt5"])
        self.assertNotIn("Multi-Random & Raw-Traj", memory_tables["glm47"])

        gemini = memory_tables["gemini"]
        self.assertIn("Full-Coverage & In-Traj & --/195 & -- & -- & --", gemini)
        self.assertIn("Multi-Coverage & In-Traj & --/74 & -- & -- & --", gemini)

    def test_write_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = exporter.write_outputs(self.rows, Path(directory))
            self.assertEqual(len(paths), 5)
            self.assertTrue(all(path.is_file() for path in paths))
            combined = (
                Path(directory) / "supplementary_experiment_results.tex"
            ).read_text(encoding="utf-8")
            standalone = (
                Path(directory)
                / "supplementary_experiment_results_standalone.tex"
            ).read_text(encoding="utf-8")
            self.assertIn(r"\subsection{Memory-selection experiments}", combined)
            self.assertNotIn("Pass/fail", combined)
            self.assertNotIn("Cross-task", combined)
            self.assertIn(r"\documentclass[10pt]{article}", standalone)
            self.assertIn(
                r"\usepackage[letterpaper,margin=1.4cm]{geometry}",
                standalone,
            )
            self.assertNotIn("a4paper", standalone)


if __name__ == "__main__":
    unittest.main()
