"""Independent checks for the CAD snapshot reopen data contract."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cad.resume_project import build_resume
from survey_solver.project_state import confirm, load, new_state, save, solve_current

from test_rectangle import FIXTURE


class CadResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="survey resume 测试 ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.drawing = self.directory / "source drawing.dwg"
        self.drawing.write_bytes(b"synthetic source binding")
        self.project = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.handles = {"inner": ["32"], "outer": ["33", "34", "35", "36"]}
        self.project["cad_rectangle_handles"] = self.handles

    def saved(self, project=None, *, confirm_candidate=False):
        state = new_state(
            self.project if project is None else project,
            sketch_ref=str(self.drawing.resolve()), entity_map=self.handles,
        )
        if confirm_candidate:
            state = solve_current(state)
            state = confirm(state, state["current_candidate"])
        snapshot = self.directory / "state.json"
        save(snapshot, state)
        return load(snapshot)

    def test_legacy_records_reopen_as_active_without_renumbering(self):
        state = self.saved(confirm_candidate=True)
        output = build_resume(state, self.directory / "." / self.drawing.name)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertTrue(output.startswith('(("32") ("33" "34" "35" "36") '))
        self.assertIn('("P1" "1" "1")', output)
        self.assertIn('("x" "P1" "P2" "3000" "clear" "normal" nil nil)', output)
        self.assertTrue(output.endswith(f'"{state["confirmation"]}" ("0" "0"))\n'))

    def test_reopen_keeps_inactive_rows_and_the_confidence_to_restore_after_unlock(self):
        first = self.project["measurements"][0]
        high = dict(first, id="M7", value_mm=3010, confidence="high")
        locked = dict(high, confidence="locked")
        deleted = dict(first, id="M8", value_mm=3015)
        self.project["measurement_records"] = [*self.project["measurements"], locked, deleted]
        self.project["measurement_status"] = {"M7": "disable", "M8": "delete"}
        self.project["measurement_history"] = [
            {"operation": "confidence", "before": high, "before_status": "active",
             "after": locked, "after_status": "active"},
            {"operation": "disable", "before": locked, "before_status": "active",
             "after": locked, "after_status": "disable"},
            {"operation": "delete", "before": deleted, "before_status": "active",
             "after": deleted, "after_status": "delete"},
        ]
        state = self.saved(confirm_candidate=True)
        before = deepcopy(state)
        output = build_resume(state, self.drawing)
        self.assertEqual(state, before)
        self.assertIn('("x" "P1" "P2" "3010" "clear" "locked" "disable" "high")', output)
        self.assertIn('("x" "P1" "P2" "3015" "clear" "normal" "delete" nil)', output)
        self.assertIn('(7 "confidence" ("x" "P1" "P2" "3010" "clear" "high" nil nil)', output)
        self.assertIn('(8 "delete" ', output)
        self.assertTrue(output.endswith(f'"{state["confirmation"]}" ("0" "0"))\n'))

    def test_legacy_status_map_uses_measurements_as_the_full_catalog(self):
        self.project["measurement_status"] = {"M2": "disable"}
        output = build_resume(self.saved(), self.drawing)
        self.assertIn('("y" "P1" "P4" "2400" "clear" "normal" "disable" nil)', output)
        self.assertIn('("y" "P5" "P1" "120" "thickness" "normal" nil nil)', output)
        self.assertTrue(output.endswith('nil ("0" "0"))\n'))

    def test_rejects_binding_to_another_drawing(self):
        state = self.saved()
        other = self.directory / "unrelated drawing.dwg"
        other.write_bytes(self.drawing.read_bytes())
        with self.assertRaisesRegex(ValueError, "drawing"):
            build_resume(state, other)

    def test_rejects_missing_rectangle_handles(self):
        self.project.pop("cad_rectangle_handles")
        with self.assertRaisesRegex(ValueError, "handles"):
            build_resume(self.saved(), self.drawing)

    def test_rejects_nonconsecutive_stable_ids(self):
        self.project["measurements"][1]["id"] = "M12"
        with self.assertRaisesRegex(ValueError, "consecutive"):
            build_resume(self.saved(), self.drawing)

    def test_rejects_unparseable_measurement_history(self):
        self.project["measurement_history"] = [
            {"operation": "correct", "before": self.project["measurements"][0]},
        ]
        with self.assertRaises((KeyError, TypeError, ValueError)):
            build_resume(self.saved(), self.drawing)

    def test_rejects_inconsistent_active_projection(self):
        self.project["measurement_records"] = deepcopy(self.project["measurements"])
        self.project["measurement_status"] = {"M2": "disable"}
        with self.assertRaisesRegex(ValueError, "record catalog"):
            build_resume(self.saved(), self.drawing)
