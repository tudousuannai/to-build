import unittest
from copy import deepcopy

from survey_solver.cad_topology import analyze_sketch


def entity(handle, vertices, *, kind="LINE", closed=False, layer="WALL", **extra):
    return dict(handle=handle, vertices=vertices, kind=kind, closed=closed, layer=layer, **extra)


def analyze(records, tolerance=1):
    return analyze_sketch(records, units="mm", repair_tolerance_mm=tolerance, opening_layer="OPEN")


class TopologyTests(unittest.TestCase):
    def test_l_shape_and_opening_preserve_raw_geometry_and_stable_ids(self):
        wall = entity("A", [[0, 0], [400, 0], [400, 2], [50, 2], [50, 900], [0, 900]],
                      kind="LWPOLYLINE", closed=True)
        opening = entity("B", [[10, 0], [15, 0], [15, 1], [10, 1]],
                         kind="LWPOLYLINE", closed=True, layer="OPEN")
        records = [wall, opening]
        original = deepcopy(records)
        result = analyze(records)
        self.assertEqual(records, original)
        self.assertEqual(result, analyze(list(reversed(records))))
        self.assertEqual(len(result["boundary_candidates"]), 1)
        self.assertEqual(result["boundary_candidates"][0]["segments"], [f"A:{i}" for i in range(6)])
        self.assertTrue(result["boundary_candidates"][0]["requires_confirmation"])
        self.assertEqual(result["opening_candidates"][0]["vertices"], ["B:0", "B:1", "B:2", "B:3"])
        self.assertNotIn("thickness_mm", result["parallel_faces"][0])

    def test_observed_shared_edges_allow_two_boundary_candidates(self):
        lines = [
            entity("A", [[0, 0], [2, 0]]), entity("B", [[2, 0], [4, 0]]),
            entity("C", [[4, 0], [4, 3]]), entity("D", [[4, 3], [2, 3]]),
            entity("E", [[2, 3], [0, 3]]), entity("F", [[0, 3], [0, 0]]),
            entity("G", [[2, 0], [2, 3]]),
        ]
        self.assertEqual(len(analyze(lines, 0)["boundary_candidates"]), 2)

    def test_malformed_or_unsupported_geometry_is_separate_from_suggestions(self):
        records = [
            entity("A", [[0, 0], [8, 3]]),
            entity("B", [[0, 0], [5, 0]], kind="LWPOLYLINE", bulges=[0.1, 0]),
            entity("C", [[1, 1], [1, 1]]),
            entity("D", [[0, 0], [10, 0]], layer="OPEN"),
        ]
        result = analyze(records)
        self.assertEqual({issue["code"] for issue in result["diagnostics"]},
                         {"unsupported_slope", "unsupported_curve", "degenerate_segment",
                          "invalid_opening"})
        self.assertEqual(result["opening_candidates"], [])

    def test_repair_tolerance_changes_suggestions_only(self):
        records = [
            entity("A", [[0, 0], [10, 0]]),
            entity("B", [[11, 0], [20, 0]]),
            entity("C", [[4, -6], [4, 1]]),
            entity("D", [[30, 0], [40, 1]]),
            entity("E", [[21, 1], [24, 1]]),
        ]
        small = analyze(records, 0.5)
        larger = analyze(records, 1.5)
        self.assertEqual(small["segments"], larger["segments"])
        self.assertIn(["A:0", "B:0"], larger["collinear_segments"])
        self.assertEqual(larger["collinear_segments"], small["collinear_segments"])
        self.assertEqual(larger["boundary_candidates"], [])
        self.assertEqual({item["code"] for item in larger["suggestions"]},
                         {"close_gap", "trim_overhang", "axis_alignment", "collinear_offset"})
        self.assertTrue(all(item["requires_confirmation"] for item in larger["suggestions"]))

    def test_units_and_duplicate_handles_fail_closed(self):
        records = [entity("A", [[0, 0], [3, 0]])]
        with self.assertRaisesRegex(ValueError, "millimetre"):
            analyze_sketch(records, units="unspecified", repair_tolerance_mm=1, opening_layer="OPEN")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            analyze(records * 2)


if __name__ == "__main__":
    unittest.main()
