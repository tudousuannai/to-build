"""Independent delivery preflight must preserve the source drawing."""

import json
from pathlib import Path
import tempfile
import unittest

from survey_solver.delivery import preflight_delivery
from survey_solver.project_state import confirm, new_state, revise, solve_current


class DeliveryPreflightTests(unittest.TestCase):
    def test_requires_current_confirmation_and_never_claims_a_file(self):
        fixture = Path(__file__).resolve().parents[1] / "examples" / "rectangle.json"
        project = json.loads(fixture.read_text(encoding="utf-8"))
        candidate = solve_current(new_state(project))
        confirmed = confirm(candidate, candidate["current_candidate"])
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "original.dwg"
            target = Path(folder) / "delivery.dxf"
            source.write_bytes(b"synthetic source")
            with self.assertRaises(ValueError):
                preflight_delivery(candidate, source, target)
            with self.assertRaises(ValueError):
                preflight_delivery(revise(confirmed, project), source, target)
            with self.assertRaises(FileExistsError):
                preflight_delivery(confirmed, source, source)
            destination, report = preflight_delivery(confirmed, source, target)
            self.assertEqual(destination, target.resolve())
            self.assertTrue(report["review_ready"])
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), b"synthetic source")
