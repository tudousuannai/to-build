"""T07 acceptance for declared wall continuations and measured face bases."""

from test_layout import layout_project, measurements, room, wall
from test_rectangle import ProjectTestCase


def stepped_wall_project():
    walls = [
        wall("W1", "P1 P2", "P6 P7", "horizontal", "negative"),
        wall("W2", "P2 P3", "P8 P9", "horizontal", "negative"),
        wall("W3", "P3 P4", "P9 P10", "vertical", "positive"),
        wall("W4", "P4 P5", "P10 P11", "horizontal", "positive"),
        wall("W5", "P5 P1", "P11 P6", "vertical", "negative"),
    ]
    records = measurements(
        ("x", "P1", "P3", 3000, "clear"),
        ("x", "P1", "P2", 1500, "offset"),
        ("x", "P6", "P1", 120, "thickness"),
        ("x", "P3", "P9", 120, "thickness"),
        ("x", "P6", "P9", 3240, "span"),
        ("y", "P7", "P1", 120, "thickness"),
        ("y", "P8", "P2", 173, "thickness"),
        ("y", "P1", "P5", 2400, "clear"),
        ("y", "P5", "P11", 120, "thickness"),
    )
    records[1]["confidence"] = "locked"
    project = layout_project(walls, [room("R1", "P1 P2 P3 P4 P5")], records)
    project["layout"]["continuations"] = [
        {"walls": ["W1", "W2"], "inner_join": "P2", "outer_ends": ["P7", "P8"]}
    ]
    return project


class WallRelationAcceptanceTest(ProjectTestCase):
    def test_confirmed_joint_retains_nonstandard_thickness_and_updates_step(self):
        project = stepped_wall_project()
        for right_thickness in (173, 210, 120):
            with self.subTest(thickness_mm=right_thickness):
                project["measurements"][6]["value_mm"] = right_thickness
                out = self.run_project(project)
                self.assertEqual(out["status"], "candidate")
                self.assertIs(out["review_ready"], True)
                self.assertIs(out["formal_output_allowed"], False)
                self.assertEqual(
                    out["connections"],
                    [{"walls": ["W1", "W2"], "inner_join": "P2",
                      "outer_ends": ["P7", "P8"], "step": right_thickness != 120}],
                )
                self.assertEqual(out["walls"]["W1"]["inner"], ["P1", "P2"])
                self.assertEqual(out["walls"]["W2"]["inner"], ["P2", "P3"])
                self.assert_distance(out["walls"]["W1"]["thickness_mm"], 120)
                self.assert_distance(out["walls"]["W2"]["thickness_mm"], right_thickness)
                for point, (x, y) in {
                    "P2": (1500, 0), "P7": (1500, -120),
                    "P8": (1500, -right_thickness), "P9": (3120, -right_thickness),
                    "P10": (3120, 2520),
                }.items():
                    self.assert_distance(out["points"][point][0], x)
                    self.assert_distance(out["points"][point][1], y)

    def test_clear_outer_span_and_thickness_retain_distinct_face_bases(self):
        out = self.run_project(stepped_wall_project())
        rows = {record["id"]: record for record in out["measurements"]}
        for identifier, (kind, from_wall, from_face, to_wall, to_face, value) in {
            "M1": ("clear", "W5", "inner", "W3", "inner", 3000),
            "M5": ("span", "W5", "outer", "W3", "outer", 3240),
            "M7": ("thickness", "W2", "outer", "W2", "inner", 173),
        }.items():
            with self.subTest(record=identifier):
                row = rows[identifier]
                self.assertEqual(row["kind"], kind)
                self.assertEqual(row["value_mm"], value)
                self.assert_distance(row["candidate_mm"], value)
                faces = row["reference_faces"]
                self.assertIn({"wall": from_wall, "face": from_face}, faces["from"])
                self.assertIn({"wall": to_wall, "face": to_face}, faces["to"])

    def test_thickness_rejects_wrong_face_or_axis(self):
        for change in ({"to": "P3"}, {"axis": "x"}):
            with self.subTest(change=change):
                project = stepped_wall_project()
                reading = project["measurements"][5]
                reading.update(change)
                out = self.run_project(project, expected_exit=2)
                self.assertEqual(out["status"], "invalid")
                self.assertIs(out["formal_output_allowed"], False)
                self.assertIn(reading["id"], str(out["diagnostics"]))

    def test_continuation_requires_matching_shared_and_outer_endpoints(self):
        for change in ({"inner_join": "P3"}, {"outer_ends": ["P8", "P7"]}):
            with self.subTest(change=change):
                project = stepped_wall_project()
                project["layout"]["continuations"][0].update(change)
                out = self.run_project(project, expected_exit=2)
                self.assertEqual(out["status"], "invalid")
                self.assertIs(out["formal_output_allowed"], False)
                self.assertIn("continu", out["diagnostics"][0]["message"].lower())
