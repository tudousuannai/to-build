"""Render a local material proof from a reviewed set of registered masks."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from colorplan import check, composite, load_png


def proof(review, config):
    report = json.loads((review/"report.json").read_text(encoding="utf8"))
    style = json.loads(config.read_text(encoding="utf-8-sig"))
    box = tuple(report["plot_box"])
    with Image.open(review.parent/"plan.png") as src:
        check(ImageOps.invert(src.convert("L")).getbbox() == box, "审查范围不一致")
        lines = np.array(src.crop(box).convert("L"))
    h,w = lines.shape
    occupied = np.zeros_like(lines, dtype=bool)
    masks = {}
    canvas = Image.new("RGB",(w,h),"white")
    for name in ("wall","partition","water","cabinet","exclude","floor","bath"):
        if name in ("partition","water") and name not in report["pixels"]:
            continue
        with Image.open(review/(name+".png")) as layer:
            check(layer.mode=="1" and layer.size==(w,h), f"{name} 遮罩异常")
            mask=np.asarray(layer)
            check(not (occupied & mask).any(), f"{name} 遮罩重叠")
            check(mask.sum()==report["pixels"][name], f"{name} 面积变化")
            occupied |= mask
            if name in ("floor","bath"):
                if mask.any():
                    texture=load_png(config.parent/style[name]["file"])
                    check(texture.size==(w,h), f"{name} 素材尺寸不一致")
                    canvas.paste(texture,mask=layer)
                    del texture
            else:
                masks[name]=mask
    check(not np.any(lines[masks["wall"]]==255), "墙体与线稿错位")
    lines[masks["wall"]]=255
    pad=max(map(abs,style["shadow"]["offset"]))+int(4*style["shadow"]["blur"])+1
    check(pad < min(w,h), "投影参数超出范围")
    result=composite(ImageOps.expand(canvas,pad,"white"),
                     Image.fromarray(np.pad(lines,pad,constant_values=255)).convert("RGB"),
                     {k:np.pad(v,pad) for k,v in masks.items()}, style)
    result.thumbnail((3840,3840),Image.Resampling.LANCZOS)
    out=Path(tempfile.mkdtemp(prefix="proof-",dir=review))
    final=ImageOps.expand(result,80,"white")
    final.save(out/"proof.jpg",quality=95,subsampling=0)
    final.thumbnail((1100,1100),Image.Resampling.LANCZOS)
    final.save(out/"preview.png")
    (out/"report.json").write_text(json.dumps(dict(status="partial",manual=report["manual"],
        style=style,source_box=box),indent=2,ensure_ascii=False),encoding="utf8")
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("review",type=Path)
    parser.add_argument("config",type=Path)
    args=parser.parse_args()
    print(proof(args.review,args.config))
