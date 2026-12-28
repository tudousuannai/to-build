"""Local diagnostic only. Inspect a monochrome CAD plot and registered HATCH pass."""
import argparse
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps


def review(folder, config):
    with Image.open(folder/"plan.png") as src, Image.open(folder/"wall.png") as aux:
        if src.size != aux.size:
            raise ValueError("导出尺寸不一致")
        plot = src.convert("L")
        box = ImageOps.invert(plot).getbbox()
        if not box:
            raise ValueError("空线稿")
        if ImageOps.invert(aux.convert("L")).getbbox() is None:
            raise ValueError("缺少墙体")
        full = np.asarray(aux.convert("L")) < 255
        if np.any(full & (np.asarray(plot) == 255)):
            raise ValueError("填充与线稿错位")
        x,y,r,b = box
        wall = full[y:b,x:r]
        lines = np.asarray(plot.crop(box)).copy()
        lines[wall] = 255
        del full
    h,w = lines.shape
    scale = np.array([w,h])/np.asarray(config["viewport"])
    if abs(scale[0]/scale[1]-1) > .005:
        raise ValueError("标记比例不匹配")
    def paint(name):
        plane = np.zeros((h,w), np.uint8)
        for polygon in config[name]:
            points = np.asarray(polygon).reshape(-1,2)
            if len(points)<3 or not np.isfinite(points).all() or (points<0).any() or (points>config["viewport"]).any():
                raise ValueError("无效标记 "+name)
            cv2.fillPoly(plane, [np.rint(points*scale).astype(np.int32)], 1)
        return plane.astype(bool)
    inside, bath, cabinet, exclude = map(paint, ("inside","bath","cabinet","exclude"))
    if "kitchen" in config:
        bath |= paint("kitchen")
    valid = inside & ~(wall | cabinet | exclude)
    masks = dict(floor=valid & ~bath, bath=valid & bath,
                 cabinet=cabinet & ~wall & ~exclude, wall=wall, exclude=exclude & ~wall)
    out = Path(tempfile.mkdtemp(prefix="review-",dir=folder))
    surface = Image.new("RGB",(w,h),"white")
    for name, mask in masks.items():
        layer = Image.fromarray(mask)
        layer.save(out/(name+".png"))
        if name!="exclude":
            surface.paste(config["swatches"][name],(0,0,w,h),layer)
    proof = ImageChops.multiply(surface,Image.fromarray(lines).convert("RGB"))
    proof.thumbnail((3840,3840),Image.Resampling.LANCZOS)
    ImageOps.expand(proof,80,"white").save(out/"mask-review.png")
    proof.thumbnail((970,970),Image.Resampling.LANCZOS)
    proof.save(out/"small.png")
    report=dict(status="diagnostic",plot_box=box,wall_source="HATCH",
                manual=[k for k in ("inside","bath","kitchen","cabinet","exclude") if k in config],
                pixels={k:int(v.sum()) for k,v in masks.items()})
    (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    return out


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("annotations",type=Path)
    args=parser.parse_args()
    print(review(args.folder,json.loads(args.annotations.read_text(encoding="utf-8-sig"))))
