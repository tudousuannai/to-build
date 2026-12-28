import io
import unittest

import ezdxf

from survey_solver.viewport_audit import compare


def clone(doc):
    stream = io.StringIO()
    doc.write(stream)
    stream.seek(0)
    return ezdxf.read(stream)


class ViewportAuditTests(unittest.TestCase):
    def setUp(self):
        self.before = ezdxf.new('R2018', units=4)
        self.view = self.before.layout().add_viewport(
            center=(100, 100), size=(80, 60), view_center_point=(0, 0), view_height=600)
        self.after = clone(self.before)

    def test_equal_and_changed_view(self):
        self.assertFalse(compare(self.before, self.after)['layouts'][0]['viewports_changed'])
        self.after.entitydb[self.view.dxf.handle].dxf.view_height += 1
        changed = compare(self.before, self.after)['layouts'][0]['viewports_changed']
        self.assertEqual(changed[self.view.dxf.handle], ['view_height'])

    def test_page_change_and_missing_view(self):
        layout = self.after.layout()
        layout.dxf_layout.dxf.paper_width = 123
        layout.delete_entity(self.after.entitydb[self.view.dxf.handle])
        row = compare(self.before, self.after)['layouts'][0]
        self.assertIn('paper_width', row['page_fields_changed'])
        self.assertIn(self.view.dxf.handle, row['viewports_removed'])

    def test_numeric_tolerance_and_units(self):
        view = self.after.entitydb[self.view.dxf.handle]
        view.dxf.view_height += 1e-9
        self.assertFalse(compare(self.before, self.after)['layouts'][0]['viewports_changed'])
        self.after.units = 1
        with self.assertRaises(ValueError):
            compare(self.before, self.after)
