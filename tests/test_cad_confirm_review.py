from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from survey_solver.project_state import change_measurement, confirmed_candidate, load, save, solve_current


class CadConfirmationTests(unittest.TestCase):
    repository = Path(__file__).resolve().parents[1]

    def test_review_confirmation_requires_unchanged_input_and_preview(self):
        with TemporaryDirectory() as folder:
            job = Path(folder)
            source = job / "project.json"
            original = (self.repository / "examples" / "rectangle.json").read_bytes()
            source.write_bytes(original)
            subprocess.run([sys.executable, "-m", "survey_solver.cad_bridge", str(job)],
                           check=True, capture_output=True, cwd=self.repository)
            command = [sys.executable, str(self.repository / "cad" / "confirm_review.py"), str(job)]
            source.write_bytes(original + b"\n")
            changed = subprocess.run(command, capture_output=True)
            self.assertEqual(changed.returncode, 2)
            self.assertIn(b"Job input changed", changed.stderr)
            source.write_bytes(original)
            preview = job / "preview.dxf"
            preview_bytes = preview.read_bytes()
            preview.write_bytes(preview_bytes + b"\n")
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            preview.write_bytes(preview_bytes)
            subprocess.run(command, check=True, capture_output=True)
            result = confirmed_candidate(load(job / "confirmed-state.json"))
            self.assertFalse(result["formal_output_allowed"])
            self.assertEqual(result["points"]["P2"], [3000, 0])

    def test_reopened_confirmation_retains_inactive_measurements(self):
        with TemporaryDirectory() as folder:
            job = Path(folder)
            project = json.loads((self.repository / "examples" / "rectangle.json").read_text())
            additional = [
                dict(project["measurements"][0], id="M7", value_mm=3020, confidence="high"),
                dict(project["measurements"][0], id="M8", value_mm=3010),
            ]
            project["measurement_records"] = project["measurements"] + additional
            project["measurement_status"] = {"M7": "disable", "M8": "delete"}
            project["measurement_history"] = [{"operation": "correct", "before": {"id": "M7", "value_mm": 3015}}]
            project["cad_rectangle_handles"] = {"inner": ["32"], "outer": ["33", "34", "35", "36"]}
            source = json.dumps(project).encode()
            (job / "project.json").write_bytes(source)
            drawing = job / "source drawing.dxf"
            subprocess.run([sys.executable, str(self.repository / "cad" / "run_bridge.py"), str(job),
                            "--source", str(drawing)],
                           check=True, capture_output=True, cwd=self.repository)
            self.assertTrue((job / "review.tsv").is_file())
            command = [sys.executable, str(self.repository / "cad" / "confirm_review.py"), str(job), "--source"]
            mismatch = subprocess.run([*command, str(job / "different.dxf")], capture_output=True)
            self.assertEqual(mismatch.returncode, 2)
            self.assertIn(b"Source drawing does not match", mismatch.stderr)
            subprocess.run([*command, str(drawing)], check=True, capture_output=True)
            path = job / "confirmed-state.json"
            original = load(path)
            self.assertEqual(original["sketch_ref"], str(drawing.resolve()))
            self.assertEqual(original["entity_map"], project["cad_rectangle_handles"])
            revision = original["current_revision"]
            self.assertEqual(confirmed_candidate(original)["points"]["P2"], [3000, 0])
            repeated = solve_current(original)
            self.assertEqual(repeated["confirmation"], original["confirmation"])
            edited = change_measurement(repeated, "M7", "restore")
            edited = change_measurement(edited, "M8", "restore")
            updated = solve_current(edited)
            save(path, updated, expected_version=original["version"])
            reopened = load(path)
            self.assertIsNone(confirmed_candidate(reopened))
            self.assertEqual(reopened["revisions"][revision], project)
            candidate = reopened["candidates"][reopened["current_candidate"]]["result"]
            self.assertEqual([row["id"] for row in candidate["measurements"]], [f"M{i}" for i in range(1, 9)])
            self.assertEqual((job / "project.json").read_bytes(), source)
