"""Read a model-space DXF snapshot for reviewable T12 topology analysis."""

import argparse
import json
from pathlib import Path

import ezdxf

from .cad_topology import analyze_sketch


def analyze_dxf(path: Path, *, wall_layers: list[str], opening_layer: str, tolerance_mm: float) -> dict:
    drawing = ezdxf.readfile(path)
    if drawing.units != 4:
        raise ValueError("The drawing must declare millimetres in INSUNITS")
    selected_layers = {name.casefold() for name in [*wall_layers, opening_layer]}
    records, excluded = [], []
    for entity in drawing.modelspace():
        layer = entity.dxf.layer
        if layer.casefold() not in selected_layers:
            continue
        handle, kind = entity.dxf.handle, entity.dxftype()
        closed, bulges, vertices = False, [], []
        if kind == "LINE":
            vertices = [entity.dxf.start, entity.dxf.end]
        elif kind == "LWPOLYLINE":
            closed = entity.closed
            vertices = list(entity.vertices_in_wcs())
            bulges = [float(point[0]) for point in entity.get_points("b")]
        elif kind == "POLYLINE" and entity.is_2d_polyline:
            closed = entity.is_closed
            vertices = list(entity.points_in_wcs())
            bulges = [vertex.dxf.get("bulge", 0) for vertex in entity.vertices]
        if any(vertex.z != 0 for vertex in vertices):
            excluded.append({"code": "nonplanar_entity", "handle": handle})
            continue
        records.append({"handle": handle, "kind": kind, "layer": layer, "closed": closed,
                        "bulges": bulges, "vertices": [[point.x, point.y] for point in vertices]})
    report = analyze_sketch(records, units="mm", repair_tolerance_mm=tolerance_mm,
                            opening_layer=opening_layer)
    report["diagnostics"].extend(excluded)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drawing", type=Path)
    parser.add_argument("--wall-layer", action="append", required=True)
    parser.add_argument("--opening-layer", required=True)
    parser.add_argument("--tolerance-mm", type=float, required=True)
    args = parser.parse_args()
    try:
        report = analyze_dxf(args.drawing, wall_layers=args.wall_layer,
                             opening_layer=args.opening_layer, tolerance_mm=args.tolerance_mm)
    except (OSError, ValueError, ezdxf.DXFError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
