import tempfile
import unittest
from pathlib import Path

from PIL import Image
from review_masks import review


class ReviewTests(unittest.TestCase):
    def test_registered_and_shifted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plane = Image.new("L", (100,80), 255)
            plane.paste(100,(5,5,20,75))
            plane.save(root/"wall.png")
            plane.paste(0,(94,74,95,75))
            plane.save(root/"plan.png")
            data = dict(viewport=[90,70], inside=[[0,0,90,0,90,70,0,70]],
                        cabinet=[], kitchen=[[50,10,60,10,60,30,50,30]], bath=[[20,10,40,10,40,30,20,30]],
                        exclude=[[23,12,26,12,26,15,23,15]],
                        swatches=dict(wall="black",bath="gray",floor="white",cabinet="gray"))
            out = review(root,data)
            with Image.open(out/"bath.png") as bath:
                self.assertFalse(bath.getpixel((24,13)))
                self.assertTrue(bath.getpixel((30,20)))
                self.assertTrue(bath.getpixel((55,20)))
            plane.paste(0,(50,50,51,51))
            plane.save(root/"wall.png")
            with self.assertRaisesRegex(ValueError,"错位"):
                review(root,data)
