"""T04 acceptance for exact cutoffs and medium-adjustment comparisons."""

from test_rectangle import ProjectTestCase


class ErrorPolicyAcceptanceTest(ProjectTestCase):
    def width_pair(self, second_length):
        original = self.project["measurements"][0]
        second = dict(original, id="M7", value_mm=second_length)
        self.project["measurements"].append(second)
        return original, second

    def test_both_residual_signs_at_the_30_and_100_mm_boundaries(self):
        _, second = self.width_pair(3060)
        scenarios = [
            (3060, 30, "normal", "auto_proposed", True),
            (3060.02, 30.01, "medium", "medium_eligible", True),
            (3199.98, 99.99, "medium", "medium_eligible", True),
            (3200, 100, "severe", "manual_review", False),
            (3200.02, 100.01, "severe", "manual_review", False),
        ]
        for length, residual, severity, decision, review_ready in scenarios:
            with self.subTest(residual_mm=residual):
                second["value_mm"] = length
                result = self.run_project(self.project)
                self.assertIs(result["review_ready"], review_ready)
                self.assertIs(result["formal_output_allowed"], False)
                records = {row["id"]: row for row in result["measurements"]}
                for identifier, sign in (("M1", 1), ("M7", -1)):
                    row = records[identifier]
                    self.assertEqual(row["severity"], severity)
                    self.assertEqual(row["decision"], decision)
                    self.assert_distance(row["residual_mm"], sign * residual)
                    if severity == "medium":
                        comparison = row["comparison"]
                        self.assertIs(comparison["retained_feasible"], True)
                        self.assertAlmostEqual(
                            comparison["retained_sse_mm2"], 4 * residual**2, delta=1e-7
                        )
                        self.assertAlmostEqual(
                            comparison["adjusted_sse_mm2"], 2 * residual**2, delta=1e-7
                        )
                        self.assertEqual(comparison["new_severe_records"], [])

    def test_thresholds_are_configurable(self):
        self.width_pair(3056)
        self.project["config"] = {"thresholds_mm": {"normal_max": 25, "severe_min": 28}}
        result = self.run_project(self.project)
        records = {row["id"]: row for row in result["measurements"]}
        self.assertEqual(records["M1"]["severity"], "severe")
        self.assertEqual(records["M7"]["severity"], "severe")
        self.assertIs(result["review_ready"], False)
        self.assertIs(result["formal_output_allowed"], False)

    def test_medium_adjustment_cannot_create_a_severe_error_elsewhere(self):
        original, high = self.width_pair(3080)
        high["confidence"] = "high"
        self.project["measurements"].append(
            dict(original, id="M8", value_mm=2950, confidence="low")
        )
        result = self.run_project(self.project)
        self.assertIs(result["review_ready"], False)
        self.assertIs(result["formal_output_allowed"], False)
        records = {row["id"]: row for row in result["measurements"]}
        medium, severe = records["M1"], records["M8"]
        self.assertEqual(medium["severity"], "medium")
        self.assertEqual(medium["decision"], "manual_review")
        self.assert_distance(medium["residual_mm"], 410 / 7)
        self.assertEqual(severe["severity"], "severe")
        self.assertEqual(severe["decision"], "manual_review")
        self.assert_distance(severe["residual_mm"], 760 / 7)
        comparison = medium["comparison"]
        self.assertTrue(comparison["retained_feasible"])
        self.assertAlmostEqual(comparison["retained_sse_mm2"], 26225, delta=1e-7)
        self.assertAlmostEqual(comparison["adjusted_sse_mm2"], 402500 / 49, delta=1e-7)
        self.assertIn("M8", comparison["new_severe_records"])
        self.assertIn("M8", medium["related_records"])
        self.assertTrue(medium["reason"])

    def test_infeasible_retention_requires_manual_review(self):
        original, second = self.width_pair(3050)
        original["confidence"] = "locked"
        result = self.run_project(self.project)
        rows = {row["id"]: row for row in result["measurements"]}
        medium = rows[second["id"]]
        self.assertEqual(medium["severity"], "medium")
        self.assertEqual(medium["decision"], "manual_review")
        self.assertFalse(medium["comparison"]["retained_feasible"])
        self.assertIn("M1", medium["related_records"])
        self.assertTrue(medium["reason"])
        self.assert_distance(rows["M1"]["candidate_mm"], 3000)
        self.assert_distance(medium["residual_mm"], -50)
        self.assertIs(result["review_ready"], False)
        self.assertIs(result["formal_output_allowed"], False)
