"""T01 acceptance tests through the public JSON command-line entry point."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "rectangle.json"
TOLERANCE_MM = 1e-7


class ProjectTestCase(unittest.TestCase):
    def setUp(self):
        self.project = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def run_project(self, project, expected_exit=0, arguments=()):
        project = deepcopy(project)
        config = project.setdefault("config", {})
        if isinstance(config, dict):
            config.setdefault("preferences", {"enabled": False})
        with tempfile.TemporaryDirectory() as temporary_dir:
            input_file = Path(temporary_dir) / "project.json"
            original = json.dumps(project)
            input_file.write_text(original, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "survey_solver", str(input_file), *arguments],
                cwd=ROOT,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(input_file.read_text(encoding="utf-8"), original)
        details = (result.stdout + result.stderr).decode("utf-8", errors="backslashreplace")
        self.assertEqual(result.returncode, expected_exit, details)
        return json.loads(result.stdout)

    def assert_distance(self, actual, expected):
        self.assertAlmostEqual(actual, expected, delta=TOLERANCE_MM)


class RectangleAcceptanceTest(ProjectTestCase):
    def test_solves_both_closed_boundaries_and_traces_all_measurements(self):
        output = self.run_project(self.project)
        self.assertEqual(output["status"], "candidate")
        self.assertIs(output["formal_output_allowed"], False)
        self.assertEqual(output["units"], "mm")

        expected_points = {
            "P1": (0, 0),
            "P2": (3000, 0),
            "P3": (3000, 2400),
            "P4": (0, 2400),
            "P5": (-173, -120),
            "P6": (3240, -120),
            "P7": (3240, 2480),
            "P8": (-173, 2480),
        }
        points = output["points"]
        self.assertEqual(points.keys(), expected_points.keys())
        for point_id, expected in expected_points.items():
            with self.subTest(point_id=point_id):
                self.assertEqual(len(points[point_id]), 2)
                self.assert_distance(points[point_id][0], expected[0])
                self.assert_distance(points[point_id][1], expected[1])

        walls = output["walls"]
        self.assertEqual(set(walls), {"W1", "W2", "W3", "W4"})
        expected_walls = [
            ("W1", ["P1", "P2"], ["P5", "P6"], 120),
            ("W2", ["P2", "P3"], ["P6", "P7"], 240),
            ("W3", ["P3", "P4"], ["P7", "P8"], 80),
            ("W4", ["P4", "P1"], ["P8", "P5"], 173),
        ]
        for wall_id, inner, outer, thickness in expected_walls:
            with self.subTest(wall_id=wall_id):
                self.assertEqual(walls[wall_id]["inner"], inner)
                self.assertEqual(walls[wall_id]["outer"], outer)
                self.assert_distance(walls[wall_id]["thickness_mm"], thickness)

        records = {record["id"]: record for record in output["measurements"]}
        self.assertEqual(len(output["measurements"]), len(self.project["measurements"]))
        self.assertEqual(records.keys(), {record["id"] for record in self.project["measurements"]})
        for original in self.project["measurements"]:
            with self.subTest(measurement_id=original["id"]):
                record = records[original["id"]]
                for field, value in original.items():
                    self.assertEqual(record[field], value)
                axis = ("x", "y").index(original["axis"])
                solved_distance = points[original["to"]][axis] - points[original["from"]][axis]
                self.assert_distance(solved_distance, original["value_mm"])
                self.assert_distance(record["candidate_mm"], solved_distance)
                self.assert_distance(record["residual_mm"], 0)

    def test_distorted_sketch_does_not_change_the_geometry_or_report(self):
        baseline = self.run_project(self.project)
        self.project["sketch"] = {
            "P1": [100, 100], "P2": [9100, 100], "P3": [9100, 102], "P4": [100, 102],
            "P5": [1, 98], "P6": [9200, 98], "P7": [9200, 103], "P8": [1, 103],
        }
        distorted = self.run_project(self.project)
        for field in ("points", "walls", "measurements"):
            self.assertEqual(distorted[field], baseline[field])

    def test_repeated_runs_return_the_same_candidate(self):
        self.assertEqual(self.run_project(self.project), self.run_project(self.project))

    def test_datum_translates_the_solved_geometry(self):
        baseline = self.run_project(self.project)
        self.project["datum"] = {"point": "P1", "x": -525.5, "y": 750}
        translated = self.run_project(self.project)
        for point_id, (x, y) in baseline["points"].items():
            with self.subTest(point_id=point_id):
                self.assert_distance(translated["points"][point_id][0], x - 525.5)
                self.assert_distance(translated["points"][point_id][1], y + 750)

    def test_missing_measurement_is_diagnosed(self):
        self.project["measurements"].pop(1)
        result = self.run_project(self.project, expected_exit=2)
        self.assertEqual(result["status"], "underdetermined")
        self.assertIs(result["formal_output_allowed"], False)
        self.assertIn("P4.y", result["diagnostics"][0]["coordinates"])

    def test_invalid_lengths_are_diagnosed(self):
        for illegal in (None, "3000", True, 0, -1):
            with self.subTest(value=illegal):
                self.project["measurements"][0]["value_mm"] = illegal
                self.assert_invalid_project()

    def test_unresolved_reference_is_diagnosed(self):
        self.project["measurements"][0]["to"] = "P99"
        self.assert_invalid_project()

    def test_ambiguous_input_units_are_diagnosed(self):
        self.project["units"] = "cm"
        self.assert_invalid_project()

    def assert_invalid_project(self):
        output = self.run_project(self.project, expected_exit=2)
        self.assertEqual(output["status"], "invalid")
        self.assertIs(output["formal_output_allowed"], False)
        self.assertTrue(output["diagnostics"])
