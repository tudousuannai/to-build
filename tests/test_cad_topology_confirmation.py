from copy import deepcopy
from itertools import pairwise
import unittest

from survey_solver.cad_topology import analyze_sketch
from survey_solver.cad_topology_confirmation import confirmed_layout
from survey_solver.solver import solve
from test_layout import three_room_project


class ConfirmedLayoutTests(unittest.TestCase):
    def capture(self, *, gap=False):
        project = three_room_project()
        baseline = solve(project)
        points = {key: [x * 2, y * 3] for key, (x, y) in baseline["points"].items()}
        refs = {key: [] for key in points}
        entities = []
        gap_ends = {}
        for wall in project["layout"]["walls"]:
            for face in ("inner", "outer"):
                for first, second in pairwise(wall[face]):
                    handle = f"{len(entities) + 1:X}"
                    corners = [points[first][:], points[second][:]]
                    for index, identifier in enumerate((first, second)):
                        vertex = f"{handle}:{index}"
                        refs[identifier].append(vertex)
                        if gap and identifier == "P1":
                            axis = 0 if corners[0][0] != corners[1][0] else 1
                            corners[index][axis] += 1
                            gap_ends[f"{handle}:0"] = vertex
                    entities.append({"handle": handle, "kind": "LINE", "layer": "WALL",
                                     "closed": False, "vertices": corners})
        report = analyze_sketch(entities, units="mm", opening_layer="OPEN", repair_tolerance_mm=2)
        plan = {"datum": project["datum"], "layout": project["layout"], "cad_points": refs}
        return report, plan, project["measurements"], gap_ends

    def test_three_rooms_keep_topology_but_use_field_dimensions(self):
        report, plan, measurements, _ = self.capture()
        source = confirmed_layout(report, plan, measurements)
        result = solve(source)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(set(result["rooms"]), {"R1", "R2", "R3"})
        self.assertEqual(source["sketch"]["P4"], [10000, 0])
        self.assertEqual(result["points"]["P4"], [5000, 0])
        self.assertEqual(source["measurements"], measurements)
        self.assertEqual(solve(confirmed_layout(report, plan, []))["status"], "underdetermined")
        self.assertFalse(result["formal_output_allowed"])

    def test_gap_rejection_preserves_original_and_approval_requires_explicit_endpoints(self):
        report, plan, measurements, gap_ends = self.capture(gap=True)
        original = deepcopy(report)
        index, suggestion = next((index, item) for index, item in enumerate(report["suggestions"], 1)
                                 if set(item["segments"]) == set(gap_ends))
        plan["repairs"] = [{"suggestion": index, "decision": "reject"}]
        with self.assertRaisesRegex(ValueError, "unconfirmed gap"):
            confirmed_layout(report, plan, measurements)
        plan["repairs"] = [{"suggestion": index, "decision": "accept",
                           "endpoints": [gap_ends[key] for key in suggestion["segments"]]}]
        source = confirmed_layout(report, plan, measurements)
        self.assertEqual(solve(source)["status"], "candidate")
        self.assertEqual(report, original)
        self.assertEqual(source["cad_topology"]["repair_decisions"], plan["repairs"])
        plan["repairs"][0]["endpoints"].reverse()
        with self.assertRaisesRegex(ValueError, "one untouched endpoint"):
            confirmed_layout(report, plan, measurements)
