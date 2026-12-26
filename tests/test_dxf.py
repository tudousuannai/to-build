"""T10 acceptance for editable, explicitly unconfirmed DXF previews."""

import math
from pathlib import Path
import tempfile

import ezdxf

from test_openings import project_with_opening
from test_rectangle import ProjectTestCase


WALL_LAYER = "SV_PREVIEW_WALL"
OPENING_LAYER = "SV_PREVIEW_OPENING"
STATUS_LAYER = "SV_PREVIEW_STATUS"
DXF_TOLERANCE_MM = 1e-7


def edge(start, end):
    return tuple(sorted((tuple(start), tuple(end))))


def expected_wall_edges(result):
    points = result["points"]
    edges = set()
    for wall in result["walls"].values():
        for face in (wall["inner"], wall["outer"]):
            for start, end in zip(face, face[1:]):
                if None not in (*points[start], *points[end]):
                    edges.add(edge(points[start], points[end]))
    for connection in result.get("connections", ()):
        start, end = connection["outer_ends"]
        if connection["step"] and None not in (*points[start], *points[end]):
            edges.add(edge(points[start], points[end]))
    return edges


class DxfAcceptanceTest(ProjectTestCase):
    def assert_preview(self, path, result, expected_incomplete=False):
        self.assertEqual(result["dxf"]["kind"], "preview")
        self.assertEqual(result["dxf"]["validation"], "passed")
        self.assertEqual(Path(result["dxf"]["path"]).resolve(), path.resolve())
        self.assertIs(result["formal_output_allowed"], False)
        drawing = ezdxf.readfile(path)
        self.assertEqual(drawing.dxfversion, "AC1032")
        self.assertEqual(drawing.header["$INSUNITS"], 4)
        self.assertFalse(drawing.audit().errors)
        modelspace = drawing.modelspace()
        markers = [
            item.dxf.text.upper() for item in modelspace.query("TEXT")
            if item.dxf.layer == STATUS_LAYER
        ]
        self.assertTrue(markers)
        self.assertIn("PREVIEW", " ".join(markers))
        self.assertIn("UNCONFIRMED", " ".join(markers))
        if expected_incomplete:
            self.assertIn("INCOMPLETE", " ".join(markers))
        return modelspace

    def assert_wall_edges_match(self, modelspace, result):
        lines = list(modelspace.query("LINE"))
        expected = sorted(expected_wall_edges(result))
        actual = []
        for line in lines:
            self.assertEqual(line.dxf.layer, WALL_LAYER)
            self.assert_distance(line.dxf.start.z, 0)
            self.assert_distance(line.dxf.end.z, 0)
            actual.append(edge((line.dxf.start.x, line.dxf.start.y),
                               (line.dxf.end.x, line.dxf.end.y)))
        self.assertEqual(len(actual), len(expected))
        for seen, wanted in zip(sorted(actual), expected):
            self.assertGreater(math.dist(*seen), 0)
            for point, expected_point in zip(seen, wanted):
                self.assertAlmostEqual(math.dist(point, expected_point), 0, delta=DXF_TOLERANCE_MM)
            self.assertAlmostEqual(math.dist(*seen), math.dist(*wanted), delta=DXF_TOLERANCE_MM)

    def test_complete_preview_round_trips_walls_steps_and_a_closed_opening_in_mm(self):
        project = project_with_opening()
        project["datum"] = {"point": "P1", "x": -11.5, "y": 101.25}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "complete.dxf")
            result = self.run_project(project, arguments=("--preview-dxf", str(output)))
            modelspace = self.assert_preview(output, result)
            self.assert_wall_edges_match(modelspace, result)
            openings = list(modelspace.query("LWPOLYLINE"))
            self.assertEqual(len(openings), 1)
            opening = openings[0]
            self.assertEqual(opening.dxf.layer, OPENING_LAYER)
            self.assertTrue(opening.closed)
            self.assertFalse(opening.has_arc)
            corners = [(v.x, v.y) for v in opening.vertices_in_wcs()]
            self.assertEqual(len(corners), 4)
            expected_corners = [result["points"][name] for name in result["openings"]["O1"]["corners"]]
            for actual, expected in zip(sorted(corners), sorted(expected_corners)):
                self.assertAlmostEqual(math.dist(actual, expected), 0, delta=DXF_TOLERANCE_MM)
            lengths = [math.dist(a, b) for a, b in zip(corners, corners[1:] + corners[:1])]
            for actual, expected in zip(sorted(lengths), [173, 173, 900, 900]):
                self.assertAlmostEqual(actual, expected, delta=DXF_TOLERANCE_MM)
            self.assertFalse(modelspace.query("ARC INSERT HATCH"))

    def test_incomplete_preview_contains_only_identifiable_wall_edges(self):
        self.project["measurements"].pop(1)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "partial.dxf")
            result = self.run_project(
                self.project, expected_exit=2, arguments=("--preview-dxf", str(output))
            )
            self.assertEqual(result["status"], "underdetermined")
            modelspace = self.assert_preview(output, result, expected_incomplete=True)
            self.assert_wall_edges_match(modelspace, result)
            self.assertEqual(len(modelspace.query("LINE")), 2)

    def test_formal_output_requires_confirmation_even_for_a_valid_complete_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "formal.dxf")
            result = self.run_project(
                self.project, expected_exit=2, arguments=("--formal-dxf", str(output))
            )
            self.assertIs(result["formal_output_allowed"], False)
            self.assertFalse(output.exists())
            self.assertTrue(result["diagnostics"])

    def test_infeasible_or_invalid_geometry_does_not_create_a_preview_file(self):
        self.project["measurements"][0]["confidence"] = "locked"
        self.project["measurements"].append(
            dict(self.project["measurements"][0], id="M9", value_mm=3001)
        )
        invalid_opening = project_with_opening()
        invalid_opening["measurements"][-1]["value_mm"] = 1800
        with tempfile.TemporaryDirectory() as folder:
            for status, project in (("infeasible", self.project), ("invalid_geometry", invalid_opening)):
                with self.subTest(status=status):
                    output = Path(folder, f"{status}.dxf")
                    result = self.run_project(
                        project, expected_exit=2, arguments=("--preview-dxf", str(output))
                    )
                    self.assertEqual(result["status"], status)
                    self.assertFalse(output.exists())
                    self.assertIs(result["formal_output_allowed"], False)

    def test_existing_target_file_is_preserved_on_export(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "existing.dxf")
            original = b"Existing CAD content"
            output.write_bytes(original)
            result = self.run_project(
                self.project, expected_exit=2, arguments=("--preview-dxf", str(output))
            )
            self.assertEqual(output.read_bytes(), original)
            self.assertTrue(result["diagnostics"])

    def test_dxf_preserves_representable_dimensions_and_refuses_large_coordinate_rounding(self):
        self.project["measurements"][0].update(value_mm=3001, confidence="locked")
        with tempfile.TemporaryDirectory() as folder:
            for datum_x, representable in ((10**12, True), (10**17, False)):
                with self.subTest(datum=datum_x):
                    self.project["datum"]["x"] = datum_x
                    output = Path(folder, f"datum-{datum_x}.dxf")
                    result = self.run_project(
                        self.project, expected_exit=0 if representable else 2,
                        arguments=("--preview-dxf", str(output)),
                    )
                    self.assertEqual(result["status"], "candidate")
                    self.assertEqual(result["points"]["P2"][0] - result["points"]["P1"][0], 3001)
                    self.assertEqual(output.exists(), representable)
                    if representable:
                        modelspace = self.assert_preview(output, result)
                        self.assert_wall_edges_match(modelspace, result)
                    else:
                        self.assert_precision_refusal(result)
                        self.assertEqual(list(Path(folder).glob(f"datum-{datum_x}*")), [])

    def test_dxf_refuses_distinct_exact_vertices_that_convert_to_the_same_double(self):
        self.project["datum"]["x"] = 2**53
        self.project["measurements"][0].update(value_mm=1, confidence="locked")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "collision.dxf")
            result = self.run_project(
                self.project, expected_exit=2, arguments=("--preview-dxf", str(output))
            )
            start, end = (result["points"][point][0] for point in ("P1", "P2"))
            self.assertEqual(end - start, 1)
            self.assertEqual(float(start), float(end))
            self.assert_precision_refusal(result)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_dxf_preserves_small_nonzero_wall_spacing(self):
        self.project["measurements"][0].update(value_mm=1e-6, confidence="locked")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder, "small-span.dxf")
            result = self.run_project(self.project, arguments=("--preview-dxf", str(output)))
            modelspace = self.assert_preview(output, result)
            self.assert_wall_edges_match(modelspace, result)
            lengths = [math.dist(line.dxf.start, line.dxf.end) for line in modelspace.query("LINE")]
            self.assertTrue(math.isclose(min(lengths), 1e-6, abs_tol=1e-15))

    def assert_precision_refusal(self, result):
        self.assertIs(result["formal_output_allowed"], False)
        self.assertNotIn("dxf", result)
        self.assertTrue(any(
            item["code"] == "export_blocked" and "precision" in item["message"].lower()
            for item in result["diagnostics"]
        ))
