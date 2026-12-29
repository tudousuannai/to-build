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

    def test_object_pass(self):
        from PIL import ImageDraw
        from review_masks import object_mask
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"objects.png"
            plane = Image.new("L",(80,40),255)
            plane.save(path)
            with self.assertRaisesRegex(ValueError,"为空"):
                object_mask(path,plane,(0,0,80,40),1)
            draw=ImageDraw.Draw(plane)
            draw.rectangle((0,0,26,25),outline=0)
            draw.rectangle((33,0,65,25),outline=0)
            plane.putpixel((12,0),255)
            plane.save(path)
            mask=object_mask(path,plane,(0,0,80,40),1)
            self.assertTrue(mask[12,12] and mask[12,42])
            self.assertFalse(mask[12,29])
            plane.putpixel((33,5),255)
            with self.assertRaisesRegex(ValueError,"错位"):
                object_mask(path,plane,(0,0,80,40),1)

    def test_partition_shadow_over_cabinet(self):
        import numpy as np
        from colorplan import composite
        masks = {k:np.zeros((6,10),bool) for k in ("wall","partition","exclude","cabinet")}
        masks["wall"][1,1] = True
        masks["partition"][2,1] = True
        masks["cabinet"][1:3,3:6] = True
        style = dict(wall="black",partition="#999999",cabinet="#c8c8c8",
                     shadow=dict(offset=[2,0],continuous=True,opacity=.5,blur=0,color="black"))
        img = Image.new("RGB",(10,6),"white")
        out = composite(img.copy(),img,masks,style)
        self.assertEqual(out.getpixel((1,1)),(0,)*3)
        self.assertEqual(out.getpixel((1,2)),(153,)*3)
        for y in [1,2]:
            self.assertEqual(out.getpixel((3,y)),(100,)*3)
            self.assertEqual(out.getpixel((5,y)),(200,)*3)

    def test_basin_rim_drain_and_leak(self):
        from review_masks import basin_mask
        import numpy as np
        lines = np.full((20,20),255,np.uint8)
        lines[3:17,3:17]=0
        lines[4:16,4:16]=255
        lines[8:12,8:12]=0
        lines[9:11,9:11]=255
        seeds=[([6,6],[1,1,19,19])]
        mask=basin_mask(lines,seeds,np.ones(2))
        self.assertTrue(mask[6,6])
        self.assertFalse(mask[3,4] or mask[10,10] or mask[1,1])
        lines[3,6]=255
        with self.assertRaisesRegex(ValueError,"未闭合"):
            basin_mask(lines,seeds,np.ones(2))
