"""T06 acceptance for connected orthogonal layouts through the JSON CLI."""

from copy import deepcopy

from test_rectangle import ProjectTestCase


def wall(identifier, inner, outer, direction, outer_side):
    return {"id": identifier, "inner": inner.split(), "outer": outer.split(),
            "direction": direction, "outer_side": outer_side}


def room(identifier, boundary):
    return {"id": identifier, "boundary": boundary.split()}


def measurements(*rows):
    return [
        {"id": f"M{index}", "axis": axis, "from": start, "to": end,
         "value_mm": value, "kind": kind}
        for index, (axis, start, end, value, kind) in enumerate(rows, start=1)
    ]


def layout_project(walls, rooms, records):
    return {"units": "mm", "datum": {"point": "P1", "x": 0, "y": 0},
            "layout": {"walls": walls, "rooms": rooms}, "measurements": records}


def l_shape_project():
    walls = [
        wall("W1", "P1 P2", "P7 P8", "horizontal", "negative"),
        wall("W2", "P2 P3", "P8 P9", "vertical", "positive"),
        wall("W3", "P3 P4", "P9 P10", "horizontal", "positive"),
        wall("W4", "P4 P5", "P10 P11", "vertical", "positive"),
        wall("W5", "P5 P6", "P11 P12", "horizontal", "positive"),
        wall("W6", "P6 P1", "P12 P7", "vertical", "negative"),
    ]
    records = measurements(
        ("x", "P1", "P2", 4200, "span"), ("x", "P1", "P4", 2000, "offset"),
        ("x", "P7", "P1", 120, "thickness"), ("x", "P2", "P8", 120, "thickness"),
        ("x", "P4", "P10", 120, "thickness"),
        ("y", "P1", "P3", 2100, "offset"), ("y", "P1", "P6", 3400, "clear"),
        ("y", "P7", "P1", 120, "thickness"), ("y", "P3", "P9", 120, "thickness"),
        ("y", "P6", "P12", 120, "thickness"),
    )
    records[0]["confidence"] = "locked"
    return layout_project(walls, [room("R1", "P1 P2 P3 P4 P5 P6")], records)


def three_room_project():
    walls = [
        wall("W1", "P1 P2 P3 P4", "P15 P16", "horizontal", "negative"),
        wall("W2", "P4 P5 P6 P7", "P16 P17", "vertical", "positive"),
        wall("W3", "P7 P8 P9 P10", "P17 P18", "horizontal", "positive"),
        wall("W4", "P10 P1", "P18 P15", "vertical", "negative"),
        wall("W5", "P2 P9", "P3 P13 P14 P8", "vertical", "positive"),
        wall("W6", "P13 P5", "P14 P6", "horizontal", "positive"),
    ]
    rooms = [
        room("R1", "P1 P2 P9 P10"),
        room("R2", "P3 P4 P5 P13"),
        room("R3", "P14 P6 P7 P8"),
    ]
    records = measurements(
        ("x", "P1", "P2", 3000, "clear"), ("x", "P2", "P3", 120, "thickness"),
        ("x", "P1", "P4", 5000, "span"), ("x", "P15", "P1", 120, "thickness"),
        ("x", "P4", "P16", 120, "thickness"),
        ("y", "P1", "P5", 2000, "clear"), ("y", "P5", "P6", 120, "thickness"),
        ("y", "P1", "P10", 4120, "span"), ("y", "P15", "P1", 120, "thickness"),
        ("y", "P10", "P18", 120, "thickness"),
    )
    records[2]["confidence"] = "locked"
    records[7]["confidence"] = "locked"
    return layout_project(walls, rooms, records)


def rectangle_walls(point_delta, wall_delta):
    points = [f"P{index + point_delta}" for index in range(1, 9)]
    walls = []
    for index, (direction, side) in enumerate(
        (("horizontal", "negative"), ("vertical", "positive"),
         ("horizontal", "positive"), ("vertical", "negative"))
    ):
        following = (index + 1) % 4
        walls.append(wall(f"W{wall_delta + index + 1}",
                          f"{points[index]} {points[following]}",
                          f"{points[index + 4]} {points[following + 4]}",
                          direction, side))
    return walls


