"""Verify multi-room CAD restart against its original selection capture."""

from copy import deepcopy
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cad.resume_project import build_resume
from survey_solver.cad_topology_bridge import capture_identity, read_selection
from survey_solver.cad_topology_confirmation import confirmed_layout
from survey_solver.project_state import confirm, load, new_state, save, solve_current
from survey_solver.solver import solve

from test_layout import three_room_project
from test_openings import project_with_opening


class LayoutResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.drawing = self.directory / "three rooms.dxf"
        self.drawing.write_bytes(b"synthetic drawing reference")
        self.project = self.capture_layout(three_room_project())

    def capture_layout(self, original):
        field_geometry = solve(original)["points"]
        refs = {identifier: [] for identifier in field_geometry}
        lines = ["OPTIONS\tmm\t0\tOPEN"]
        count = 0
        for wall in original["layout"]["walls"]:
            for face in ("inner", "outer"):
                for first, second in pairwise(wall[face]):
                    count += 1
                    handle = f"{count:X}"
                    lines.append(f"ENTITY\t{handle}\tLINE\tWALL\t0")
                    for index, identifier in enumerate((first, second)):
                        x, y = field_geometry[identifier]
                        lines.append(f"VERTEX\t{x * 2}\t{y * 3}\t0\t0")
                        refs[identifier].append(f"{handle}:{index}")

        openings = {}
        for opening in original["layout"].get("openings", []):
            count += 1
            handle = f"{count:X}"
            lines.append(f"ENTITY\t{handle}\tLWPOLYLINE\tOPEN\t1")
            openings[opening["id"]] = handle
            for index, identifier in enumerate(opening["corners"]):
                x, y = field_geometry[identifier]
                lines.append(f"VERTEX\t{x * 2}\t{y * 3}\t0\t0")
                refs[identifier].append(f"{handle}:{index}")

        capture = self.directory / "topology.tsv"
        capture.write_text("\n".join(lines) + "\n", encoding="utf-8")
        review = read_selection(capture)
        plan = {"datum": original["datum"], "layout": original["layout"], "cad_points": refs,
                "cad_openings": openings}
        project = confirmed_layout(review, plan, original["measurements"])
        project["cad_topology"]["source_capture_sha256"] = capture_identity(capture)
        project["cad_topology"]["source_capture"] = capture.read_text(encoding="utf-8")
        return project

    def saved(self, project):
        path = self.directory / "versioned-state.json"
        state = new_state(project, sketch_ref=str(self.drawing), entity_map=project["cad_topology"])
        state = solve_current(state)
        save(path, confirm(state, state["current_candidate"]))
        return load(path)

    def test_restores_multiroom_layout_and_raw_measurements_without_using_sketch_scale(self):
        state = self.saved(self.project)
        original = deepcopy(state)
        literal = build_resume(state, self.drawing)
        self.assertEqual(state, original)
        self.assertEqual(len(literal.splitlines()), 1)
        self.assertTrue(literal.startswith('("layout" '))
        self.assertIn('("P15" "-240" "-360")', literal)
        self.assertIn('("x" "P1" "P2" "3000" "clear" "normal" nil nil)', literal)
        self.assertIn('("x" "P15" "P1" "120" "thickness" "normal" nil nil)', literal)
        self.assertIn(f'"{state["confirmation"]}"', literal)
        candidate = state["candidates"][state["confirmation"]]["result"]
        self.assertEqual(set(candidate["rooms"]), {"R1", "R2", "R3"})
        self.assertEqual(candidate["points"]["P15"], [-120, -120])
        self.assertFalse(candidate["formal_output_allowed"])

    def test_rejects_changed_embedded_capture_even_when_both_saved_metadata_copies_agree(self):
        binding = self.project["cad_topology"]
        capture = binding["source_capture"]
        binding["source_capture"] = capture.replace("VERTEX\t0\t0\t0\t0", "VERTEX\t1\t0\t0\t0", 1)
        self.assertNotEqual(binding["source_capture"], capture)
        state = self.saved(self.project)
        with self.assertRaisesRegex(ValueError, "original CAD capture"):
            build_resume(state, self.drawing)

    def test_restores_observed_opening_width_and_locked_depth(self):
        original = project_with_opening("independent", "outer", vertical=True)
        state = self.saved(self.capture_layout(original))
        output = build_resume(state, self.drawing)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertIn('("y" "P21" "P24" "800" "opening_width" "normal" nil nil)', output)
        self.assertIn('("x" "P21" "P22" "90" "opening_depth" "locked" nil nil)', output)
        opening = state["candidates"][state["confirmation"]]["result"]["openings"]["O1"]
        self.assertEqual((opening["width_mm"], opening["depth_mm"]), (800, 90))
