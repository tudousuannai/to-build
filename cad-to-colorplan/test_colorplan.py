import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from colorplan import run


def fixture(root):
    mapping = dict(window=[0,0,100,60], size=[100,60], pixel_mm=1, origin=[0,60], axes="right-down")
    layers = {}
    wall = np.zeros((60,100), np.uint8)
    wall[5:55,5:95] = 255
    wall[8:52,8:92] = 0
    wall[8:38,60:63] = 255
    boundary = np.zeros_like(wall)
    boundary[38:52,61] = 255
    cabinet = np.zeros_like(wall)
    cabinet[10:30,10:20] = 255
    exclude = np.zeros_like(wall)
    exclude[30:40,25:35] = exclude[30:40,40:50] = 255
    lines = np.full_like(wall,255)
    lines[20,10:20] = 0
    for key, arr in dict(wall=wall, cabinet=cabinet, exclude=exclude,
                         boundary=boundary, lines=lines).items():
        Image.fromarray(arr).save(root/(key+".png"))
        layers[key] = dict(file=key+".png", mapping=mapping.copy())
    style = dict(wall="#484848", cabinet="#c08040",
                 shadow=dict(offset=[3,3], opacity=0.5, blur=0, color="black"))
    for key, n in (("floor",100),("bath",10)):
        Image.fromarray(np.tile(np.arange(100,dtype=np.uint8)+n,(60,1))).save(root/(key+".png"))
        style[key] = dict(file=key+".png", pixel_mm=1)
    return dict(mapping=mapping, layers=layers, style=style, source="模拟.dwg", margin=20,
                seeds=dict(floor=[[32,22]], bath=[[70,22]]))


class Pipeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = fixture(self.root)

    def execute(self, debug=False):
        job = self.root/"job.json"
        job.write_text(json.dumps(self.data),encoding="utf8")
        return run(job,debug)

    def test_output(self):
        r = self.execute(True)
        self.assertEqual(r["status"], "success", r)
        with Image.open(r["output"]) as im:
            self.assertEqual(im.size,(4000,2416))
            im.verify()
        with Image.open(Path(r["debug"])/"preview.png") as im:
            for xy, expected in [((37,35),137), ((30,35),255), ((70,45),80),
                                 ((58,45),158), ((15,20),0), ((15,15),192),
                                 ((6,6),72), ((96,30),127), ((0,0),255)]:
                self.assertEqual(im.getpixel(xy)[0], expected, xy)
        before = Path(r["output"]).read_bytes()
        self.assertEqual(self.execute()["status"],"failed")
        self.assertEqual(before,Path(r["output"]).read_bytes())

    def test_kitchen_uses_bath_texture(self):
        path = self.root/"boundary.png"
        with Image.open(path) as im:
            pixels = np.array(im)
        pixels[30,62:92] = 255
        Image.fromarray(pixels).save(path)
        self.data["seeds"]["kitchen"] = [[70,45]]
        r = self.execute(True)
        self.assertEqual(r["status"], "success", r)
        with Image.open(Path(r["debug"])/"preview.png") as im:
            self.assertEqual(im.getpixel((70,45)), (80,80,80))
            self.assertEqual(im.getpixel((70,22)), (80,80,80))
            self.assertEqual(im.getpixel((40,22)), (140,140,140))

    def test_open_kitchen_requires_boundary(self):
        self.data["seeds"]["kitchen"] = [[40,22]]
        r = self.execute()
        self.assertEqual(r["status"], "partial")
        self.assertIn("厨卫", r["warnings"][0])

    def test_swept_shadow(self):
        self.data["style"]["shadow"].update(continuous=True,offset=[15,0])
        r = self.execute(True)
        self.assertEqual(r["status"], "success", r)
        with Image.open(Path(r["debug"])/"preview.png") as im:
            self.assertEqual(im.getpixel((96,30)), (127,127,127))
            self.assertEqual(im.getpixel((35,35)), (135,135,135))
            self.assertEqual(im.getpixel((40,35)), (255,255,255))
            self.assertEqual(im.getpixel((15,20)), (0,0,0))

    def test_alignment(self):
        self.data["layers"]["wall"]["mapping"]["origin"] = [1,60]
        self.assertIn("坐标",self.execute()["error"])
        self.assertFalse(list(self.root.glob("*.jpg")))

    def test_conflict(self):
        self.data["seeds"]["bath"] = [[33,22]]
        self.assertEqual(self.execute()["status"],"failed")

    def test_leak(self):
        self.data["seeds"]["bath"] = [[1,1]]
        self.assertEqual(self.execute()["status"],"partial")

    def test_virtual_separator(self):
        r = self.execute(True)
        with Image.open(Path(r["debug"])/"preview.png") as im:
            self.assertIn(im.getpixel((61,45))[0], (71,161))

    def test_gap_repair_keeps_lines(self):
        path = self.root/"wall.png"
        with Image.open(path) as wall:
            pixels = np.array(wall)
        pixels[5:8,40] = 0
        Image.fromarray(pixels).save(path)
        self.data["close_px"] = 2
        r = self.execute(True)
        self.assertEqual(r["status"], "success", r)
        with Image.open(Path(r["debug"])/"lines.png") as im:
            self.assertEqual(im.getpixel((40,6)),(255,255,255))

    def test_short_texture(self):
        self.data["style"]["floor"]["pixel_mm"] = .5
        self.assertIn("素材不足",self.execute()["error"])


if __name__ == "__main__":
    unittest.main()
