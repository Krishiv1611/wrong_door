"""V3 S7: synthetic history advantage study across 9 scenarios and 3 information budgets."""
import unittest

from tools.history_study import run_study


class HistoryStudyTests(unittest.TestCase):
    def test_full_history_answers_every_scenario_with_zero_wrong_or_phantom(self):
        data = run_study()
        self.assertEqual(data["denominator"], 9)
        fh = data["summary"]["full_history"]
        self.assertEqual(fh["wrong"], 0, data)
        self.assertEqual(fh["phantom"], 0, data)
        self.assertEqual(fh["missing"], 0, data)
        self.assertEqual(fh["correct_direct"] + fh["correct_fallback"], 9, data)

    def test_endpoints_only_misses_intermediate_stop_in_aba_and_abc(self):
        data = run_study()
        by_name = {r["scenario"]: r["outcomes"] for r in data["rows"]}
        self.assertEqual(by_name["A_to_B_to_A"]["first_and_final"], "missing")
        self.assertEqual(by_name["A_to_B_to_A"]["full_history"], "correct_direct")
        self.assertEqual(by_name["A_to_B_to_C"]["first_and_final"], "missing")
        self.assertEqual(by_name["A_to_B_to_C"]["full_history"], "correct_direct")
        self.assertEqual(by_name["unpublished_preview"]["full_history"], "correct_direct")
        self.assertEqual(by_name["split_track"]["full_history"], "correct_direct")
        self.assertEqual(by_name["overfull_door"]["full_history"], "correct_fallback")


if __name__ == "__main__":
    unittest.main()
