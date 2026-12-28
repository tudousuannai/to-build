"""Regression checks for anonymous ASCII DXF comparisons."""
from pathlib import Path
import tempfile
import unittest

from acceptance.compare_dxf import compare


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.first = Path(folder.name) / "first.dxf"
        self.second = self.first.with_name("second.dxf")
        self.data = ("0\nSECTION\n2\nENTITIES\n0\nTEXT\n5\nA\n1\nprivate label\n"
                     "0\nENDSEC\n0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nDIMSTYLE\n5\nB\n"
                     "0\nDIMSTYLE\n105\nC\n340\nD\n0\nENDTAB\n0\nENDSEC\n0\nEOF\n")
        self.first.write_bytes(self.data.encode())

    def test_identical_and_changes_are_anonymous(self):
        self.second.write_bytes(self.first.read_bytes())
        self.assertFalse(compare(self.first, self.second)["differences"])
        changed = self.data.replace("private label", "new text").replace("340\nD", "340\nE")
        self.second.write_bytes(changed.encode())
        report = compare(self.first, self.second)
        self.assertEqual(report["differences"], {
            "ENTITIES/TEXT": {"changed": 1}, "TABLES/DIMSTYLE": {"changed": 1}})
        self.assertNotIn("private", str(report))
        self.assertNotIn("new text", str(report))

    def test_same_count_replacement(self):
        self.second.write_bytes(self.data.replace("5\nA", "5\nF").encode())
        self.assertEqual(compare(self.first, self.second)["differences"]["ENTITIES/TEXT"],
                         {"added": 1, "removed": 1})

    def test_incomplete_duplicate_or_unidentified_input(self):
        for data in ("", self.data[:-6], self.data.replace("105\nC", "105\nA"),
                     self.data.replace("5\nA\n", ""), self.data.replace("0\nENDSEC\n", "")):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                self.second.write_bytes(data.encode())
                compare(self.first, self.second)
