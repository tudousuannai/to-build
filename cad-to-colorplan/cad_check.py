"""Local model-space inventory and ColorPlan profile checks. Read-only."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import ezdxf
from ezdxf import bbox
from wall_doors import door_swings


def inspect_dxf(source, profile=None):
    doc = ezdxf.readfile(source)
    model = doc.modelspace()
    counts = defaultdict(Counter)
    objects, rooms, errors, warnings = {}, [], [], []
    if not len(model):
        errors.append("模型空间为空")
    if doc.units != 4:
        errors.append("项目要求毫米单位，请核对 INSUNITS")
    for block in doc.blocks:
        if block.block.is_xref:
            warnings.append("外部参照需另行核对 " + block.name)
    cache = bbox.Cache()
    for entity in model:
        kind, layer = entity.dxftype(), entity.dxf.layer
        counts[layer][kind] += 1
        if kind in ("TEXT", "MTEXT"):
            label = "".join(entity.plain_text().split())
            if label in ("厨房","厨房间","主卫","次卫","卫生间","客厅","餐厅","主卧","卧室","儿童房","阳台","衣帽间"):
                rooms.append(dict(label=label, xy=list(entity.dxf.insert)[:2],
                                  surface="bath" if label in ("厨房","厨房间","主卫","次卫","卫生间") else "floor"))
        if kind not in ("INSERT","CIRCLE","HATCH"):
            continue
        item = dict(kind=kind, layer=layer)
        if kind == "INSERT":
            item["name"] = entity.dxf.name
        if kind == "HATCH":
            item["pattern"] = entity.dxf.pattern_name
        box = bbox.extents([entity], fast=True, cache=cache)
        if box.has_data:
            item["bounds"] = [round(v,3) for p in (box.extmin,box.extmax) for v in (p.x,p.y)]
        else:
            warnings.append("无法确定范围 "+entity.dxf.handle)
        objects[entity.dxf.handle] = item
    if profile is not None:
        x,y,r,t = profile["window"]
        if not (x<r and y<t and profile["handles"]):
            errors.append("选区或家具清单无效")
        for key in profile["handles"]:
            item = objects.get(key.upper(), {})
            if item.get("kind") not in ("INSERT","CIRCLE") or "bounds" not in item:
                errors.append("家具句柄无效 "+key)
                continue
            a,b,c,d = item["bounds"]
            if c<x or d<y or a>r or b>t:
                errors.append("家具在选区外 "+key)
        fills = []
        for obj in objects.values():
            if obj["kind"] == "HATCH" and "bounds" in obj:
                a,b,c,d = obj["bounds"]
                if not (c<x or d<y or a>r or b>t):
                    fills.append(obj["pattern"])
        if not fills or any(p!="SOLID" for p in fills):
            errors.append("选区缺少实体填充或混有图案填充，需复核墙体")
    return dict(units=doc.units, entities=len(model), layers=dict(counts), objects=objects,
                rooms=rooms, swing_candidates=list(door_swings(model)) if doc.units == 4 else [], errors=errors, warnings=warnings)


def compare(old, new):
    a,b = old["objects"],new["objects"]
    return dict(added=sorted(b.keys()-a.keys()), removed=sorted(a.keys()-b.keys()),
                changed=sorted(k for k in a.keys() & b.keys() if a[k]!=b[k]),
                entity_delta=new["entities"]-old["entities"])


def check_file(source, out, profile=None, baseline=None):
    data=inspect_dxf(source,profile)
    if baseline:
        data["comparison"]=compare(inspect_dxf(baseline),data)
    with out.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
    if data["errors"]:
        raise ValueError(" / ".join(data["errors"]))
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--profile",type=Path)
    parser.add_argument("--baseline",type=Path)
    args=parser.parse_args()
    profile=json.loads(args.profile.read_text(encoding="utf-8-sig")) if args.profile else None
    result=check_file(args.source,args.out,profile,args.baseline)
    print(result["entities"],len(result["layers"]),len(result["rooms"]),result["warnings"][:5])
