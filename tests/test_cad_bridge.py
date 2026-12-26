"""Public subprocess checks for the file-based AutoCAD bridge."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import ezdxf

from test_rectangle import FIXTURE, ROOT


class CadBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="survey CAD 测试 ")
        self.addCleanup(temporary.cleanup)
        self.job = Path(temporary.name)
        self.project = self.job / "project.json"
        shutil.copyfile(FIXTURE, self.project)

    def run_bridge(self, expected_exit, *, external=False):
        original = self.project.read_bytes()
        if external:
            bootstrap = (
                "import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
                "runpy.run_module('survey_solver.cad_bridge', run_name='__main__', alter_sys=True)"
            )
            arguments = ["-c", bootstrap, str(ROOT)]
        else:
            arguments = ["-m", "survey_solver.cad_bridge"]
        result = subprocess.run(
            [sys.executable, *arguments, str(self.job)],
            cwd=self.job if external else ROOT, capture_output=True, check=False, timeout=30,
        )
        self.assertEqual(result.returncode, expected_exit, result.stderr)
        self.assertEqual(self.project.read_bytes(), original)
        return result

    def read_response(self):
        self.assertFalse((self.job / "job.lock").exists())
        return json.loads((self.job / "response.json").read_text(encoding="utf-8"))

    def test_synthetic_rectangle_publishes_dxf_and_matching_cad_rows(self):
        self.run_bridge(0)
        response = self.read_response()
        candidate = response["candidate"]
        self.assertEqual(candidate["status"], "candidate")
        self.assertIs(candidate["formal_output_allowed"], False)
        self.assertEqual(response["preview"], "preview.dxf")
        drawing = ezdxf.readfile(self.job / response["preview"])
        self.assertEqual(drawing.units, 4)
        rows = (self.job / "preview.tsv").read_text(encoding="ascii").splitlines()
        self.assertEqual(rows[0], "STATUS\tcandidate")
        edges = []
        for row in rows[1:]:
            command, *coordinates = row.split("\t")
            self.assertEqual(command, "LINE")
            self.assertEqual(len(coordinates), 4)
            edges.append(tuple(map(float, coordinates)))
        dxf_edges = [
            (line.dxf.start.x, line.dxf.start.y, line.dxf.end.x, line.dxf.end.y)
            for line in drawing.modelspace().query("LINE")
        ]
        self.assertEqual(len(edges), 8)
        self.assertCountEqual(edges, dxf_edges)

    def test_malformed_input_publishes_diagnostics_only(self):
        self.project.write_bytes(b"{")
        self.run_bridge(2)
        response = self.read_response()
        candidate = response["candidate"]
        self.assertEqual(candidate["status"], "invalid")
        self.assertTrue(candidate["diagnostics"])
        self.assertIsNone(response["preview"])
        self.assertFalse((self.job / "preview.dxf").exists())
        self.assertEqual((self.job / "preview.tsv").read_text(encoding="ascii"), "STATUS\tinvalid\n")

    def test_external_cad_working_directory_does_not_break_solver_import(self):
        self.run_bridge(0, external=True)
        response = self.read_response()
        self.assertEqual(response["candidate"]["status"], "candidate")
        self.assertEqual(response["preview"], "preview.dxf")

    def test_existing_output_or_active_job_refuses_without_mutating_files(self):
        for name in ("preview.dxf", "preview.tsv", "response.json", "job.lock"):
            with self.subTest(name=name):
                existing = self.job / name
                existing.write_bytes(b"existing")
                originals = {item.name: item.read_bytes() for item in self.job.iterdir()}
                self.run_bridge(2)
                self.assertEqual(
                    {item.name: item.read_bytes() for item in self.job.iterdir()}, originals
                )
                existing.unlink()
