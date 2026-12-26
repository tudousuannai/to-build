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
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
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
