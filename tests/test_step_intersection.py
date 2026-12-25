"""An exterior thickness step must obey the same joint rules as other faces."""

from test_rectangle import ProjectTestCase
from test_wall_relations import stepped_wall_project


class WallStepAcceptanceTest(ProjectTestCase):
    def test_step_blocks_unconfirmed_touches_in_its_interior(self):
        project = stepped_wall_project()
        project["measurements"][6]["value_mm"] = 240
        project["layout"]["walls"].append({
            "id": "W6",
            "inner": ["P20", "P21"],
            "outer": ["P22", "P23"],
            "direction": "horizontal",
            "outer_side": "positive",
        })
        projections = (
            ("x", "P1", "P20", 1000), ("x", "P1", "P21", 1500),
            ("x", "P1", "P22", 1000), ("x", "P1", "P23", 1500),
            ("y", "P20", "P1", 225), ("y", "P22", "P1", 210),
        )
        for index, (axis, start, end, value) in enumerate(projections, start=90):
            project["measurements"].append({"id": f"M{index}", "axis": axis, "from": start,
                                            "to": end, "value_mm": value, "kind": "offset"})
        result = self.run_project(project, expected_exit=2)
        self.assertEqual(result["status"], "invalid_geometry")
        self.assertIn("invalid_wall_step_intersection", {row["code"] for row in result["diagnostics"]})
        self.assertIs(result["formal_output_allowed"], False)
