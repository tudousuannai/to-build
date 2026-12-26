"""T09 acceptance for wall targets, 0/5 dimensions and adjustment budgets."""

from test_rectangle import ProjectTestCase


class PreferencesAcceptanceTest(ProjectTestCase):
    def select_preferences(self, budget=5, thicknesses=None):
        preferences = {"enabled": True, "budget_mm": budget}
        if thicknesses is not None:
            preferences["wall_thicknesses_mm"] = thicknesses
        self.project["config"] = {"preferences": preferences}

    def set_south_wall_measurement(self, length, locked=False):
        for row in self.project["measurements"]:
            row["confidence"] = "locked"
        south = self.project["measurements"][2]
        south["value_mm"] = length
        if not locked:
            south["confidence"] = "normal"
        return south

    def width_between(self, result, start, end):
        return result["points"][end][0] - result["points"][start][0]

    def rows_by_id(self, result):
        return {row["id"]: row for row in result["measurements"]}

    def test_common_thickness_uses_exactly_the_five_mm_budget_and_preserves_baseline(self):
        self.set_south_wall_measurement(115)
        self.select_preferences()
        result = self.run_project(self.project)
        self.assertEqual(result["status"], "candidate")
        self.assertIs(result["formal_output_allowed"], False)
        self.assertIs(result["review_ready"], True)
        self.assertTrue(result["beautification"]["applied"])
        self.assert_distance(result["beautification"]["budget_mm"], 5)
        self.assert_distance(result["baseline"]["walls"]["W1"]["thickness_mm"], 115)
        self.assert_distance(result["walls"]["W1"]["thickness_mm"], 120)
        self.assert_distance(result["baseline"]["weighted_rms_mm"], 0)
        self.assert_distance(result["weighted_rms_mm"], 5)
        self.assertAlmostEqual(result["weighted_sse_mm2"], 25, delta=1e-7)
        self.assertAlmostEqual(result["baseline"]["weighted_sse_mm2"], 0, delta=1e-7)
        self.assert_distance(result["points"]["P1"][1] - result["points"]["P5"][1], 120)
        before, after = self.rows_by_id(result["baseline"]), self.rows_by_id(result)
        self.assertEqual(before["M3"]["value_mm"], 115)
        self.assertEqual(after["M3"]["value_mm"], 115)
        self.assert_distance(before["M3"]["residual_mm"], 0)
        self.assert_distance(after["M3"]["residual_mm"], 5)
        self.assertTrue(
            any(change["id"] == "W1" and change["kind"]
                and change["from_mm"] == 115 and change["to_mm"] == 120
                for change in result["beautification"]["changes"])
        )

    def test_target_outside_budget_is_rejected_and_a_tighter_budget_is_respected(self):
        self.set_south_wall_measurement(114.99)
        self.select_preferences()
        result = self.run_project(self.project)
        self.assert_distance(result["baseline"]["walls"]["W1"]["thickness_mm"], 114.99)
        self.assert_distance(result["walls"]["W1"]["thickness_mm"], 115)
        self.assert_distance(result["weighted_rms_mm"], 0.01)
        self.assert_distance(self.rows_by_id(result)["M3"]["absolute_residual_mm"], 0.01)

        self.set_south_wall_measurement(115)
        self.select_preferences(budget=4.99)
        constrained = self.run_project(self.project)
        self.assert_distance(constrained["walls"]["W1"]["thickness_mm"], 115)
        self.assertFalse(constrained["beautification"]["applied"])

    def test_locked_nonstandard_thickness_and_custom_soft_target(self):
        self.set_south_wall_measurement(115, locked=True)
        self.select_preferences(thicknesses=[118, 120])
        locked = self.run_project(self.project)
        self.assertFalse(locked["beautification"]["applied"])
        self.assert_distance(locked["walls"]["W1"]["thickness_mm"], 115)
        self.assert_distance(locked["weighted_rms_mm"], 0)
        self.assert_distance(self.rows_by_id(locked)["M3"]["residual_mm"], 0)
        self.assert_distance(locked["walls"]["W4"]["thickness_mm"], 173)

        self.set_south_wall_measurement(116)
        self.select_preferences(thicknesses=[118])
        custom = self.run_project(self.project)
        self.assert_distance(custom["walls"]["W1"]["thickness_mm"], 118)
        self.assert_distance(custom["weighted_rms_mm"], 2)

    def test_candidate_must_not_raise_warning_in_either_residual_direction(self):
        for raw_primary, raw_secondary, baseline, initial_residual in (
            (114.75, 151, 122, -29),
            (125.25, 89, 118, 29),
        ):
            with self.subTest(initial_residual=initial_residual):
                primary = self.set_south_wall_measurement(raw_primary)
                primary["confidence"] = "high"
                self.project["measurements"] = self.project["measurements"][:6]
                self.project["measurements"].append(
                    dict(primary, id="M7", value_mm=raw_secondary, confidence="normal")
                )
                self.select_preferences(thicknesses=[120])
                result = self.run_project(self.project)
                before = self.rows_by_id(result["baseline"])["M7"]
                after = self.rows_by_id(result)["M7"]
                self.assert_distance(result["baseline"]["walls"]["W1"]["thickness_mm"], baseline)
                self.assert_distance(before["residual_mm"], initial_residual)
                self.assertEqual(before["severity"], "normal")
                self.assertEqual(after["severity"], "normal")
                self.assertNotEqual(result["walls"]["W1"]["thickness_mm"], 120)
                self.assertEqual(after["value_mm"], raw_secondary)
                self.assertLessEqual(abs(after["residual_mm"]) - abs(before["residual_mm"]), 5)

    def test_tail_preferences_keep_a_closed_locked_total(self):
        self.select_preferences()
        for raw in self.project["measurements"]:
            raw["confidence"] = "locked"
        for index, updated in ((0, 3003), (3, 242), (5, 173)):
            self.project["measurements"][index].update(value_mm=updated, confidence="normal")
        self.project["measurements"].append(
            {"id": "M7", "axis": "x", "from": "P5", "to": "P6", "value_mm": 3418,
             "kind": "span", "confidence": "locked"}
        )
        result = self.run_project(self.project)
        self.assertTrue(result["beautification"]["applied"])
        self.assert_distance(self.width_between(result["baseline"], "P5", "P6"), 3418)
        self.assert_distance(self.width_between(result, "P5", "P6"), 3418)
        self.assert_distance(self.width_between(result, "P8", "P7"), 3418)
        self.assert_distance(self.rows_by_id(result)["M7"]["residual_mm"], 0)
        self.assert_distance(result["walls"]["W2"]["thickness_mm"], 240)
        self.assertLessEqual(result["weighted_rms_mm"] - result["baseline"]["weighted_rms_mm"], 5)
        before, after = self.rows_by_id(result["baseline"]), self.rows_by_id(result)
        for identifier, raw in before.items():
            self.assertEqual(after[identifier]["value_mm"], raw["value_mm"])
            self.assertLessEqual(after[identifier]["absolute_residual_mm"] - raw["absolute_residual_mm"], 5)

    def test_budget_may_not_exceed_five_mm(self):
        self.select_preferences(budget=5.01)
        invalid = self.run_project(self.project, expected_exit=2)
        self.assertEqual(invalid["status"], "invalid")
        self.assertIs(invalid["formal_output_allowed"], False)
        self.assertIn("budget", invalid["diagnostics"][0]["message"].lower())
