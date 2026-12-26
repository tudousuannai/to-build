from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from survey_solver.project_state import confirmed_candidate, load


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
