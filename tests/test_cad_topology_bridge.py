import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class TopologyBridgeTests(unittest.TestCase):
    launcher = Path(__file__).resolve().parents[1] / "cad" / "run_topology.py"

    def test_capture_outside_checkout_with_stable_handles_and_rejected_curves(self):
        capture = (
            "OPTIONS\tmm\t0\tOPEN\n"
            "ENTITY\tA\tLWPOLYLINE\tWALL\t1\n"
            "VERTEX\t0\t0\t0\t0\nVERTEX\t20\t0\t0\t0\n"
            "VERTEX\t20\t10\t0\t0\nVERTEX\t0\t10\t0\t0\n"
            "ENTITY\tB\tLWPOLYLINE\tOPEN\t0\n"
            "VERTEX\t4\t0\t0\t1\nVERTEX\t8\t1\t0\t0\n"
            "ENTITY\tC\tLINE\tWALL\t0\n"
            "VERTEX\t0\t0\t1\t0\nVERTEX\t10\t0\t1\t0\n"
        )
        with TemporaryDirectory() as folder:
            job = Path(folder) / "job with spaces"
            job.mkdir()
            source = job / "topology.tsv"
            source.write_text(capture, encoding="utf-8-sig")
            original = source.read_bytes()
            command = [sys.executable, str(self.launcher), job.name]
            subprocess.run(command, cwd=folder, check=True, capture_output=True)
            result = json.loads((job / "topology-response.json").read_text())
            self.assertEqual(result["status"], "review")
            self.assertEqual(len(result["report"]["boundary_candidates"]), 1)
            self.assertIn("A:0", result["report"]["boundary_candidates"][0]["segments"])
            self.assertEqual([row["code"] for row in result["report"]["diagnostics"]],
                             ["unsupported_curve", "nonplanar_entity"])
            self.assertEqual((job / "topology-summary.tsv").read_text(), "REVIEW\t4\t1\t0\t0\t2\n")
            again = subprocess.run(command, cwd=folder, capture_output=True)
            self.assertEqual(again.returncode, 2)
            self.assertEqual(source.read_bytes(), original)

    def test_explicit_rectangle_selection_uses_field_dimensions(self):
        from survey_solver.cad_topology_bridge import confirmed_rectangle
        from survey_solver.solver import solve

        original = json.loads((self.launcher.parents[1] / "examples" / "rectangle.json").read_text())
        inner = {"outline": [[0, 0], [800, 0], [800, 1400], [0, 1400]], "segments": ["32:0"]}
        outer = {"outline": [[-200, -200], [1000, -200], [1000, 1700], [-200, 1700]],
                 "segments": ["33:0"]}
        report = {"boundary_candidates": [inner, outer]}
        project = confirmed_rectangle(report, 1, 2, original["measurements"])
        candidate = solve(json.loads(json.dumps(project)))
        self.assertEqual(candidate["points"]["P2"], [3000, 0])
        self.assertEqual(candidate["points"]["P4"], [0, 2400])
        self.assertEqual(project["cad_topology"]["inner_segments"], ["32:0"])
        self.assertFalse(candidate["formal_output_allowed"])
        with self.assertRaisesRegex(ValueError, "enclose"):
            confirmed_rectangle(report, 2, 1, original["measurements"])
