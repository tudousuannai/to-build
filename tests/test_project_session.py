import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from survey_solver.cad_topology_bridge import capture_identity
from survey_solver.project_state import confirm, load, new_state, save, solve_current


class ProjectSessionTests(unittest.TestCase):
    def test_reopened_selection_matches_original_geometry_in_any_entity_order(self):
        repository = Path(__file__).resolve().parents[1]
        project = json.loads((repository / "examples" / "rectangle.json").read_text())
        header = "OPTIONS\tmm\t0\tOPENINGS\n"
        first = "ENTITY\t32\tLINE\tWALL\t0\nVERTEX\t0\t0\t0\t0\nVERTEX\t10\t0\t0\t0\n"
        second = "ENTITY\t33\tLINE\tWALL\t0\nVERTEX\t10\t0\t0\t0\nVERTEX\t10\t10\t0\t0\n"
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            source = folder / "original.dxf"
            capture = folder / "capture.tsv"
            capture.write_text(header + first + second)
            state = new_state(project, sketch_ref=str(source),
                              entity_map={"source_capture_sha256": capture_identity(capture)})
            snapshot = folder / "state.json"
            save(snapshot, state)
            command = [sys.executable, "-m", "survey_solver.project_session", str(snapshot),
                       "verify-capture", str(source), str(capture)]
            capture.write_text(header + second + first)
            subprocess.run(command, check=True, capture_output=True, cwd=repository)
            capture.write_text(header + second.replace("\t10\t10\t", "\t10\t11\t") + first)
            mismatch = subprocess.run(command, capture_output=True, cwd=repository)
            self.assertEqual(mismatch.returncode, 2)
            self.assertIn(b"geometry does not match", mismatch.stderr)
            self.assertEqual(load(snapshot), state)

    def test_reopen_layout_record_and_correct_without_losing_confirmed_revision(self):
        repository = Path(__file__).resolve().parents[1]
        project = json.loads((repository / "examples" / "step-opening.json").read_text())
        state = solve_current(new_state(project, sketch_ref="synthetic.dxf", entity_map={"W1": "32"}))
        approved = confirm(state, state["current_candidate"])
        with TemporaryDirectory() as folder:
            snapshot = Path(folder) / "project.json"
            observation = Path(folder) / "reading.json"
            save(snapshot, approved)
            row = dict(project["measurements"][0], id="M12")
            observation.write_text(json.dumps(row))
            command = [sys.executable, "-m", "survey_solver.project_session", str(snapshot)]

            def run(*args):
                return subprocess.run([*command, *args], check=True, capture_output=True, cwd=repository)

            repeated = json.loads(run("solve").stdout)
            self.assertTrue(repeated["confirmed"])
            added = json.loads(run("record", str(observation)).stdout)
            self.assertFalse(added["confirmed"])
            self.assertEqual(added["project"]["measurements"][-1], row)
            before = snapshot.read_bytes()
            duplicate = subprocess.run([*command, "record", str(observation)], capture_output=True, cwd=repository)
            self.assertEqual(duplicate.returncode, 2)
            self.assertEqual(snapshot.read_bytes(), before)
            revised = json.loads(run("correct", "M12", str(row["value_mm"] + 1)).stdout)
            self.assertFalse(revised["confirmed"])
            self.assertEqual(revised["entity_map"], {"W1": "32"})
            self.assertTrue(revised["candidate"]["openings"])
            self.assertFalse(revised["candidate"]["formal_output_allowed"])
            history = load(snapshot)
            self.assertEqual(history["revisions"][approved["current_revision"]], project)
            self.assertEqual(history["candidates"][approved["confirmation"]],
                             approved["candidates"][approved["confirmation"]])
