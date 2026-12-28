import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from survey_solver.quickstart import run
from survey_solver.project_state import load, confirmed_candidate


class QuickStartTests(unittest.TestCase):
    def test_manual_input_requires_review_and_keeps_original(self):
        with TemporaryDirectory() as tmp:
            for answer in ("", "YES"):
                with patch("builtins.input", side_effect=["1", "3000", "2400", "120", "240",
                                                          "80", "173", answer]), patch("builtins.print"):
                    folder = run(Path(tmp))
                self.assertTrue((folder / "preview.dxf").is_file())
                raw = json.loads((folder / "input.json").read_text(encoding="utf8"))
                self.assertEqual(raw["measurements"][-1]["value_mm"], 173)
                self.assertNotIn("sketch", raw)
                self.assertEqual((folder / "delivery").exists(), bool(answer))
                self.assertIsNone(confirmed_candidate(load(folder / "review.json")))
            self.assertTrue((folder / "delivery/drawing.dxf").is_file())
            self.assertIsNotNone(confirmed_candidate(load(folder / "delivery/project.json")))

    def test_missing_width_does_not_borrow_example(self):
        with TemporaryDirectory() as tmp, patch("builtins.input", side_effect=["1", ""]), self.assertRaises(ValueError):
            run(Path(tmp))
    def test_resume_rejects_changed_input(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            with patch("builtins.input", side_effect=["2", ""]):
                folder = run(Path(tmp))
            review = str(folder / "review.json")
            (folder / "input.json").write_text("{}", encoding="utf8")
            with patch("builtins.input", side_effect=["4", review, "YES"]), self.assertRaises(ValueError):
                run(Path(tmp))
            self.assertFalse((folder / "delivery").exists())
