import unittest
import ezdxf
from wall_doors import door_swings, threshold, wall_strip


class Geometry(unittest.TestCase):
    def test_diagonal(self):
        strip=wall_strip([(0,0),(500,500)],[(400,600),(-100,100)])
        self.assertAlmostEqual(strip[2][0],400)
        self.assertIsNone(wall_strip([(0,0),(500,500)],[(0,20),(500,0)]))

    def test_mirror(self):
        doc=ezdxf.new()
        doc.blocks.new("door").add_arc((0,0),750,0,90)
        doc.modelspace().add_blockref("door",(1200,300),dxfattribs={"xscale":-1})
        swing,=door_swings(doc.modelspace())
        jambs=[(1200,300),(450,300)]
        self.assertEqual(threshold(swing,jambs),tuple(jambs))
        self.assertIsNone(threshold(swing,[(0,0),(0,750)]))
