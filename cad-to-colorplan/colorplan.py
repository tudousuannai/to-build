"""Offline prototype for registered PNG exports. Coordinates are image x,y."""
import argparse
import json
import os
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageFilter


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def load_png(path):
    with Image.open(path, formats=["PNG"]) as im:
        check(im.mode in ("RGB", "L") and "transparency" not in im.info, f"需不透明 PNG {path}")
        return im.convert("RGB")


def render(job, debug=None):
    root = job.parent
    data = json.loads(job.read_text(encoding="utf-8-sig"))
    style = data["style"]
    mapping = data["mapping"]
    x0, y0, x1, y1 = mapping["window"]
    w, h = mapping["size"]
    check(x1 > x0 and y1 > y0 and mapping["pixel_mm"] > 0 and
          mapping["axes"] == "right-down" and len(mapping["origin"]) == 2, "无效坐标映射")
    masks = {}
    for key in ("lines", "wall", "cabinet", "exclude", "boundary"):
        layer = data["layers"][key]
        check(layer["mapping"] == mapping, f"{key} 坐标不一致")
        im = load_png(root / layer["file"])
        check(im.size == (w, h), f"{key} 尺寸不一致")
        if debug:
            im.save(debug / f"{key}.png")
        if key == "lines":
            lines = im
        else:
            pixels = np.asarray(im)
            check(np.all((pixels == 0).all(2) | (pixels == 255).all(2)), f"{key} 需二值图")
            masks[key] = pixels[:, :, 0] == 255

    wall, cabinet, exclude, boundary = masks.values()
    check(wall.any() and not ((wall & cabinet) | (exclude & (wall | cabinet))).any(),
          "缺少墙体或元素遮罩冲突")
    barrier = wall | boundary
    gap = data.get("close_px", 0)
    check(isinstance(gap, int) and 0 <= gap < min(w, h), "闭合参数无效")
    if gap:
        side = 2 * ((gap + 1) // 2) + 1
        barrier = cv2.morphologyEx(barrier.astype("uint8"), cv2.MORPH_CLOSE,
                                   np.ones((side, side), "uint8")).astype(bool)
    _, labels = cv2.connectedComponents((~barrier).astype("uint8"), connectivity=4)
    outside = set(np.r_[labels[0], labels[-1], labels[:, 0], labels[:, -1], 0])
    owners, warnings = {}, []
    seeds = data["seeds"]
    for kind, points in (("floor", seeds["floor"]), ("bath", seeds["bath"]),
                         ("kitchen", seeds.get("kitchen", []))):
        for x, y in points:
            if not (0 <= x < w and 0 <= y < h) or labels[y,x] in outside or exclude[y,x] or cabinet[y,x]:
                warnings.append(f"{kind} 点位无效或连通外部 ({x},{y})")
                continue
            owners.setdefault(labels[y,x], set()).add("bath" if kind == "kitchen" else kind)
    for region, kinds in owners.items():
        if len(kinds) > 1:
            warnings.append(f"区域 {region} 厨卫与普通地面连通，已跳过")
    # Restore virtual separators to the nearest region without crossing real walls.
    virtual = boundary & ~wall
    if virtual.any():
        _, nearest = cv2.distanceTransformWithLabels(
            barrier.astype("uint8"), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        lookup = np.zeros(int(nearest.max())+1, dtype=labels.dtype)
        lookup[nearest[~barrier]] = labels[~barrier]
        labels[virtual] = lookup[nearest[virtual]]
    canvas = Image.new("RGB", (w,h), "white")
    covered = False
    for kind in ("floor", "bath"):
        mask = np.isin(labels, [i for i,v in owners.items() if v == {kind}]) & ~(exclude | cabinet)
        if debug:
            Image.fromarray(mask).save(debug / f"{kind}.png")
        if not mask.any():
            continue
        covered = True
        asset = style[kind]
        texture = load_png(root / asset["file"])
        scale = asset["pixel_mm"] / mapping["pixel_mm"]
        check(scale > 0 and texture.width*scale >= w and texture.height*scale >= h,
              f"{kind} 连续素材不足")
        texture = texture.resize((w,h), Image.Resampling.LANCZOS, box=(0,0,w/scale,h/scale))
        canvas.paste(texture, mask=Image.fromarray(mask))
    check(covered, "无可用地面 " + " ".join(warnings))
    result = composite(canvas, lines, masks, style)
    if debug:
        result.save(debug / "preview.png")
    return result, warnings, data


def composite(canvas, lines, masks, style):
    """Compose registered surfaces. Callers supply any necessary shadow margins."""
    w,h = canvas.size
    wall, exclude = masks["wall"], masks["exclude"]
    if "partition" in masks:
        wall = wall | masks["partition"]
    shadow = style["shadow"]
    check(0 <= shadow["opacity"] <= 1 and shadow["blur"] >= 0, "阴影参数无效")
    alpha = Image.new("L", (w,h))
    dx, dy = shadow["offset"]
    if shadow.get("continuous", False):
        # Sweep the silhouette along the measured projection direction.
        kernel = np.zeros((abs(dy)+1, abs(dx)+1), np.uint8)
        anchor = (max(dx,0), max(dy,0))
        cv2.line(kernel, anchor, (max(-dx,0), max(-dy,0)), 1)
        projected = cv2.dilate(wall.astype(np.uint8), kernel, anchor=anchor)
        alpha = Image.fromarray(projected*255)
    else:
        alpha.paste(Image.fromarray(wall).convert("L"), (dx,dy))
    alpha = alpha.filter(ImageFilter.GaussianBlur(shadow["blur"])).point(
        lambda p: p * shadow["opacity"])
    alpha.paste(0, (0,0,w,h), Image.fromarray(exclude))
    canvas.paste(style["cabinet"], (0,0,w,h), Image.fromarray(masks["cabinet"]))
    canvas.paste(shadow["color"], (0,0,w,h), alpha)
    canvas.paste(style["wall"], (0,0,w,h), Image.fromarray(masks["wall"]))
    if "partition" in masks and masks["partition"].any():
        canvas.paste(style["partition"], (0,0,w,h), Image.fromarray(masks["partition"]))
    if "water" in masks:
        canvas.paste(style["water"], (0,0,w,h), Image.fromarray(masks["water"]))
    return ImageChops.multiply(canvas, lines)


def run(job, debug=False):
    folder = Path(tempfile.mkdtemp(dir=job.parent, prefix="debug-")) if debug else None
    try:
        im, warnings, data = render(job, folder)
        size, margin, quality = data.get("long_edge",4000), data["margin"], data.get("quality",95)
        check(0 <= margin*2 < size and 1 <= quality <= 100, "输出参数无效")
        ratio = (size - margin*2) / max(im.size)
        dims = tuple(max(1,round(n*ratio)) for n in im.size)
        out = Image.new("RGB", tuple(n+2*margin for n in dims), "white")
        out.paste(im.resize(dims, Image.Resampling.LANCZOS), (margin,margin))
        stem = Path(data["source"]).stem
        check(stem and Path(data["source"]).suffix.lower()==".dwg", "缺少源 DWG 名称")
        dest = job.parent / (stem + "_彩平图.jpg")
        with tempfile.TemporaryDirectory(dir=job.parent) as temp:
            tmp = Path(temp)/"result.jpg"
            out.save(tmp, quality=quality, subsampling=0)
            (os.rename if os.name == "nt" else os.link)(tmp, dest)
        report = dict(status="partial" if warnings else "success", warnings=warnings, output=str(dest))
    except Exception as exc:
        report = dict(status="failed", error=str(exc))
    if folder:
        report["debug"] = str(folder)
        (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    report = run(args.job, args.debug)
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit({"success":0, "partial":2, "failed":1}[report["status"]])
