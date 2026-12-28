import unittest

import ezdxf

from survey_solver.dimension_audit import audit


class DimensionAuditTests(unittest.TestCase):
    def setUp(self):
        self.doc = ezdxf.new("R2018", units=4)

    def dimension(self, kind, cache, text="<>", space=None):
        entity = (space if space is not None else self.doc.modelspace()).new_entity(
            "DIMENSION", dxfattribs={"dimtype": kind | 32, "defpoint2": (0, 0),
                                     "defpoint3": (3, 4), "angle": 90, "text": text})
        if cache is not None:
            entity.dxf.actual_measurement = cache
        return entity

    def test_projection_and_alignment_in_all_spaces(self):
        self.dimension(0, 4)
        self.dimension(1, 5, space=self.doc.blocks.new("fixture"))
        self.dimension(1, 5, "", self.doc.layout())
        result = audit(self.doc)
        self.assertTrue(result["passed"])
        self.assertEqual(result["checked"], 3)

    def test_overrides_and_cache_mismatch(self):
        self.dimension(1, 5.000001, "private")
        self.dimension(1, 5, " ")
        self.dimension(1, 5, "<> mm")
        result = audit(self.doc)
        self.assertFalse(result["passed"])
        self.assertEqual(result["mismatches"], 1)
        self.assertEqual(result["nondefault_text"], 3)
        self.assertNotIn("private", str(result))

    def test_incomplete_or_unsupported_dimensions(self):
        self.assertFalse(audit(self.doc)["passed"])
        for value in (None, -1, float("nan")):
            self.dimension(1, value)
        self.dimension(2, 5)
        self.dimension(1, 5).dxf.discard("defpoint2")
        result = audit(self.doc)
        self.assertEqual(result["unchecked"], 5)
        self.assertFalse(result["passed"])

    def test_units_required(self):
        self.doc.units = 1
        with self.assertRaises(ValueError):
            audit(self.doc)

    def test_rotated_dimension_with_implicit_zero_type(self):
        self.dimension(0, 4).dxf.discard("dimtype")
        self.assertTrue(audit(self.doc)["passed"])

    def test_style_factor_and_local_override(self):
        entity = self.dimension(1, 5)
        self.doc.dimstyles.get("Standard").dxf.dimlfac = 2
        self.assertEqual(audit(self.doc)["scale_review"]["nonunit_factors"], 1)
        override = entity.override()
        override["dimlfac"] = 1
        override.commit()
        self.assertEqual(audit(self.doc)["scale_review"]["nonunit_factors"], 0)

    def test_nested_transform_and_repeated_instances(self):
        inner = self.doc.blocks.new("inner")
        outer = self.doc.blocks.new("outer")
        self.dimension(1, 5, space=inner)
        outer.add_blockref("inner", (0, 0), dxfattribs={"xscale": 2, "yscale": 2})
        model = self.doc.modelspace()
        model.add_blockref("outer", (0, 0), dxfattribs={"xscale": -0.5, "yscale": 0.5,
                                                       "rotation": 30})
        model.add_blockref("outer", (1, 0), dxfattribs={"row_count": 2, "row_spacing": 1})
        result = audit(self.doc)["scale_review"]
        self.assertEqual(result["instances"], 3)
        self.assertEqual(result["scaled_instances"], 2)

    def test_cycle_and_unresolved_reference(self):
        inner = self.doc.blocks.new("loop")
        inner.add_blockref("loop", (0, 0))
        self.doc.modelspace().add_blockref("loop", (0, 0))
        self.doc.modelspace().add_blockref("missing", (0, 0))
        self.assertEqual(audit(self.doc)["scale_review"]["unresolved_inserts"], 2)

    def test_precision_boundary(self):
        self.dimension(1, 5 + 5e-9)
        self.dimension(1, 5 + 2e-8)
        self.assertEqual(audit(self.doc)["mismatches"], 1)
