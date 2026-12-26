"""T08 acceptance for host-wall opening rectangles and measurement linkage."""

from test_rectangle import ProjectTestCase
from test_wall_relations import stepped_wall_project


OPENING_CORNERS = ["P21", "P22", "P23", "P24"]


def project_with_opening(depth_mode="wall", anchor_face="inner", vertical=False):
    project = stepped_wall_project()
    project["layout"]["openings"] = [
        {"id": "O1", "wall": "W3" if vertical else "W2", "corners": OPENING_CORNERS.copy(),
         "depth_mode": depth_mode, "anchor_face": anchor_face}
    ]
    offset_axis, offset_start = ("y", "P3") if vertical else ("x", "P2")
    width_end = "P24" if vertical else "P22"
    project["measurements"].extend([
        {"id": "M10", "axis": offset_axis, "from": offset_start, "to": "P21",
         "value_mm": 250, "kind": "offset"},
        {"id": "M11", "axis": offset_axis, "from": "P21", "to": width_end,
         "value_mm": 800 if vertical else 900, "kind": "opening_width"},
    ])
    if depth_mode == "independent":
        project["measurements"].append(
            {"id": "M12", "axis": "x" if vertical else "y", "from": "P21",
             "to": "P22" if vertical else "P24", "value_mm": 90, "kind": "opening_depth",
             "confidence": "locked"}
        )
    return project


class OpeningAcceptanceTest(ProjectTestCase):
    def assert_opening(self, result, expected, wall, depth_mode, anchor_face, width, depth):
        self.assertEqual(result["status"], "candidate")
        self.assertIs(result["review_ready"], True)
        self.assertIs(result["formal_output_allowed"], False)
        self.assertEqual(set(result["openings"]), {"O1"})
        opening = result["openings"]["O1"]
        self.assertEqual(opening["wall"], wall)
        self.assertEqual(opening["corners"], OPENING_CORNERS)
        self.assertEqual(opening["depth_mode"], depth_mode)
        self.assertEqual(opening["anchor_face"], anchor_face)
        self.assert_distance(opening["width_mm"], width)
        self.assert_distance(opening["depth_mm"], depth)
        for point, (x, y) in zip(OPENING_CORNERS, expected):
            self.assert_distance(result["points"][point][0], x)
            self.assert_distance(result["points"][point][1], y)

    def test_default_opening_remains_aligned_when_the_host_wall_moves_and_deepens(self):
        project = project_with_opening()
        for key in ("depth_mode", "anchor_face"):
            del project["layout"]["openings"][0][key]
        before = self.run_project(project)
        self.assert_opening(
            before, [(1750, -173), (2650, -173), (2650, 0), (1750, 0)],
            "W2", "wall", "inner", 900, 173
        )
        project["measurements"][1]["value_mm"] = 1650
        project["measurements"][6]["value_mm"] = 210
        after = self.run_project(project)
        self.assert_opening(
            after, [(1900, -210), (2800, -210), (2800, 0), (1900, 0)],
            "W2", "wall", "inner", 900, 210
        )
        self.assertEqual(after["walls"]["W2"]["inner"], ["P2", "P3"])
        self.assertEqual(after["walls"]["W2"]["outer"], ["P8", "P9"])

    def test_independent_depth_stays_fixed_on_the_moving_outer_face_of_a_vertical_wall(self):
        project = project_with_opening("independent", "outer", vertical=True)
        before = self.run_project(project)
        self.assert_opening(
            before, [(3030, 250), (3120, 250), (3120, 1050), (3030, 1050)],
            "W3", "independent", "outer", 800, 90
        )
        project["measurements"][3]["value_mm"] = 160
        project["measurements"][4]["value_mm"] = 3280
        after = self.run_project(project)
        self.assert_opening(
            after, [(3070, 250), (3160, 250), (3160, 1050), (3070, 1050)],
            "W3", "independent", "outer", 800, 90
        )

    def test_missing_location_or_independent_depth_remains_an_identified_gap(self):
        for missing_id, expected_point, unknown_axis in (
            ("M10", [None, -90], "x"), ("M12", [1750, None], "y"),
        ):
            with self.subTest(missing=missing_id):
                project = project_with_opening("independent")
                project["measurements"] = [
                    record for record in project["measurements"] if record["id"] != missing_id
                ]
                partial = self.run_project(project, expected_exit=2)
                self.assertEqual(partial["status"], "underdetermined")
                self.assertEqual(partial["points"]["P21"], expected_point)
                self.assertIs(partial["formal_output_allowed"], False)
                diagnosis = partial["diagnostics"][0]
                self.assertIn(f"P21.{unknown_axis}", diagnosis["coordinates"])
                self.assertTrue(
                    any(
                        suggestion["axis"] == unknown_axis
                        and ({suggestion["from"], suggestion["to"]} & set(OPENING_CORNERS))
                        for suggestion in diagnosis["needed_measurements"]
                    )
                )

    def test_opening_cannot_extend_beyond_its_host_length_or_depth(self):
        for reading_id, value in (("M10", 800), ("M12", 180)):
            with self.subTest(reading=reading_id):
                project = project_with_opening("independent")
                record = next(record for record in project["measurements"] if record["id"] == reading_id)
                record["value_mm"] = value
                invalid = self.run_project(project, expected_exit=2)
                self.assertEqual(invalid["status"], "invalid_geometry")
                self.assertIs(invalid["formal_output_allowed"], False)
                self.assertIn("O1", str(invalid["diagnostics"]))

    def test_wall_following_depth_lock_cannot_conflict_with_the_host_lock(self):
        project = project_with_opening()
        project["measurements"][6]["confidence"] = "locked"
        project["measurements"].append(
            {"id": "M12", "axis": "y", "from": "P21", "to": "P24", "value_mm": 174,
             "kind": "opening_depth", "confidence": "locked"}
        )
        conflict = self.run_project(project, expected_exit=2)
        self.assertEqual(conflict["status"], "infeasible")
        self.assertIs(conflict["formal_output_allowed"], False)
        self.assertTrue({"M7", "M12"}.issubset(conflict["diagnostics"][0]["records"]))