class LayoutAcceptanceTest(ProjectTestCase):
    def assert_point(self, result, point, x, y):
        actual_x, actual_y = result["points"][point]
        self.assert_distance(actual_x, x)
        self.assert_distance(actual_y, y)

    def assert_geometry_rejected(self, project):
        rejected = self.run_project(project, expected_exit=2)
        self.assertEqual(rejected["status"], "invalid_geometry")
        self.assertTrue(rejected["diagnostics"])
        self.assertIs(rejected["formal_output_allowed"], False)
        self.assertIs(rejected["review_ready"], False)

    def test_concave_room_closes_and_recalculates_when_a_locked_span_is_updated(self):
        project = l_shape_project()
        solved = self.run_project(project)
        self.assertEqual(solved["status"], "candidate")
        self.assertIs(solved["review_ready"], True)
        self.assertIs(solved["formal_output_allowed"], False)
        self.assertEqual(solved["rooms"]["R1"]["boundary"], ["P1", "P2", "P3", "P4", "P5", "P6"])
        for identifier, (x, y) in enumerate(
            [(0, 0), (4200, 0), (4200, 2100), (2000, 2100), (2000, 3400), (0, 3400),
             (-120, -120), (4320, -120), (4320, 2220), (2120, 2220),
             (2120, 3520), (-120, 3520)], start=1
        ):
            self.assert_point(solved, f"P{identifier}", x, y)
        project["sketch"] = {"P2": [2, 50], "P4": [9999, 3]}
        self.assertEqual(self.run_project(project)["points"], solved["points"])
        project["measurements"][0]["value_mm"] = 4300
        updated = self.run_project(project)
        self.assert_point(updated, "P1", 0, 0)
        self.assert_point(updated, "P3", 4300, 2100)
        self.assert_point(updated, "P4", 2000, 2100)
        self.assert_point(updated, "P9", 4420, 2220)

    def test_three_rooms_keep_explicit_partition_junctions_and_locked_totals(self):
        project = three_room_project()
        solved = self.run_project(project)
        self.assertEqual(solved["status"], "candidate")
        self.assertIs(solved["review_ready"], True)
        self.assertEqual(set(solved["rooms"]), {"R1", "R2", "R3"})
        self.assertEqual(solved["walls"]["W5"]["outer"], ["P3", "P13", "P14", "P8"])
        self.assert_point(solved, "P13", 3120, 2000)
        self.assert_point(solved, "P14", 3120, 2120)
        self.assert_point(solved, "P7", 5000, 4120)

        project["measurements"][5]["value_mm"] = 2250
        updated = self.run_project(project)
        self.assert_point(updated, "P13", 3120, 2250)
        self.assert_point(updated, "P14", 3120, 2370)
        self.assert_point(updated, "P7", 5000, 4120)
        self.assert_distance(updated["walls"]["W6"]["thickness_mm"], 120)

    def test_layout_stays_partial_until_a_missing_projection_is_measured(self):
        project = three_room_project()
        project["measurements"].pop(5)
        partial = self.run_project(project, expected_exit=2)
        self.assertEqual(partial["status"], "underdetermined")
        self.assertIs(partial["formal_output_allowed"], False)
        self.assertEqual(partial["points"]["P13"], [3120, None])
        self.assert_point(partial, "P7", 5000, 4120)
        project["measurements"] = three_room_project()["measurements"]
        self.assertEqual(self.run_project(project)["status"], "candidate")

    def test_crossing_nested_and_overlapping_room_walls_are_rejected(self):
        scenarios = [
            ("crossing", 500, 3000, 2400),
            ("nested", 500, 800, 600),
            ("overlapping_bands", 3300, 800, 1300),
        ]
        for case, x_offset, width, height in scenarios:
            with self.subTest(case=case):
                second_room_records = []
                for raw in deepcopy(self.project["measurements"]):
                    raw["id"] = f"M{100 + int(raw['id'][1:])}"
                    raw["from"] = f"P{100 + int(raw['from'][1:])}"
                    raw["to"] = f"P{100 + int(raw['to'][1:])}"
                    second_room_records.append(raw)
                second_room_records[0]["value_mm"] = width
                second_room_records[1]["value_mm"] = height
                offsets = [
                    {"id": "M90", "axis": "x", "from": "P1", "to": "P101",
                     "value_mm": x_offset, "kind": "offset"},
                    {"id": "M91", "axis": "y", "from": "P1", "to": "P101",
                     "value_mm": 400, "kind": "offset"},
                ]
                project = layout_project(
                    [*rectangle_walls(0, 0), *rectangle_walls(100, 100)],
                    [room("R1", "P1 P2 P3 P4"), room("R2", "P101 P102 P103 P104")],
                    [*self.project["measurements"], *second_room_records, *offsets],
                )
                self.assert_geometry_rejected(project)

    def test_collapsed_wall_face_and_missing_room_face_are_rejected(self):
        collapsed = l_shape_project()
        collapsed["measurements"][0]["value_mm"] = 2000
        self.assert_geometry_rejected(collapsed)

        unclosed = l_shape_project()
        unclosed["layout"]["rooms"][0]["boundary"].remove("P3")
        self.assert_geometry_rejected(unclosed)

    def test_face_thickness_outside_the_configured_range_is_rejected(self):
        project = l_shape_project()
        project["config"] = {"wall_thickness_mm": {"min": 121, "max": 500}}
        self.assert_geometry_rejected(project)

    def test_unsupported_wall_directions_produce_explicit_input_errors(self):
        project = l_shape_project()
        for direction in ("diagonal", "arc"):
            with self.subTest(direction=direction):
                project["layout"]["walls"][0]["direction"] = direction
                rejected = self.run_project(project, expected_exit=2)
                self.assertEqual(rejected["status"], "invalid")
                text = rejected["diagnostics"][0]["message"].lower()
                self.assertTrue(any(word in text for word in ("direction", "wall", "orthogonal")))
                self.assertIs(rejected["formal_output_allowed"], False)
