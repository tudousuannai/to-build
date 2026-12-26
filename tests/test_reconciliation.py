"""T02 and T03 acceptance tests for reconciliation and exact locks."""

from test_rectangle import ProjectTestCase


SSE_TOLERANCE_MM2 = 1e-7


class ReconciliationAcceptanceTest(ProjectTestCase):
    def add_width_record(self, length, confidence=None):
        first = self.project["measurements"][0]
        duplicate = dict(first, id="M7", value_mm=length)
        if confidence is not None:
            duplicate["confidence"] = confidence
        self.project["measurements"].append(duplicate)
        return duplicate

    def assert_sse(self, result, expected):
        self.assertAlmostEqual(result["weighted_sse_mm2"], expected, delta=SSE_TOLERANCE_MM2)

    def assert_width_records(self, result, candidate, expected_records):
        self.assertEqual(result["status"], "candidate")
        self.assertIs(result["formal_output_allowed"], False)
        points = result["points"]
        self.assert_distance(points["P2"][0] - points["P1"][0], candidate)
        report = {entry["id"]: entry for entry in result["measurements"]}
        self.assertEqual(len(result["measurements"]), len(self.project["measurements"]))
        for record in self.project["measurements"]:
            self.assertEqual(report[record["id"]]["value_mm"], record["value_mm"])
        for identifier, (confidence, weight, residual) in expected_records.items():
            with self.subTest(identifier=identifier):
                row = report[identifier]
                self.assertEqual(row["confidence"], confidence)
                self.assertEqual(row["weight"], weight)
                self.assert_distance(row["candidate_mm"], candidate)
                self.assert_distance(row["residual_mm"], residual)
                self.assert_distance(row["absolute_residual_mm"], abs(residual))

    def test_default_equal_weights_use_the_mean(self):
        self.add_width_record(3025)
        result = self.run_project(self.project)
        self.assert_width_records(
            result, 3012.5, {"M1": ("normal", 1, 12.5), "M7": ("normal", 1, -12.5)}
        )
        self.assert_sse(result, 312.5)
        self.assertIs(result["review_ready"], True)

    def test_high_confidence_preserves_repeated_observations_and_is_order_independent(self):
        self.add_width_record(3025)
        self.project["measurements"][0]["confidence"] = "high"
        result = self.run_project(self.project)
        self.assert_width_records(
            result, 3005, {"M1": ("high", 4, 5), "M7": ("normal", 1, -20)}
        )
        self.assert_sse(result, 500)
        self.assertIs(result["review_ready"], True)
        self.assertEqual(self.run_project(self.project), result)
        self.project["measurements"].reverse()
        reordered = self.run_project(self.project)
        for field in ("points", "walls", "weighted_sse_mm2", "status", "review_ready"):
            self.assertEqual(reordered[field], result[field])
        self.assertCountEqual(reordered["measurements"], result["measurements"])

    def test_low_confidence_is_configurable(self):
        self.add_width_record(3025, "low")
        default = self.run_project(self.project)
        self.assert_width_records(
            default, 3005, {"M1": ("normal", 1, 5), "M7": ("low", 0.25, -20)}
        )
        self.assert_sse(default, 125)
        self.project["config"] = {"weights": {"low": 1}}
        configured = self.run_project(self.project)
        self.assert_width_records(
            configured, 3012.5, {"M1": ("normal", 1, 12.5), "M7": ("low", 1, -12.5)}
        )
        self.assert_sse(configured, 312.5)

    def test_weighted_closure_distributes_a_redundant_outer_span(self):
        self.project["measurements"].append(
            {"id": "M7", "axis": "x", "from": "P5", "to": "P6",
             "kind": "clear", "value_mm": 3443}
        )
        result = self.run_project(self.project)
        records = {row["id"]: row for row in result["measurements"]}
        for identifier in ("M1", "M4", "M6"):
            self.assert_distance(records[identifier]["residual_mm"], 7.5)
        self.assert_distance(records["M7"]["residual_mm"], -7.5)
        self.assert_sse(result, 225)

    def test_automatic_proposals_include_30_mm(self):
        self.add_width_record(3060)
        boundary = self.run_project(self.project)
        self.assert_width_records(
            boundary, 3030, {"M1": ("normal", 1, 30), "M7": ("normal", 1, -30)}
        )
        self.assertIs(boundary["review_ready"], True)
        report = {entry["id"]: entry for entry in boundary["measurements"]}
        self.assertEqual(report["M1"]["severity"], "normal")
        self.assertEqual(report["M7"]["severity"], "normal")

    def test_locked_conflict_names_both_measurements_and_explicit_unlock_recovers(self):
        self.project["measurements"][0]["confidence"] = "locked"
        duplicate = self.add_width_record(3001, "locked")
        conflict = self.run_project(self.project, expected_exit=2)
        self.assertEqual(conflict["status"], "infeasible")
        self.assertIs(conflict["formal_output_allowed"], False)
        self.assertFalse(conflict.get("points"))
        self.assertTrue({"M1", "M7"}.issubset(conflict["diagnostics"][0]["records"]))

        duplicate["confidence"] = "normal"
        unlocked = self.run_project(self.project)
        self.assert_width_records(
            unlocked, 3000, {"M1": ("locked", None, 0), "M7": ("normal", 1, -1)}
        )
        self.assert_sse(unlocked, 1)
        self.assertIs(unlocked["review_ready"], True)

    def test_locks_do_not_tolerate_even_a_tiny_disagreement(self):
        self.project["measurements"][0]["confidence"] = "locked"
        self.add_width_record(3000.0000000001, "locked")
        result = self.run_project(self.project, expected_exit=2)
        self.assertEqual(result["status"], "infeasible")
        self.assertIs(result["formal_output_allowed"], False)
        self.assertTrue({"M1", "M7"}.issubset(result["diagnostics"][0]["records"]))

    def test_changing_datum_keeps_locked_width_and_orthogonal_alignment(self):
        self.project["measurements"][0]["confidence"] = "locked"
        self.add_width_record(3025, "high")
        self.project["datum"] = {"point": "P3", "x": 12.5, "y": 25}
        result = self.run_project(self.project)
        self.assert_width_records(
            result, 3000, {"M1": ("locked", None, 0), "M7": ("high", 4, -25)}
        )
        self.assert_sse(result, 2500)
        points = result["points"]
        self.assert_distance(points["P3"][0], 12.5)
        self.assert_distance(points["P3"][1], 25)
        self.assert_distance(points["P2"][0], points["P3"][0])
        self.assert_distance(points["P1"][0], points["P4"][0])
        self.assert_distance(points["P1"][1], points["P2"][1])
        self.assert_distance(points["P3"][1], points["P4"][1])
