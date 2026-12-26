"""T05 acceptance for individually identifiable points and measurements."""

from test_rectangle import ProjectTestCase


class MissingGeometryAcceptanceTest(ProjectTestCase):
    def test_repeated_total_span_leaves_its_wall_split_unknown_until_measured(self):
        west = self.project["measurements"].pop()
        span = self.project["measurements"][0]
        span.update({"from": "P5", "to": "P2", "value_mm": 3173})
        self.project["measurements"].append(dict(span, id="M7"))
        partial = self.run_project(self.project, expected_exit=2)
        self.assertEqual(partial["status"], "underdetermined")
        self.assertIs(partial["formal_output_allowed"], False)
        self.assertIs(partial["review_ready"], False)
        points = partial["points"]
        self.assertEqual(points["P1"], [0, 0])
        self.assertEqual(points["P4"], [0, 2400])
        for point_id, y in (("P2", 0), ("P3", 2400), ("P5", -120), ("P6", -120)):
            with self.subTest(point_id=point_id):
                self.assertIsNone(points[point_id][0])
                self.assert_distance(points[point_id][1], y)
        diagnostics = partial["diagnostics"][0]
        self.assertTrue({"P2.x", "P5.x"}.issubset(diagnostics["coordinates"]))
        self.assertTrue(
            any(
                suggestion["axis"] == "x"
                and suggestion["kind"]
                and (points[suggestion["from"]][0] is None)
                != (points[suggestion["to"]][0] is None)
                for suggestion in diagnostics["needed_measurements"]
            )
        )

        records = {row["id"]: row for row in partial["measurements"]}
        for identifier in ("M1", "M7"):
            self.assertEqual(records[identifier]["value_mm"], 3173)
            self.assert_distance(records[identifier]["candidate_mm"], 3173)
        self.assertIsNone(partial["walls"]["W4"]["thickness_mm"])
        self.assert_distance(partial["walls"]["W2"]["thickness_mm"], 240)

        self.project["measurements"].append(west)
        complete = self.run_project(self.project)
        self.assertEqual(complete["status"], "candidate")
        self.assertIs(complete["review_ready"], True)
        self.assertIs(complete["formal_output_allowed"], False)
        self.assert_distance(complete["points"]["P2"][0], 3000)
        self.assert_distance(complete["points"]["P5"][0], -173)
        complete_records = {row["id"]: row for row in complete["measurements"]}
        self.assertEqual(complete_records["M1"]["value_mm"], 3173)
        self.assertEqual(complete_records["M7"]["value_mm"], 3173)
        self.assertEqual(complete_records["M6"]["value_mm"], 173)
