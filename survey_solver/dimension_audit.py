"""Check linear DXF dimension caches against definition points, without editing."""
import argparse
import json
import math
from pathlib import Path

import ezdxf
from ezdxf.math import Matrix44, Vec3

from .dxf import PRECISION_MM


def _error_mm(entity):
    data = entity.dxf
    cached = data.get("actual_measurement")
    if cached is None or cached < 0 or not math.isfinite(cached):
        return None
    if not all(data.hasattr(name) for name in ("defpoint2", "defpoint3")):
        return None
    delta = data.defpoint3 - data.defpoint2
    # AutoCAD may omit code 70 for rotated dimensions with default type 0.
    if entity.dimtype == 1:
        length = delta.magnitude
    elif entity.dimtype == 0 and math.isfinite(data.angle):
        axis = entity.ocs().to_wcs(Vec3.from_deg_angle(data.angle))
        length = abs(delta.dot(axis))
    else:
        return None
    return abs(length - cached) if math.isfinite(length) else None


def _plane_scaled(entity, transform):
    # Test both in-plane axes and shear after composing all insertions.
    ocs = entity.ocs()
    x = transform.transform_direction(ocs.to_wcs(Vec3(1, 0, 0)))
    y = transform.transform_direction(ocs.to_wcs(Vec3(0, 1, 0)))
    return not (math.isclose(x.magnitude, 1, rel_tol=1e-12)
                and math.isclose(y.magnitude, 1, rel_tol=1e-12)
                and abs(x.dot(y)) <= 1e-12)


def _scale_review(doc):
    instances = scaled = factors = unresolved = 0
    pending = [(layout, Matrix44(), frozenset(), 1) for layout in doc.layouts]
    while pending:
        layout, transform, ancestors, count = pending.pop()
        for entity in layout:
            if entity.dxftype() == "DIMENSION":
                instances += count
                if entity.override().get("dimlfac", 1) != 1:
                    factors += count
                if _plane_scaled(entity, transform):
                    scaled += count
            elif entity.dxftype() == "INSERT":
                block = entity.block()
                copies = count * entity.mcount
                if block is None or block.layout_key in ancestors or block.block.is_xref:
                    unresolved += copies
                    continue
                # Array offsets are translations and do not affect scale.
                pending.append((block, entity.matrix44() @ transform,
                                ancestors | {block.layout_key}, copies))
    return {"requires_review": not instances or bool(scaled or factors or unresolved),
            "instances": instances, "scaled_instances": scaled,
            "nonunit_factors": factors, "unresolved_inserts": unresolved}


def audit(doc):
    if doc.units != ezdxf.units.MM:
        raise ValueError("Expected millimetres")
    checked = unchecked = mismatches = nondefault = 0
    maximum = None
    for entity in doc.entitydb.values():
        if entity.dxftype() != "DIMENSION":
            continue
        if entity.dxf.get("text", "") not in ("", "<>"):
            nondefault += 1
        error = _error_mm(entity)
        if error is None:
            unchecked += 1
            continue
        checked += 1
        maximum = error if maximum is None else max(error, maximum)
        if error > float(PRECISION_MM):
            mismatches += 1
    return {
        "scale_review": _scale_review(doc),
        "checked": checked, "unchecked": unchecked, "mismatches": mismatches,
        "nondefault_text": nondefault, "max_error_mm": maximum,
        "passed": checked > 0 and not (unchecked or mismatches or nondefault),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drawing", type=Path)
    args = parser.parse_args()
    try:
        report = audit(ezdxf.readfile(args.drawing))
    except (OSError, ValueError, ezdxf.DXFError) as error:
        parser.exit(2, f"Cannot audit DXF ({type(error).__name__}). Check format and units.\n")
    print(json.dumps(report, allow_nan=False))
    return int(not report["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
