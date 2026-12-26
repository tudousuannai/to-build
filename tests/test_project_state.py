"""Exercise durable project snapshots and the explicit confirmation gate."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from survey_solver import project_state as store

from test_rectangle import FIXTURE


class ProjectStateTests(unittest.TestCase):
    def setUp(self):
        self.project = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.project["config"] = {"preferences": {"enabled": False}}
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "versioned project.json"
        self.mapping = {"W1": {"handle": "A1"}}

    def confirmed(self):
        initial = store.new_state(self.project, sketch_ref="survey copy.dwg", entity_map=self.mapping)
        solved = store.solve_current(initial)
        self.assertIsNone(store.confirmed_candidate(solved))
        return store.confirm(solved, solved["current_candidate"])

    def test_reopen_preserves_raw_data_versions_references_and_explicit_confirmation(self):
        confirmed = self.confirmed()
        store.save(self.path, confirmed)
        reopened = store.load(self.path)
        self.assertEqual(reopened, confirmed)
        self.assertEqual(reopened["sketch_ref"], "survey copy.dwg")
        self.assertEqual(reopened["entity_map"], self.mapping)
        self.assertEqual(reopened["revisions"][reopened["current_revision"]], self.project)
        result = store.confirmed_candidate(reopened)
        self.assertEqual(result["points"]["P2"][0], 3000)
        self.assertIs(result["formal_output_allowed"], False)
        result["points"]["P2"][0] = -1
        self.assertEqual(store.confirmed_candidate(reopened)["points"]["P2"][0], 3000)

    def test_input_or_configuration_revision_invalidates_confirmation_without_erasing_history(self):
        base = self.confirmed()
        original_candidate = base["current_candidate"]
        original_revision = base["current_revision"]
        updated = deepcopy(self.project)
        updated["config"]["preferences"]["enabled"] = True
        revised = store.revise(base, updated)
        self.assertIsNone(store.confirmed_candidate(revised))
        self.assertEqual(revised["revisions"][original_revision], self.project)
        solved = store.solve_current(revised)
        self.assertNotEqual(solved["current_candidate"], original_candidate)
        with self.assertRaises(ValueError):
            store.confirm(solved, original_candidate)
        restored = store.solve_current(store.restore(solved, original_revision))
        self.assertIsNone(store.confirmed_candidate(restored))
        self.assertEqual(restored["revisions"][restored["current_revision"]], self.project)
        self.assertIn(original_candidate, restored["candidates"])
        self.assertIsNotNone(store.confirmed_candidate(base))

    def test_incomplete_candidate_cannot_be_confirmed(self):
        self.project["measurements"].pop(1)
        state = store.solve_current(store.new_state(self.project))
        self.assertIsNone(store.confirmed_candidate(state))
        with self.assertRaises(ValueError):
            store.confirm(state, state["current_candidate"])

    def test_version_conflict_and_interrupted_save_preserve_last_known_good_bytes(self):
        base = self.confirmed()
        store.save(self.path, base)
        original = self.path.read_bytes()
        updated = deepcopy(self.project)
        updated["measurements"][0]["value_mm"] = 3010
        next_state = store.revise(base, updated)
        with self.assertRaises(FileExistsError):
            store.save(self.path, next_state)
        with self.assertRaises(ValueError):
            store.save(self.path, next_state, expected_version=base["version"] - 1)
        with patch.object(store.os, "fsync", side_effect=OSError("simulated interrupted write")):
            with self.assertRaises(OSError):
                store.save(self.path, next_state, expected_version=base["version"])
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual({item.name for item in self.path.parent.iterdir()},
                         {self.path.name, self.path.name + ".lock"})
        store.save(self.path, next_state, expected_version=base["version"])
        self.assertEqual(store.load(self.path), next_state)
        with self.assertRaises(ValueError):
            store.save(self.path, next_state, expected_version=base["version"])

    def test_loaded_snapshot_rejects_unbound_revision_or_candidate_content(self):
        state = self.confirmed()
        for target in ("revision", "candidate"):
            with self.subTest(target=target):
                modified = deepcopy(state)
                if target == "revision":
                    project = modified["revisions"][state["current_revision"]]
                    project["measurements"][0]["value_mm"] = 999
                else:
                    result = modified["candidates"][state["current_candidate"]]["result"]
                    result["points"]["P2"][0] = 999
                self.path.write_text(json.dumps(modified), encoding="utf-8")
                with self.assertRaises(ValueError):
                    store.load(self.path)

    def test_stale_branch_cannot_replace_state_even_with_current_version_and_newer_revision(self):
        base = self.confirmed()
        first = deepcopy(self.project)
        first["measurements"][0]["value_mm"] = 3010
        branch_one = store.revise(base, first)
        store.save(self.path, branch_one)
        second = deepcopy(self.project)
        second["measurements"][0]["value_mm"] = 3020
        branch_two = store.solve_current(store.revise(base, second))
        self.assertGreater(branch_two["version"], branch_one["version"])
        with self.assertRaises(ValueError):
            store.save(self.path, branch_two, expected_version=branch_one["version"])
        self.assertEqual(store.load(self.path), branch_one)

    def test_compare_reports_affected_stable_objects_and_preserves_prior_candidate(self):
        base = self.confirmed()
        changed = deepcopy(self.project)
        changed["measurements"][0]["value_mm"] = 3010
        solved = store.solve_current(store.revise(base, changed))
        comparison = store.compare_candidates(
            solved, base["current_candidate"], solved["current_candidate"]
        )
        self.assertEqual(comparison["points"]["P2"]["before"][0], 3000)
        self.assertEqual(comparison["points"]["P2"]["after"][0], 3010)
        self.assertNotIn("P1", comparison["points"])
        self.assertIn("W1", comparison["walls"])
        self.assertEqual(comparison["measurements"]["M1"]["after"]["value_mm"], 3010)
        self.assertIsNone(store.confirmed_candidate(solved))
        self.assertEqual(store.confirmed_candidate(base)["points"]["P2"][0], 3000)

    def test_restore_latest_confirmed_revision_after_reopening_edited_project(self):
        initial = self.confirmed()
        revised = store.change_measurement(initial, "M1", "correct", value_mm=3010)
        solved = store.solve_current(revised)
        approved = store.confirm(solved, solved["current_candidate"])
        broken = store.solve_current(store.change_measurement(approved, "M1", "disable"))
        store.save(self.path, broken)
        restored = store.restore_last_confirmed(store.load(self.path))
        rebuilt = store.solve_current(restored)
        self.assertIsNone(store.confirmed_candidate(rebuilt))
        self.assertEqual(restored["history"][-1]["source_revision"], approved["current_revision"])
        self.assertEqual(rebuilt["candidates"][rebuilt["current_candidate"]]["result"],
                         store.confirmed_candidate(approved))
        for candidate_id in (initial["current_candidate"], approved["current_candidate"]):
            self.assertEqual(rebuilt["candidates"][candidate_id], broken["candidates"][candidate_id])
        self.assertNotEqual(rebuilt["current_candidate"], approved["current_candidate"])
        with self.assertRaisesRegex(ValueError, "No confirmed version"):
            store.restore_last_confirmed(store.new_state(self.project))

    def test_correct_and_change_confidence_preserve_original_measurement_and_require_review(self):
        base = self.confirmed()
        corrected = store.change_measurement(base, "M1", "correct", value_mm=3015)
        locked = store.change_measurement(corrected, "M1", "confidence", confidence="locked")
        old_project = locked["revisions"][base["current_revision"]]
        updated_project = locked["revisions"][locked["current_revision"]]
        self.assertEqual(old_project["measurements"][0], self.project["measurements"][0])
        self.assertEqual(updated_project["measurements"][0]["value_mm"], 3015)
        self.assertEqual(updated_project["measurements"][0]["confidence"], "locked")
        self.assertEqual(locked["history"][-2]["operation"], "correct")
        self.assertEqual(locked["history"][-1]["operation"], "confidence")
        solved = store.solve_current(locked)
        self.assertIsNone(store.confirmed_candidate(solved))
        result = solved["candidates"][solved["current_candidate"]]["result"]
        self.assertEqual(result["points"]["P2"][0], 3015)

    def test_disabled_and_deleted_measurements_stay_in_input_history_and_can_be_restored(self):
        base = self.confirmed()
        for operation in ("disable", "delete"):
            with self.subTest(operation=operation):
                edited = store.change_measurement(base, "M1", operation)
                raw = edited["revisions"][edited["current_revision"]]
                self.assertEqual(raw["measurements"], self.project["measurements"])
                self.assertEqual(raw["measurement_status"]["M1"], operation)
                solved = store.solve_current(edited)
                result = solved["candidates"][solved["current_candidate"]]["result"]
                self.assertEqual(result["status"], "underdetermined")
                self.assertIsNone(store.confirmed_candidate(solved))
                restored = store.solve_current(store.change_measurement(solved, "M1", "restore"))
                restored_result = restored["candidates"][restored["current_candidate"]]["result"]
                self.assertEqual(restored_result["status"], "candidate")
                self.assertEqual(restored_result["points"]["P2"][0], 3000)
                self.assertIsNone(store.confirmed_candidate(restored))

    def test_confirmation_rejects_direct_input_mutation_after_review(self):
        confirmed = self.confirmed()
        raw = confirmed["revisions"][confirmed["current_revision"]]
        raw["measurements"][0]["value_mm"] = 1234
        self.assertIsNone(store.confirmed_candidate(confirmed))
        with self.assertRaises(ValueError):
            store.confirm(confirmed, confirmed["current_candidate"])
