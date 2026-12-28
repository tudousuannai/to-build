"""Check linear DXF dimension caches against definition points, without editing."""
import argparse
import json
import math
from pathlib import Path

import ezdxf
from ezdxf.math import Vec3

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
