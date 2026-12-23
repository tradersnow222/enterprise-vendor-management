import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.followup import grade_followup
from scripts.samples import SAMPLES_DIR

REPO = Path(__file__).resolve().parent.parent
GOLDEN = json.loads((SAMPLES_DIR / "golden-cases.json").read_text())


class GoldenEvalTest(unittest.TestCase):
    def test_golden_file_has_ten_cases_with_input_expected_and_grader(self):
        self.assertEqual(len(GOLDEN["cases"]), 10)
        self.assertEqual([case["id"] for case in GOLDEN["cases"]], list(range(1, 11)))
        for case in GOLDEN["cases"]:
            with self.subTest(case=case["id"]):
                self.assertIn("input", case)
                self.assertIn("expected", case)
                self.assertEqual(case["grader"], "code")

    def test_wording_rows_match_the_expected_grade(self):
        for row in GOLDEN["wording"]:
            with self.subTest(row=row["id"]):
                grade, _why = grade_followup(row["text"], row["fields"])
                self.assertEqual(grade, row["expected"])

    def test_script_passes_every_golden_case_and_wording_row(self):
        result = subprocess.run(
            [sys.executable, "-m", "scripts.golden_eval"],
            cwd=REPO, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[-4], f"golden cases: {len(GOLDEN['cases'])} of {len(GOLDEN['cases'])} PASS")
        self.assertEqual(lines[-3], f"wording checks: {len(GOLDEN['wording'])} of {len(GOLDEN['wording'])} PASS")
        mutations = [row for row in GOLDEN["wording"] if row["kind"] in ("broken", "mutation")]
        goods = [row for row in GOLDEN["wording"] if row["kind"] in ("good", "reworded")]
        self.assertEqual(
            lines[-2],
            f"mutation audit: {len(mutations)} of {len(mutations)} broken messages failed; "
            f"{len(goods)} of {len(goods)} good messages passed",
        )
        total = len(GOLDEN["cases"]) + len(GOLDEN["wording"])
        self.assertEqual(lines[-1], f"golden eval: {total} of {total} PASS")
        for case in GOLDEN["cases"]:
            self.assertTrue(any(line.startswith(f"PASS golden {case['id']}:") for line in lines), case["id"])
        for row in GOLDEN["wording"]:
            self.assertIn(f"PASS wording {row['id']}: {row['expected']}", lines)

    def test_make_eval_runs_lifecycle_then_golden_cases(self):
        makefile = (REPO / "Makefile").read_text()
        self.assertIn("eval:\n\t@python3 -m scripts.lifecycle_check\n\t@python3 -m scripts.golden_eval\n", makefile)


if __name__ == "__main__":
    unittest.main()
