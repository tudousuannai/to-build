"""Independent CLI regression for project comparison and confirmed recovery."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from survey_solver.project_state import change_measurement, confirm, load, new_state, save, solve_current

from test_openings import project_with_opening
from test_rectangle import ROOT


class SessionHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="survey project history ")
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        self.snapshot = directory / "project-state.json"
        self.drawing = directory / "source drawing.dxf"
        self.drawing.write_bytes(b"synthetic drawing reference")
        self.entity_map = {"W2": ["33", "34"], "O1": "35"}
        self.project = project_with_opening()
        self.project["config"] = {"preferences": {"enabled": False}}

    def initial_state(self):
        return new_state(self.project, sketch_ref=str(self.drawing), entity_map=self.entity_map)

    def run_command(self, *args, exit_code=0):
        result = subprocess.run(
            [sys.executable, "-m", "survey_solver.project_session", str(self.snapshot), *args],
            cwd=ROOT, capture_output=True, check=False, timeout=30,
        )
        self.assertEqual(result.returncode, exit_code, result.stderr.decode("utf-8", "replace"))
        return result

    def test_compare_and_restore_latest_confirmed_wall_and_opening(self):
        first = solve_current(self.initial_state())
        first = confirm(first, first["current_candidate"])
        second = solve_current(change_measurement(first, "M2", "correct", value_mm=1600))
        latest = confirm(second, second["current_candidate"])
        save(self.snapshot, latest)
        original_drawing = self.drawing.read_bytes()

        edited = json.loads(self.run_command("correct", "M2", "1700").stdout)
        self.assertFalse(edited["confirmed"])
        unconfirmed = load(self.snapshot)
        before_compare = self.snapshot.read_bytes()
        result = json.loads(self.run_command("compare").stdout)
        self.assertEqual(self.snapshot.read_bytes(), before_compare)
        self.assertEqual(result["previous"], latest["confirmation"])
        self.assertNotEqual(result["previous"], first["confirmation"])
        self.assertEqual(result["current"], unconfirmed["current_candidate"])
        changes = result["changes"]
        self.assertEqual(set(changes), {"points", "walls", "openings", "measurements"})
        self.assertNotIn("P1", changes["points"])
        self.assertEqual(changes["points"]["P2"], {"before": [1600, 0], "after": [1700, 0]})
        self.assertIn("W2", changes["walls"])
        opening = changes["openings"]["O1"]
        self.assertEqual(opening["before"]["coordinates"]["P21"], [1850, -173])
        self.assertEqual(opening["after"]["coordinates"]["P21"], [1950, -173])
        self.assertEqual(opening["before"]["width_mm"], 900)
        self.assertEqual(opening["after"]["width_mm"], 900)
        self.assertEqual(changes["measurements"]["M2"]["before"]["value_mm"], 1600)
        self.assertEqual(changes["measurements"]["M2"]["after"]["value_mm"], 1700)

        restored = json.loads(self.run_command("restore-confirmed").stdout)
        self.assertEqual(restored, json.loads(self.run_command("show").stdout))
        self.assertFalse(restored["confirmed"])
        self.assertEqual(restored["source_drawing"], str(self.drawing))
        self.assertEqual(restored["entity_map"], self.entity_map)
        self.assertEqual(restored["project"], latest["revisions"][latest["current_revision"]])
        self.assertEqual(restored["candidate"], latest["candidates"][latest["confirmation"]]["result"])
        self.assertFalse(restored["candidate"]["formal_output_allowed"])
        current = load(self.snapshot)
        self.assertNotEqual(current["current_revision"], latest["current_revision"])
        self.assertNotEqual(current["current_candidate"], latest["confirmation"])
        for history_state in (first, latest, unconfirmed):
            revision = history_state["current_revision"]
            candidate = history_state["current_candidate"]
            self.assertEqual(current["revisions"][revision], history_state["revisions"][revision])
            self.assertEqual(current["candidates"][candidate], history_state["candidates"][candidate])
        self.assertEqual(self.drawing.read_bytes(), original_drawing)

    def test_missing_confirmation_refuses_both_commands_and_preserves_snapshot(self):
        save(self.snapshot, solve_current(self.initial_state()))
        before = self.snapshot.read_bytes()
        for command in ("compare", "restore-confirmed"):
            with self.subTest(command=command):
                refused = self.run_command(command, exit_code=2)
                self.assertIn(b"No confirmed version", refused.stderr)
                self.assertEqual(self.snapshot.read_bytes(), before)
