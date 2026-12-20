"""H5: the fixed-seed validation corpus counts every generated input."""
import unittest


class CorpusTests(unittest.TestCase):
    def test_attack_small_run_has_no_crash(self):
        from tools.attack import run

        report = run(1, 200)
        counts = report["counts"]
        self.assertEqual(counts["crashed"], 0)
        self.assertEqual(sum(counts.values()), 200)
        self.assertGreater(counts["accepted"], 0)
        self.assertGreater(counts["refused"], 0)
        self.assertEqual(report["disagreements"], 0)
        self.assertEqual({row["surface"] for row in report["cases"]}, {"csv", "xml", "reimport", "http", "own_plan"})
        for row in report["cases"]:
            self.assertRegex(row["input_hash"], r"^[a-f0-9]{64}$")
            self.assertTrue(row["reason"], row)
