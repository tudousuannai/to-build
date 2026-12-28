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

    def test_ordered_sections_cover_metadata_and_repeated_binary_tags(self):
        for section, body, altered in (
            ("HEADER", "9\n$INSUNITS\n70\n4\n", "9\n$INSUNITS\n70\n1\n"),
            ("CLASSES", "0\nCLASS\n1\nsecret\n", "0\nCLASS\n1\nother\n"),
            ("ACDSDATA", "70\n1\n0\nACDSRECORD\n310\nAA\n310\nBB\n",
             "70\n1\n0\nACDSRECORD\n310\nCC\n310\nBB\n"),
            ("ACDSDATA", "70\n1\n", "70\n2\n"),
        ):
            with self.subTest(section=section):
                prefix = f"0\nSECTION\n2\n{section}\n"
                suffix = "0\nENDSEC\n" + self.data
                self.first.write_bytes((prefix + body + suffix).encode())
                self.second.write_bytes((prefix + altered + suffix).encode())
                report = compare(self.first, self.second)
                self.assertEqual(report["differences"], {section + "/SECTION": {"changed": 1}})
                self.assertFalse(report["excluded_sections"]["before"])
                self.assertNotIn("secret", str(report))
                self.assertEqual(report["before"], 3)

    def test_empty_section_presence_and_unknown_section(self):
        extra = "0\nSECTION\n2\nCLASSES\n0\nENDSEC\n0\nSECTION\n2\nUNKNOWN\n0\nENDSEC\n"
        self.second.write_bytes((extra + self.data).encode())
        report = compare(self.first, self.second)
        self.assertEqual(report["differences"], {"CLASSES/SECTION": {"added": 1}})
        self.assertEqual(report["excluded_sections"]["after"], ["UNKNOWN"])

    def test_extra_tags_on_section_or_file_terminator_are_invalid(self):
        for marker in ("ENDSEC", "EOF"):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                self.second.write_bytes(self.data.replace(marker, marker + "\n310\nAA").encode())
                compare(self.first, self.second)
