"""Confirmed opening rectangles and their measured host-wall projections."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from .constraints import Coordinate, Difference
from .geometry import Wall
from .weighted import Fit

Span = tuple[Coordinate, Coordinate]


@dataclass(frozen=True)
class Opening:
    id: str
    wall: str
    corners: tuple[str, ...]
    depth_mode: str
    anchor_face: str

    def spans(self, wall: Wall) -> tuple[Span, Span]:
        sw, se, _, nw = self.corners
        horizontal = ((sw, "x"), (se, "x"))
        vertical = ((sw, "y"), (nw, "y"))
        return (horizontal, vertical) if wall.direction == "horizontal" else (vertical, horizontal)

    def equalities(self, wall: Wall) -> list[Difference]:
        result = []
        for index, axis in enumerate(("y", "x", "y", "x")):
            first = self.corners[index]
            second = self.corners[(index + 1) % 4]
            result.append(Difference((first, axis), (second, axis), Fraction(), f"{self.id}:{axis}"))
        _, (lower, upper) = self.spans(wall)
        inner, outer = (upper, lower) if wall.outer_side == "negative" else (lower, upper)
        for side, corner, face in (("inner", inner, wall.inner), ("outer", outer, wall.outer)):
            if self.depth_mode == "wall" or side == self.anchor_face:
                result.append(Difference((face[0], corner[1]), corner, Fraction(), f"{self.id}:{side}"))
        return result


def describe_openings(
    openings: tuple[Opening, ...], walls: dict[str, Wall], result: Fit,
) -> tuple[dict, list[dict]]:
    records = {}
    diagnostics = []
    boxes: dict[str, dict[str, tuple[Fraction, ...]]] = {}
    for opening in openings:
        wall = walls[opening.wall]
        width_span, depth_span = opening.spans(wall)
        width = result.difference(*width_span)
        depth = result.difference(*depth_span)
        records[opening.id] = {
            "wall": opening.wall, "corners": list(opening.corners), "depth_mode": opening.depth_mode,
            "anchor_face": opening.anchor_face, "width_mm": width, "depth_mm": depth,
        }
        if ((width is not None and width <= 0) or (depth is not None and depth <= 0)
                or (width is not None and depth is not None and width < depth)):
            diagnostics.append(_problem(opening, "Opening width and depth must describe a positive wall-aligned rectangle."))
            continue
        if width is not None and _outside_tangent_extent(wall, result, width_span[0], width):
            diagnostics.append(_problem(opening, "The opening extends beyond the usable length of its host wall."))
        if depth is not None and _outside_wall_depth(wall, result, depth_span[0], depth):
            diagnostics.append(_problem(opening, "The opening extends beyond its host wall faces."))
        starts = [result.coordinate(span[0]) for span in (width_span, depth_span)]
        if width is not None and depth is not None and all(value is not None for value in starts):
            tangent, normal = starts
            boxes.setdefault(wall.id, {})[opening.id] = (tangent, tangent + width, normal, normal + depth)
    for wall_id, members in boxes.items():
        for (first_id, first), (second_id, second) in combinations(members.items(), 2):
            if (max(first[0], second[0]) < min(first[1], second[1])
                    and max(first[2], second[2]) < min(first[3], second[3])):
                diagnostics.append({"code": "opening_overlap", "wall": wall_id,
                                    "openings": [first_id, second_id],
                                    "message": "Openings on the same wall have overlapping interiors."})
    return records, diagnostics


def _outside_tangent_extent(wall: Wall, result: Fit, start: Coordinate, width: Fraction) -> bool:
    for face in (wall.inner, wall.outer):
        bounds = [result.difference(start, (point, start[1])) for point in (face[0], face[-1])]
        if all(value is not None for value in bounds) and (min(bounds) > 0 or max(bounds) < width):
            return True
    return False


def _outside_wall_depth(wall: Wall, result: Fit, start: Coordinate, depth: Fraction) -> bool:
    inner = result.difference(start, (wall.inner[0], start[1]))
    outer = result.difference(start, (wall.outer[0], start[1]))
    if inner is None or outer is None:
        return False
    return min(inner, outer) > 0 or max(inner, outer) < depth


def _problem(opening: Opening, message: str) -> dict:
    return {"code": "invalid_opening_geometry", "opening": opening.id,
            "wall": opening.wall, "message": message}
