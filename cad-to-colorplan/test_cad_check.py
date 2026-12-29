from pathlib import Path
import tempfile
import unittest
import ezdxf
from cad_check import inspect_dxf,compare,check_file


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src=Path(tmp.name)/"drawing.dxf"
        self.doc=ezdxf.new(units=4)
        model=self.doc.modelspace()
        model.add_text("厨 房")
        self.obj=model.add_circle((5,5),1)
        model.add_hatch().paths.add_polyline_path([(1,1),(2,1),(2,3)],is_closed=True)
        self.profile=dict(window=[0,0,10,10],handles=[self.obj.dxf.handle])
        self.doc.saveas(self.src)

    def test_safe_read_and_kitchen(self):
        original=self.src.read_bytes()
        out=self.src.with_suffix(".json")
        data=check_file(self.src,out,self.profile)
        self.assertEqual(data["rooms"][0]["surface"],"bath")
        self.assertEqual(self.src.read_bytes(),original)
        with self.assertRaises(FileExistsError):
            check_file(self.src,out,self.profile)

    def test_moved(self):
        old=inspect_dxf(self.src)
        self.obj.dxf.center=(25,25)
        self.doc.saveas(self.src)
        new=inspect_dxf(self.src,self.profile)
        self.assertTrue(new["errors"])
        self.assertEqual(compare(old,new)["changed"],self.profile["handles"])

    def test_missing_and_units(self):
        self.doc.units=1
        self.doc.saveas(self.src)
        self.profile["handles"]=["FFFF"]
        self.assertEqual(len(inspect_dxf(self.src,self.profile)["errors"]),2)
