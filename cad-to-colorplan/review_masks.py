"""Local diagnostic only. Inspect a monochrome CAD plot and registered HATCH pass."""
import argparse
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps


def object_mask(path, plot, box, radius):
    """Fill enclosed objects on one explicitly selected CAD export."""
    with Image.open(path, formats=["PNG"]) as src:
        if src.size != plot.size or src.mode not in ("L", "RGB"):
            raise ValueError(f"{path.name} 尺寸或格式不一致")
        ink = np.asarray(src.convert("L")) < 255
    if not ink.any():
        raise ValueError(f"{path.name} 辅助图为空")
    if np.any(ink & (np.asarray(plot) == 255)):
        raise ValueError(f"{path.name} 与原始线稿错位")
    x,y,r,b = box
    # A white frame guarantees an exterior seed even at a tight crop.
    plane = np.pad(ink[y:b,x:r].astype(np.uint8),radius+1)
    if radius:
        plane = cv2.morphologyEx(plane, cv2.MORPH_CLOSE,
                                 np.ones((2*radius+1,)*2,np.uint8))
    cv2.floodFill(plane, None, (0,0), 2, flags=4)
    if not (plane == 0).any():
        raise ValueError(f"{path.name} 未找到闭合区域")
    trim = radius+1
    return plane[trim:-trim,trim:-trim] != 2


def basin_mask(lines, seeds, scale):
    """Fill only enclosed white pixels, rejecting leaks at each local guard box."""
    water = np.zeros(lines.shape, dtype=bool)
    h, w = lines.shape
    for point, bounds in seeds:
        x,y = np.rint(np.asarray(point)*scale).astype(int)
        l,t,r,b = np.rint(np.asarray(bounds)*np.tile(scale,2)).astype(int)
        if not (0 <= l < x < r <= w and 0 <= t < y < b <= h and lines[y,x]==255):
            raise ValueError("池体点位或检查范围无效")
        crop = lines[t:b,l:r].copy()
        cv2.floodFill(crop,None,(int(x-l),int(y-t)),0,flags=4)
        fill = (crop==0) & (lines[t:b,l:r]==255)
        if fill[[0,-1],:].any() or fill[:,[0,-1]].any():
            raise ValueError(f"池体未闭合 {point}")
        water[t:b,l:r] |= fill
    return water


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
    passes = config.get("object_passes", {})
    radius = config.get("object_close_radius", 0)
    if not isinstance(radius, int) or not 0 <= radius <= 4:
        raise ValueError("对象闭合半径需为 0 至 4 像素")
    targets = {"cabinet": cabinet, "exclude": exclude}
    counts = {}
    for kind, filename in passes.items():
        if kind not in targets:
            raise ValueError(f"未知对象类型 {kind}")
        extracted = object_mask(folder/filename, plot, box, radius)
        counts[kind] = int(extracted.sum())
        targets[kind] |= extracted
    partition = paint("partition") & ~wall if "partition" in config else np.zeros_like(wall)
    solid = wall | partition
    if config.get("unpainted"):
        exclude |= paint("unpainted")
    water = basin_mask(lines, config.get("basins", []), scale)
    if (water & solid).any():
        raise ValueError("池体与墙体冲突")
    exclude |= water
    valid = inside & ~(solid | cabinet | exclude)
    masks = dict(floor=valid & ~bath, bath=valid & bath,
                 cabinet=cabinet & ~solid & ~exclude, wall=wall, partition=partition, exclude=exclude & ~solid & ~water)
    if water.any():
        masks["water"] = water
    out = Path(tempfile.mkdtemp(prefix="review-",dir=folder))
    surface = Image.new("RGB",(w,h),"white")
    for name, mask in masks.items():
        layer = Image.fromarray(mask)
        layer.save(out/(name+".png"))
        if name!="exclude" and mask.any():
            surface.paste(config["swatches"][name],(0,0,w,h),layer)
    proof = ImageChops.multiply(surface,Image.fromarray(lines).convert("RGB"))
    proof.thumbnail((3840,3840),Image.Resampling.LANCZOS)
    ImageOps.expand(proof,80,"white").save(out/"mask-review.png")
    proof.thumbnail((970,970),Image.Resampling.LANCZOS)
    proof.save(out/"small.png")
    report=dict(status="diagnostic",plot_box=box,wall_source="HATCH",
                manual=[k for k in ("inside","bath","kitchen","cabinet","exclude","partition","unpainted","basins") if config.get(k)],
                extracted_pixels=counts,
                pixels={k:int(v.sum()) for k,v in masks.items()})
    (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    return out


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("annotations",type=Path)
    args=parser.parse_args()
    print(review(args.folder,json.loads(args.annotations.read_text(encoding="utf-8-sig"))))
