"""Command-line entry point for the offline JSON solver."""

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path

from .dxf import ExportError, export_preview
from .solver import invalid, solve


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite JSON number: {value}")
    if Fraction(value) != Fraction(str(number)):
        raise ValueError(f"JSON number exceeds supported decimal precision: {value}")
    return number


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Solve a local millimetre survey project.")
    parser.add_argument("project", type=Path, help="Path to a UTF-8 JSON project")
    export = parser.add_mutually_exclusive_group()
    export.add_argument("--preview-dxf", type=Path, help="Write a new, unconfirmed DXF preview")
    export.add_argument("--formal-dxf", type=Path, help="Request a confirmed formal DXF")
    args = parser.parse_args()
    try:
        source = json.loads(
            args.project.read_text(encoding="utf-8-sig"),
            parse_float=_finite_float,
            parse_constant=_finite_float,
            object_pairs_hook=_unique_object,
        )
    except (OSError, ValueError) as error:
        result = invalid(str(error), code="unreadable_project")
    else:
        result = solve(source)
    try:
        if args.formal_dxf:
            raise ExportError("Formal DXF requires a confirmed candidate and successful formal validation")
        if args.preview_dxf:
            result["dxf"] = export_preview(result, args.preview_dxf)
    except ExportError as error:
        result["diagnostics"].append({"code": "export_blocked", "message": str(error)})
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["status"] == "candidate" else 2


if __name__ == "__main__":
    raise SystemExit(main())
