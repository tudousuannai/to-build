"""Independent local checks for the confirmed formal DXF bundle."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import ezdxf

from survey_solver import delivery
from survey_solver.project_state import (
    confirm, confirmed_candidate, load, new_state, restore_last_confirmed, solve_current,
)

from test_openings import project_with_opening


class DeliveryBundleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="survey delivery ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / "authorized source.dxf"
        source = ezdxf.new("R2018", units=4)
        source.modelspace().add_line((-500, -500), (-400, -400))
        source.saveas(self.source)
        self.source_bytes = self.source.read_bytes()

        project = project_with_opening("independent", "outer", vertical=True)
        project["config"] = {"preferences": {"enabled": False}}
        self.solved = solve_current(new_state(
            project, sketch_ref=str(self.source), entity_map={"W3": "32", "O1": "39"},
        ))
        self.approved = confirm(self.solved, self.solved["current_candidate"])

    def check_no_bundle(self, state, source, destination, error=ValueError):
        with self.assertRaises(error):
            delivery.export_bundle(state, source, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_committed_bundle_keeps_complete_state_and_editable_formal_dxf(self):
        destination = self.directory / "issued"
        delivery.export_bundle(self.approved, self.source, destination)
        self.assertEqual({entry.name for entry in destination.iterdir()},
                         {"drawing.dxf", "project.json", "report.json"})
        self.assertEqual(load(destination / "project.json"), self.approved)
        report = json.loads((destination / "report.json").read_text(encoding="utf-8"))
        reviewed = confirmed_candidate(self.approved)
        for field in ("status", "units", "points", "walls", "rooms", "openings", "measurements"):
            self.assertEqual(report[field], reviewed[field])

        drawing = ezdxf.readfile(destination / "drawing.dxf")
        self.assertEqual(drawing.units, 4)
        self.assertFalse(drawing.audit().errors)
        model = drawing.modelspace()
        self.assertTrue(model.query("LINE"))
        dimensions = model.query("DIMENSION")
        self.assertEqual(len(dimensions), len(reviewed["measurements"]))
        for dimension, row in zip(dimensions, reviewed["measurements"]):
            self.assertEqual(dimension.dxf.text, "<>")
            self.assertAlmostEqual(abs(dimension.get_measurement()), row["candidate_mm"], places=7)
        opening_entities = model.query("LWPOLYLINE")
        self.assertEqual(len(opening_entities), 1)
        opening = opening_entities[0]
        self.assertTrue(opening.closed)
        expected = [tuple(reviewed["points"][point]) for point in reviewed["openings"]["O1"]["corners"]]
        self.assertEqual([(vertex.x, vertex.y) for vertex in opening.vertices_in_wcs()], expected)
        opening.set_points([(x + 10, y) for x, y in expected], format="xy")
        self.assertEqual([(vertex.x, vertex.y) for vertex in opening.vertices_in_wcs()],
                         [(x + 10, y) for x, y in expected])
        for entity in model:
            self.assertNotIn("PREVIEW", entity.dxf.layer.upper())
            if entity.dxftype() in ("TEXT", "MTEXT"):
                label = entity.plain_text().upper()
                self.assertNotIn("PREVIEW", label)
                self.assertNotIn("UNCONFIRMED", label)
        self.assertFalse(model.query("INSERT"))
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_refuses_candidate_without_explicit_confirmation(self):
        destination = self.directory / "no approval"
        self.check_no_bundle(self.solved, self.source, destination)

    def test_refuses_existing_output_folder_and_preserves_contents(self):
        destination = self.directory / "already issued"
        destination.mkdir()
        sentinel = destination / "drawing.dxf"
        sentinel.write_bytes(b"existing delivery")
        with self.assertRaises(FileExistsError):
            delivery.export_bundle(self.approved, self.source, destination)
        self.assertEqual(list(destination.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"existing delivery")
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_refuses_identical_source_at_a_different_bound_path(self):
        clone = self.directory / "different source.dxf"
        clone.write_bytes(self.source_bytes)
        self.check_no_bundle(self.approved, clone, self.directory / "wrong source")
        self.assertEqual(clone.read_bytes(), self.source_bytes)

    def test_restoring_identical_confirmed_geometry_still_requires_a_new_approval(self):
        restored = solve_current(restore_last_confirmed(self.approved))
        self.assertEqual(
            restored["candidates"][restored["current_candidate"]]["result"],
            confirmed_candidate(self.approved),
        )
        self.assertNotEqual(restored["current_candidate"], self.approved["confirmation"])
        self.check_no_bundle(restored, self.source, self.directory / "restored without approval")
