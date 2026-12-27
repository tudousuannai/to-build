"""Independent checks for explicitly authorized DXF updates in a new bundle."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import ezdxf

from survey_solver.delivery import export_bundle, update_bundle
from survey_solver.dxf import APP_ID
from survey_solver.project_state import (
    change_measurement, confirm, confirmed_candidate, load, new_state, solve_current,
)

from test_openings import project_with_opening


class ManagedUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="survey managed update ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.source = self.directory / "source sketch.dxf"
        original = ezdxf.new("R2018", units=4)
        original.modelspace().add_line((-500, -500), (-400, -400))
        original.saveas(self.source)
        self.source_bytes = self.source.read_bytes()
        layout = project_with_opening()
        layout["config"] = {"preferences": {"enabled": False}}
        candidate = solve_current(new_state(layout, sketch_ref=str(self.source)))
        self.previous_state = confirm(candidate, candidate["current_candidate"])
        self.previous = self.directory / "delivered"
        export_bundle(self.previous_state, self.source, self.previous)

        drawing_path = self.previous / "drawing.dxf"
        drawing = ezdxf.readfile(drawing_path)
        model = drawing.modelspace()
        # A user can draw an unmanaged line even on a production wall layer.
        manual = model.add_line((-500, -500), (-400, -400),
                                dxfattribs={"layer": "SV_WALL", "color": 1})
        self.manual_line = manual.dxf.handle
        drawing.layers.new("HAND_NOTES")
        note = model.add_text("Site note", dxfattribs={"layer": "HAND_NOTES", "insert": (-100, -200)})
        self.manual_note = note.dxf.handle
        drawing.saveas(drawing_path)
        self.previous_files = self.bundle_contents(self.previous)

        corrected = change_measurement(self.previous_state, "M2", "correct", value_mm=1700)
        self.changed = solve_current(corrected)
        self.approved = confirm(self.changed, self.changed["current_candidate"])
        self.destination = self.directory / "issued update"

    def bundle_contents(self, folder):
        return {entry.name: entry.read_bytes() for entry in folder.iterdir()}

    def assert_originals_unchanged(self):
        self.assertEqual(self.bundle_contents(self.previous), self.previous_files)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)

    def test_authorized_update_copies_manual_entities_and_updates_only_managed_geometry(self):
        update_bundle(self.previous, self.approved, self.source, self.destination, authorized=True)
        self.assert_originals_unchanged()
        self.assertEqual(set(self.bundle_contents(self.destination)),
                         {"drawing.dxf", "project.json", "report.json"})
        self.assertEqual(load(self.destination / "project.json"), self.approved)
        candidate = confirmed_candidate(self.approved)
        report = json.loads((self.destination / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["points"], candidate["points"])
        self.assertEqual(report["openings"], candidate["openings"])
        self.assertEqual(report["measurements"], candidate["measurements"])

        drawing = ezdxf.readfile(self.destination / "drawing.dxf")
        self.assertEqual(drawing.units, 4)
        self.assertFalse(drawing.audit().errors)
        line = drawing.entitydb[self.manual_line]
        self.assertEqual(line.dxftype(), "LINE")
        self.assertEqual((line.dxf.layer, line.dxf.color), ("SV_WALL", 1))
        self.assertEqual(tuple(line.dxf.start), (-500, -500, 0))
        self.assertEqual(tuple(line.dxf.end), (-400, -400, 0))
        self.assertFalse(line.has_xdata(APP_ID))
        note = drawing.entitydb[self.manual_note]
        self.assertEqual((note.dxf.layer, note.plain_text()), ("HAND_NOTES", "Site note"))
        self.assertEqual(tuple(note.dxf.insert), (-100, -200, 0))
        self.assertFalse(note.has_xdata(APP_ID))

        model = drawing.modelspace()
        previous = ezdxf.readfile(self.previous / "drawing.dxf").modelspace()
        self.assertEqual(len(model), len(previous))
        old_opening, = previous.query("LWPOLYLINE")
        opening, = model.query("LWPOLYLINE")
        self.assertTrue(opening.closed)
        self.assertEqual(
            [(point.x, point.y) for point in opening.vertices_in_wcs()],
            [tuple(candidate["points"][point]) for point in candidate["openings"]["O1"]["corners"]],
        )
        self.assertEqual(next(old_opening.vertices_in_wcs()).x, 1750)
        self.assertEqual(next(opening.vertices_in_wcs()).x, 1950)
        matching = [dimension for dimension in model.query("DIMENSION")
                    if [tag.value for tag in dimension.get_xdata(APP_ID)] == ["M2"]]
        dimension, = matching
        self.assertEqual(dimension.dxf.text, "<>")
        self.assertEqual(abs(dimension.get_measurement()), 1700)

    def test_refuses_update_without_explicit_authorization(self):
        with self.assertRaises(PermissionError):
            update_bundle(self.previous, self.approved, self.source, self.destination)
        self.assertFalse(self.destination.exists())
        self.assert_originals_unchanged()

    def test_authorization_does_not_reuse_confirmation_invalidated_by_edit(self):
        with self.assertRaises(ValueError):
            update_bundle(self.previous, self.changed, self.source, self.destination, authorized=True)
        self.assertFalse(self.destination.exists())
        self.assert_originals_unchanged()
