"""Synthetic tests for the local-only DWG inspection utility."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from acceptance.inspect_dwg import PROBE, inspect, parse_summary


class DwgInspectionTests(unittest.TestCase):
    def test_probe_discards_changes_on_quit(self):
        self.assertTrue(PROBE.endswith("_.QUIT\n_Y\n"))

    def test_summary_and_empty_drawing(self):
        summary = parse_summary("(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 3 TYPES ((LINE . 2) (TEXT . 1)))\n")
        self.assertEqual(summary["types"], {"LINE": 2, "TEXT": 1})
        self.assertEqual(parse_summary("(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 0 TYPES nil)")["types"], {})

    def test_reject_incomplete_or_inconsistent_output(self):
        for output in ("", "(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 4 TYPES ((LINE . 2)))",
                       "(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 2 TYPES ((LINE . 1) (LINE . 1)))",
                       "(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 1 TYPES ((LINE . 1) garbage))"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                parse_summary(output)

    def test_inspection_uses_a_new_copy_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, console, folder = root / "source.dwg", root / "console.exe", root / "inspection"
            source.write_bytes(b"synthetic")
            console.touch()
            output = "(SV_INSPECT ACADVER 24.3 INSUNITS 4 COUNT 1 TYPES ((LINE . 1)))\n"
            result = subprocess.CompletedProcess([], 0, output.encode("utf-16-le"), b"")
            with patch("acceptance.inspect_dwg.subprocess.run", return_value=result) as run:
                report = inspect(source, folder, console)
            self.assertEqual(report["model_entities"], 1)
            self.assertEqual(source.read_bytes(), b"synthetic")
            self.assertEqual((folder / "inspection.dwg").read_bytes(), b"synthetic")
            self.assertIn(str((folder / "inspection.dwg").resolve()), run.call_args.args[0])
            with self.assertRaises(FileExistsError):
                inspect(source, folder, console)

    def test_modified_inspection_copy_fails_without_changing_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, console, folder = root / "source.dwg", root / "console.exe", root / "inspection"
            source.write_bytes(b"original")
            console.touch()

            def modify(*args, **kwargs):
                (folder / "inspection.dwg").write_bytes(b"modified")
                return subprocess.CompletedProcess([], 0, b"", b"")

            with patch("acceptance.inspect_dwg.subprocess.run", side_effect=modify):
                with self.assertRaisesRegex(ValueError, "changed"):
                    inspect(source, folder, console)
            self.assertEqual(source.read_bytes(), b"original")
