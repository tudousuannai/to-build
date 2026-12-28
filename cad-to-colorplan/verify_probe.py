"""Integration check exclusively for the synthetic registered.scr drawing."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from colorplan import check, load_png, run


def read_exports(folder):
    planes = {}
    reference = None
    for name in ("lines", "wall", "cabinet", "exclude", "boundary"):
        image = load_png(folder / (name + ".png")).convert("L")
        if folder.name.startswith("hd-"):
            check(image.size == (5120,2880), f"{name} 非 5K 画幅")
        white = image.getpixel((0,0)) == 255
        if reference is None:
            white_background = white
        check(white == white_background, "导出背景不一致")
        pixels = np.asarray(image)
        ink = (pixels < 128 if white else pixels > 200).astype("uint8")
        _, ids, stats, _ = cv2.connectedComponentsWithStats(ink)
        side = image.height * 2 / 110
        marks = [i for i, (x,y,w,h,n) in enumerate(stats)
                 if i and abs(w-h) <= 1 and abs(w-side) <= 2]
        check(len(marks) == 2, f"{name} 定位框异常")
        registration = (ids == marks[0]) | (ids == marks[1])
        del ids
        if reference is None:
            reference = registration
            yy, xx = np.where(reference)
            left, right = int(xx.min()), int(xx.max())
            top, bottom = int(yy.min()), int(yy.max())
            check(abs((right-left)*.625 - (bottom-top)) < 2, "框选比例异常")
        check(np.array_equal(reference, registration), f"{name} 定位框错位")
        ink[registration] = 0
        planes[name] = ink[top:bottom+1,left:right+1].copy()
    for name in ("wall", "cabinet", "exclude"):
        check(not np.any(planes[name] > planes["lines"]), f"{name} 轮廓错位")
    return planes


def prepare(folder, compare=None):
    planes = read_exports(folder)
    changes = {}
    if compare is not None or folder.name.startswith("repeat-"):
        original = read_exports(compare or folder.parent)
        for key, plane in planes.items():
            check(original[key].shape == plane.shape, f"{key} 副本范围变化")
            changes[key] = int(np.count_nonzero(original[key] != plane))
    h, w = planes["lines"].shape
    if folder.name.startswith("hd-"):
        check(w >= 4000, "定位框内原生采样不足")
        check(not any(changes.values()), f"重复出图不一致 {changes}")
    # One synthetic drawing unit represents 100 mm.
    pitch = 16000 / (w-1)
    def point(x,y):
        return [round(x*100/pitch), round((100-y)*100/pitch)]
    seeds = dict(floor=[point(45,40)], bath=[point(120,40)])
    mapping = dict(window=[0,0,16000,10000], size=[w,h], pixel_mm=pitch,
                   origin=[0,10000], axes="right-down")
    root = Path(tempfile.mkdtemp(prefix="verified-", dir=folder))
    layers = {}
    for name, ink in planes.items():
        if name == "lines":
            mask = 1-ink
        else:
            # Fill enclosed outlines except for the occupied room inside the wall ring.
            mask = ink.copy()
            cv2.floodFill(mask, None, (0,0), 2)
            if name == "wall":
                for points in seeds.values():
                    x,y = points[0]
                    check(mask[y,x] != 1, "墙体点位冲突")
                    if not mask[y,x]:
                        cv2.floodFill(mask, None, (x,y), 2)
            mask = (mask != 2).astype("uint8")
        Image.fromarray(mask*255).save(root/(name+".png"))
        layers[name] = dict(file=name+".png", mapping=mapping)
    style = dict(wall="#484848", cabinet="#c08040",
                 shadow=dict(offset=[5,5], opacity=.35, blur=3, color="black"))
    for name, base in (("floor",150),("bath",70)):
        gradient = np.tile(np.linspace(base,base+50,w,dtype="uint8"),(h,1))
        Image.fromarray(gradient).save(root/(name+".png"))
        style[name] = dict(file=name+".png", pixel_mm=pitch)
    job = root/"job.json"
    job.write_text(json.dumps(dict(mapping=mapping, layers=layers, seeds=seeds,
                                   style=style, margin=80, source="CAD_probe.dwg")),encoding="utf8")
    report = run(job, debug=True)
    check(report["status"] == "success", str(report))
    debug = Path(report["debug"])
    with Image.open(debug/"preview.png") as preview:
        for xy,low,high in [((60,60),255,255), ((77,60),150,200), ((22,25),192,192),
                            ((120,40),70,120), ((11,45),72,72), ((1,1),255,255)]:
            value = preview.getpixel(tuple(point(*xy)))[0]
            check(low <= value <= high, f"{xy} 像素异常 {value}")
    with Image.open(debug/"floor.png") as floor, Image.open(debug/"bath.png") as bath:
        check(not np.any(np.asarray(floor) & np.asarray(bath)), "地面重叠")
        for x in range(point(98,68)[0], point(106,68)[0]):
            pixel = (x,point(98,68)[1])
            check(floor.getpixel(pixel) or bath.getpixel(pixel), "门洞白缝")
    report["native_crop"] = [w,h]
    report["changed_pixels"] = changes
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.folder, args.compare)))
