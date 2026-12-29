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

    def test_correct_approved_job_and_resume_in_new_folder(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            with patch("builtins.input", side_effect=["2", "YES"]):
                old = run(Path(tmp))
            path = old / "delivery/project.json"
            original = load(path)
            before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
            with patch("builtins.input", side_effect=["5", str(path), "M2", "1700", ""]):
                new = run(Path(tmp))
            self.assertNotEqual(old, new)
            review = new / "review.json"
            state = load(review)
            self.assertIsNone(confirmed_candidate(state))
            self.assertFalse((new / "delivery").exists())
            self.assertEqual(state["history"][:original["version"]], original["history"])
            self.assertIn(original["confirmation"], state["candidates"])
            with patch("builtins.input", side_effect=["4", str(review), "YES"]):
                run(Path(tmp))
            result = confirmed_candidate(load(new / "delivery/project.json"))
            self.assertEqual(next(m["value_mm"] for m in result["measurements"] if m["id"] == "M2"), 1700)
            for file, data in before.items():
                self.assertEqual(file.read_bytes(), data)

    def test_input_never_silently_rounds(self):
        from survey_solver.quickstart import measurement
        self.assertEqual(measurement("9007199254740993"), 9007199254740993)
        self.assertEqual(measurement("120.25"), 120.25)
        for text in ("12.0000000000000001", "NaN", "Infinity", "0", "-1", ""):
            with self.assertRaises(ValueError):
                measurement(text)

    def test_manual_step_input_uses_field_values_and_confirmed_opening(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            values = ["4200", "1600", "140", "180", "4520", "125", "200", "3100", "150", "350", "980"]
            with patch("builtins.input", side_effect=["6", *values, "YES"]):
                folder = run(Path(tmp))
            raw = json.loads((folder / "input.json").read_text(encoding="utf8"))
            self.assertEqual([r["value_mm"] for r in raw["measurements"]], list(map(int, values)))
            self.assertEqual(raw["measurements"][1]["confidence"], "locked")
            result = confirmed_candidate(load(folder / "delivery/project.json"))
            points = result["points"]
            self.assertEqual(points["P1"], [0, 0])
            self.assertEqual(points["P2"], [1600, 0])
            self.assertEqual(points["P21"], [1950, -200])
            self.assertEqual(points["P22"], [2930, -200])
            self.assertEqual(points["P23"], [2930, 0])
            self.assertEqual(points["P24"], [1950, 0])

    def test_step_without_span_never_invents_reading_and_blocks_overrun(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            for width in ("900", "1900"):
                inputs = ["6", "3000", "1500", "120", "120", "", "120", "173",
                          "2400", "120", "250", width]
                with patch("builtins.input", side_effect=inputs + [""]):
                    folder = run(Path(tmp))
                raw = json.loads((folder / "input.json").read_text(encoding="utf8"))
                self.assertNotIn("M5", [r["id"] for r in raw["measurements"]])
                state = load(folder / "review.json")
                result = state["candidates"][state["current_candidate"]]["result"]
                self.assertEqual(result["status"], "candidate" if width == "900" else "invalid_geometry")
                self.assertFalse((folder / "delivery").exists())

    def test_two_room_shared_wall_and_optional_span(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            values = ["3100", "140", "2800", "150", "180", "3500", "200", "220"]
            for span in ("", "6040"):
                with patch("builtins.input", side_effect=["7", *values, span, "YES"]):
                    folder = run(Path(tmp))
                state = load(folder / "delivery/project.json")
                result = confirmed_candidate(state)
                self.assertEqual(len(result["rooms"]), 2)
                self.assertEqual(len(result["walls"]), 5)
                self.assertEqual(result["points"]["P2"], [3100, 0])
                self.assertEqual(result["points"]["P8"], [3240, 3500])
                self.assertEqual(result["points"]["P4"], [6040, 0])
                self.assertEqual(len(result["measurements"]), 9 if span else 8)
                self.assertEqual(result["walls"]["W5"]["thickness_mm"], 140)

    def test_three_rooms_locked_spans_and_invalid_split(self):
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            for width in ("5300", "3000"):
                values = ["3100", "140", width, "130", "180", "2100", "150", "4500", "160", "120"]
                with patch("builtins.input", side_effect=["8", *values, "YES"]):
                    folder = run(Path(tmp))
                if width == "3000":
                    self.assertFalse((folder / "delivery").exists())
                    continue
                result = confirmed_candidate(load(folder / "delivery/project.json"))
                self.assertEqual(len(result["rooms"]), 3)
                self.assertEqual(result["points"]["P14"], [3240, 2250])
                self.assertEqual(result["points"]["P7"], [5300, 4500])
                for row in result["measurements"]:
                    if row["id"] in ("M3", "M8"):
                        self.assertEqual(row["confidence"], "locked")
