import hashlib
from pathlib import Path
import tempfile
import unittest

import ezdxf

from survey_solver.cad_topology_dxf import analyze_dxf


class DxfTopologyTests(unittest.TestCase):
    def test_model_layers_handles_and_elevation_without_writing_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sketch.dxf"
            drawing = ezdxf.new("R2018", units=4)
            model = drawing.modelspace()
            wall = model.add_polyline2d([(0, 0), (20, 0), (20, 10), (0, 10)], close=True,
                                        dxfattribs={"layer": "WALL"})
            opening = model.add_lwpolyline([(4, 0), (8, 0), (8, 1), (4, 1)], close=True,
                                           dxfattribs={"layer": "OPEN"})
            raised = model.add_line((0, 0, 1), (20, 0, 1), dxfattribs={"layer": "WALL"})
            model.add_line((0, 0), (20, 10), dxfattribs={"layer": "UNRELATED"})
            drawing.saveas(path)
            original = hashlib.sha256(path.read_bytes()).digest()
            report = analyze_dxf(path, wall_layers=["Wall"], opening_layer="Open", tolerance_mm=0)
            self.assertEqual(len(report["boundary_candidates"]), 1)
            self.assertIn(f"{wall.dxf.handle}:0", report["boundary_candidates"][0]["segments"])
            self.assertEqual(report["opening_candidates"][0]["handle"], opening.dxf.handle)
            self.assertEqual(report["diagnostics"], [{"code": "nonplanar_entity", "handle": raised.dxf.handle}])
            self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), original)

    def test_missing_units_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "unknown.dxf"
            ezdxf.new("R2018", units=0).saveas(path)
            with self.assertRaisesRegex(ValueError, "millimetres"):
                analyze_dxf(path, wall_layers=["WALL"], opening_layer="OPEN", tolerance_mm=0)
