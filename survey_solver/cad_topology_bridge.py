"""Analyze an immutable selection capture produced by the CAD desktop."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from .__main__ import _finite_float, _unique_object
from .cad_bridge import _publish
from .cad_topology import analyze_sketch
from .cad_topology_confirmation import confirmed_layout
from .model import Project


def _number(token: str) -> float:
    value = float(token)
    if not isfinite(value):
        raise ValueError("Non-finite topology coordinate or option")
    return value


def read_selection(path: Path) -> dict:
    return _read_selection(path.read_text(encoding="utf-8-sig").splitlines())


def _read_selection(rows: list[str]) -> dict:
    if not rows:
        raise ValueError("Selection capture is empty")
    header = rows[0].split("\t")
    if len(header) != 4 or header[0] != "OPTIONS":
        raise ValueError("Expected topology selection options")
    _, units, tolerance, opening_layer = header
    entities, excluded = [], []
    current = None
    elevated = False
    handles = set()

    def finish():
        if current is not None:
            if elevated:
                excluded.append({"code": "nonplanar_entity", "handle": current["handle"]})
            else:
                entities.append(current)

    for line in rows[1:]:
        fields = line.split("\t")
        if len(fields) == 5 and fields[0] == "ENTITY" and fields[4] in ("0", "1"):
            finish()
            _, handle, kind, layer, closed = fields
            if not handle or ":" in handle or handle.casefold() in handles:
                raise ValueError("Selection requires nonempty unique CAD handles")
            handles.add(handle.casefold())
            current = {"handle": handle, "kind": kind, "layer": layer, "closed": closed == "1",
                       "vertices": [], "bulges": []}
            elevated = False
        elif len(fields) == 5 and fields[0] == "VERTEX" and current is not None:
            x, y, z, bulge = map(_number, fields[1:])
            current["vertices"].append([x, y])
            current["bulges"].append(bulge)
            elevated = elevated or z != 0
        else:
            raise ValueError("Malformed topology selection row")
    finish()
    if not entities and not excluded:
        raise ValueError("No model-space entities in the selection")
    report = analyze_sketch(entities, units=units, repair_tolerance_mm=_number(tolerance),
                            opening_layer=opening_layer)
    report["diagnostics"].extend(excluded)
    return report


def capture_identity(path: Path) -> str:
    """Identify observed geometry before virtual repairs, independent of selection order."""
    rows = path.read_text(encoding="utf-8-sig").splitlines()
    _read_selection(rows)
    return _capture_identity(rows)


def _capture_identity(rows: list[str]) -> str:
    header, *rows = rows
    entities = []
    for row in rows:
        if row.startswith("ENTITY\t"):
            entities.append([])
        entities[-1].append(row)
    canonical = "\n".join([header, *("\n".join(entity) for entity in sorted(entities))])
    return sha256(canonical.encode("utf-8")).hexdigest()


def confirmed_rectangle(report: dict, inner_index: int, outer_index: int, measurements: list) -> dict:
    """Use explicitly chosen review boundaries as a rectangle solver input."""
    candidates = report["boundary_candidates"]
    if (inner_index == outer_index or
            any(index < 1 or index > len(candidates) for index in (inner_index, outer_index))):
        raise ValueError("Choose two distinct boundary numbers from the review report")
    if not isinstance(measurements, list):
        raise ValueError("Measurements must be a list of field observations")

    def corners(candidate):
        outline = [tuple(point) for point in candidate["outline"]]
        low_x, high_x = min(x for x, _ in outline), max(x for x, _ in outline)
        low_y, high_y = min(y for _, y in outline), max(y for _, y in outline)
        ordered = [(low_x, low_y), (high_x, low_y), (high_x, high_y), (low_x, high_y)]
        if len(outline) != 4 or len(set(ordered)) != 4 or set(outline) != set(ordered):
            raise ValueError("Confirmed boundary is not a closed four-corner rectangle")
        return ordered

    inner, outer = (candidates[index - 1] for index in (inner_index, outer_index))
    inner_points, outer_points = corners(inner), corners(outer)
    if not all(outer_points[0][axis] < inner_points[0][axis] < inner_points[2][axis] <
               outer_points[2][axis] for axis in range(2)):
        raise ValueError("The chosen outer boundary must strictly enclose the inner boundary")
    identifiers = [f"P{index}" for index in range(1, 9)]
    project = {
        "units": "mm",
        "datum": {"point": "P1", "x": inner_points[0][0], "y": inner_points[0][1]},
        "rectangle": {"inner": identifiers[:4], "outer": identifiers[4:],
                      "walls": ["W1", "W2", "W3", "W4"]},
        "sketch": dict(zip(identifiers, inner_points + outer_points)),
        "measurements": measurements,
        "cad_topology": {"confirmed_boundary_numbers": [inner_index, outer_index],
                         "inner_segments": inner["segments"], "outer_segments": outer["segments"]},
    }
    Project.parse(project)
    return project


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    confirmation = parser.add_mutually_exclusive_group()
    confirmation.add_argument("--confirm-rectangle", type=int, nargs=2, metavar=("INNER", "OUTER"))
    confirmation.add_argument("--confirm-layout", type=Path, metavar="PLAN_JSON")
    parser.add_argument("--measurements", type=Path, help="JSON list or existing project measurements")
    args = parser.parse_args()
    result_path = args.job / "topology-response.json"
    summary_path = args.job / "topology-summary.tsv"
    if args.confirm_rectangle or args.confirm_layout:
        try:
            if args.measurements is None:
                raise ValueError("Explicit topology confirmation requires a measurements file")
            recorded = json.loads(result_path.read_text(encoding="utf-8"))
            selection = (args.job / "topology.tsv").read_text(encoding="utf-8-sig").splitlines()
            report = _read_selection(selection)
            if recorded != {"status": "review", "report": report}:
                raise ValueError("Selection no longer matches the recorded topology review")
            readings = json.loads(args.measurements.read_text(encoding="utf-8-sig"),
                                  parse_float=_finite_float, parse_constant=_finite_float,
                                  object_pairs_hook=_unique_object)
            if isinstance(readings, dict):
                readings = readings.get("measurements")
            if args.confirm_layout:
                plan = json.loads(args.confirm_layout.read_text(encoding="utf-8-sig"),
                                  parse_float=_finite_float, parse_constant=_finite_float,
                                  object_pairs_hook=_unique_object)
                project = confirmed_layout(report, plan, readings)
            else:
                project = confirmed_rectangle(report, *args.confirm_rectangle, readings)
            project["cad_topology"]["source_capture_sha256"] = _capture_identity(selection)
            if args.confirm_layout:
                project["cad_topology"]["source_capture"] = "\n".join(selection)
            _publish(args.job / "project.json", json.dumps(project, allow_nan=False) + "\n", "utf-8")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        return 0
    if args.measurements:
        parser.error("--measurements requires a topology confirmation option")
    if result_path.exists() or summary_path.exists():
        parser.error("Topology job already has output files")
    try:
        report = read_selection(args.job / "topology.tsv")
        result = {"status": "review", "report": report}
        counts = [len(report[key]) for key in
                  ("segments", "boundary_candidates", "opening_candidates", "suggestions", "diagnostics")]
        summary = "REVIEW\t" + "\t".join(map(str, counts)) + "\n"
    except (OSError, ValueError) as error:
        result = {"status": "invalid", "message": str(error)}
        summary = "INVALID\n"
    _publish(result_path, json.dumps(result, ensure_ascii=True, allow_nan=False) + "\n", "utf-8")
    _publish(summary_path, summary, "ascii")
    return 0 if result["status"] == "review" else 2


if __name__ == "__main__":
    raise SystemExit(main())
