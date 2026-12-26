"""Analyze orthogonal CAD sketch topology and propose unconfirmed repairs."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import isfinite

Point = tuple[Fraction, Fraction]


@dataclass(frozen=True)
class Segment:
    handle: str
    index: int
    start: Point
    end: Point
    axis: int | None

    @property
    def identifier(self) -> str:
        return f"{self.handle}:{self.index}"

    @property
    def span(self) -> tuple[Fraction, Fraction]:
        return tuple(sorted((self.start[self.axis], self.end[self.axis])))


def analyze_sketch(
    entities: Iterable[Mapping], *, units: str, repair_tolerance_mm: int | float,
    opening_layer: str,
) -> dict:
    """Return observed geometry and reviewable suggestions for explicit WCS mm records.

    Each entity provides handle, kind, vertices, closed, layer and optional bulges.
    The topology observations carry no measured dimensions or accepted constraints.
    """
    if units != "mm":
        raise ValueError("CAD input requires explicit millimetre units")
    if not isinstance(opening_layer, str) or not opening_layer.strip():
        raise ValueError("A dedicated opening layer is required")
    tolerance = _number(repair_tolerance_mm)
    if tolerance < 0:
        raise ValueError("Repair tolerance must be nonnegative")
    records = {}
    for record in entities:
        handle = record.get("handle") if isinstance(record, Mapping) else None
        if not isinstance(handle, str) or not handle or ":" in handle:
            raise ValueError("Each CAD record requires a stable handle without colons")
        if handle.casefold() in records:
            raise ValueError(f"CAD input contains a duplicate handle {handle}")
        records[handle.casefold()] = record

    diagnostics, suggestions, openings, segments, walls = [], [], [], [], []
    vertices = {}
    for record in (records[key] for key in sorted(records)):
        handle = record["handle"]
        try:
            points = _points(record)
        except ValueError as error:
            diagnostics.append({"code": str(error), "handle": handle})
            continue
        vertices.update({f"{handle}:{index}": _public(point) for index, point in enumerate(points)})
        starts = points if record["closed"] else points[:-1]
        group = [_segment(handle, index, point, points[(index + 1) % len(points)])
                 for index, point in enumerate(starts)]
        if record["layer"].casefold() == opening_layer.casefold():
            if _opening(record, group):
                openings.append({"handle": handle, "vertices": [f"{handle}:{i}" for i in range(4)],
                                 "requires_confirmation": True})
            else:
                diagnostics.append({"code": "invalid_opening", "handle": handle})
            continue

        for item in group:
            if item.start == item.end:
                diagnostics.append({"code": "degenerate_segment", "segment": item.identifier})
                continue
            segments.append(_segment_record(item, len(points), record["layer"]))
            if item.axis is not None:
                walls.append(item)
            elif min(abs(a - b) for a, b in zip(item.start, item.end)) <= tolerance:
                suggestions.append(_suggest("axis_alignment", item))
            else:
                diagnostics.append({"code": "unsupported_slope", "segment": item.identifier})

    joints = defaultdict(list)
    for item in walls:
        joints[item.start].append(item.identifier)
        joints[item.end].append(item.identifier)
    parallel, collinear, blocked = _compare_pairs(walls, tolerance, suggestions)
    cycles = _boundaries([wall for wall in walls if wall.identifier not in blocked])
    return {
        "units": "mm",
        "repair_tolerance_mm": _public_number(tolerance),
        "vertices": vertices,
        "segments": segments,
        "connections": [{"point": _public(point), "segments": sorted(identifiers)}
                        for point, identifiers in sorted(joints.items()) if len(identifiers) > 1],
        "parallel_faces": parallel,
        "collinear_segments": collinear,
        "boundary_candidates": cycles,
        "opening_candidates": openings,
        "suggestions": suggestions,
        "diagnostics": diagnostics,
    }


def _number(value) -> Fraction:
    if type(value) is int or (type(value) is float and isfinite(value)):
        return Fraction(str(value))
    raise ValueError("Expected a finite number")


def _points(record: Mapping) -> tuple[Point, ...]:
    kind = record.get("kind")
    if kind not in ("LINE", "LWPOLYLINE", "PLINE", "POLYLINE"):
        raise ValueError("unsupported_entity")
    rows, closed, layer = record.get("vertices"), record.get("closed"), record.get("layer")
    if (not isinstance(rows, (list, tuple)) or len(rows) < 2
            or not isinstance(closed, bool) or not isinstance(layer, str)
            or (kind == "LINE" and (closed or len(rows) != 2))):
        raise ValueError("invalid_entity")
    try:
        points = tuple((_number(row[0]), _number(row[1])) for row in rows
                       if isinstance(row, (list, tuple)) and len(row) == 2)
        bulges = record.get("bulges", ())
        if not isinstance(bulges, (list, tuple)):
            raise ValueError
        curved = any(_number(bulge) != 0 for bulge in bulges)
    except ValueError:
        raise ValueError("invalid_entity") from None
    if len(points) != len(rows):
        raise ValueError("invalid_entity")
    if curved:
        raise ValueError("unsupported_curve")
    return points


def _segment(handle: str, index: int, start: Point, end: Point) -> Segment:
    changed = [axis for axis in range(2) if start[axis] != end[axis]]
    return Segment(handle, index, start, end, changed[0] if len(changed) == 1 else None)


def _segment_record(segment: Segment, count: int, layer: str) -> dict:
    axis = ("x", "y")[segment.axis] if segment.axis is not None else None
    return {"id": segment.identifier, "handle": segment.handle, "layer": layer, "axis": axis,
            "vertices": [segment.identifier, f"{segment.handle}:{(segment.index + 1) % count}"]}


def _opening(record: Mapping, segments: list[Segment]) -> bool:
    if not record["closed"] or len(segments) != 4:
        return False
    points = {item.start for item in segments}
    return (len(points) == 4 and all(item.axis is not None for item in segments)
            and len({point[0] for point in points}) == len({point[1] for point in points}) == 2)


def _public_number(value: Fraction) -> int | float:
    return int(value) if value.denominator == 1 else float(value)


def _public(point: Point) -> list[int | float]:
    return [_public_number(value) for value in point]


def _suggest(code: str, *items: Segment, point: Point | None = None) -> dict:
    result = {"code": code, "segments": [item.identifier for item in items],
              "requires_confirmation": True}
    if point is not None:
        result["point"] = _public(point)
    return result


def _compare_pairs(walls, tolerance, suggestions):
    parallel, collinear, blocked = [], [], set()
    for first, second in combinations(walls, 2):
        if first.axis == second.axis:
            separation = abs(first.start[1 - first.axis] - second.start[1 - first.axis])
            overlap = min(first.span[1], second.span[1]) - max(first.span[0], second.span[0])
            if separation == 0:
                collinear.append([first.identifier, second.identifier])
            if overlap > 0 and separation > 0:
                parallel.append({"segments": [first.identifier, second.identifier],
                                 "requires_confirmation": True})
            if separation == 0 and overlap > 0:
                suggestions.append(_suggest("resolve_overlap", first, second))
                blocked.update((first.identifier, second.identifier))
            elif separation and separation**2 + max(0, -overlap)**2 <= tolerance**2:
                suggestions.append(_suggest("collinear_offset", first, second))
            elif separation == 0 and -tolerance <= overlap < 0:
                suggestions.append(_suggest("close_gap", first, second))
            continue
        horizontal, vertical = (first, second) if first.axis == 0 else (second, first)
        cross = (vertical.start[0], horizontal.start[1])
        dx = _distance_to_end(cross[0], horizontal)
        dy = _distance_to_end(cross[1], vertical)
        if dx == dy == 0:
            continue
        if dx >= 0 and dy >= 0:
            code = "confirm_intersection"
            if 0 < min(dx, dy) <= tolerance:
                code = "trim_overhang"
            suggestions.append(_suggest(code, first, second, point=cross))
            blocked.update((first.identifier, second.identifier))
        elif (min(dx, dy) >= -tolerance and max(dx, dy) <= tolerance
              and min(0, dx)**2 + min(0, dy)**2 <= tolerance**2):
            suggestions.append(_suggest("close_gap", first, second, point=cross))
    return parallel, collinear, blocked


def _distance_to_end(value: Fraction, segment: Segment) -> Fraction:
    lower, upper = segment.span
    return min(value - lower, upper - value)


def _boundaries(walls: list[Segment]) -> list[dict]:
    graph = defaultdict(dict)
    for item in walls:
        graph[item.start][item.end] = item.identifier
        graph[item.end][item.start] = item.identifier
    ordered = {point: sorted(neighbors, key=lambda neighbor: _direction(point, neighbor))
               for point, neighbors in graph.items()}
    seen = set()
    candidates = []
    for start in sorted(ordered):
        for end in ordered[start]:
            first = start, end
            current = first
            points, ids = [], []
            while current not in seen:
                seen.add(current)
                before, after = current
                points.append(before)
                ids.append(graph[before][after])
                neighbors = ordered[after]
                current = after, neighbors[neighbors.index(before) - 1]
            if current == first and len(points) >= 4 and len(set(points)) == len(points) and _area(points) > 0:
                origin = ids.index(min(ids))
                ids = ids[origin:] + ids[:origin]
                points = points[origin:] + points[:origin]
                candidates.append({"segments": ids, "outline": [_public(point) for point in points],
                                   "requires_confirmation": True})
    return sorted(candidates, key=lambda item: item["segments"])


def _direction(point: Point, neighbor: Point) -> int:
    if neighbor[0] != point[0]:
        return 0 if neighbor[0] > point[0] else 2
    return 1 if neighbor[1] > point[1] else 3


def _area(points: list[Point]) -> Fraction:
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))
