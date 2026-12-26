"""Validated input model for confirmed, orthogonal rectangle projects."""

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from .constraints import Coordinate, Difference, ORIGIN
from .geometry import Room, Wall
from .openings import Opening

AXES = ("x", "y")
DEFAULT_WEIGHTS = {"high": Fraction(4), "normal": Fraction(1), "low": Fraction(1, 4)}


class InvalidProject(ValueError):
    """An input cannot be interpreted as a supported project."""


def _object(value: object, field: str) -> dict:
    if not isinstance(value, dict):
        raise InvalidProject(f"{field} must be an object")
    return value


def _identifier(value: object, prefix: str, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(prefix + r"[A-Za-z0-9_-]+", value):
        raise InvalidProject(f"{field} must be a stable {prefix} identifier")
    return value


def _four_ids(value: object, prefix: str, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) != 4:
        raise InvalidProject(f"{field} must contain four identifiers")
    ids = tuple(_identifier(item, prefix, field) for item in value)
    if len(set(ids)) != len(ids):
        raise InvalidProject(f"{field} contains a duplicate identifier")
    return ids


def _number(value: object, field: str) -> Fraction:
    if type(value) not in (int, float):
        raise InvalidProject(f"{field} must be a finite number")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise InvalidProject(f"{field} must be a finite number")
    return Fraction(str(value))


@dataclass(frozen=True)
class Measurement:
    source: dict
    equation: Difference
    confidence: str

    @property
    def locked(self) -> bool:
        return self.confidence == "locked"


@dataclass(frozen=True)
class Preferences:
    enabled: bool
    budget: Fraction
    common_thicknesses: tuple[Fraction, ...]

    @classmethod
    def parse(cls, source: object) -> "Preferences":
        data = _object(source, "config.preferences")
        enabled = data.get("enabled", True)
        if not isinstance(enabled, bool):
            raise InvalidProject("preferences.enabled must be a boolean")
        budget = _number(data.get("budget_mm", 5), "preferences.budget_mm")
        if not 0 <= budget <= 5:
            raise InvalidProject("preferences.budget_mm must be between 0 and 5")
        common = data.get("wall_thicknesses_mm", [80, 120, 240, 280, 300])
        if not isinstance(common, list):
            raise InvalidProject("preferences.wall_thicknesses_mm must be an array")
        thicknesses = {_number(value, "preferences.wall_thicknesses_mm") for value in common}
        if any(value <= 0 for value in thicknesses):
            raise InvalidProject("Preferred wall thicknesses must be positive")
        return cls(enabled, budget, tuple(sorted(thicknesses)))


@dataclass(frozen=True)
class Rectangle:
    inner: tuple[str, ...]
    outer: tuple[str, ...]
    walls: tuple[str, ...]

    def point_ids(self) -> set[str]:
        return set(self.inner + self.outer)

    def equalities(self) -> list[Difference]:
        equalities = []
        for boundary in (self.inner, self.outer):
            for index, axis in enumerate(("y", "x", "y", "x")):
                first = boundary[index]
                second = boundary[(index + 1) % 4]
                equalities.append(
                    Difference((first, axis), (second, axis), Fraction(), f"{first}/{second}:{axis}")
                )
        return equalities

    def required_spans(self) -> list[tuple[Coordinate, Coordinate, str]]:
        inner_sw, inner_se, _, inner_nw = self.inner
        outer_sw, outer_se, _, outer_nw = self.outer
        spans = ((outer_sw, inner_sw, inner_se, outer_se, "x"),
                 (outer_sw, inner_sw, inner_nw, outer_nw, "y"))
        return [
            ((start, axis), (end, axis), kind)
            for outside_start, inside_start, inside_end, outside_end, axis in spans
            for start, end, kind in (
                (outside_start, inside_start, "thickness"),
                (inside_start, inside_end, "clear"),
                (inside_end, outside_end, "thickness"),
            )
        ]


@dataclass(frozen=True)
class Continuation:
    walls: tuple[str, str]
    inner_join: str
    outer_ends: tuple[str, str]


@dataclass(frozen=True)
class Layout:
    walls: tuple[Wall, ...]
    rooms: tuple[Room, ...]
    continuations: tuple[Continuation, ...]
    openings: tuple[Opening, ...]

    @classmethod
    def parse(cls, source: object) -> "Layout":
        data = _object(source, "layout")
        wall_rows = data.get("walls")
        room_rows = data.get("rooms")
        if not isinstance(wall_rows, list) or not wall_rows:
            raise InvalidProject("layout.walls must be a nonempty array")
        if not isinstance(room_rows, list) or not room_rows:
            raise InvalidProject("layout.rooms must be a nonempty array")
        walls = []
        for row in wall_rows:
            wall = _object(row, "wall")
            identifier = _identifier(wall.get("id"), "W", "wall.id")
            direction = wall.get("direction")
            if direction not in ("horizontal", "vertical"):
                raise InvalidProject(f"{identifier}: unsupported wall direction {direction!r}; "
                                     "only confirmed horizontal/vertical faces can be solved")
            outer_side = wall.get("outer_side")
            if outer_side not in ("negative", "positive"):
                raise InvalidProject(f"{identifier}.outer_side must be negative or positive")
            inner = _point_chain(wall.get("inner"), 2, f"{identifier}.inner")
            outer = _point_chain(wall.get("outer"), 2, f"{identifier}.outer")
            walls.append(Wall(identifier, inner, outer, direction, outer_side))
        points = {point for wall in walls for point in wall.inner + wall.outer}
        rooms = []
        for row in room_rows:
            room = _object(row, "room")
            identifier = _identifier(room.get("id"), "R", "room.id")
            boundary = _point_chain(room.get("boundary"), 4, f"{identifier}.boundary")
            if set(boundary) - points:
                raise InvalidProject(f"{identifier}.boundary references an unknown wall point")
            rooms.append(Room(identifier, boundary))
        if len({wall.id for wall in walls}) != len(walls):
            raise InvalidProject("layout.walls contains a duplicate identifier")
        if len({room.id for room in rooms}) != len(rooms):
            raise InvalidProject("layout.rooms contains a duplicate identifier")
        continuation_rows = data.get("continuations", [])
        if not isinstance(continuation_rows, list):
            raise InvalidProject("layout.continuations must be an array")
        by_id = {wall.id: wall for wall in walls}
        continuations = tuple(
            sorted((_continuation(row, by_id) for row in continuation_rows),
                   key=lambda item: (item.walls, item.inner_join))
        )
        pairs = {frozenset(item.walls) for item in continuations}
        if len(pairs) != len(continuations):
            raise InvalidProject("layout.continuations repeats a wall pair")
        opening_rows = data.get("openings", [])
        if not isinstance(opening_rows, list):
            raise InvalidProject("layout.openings must be an array")
        openings = tuple(sorted((_opening(row, by_id) for row in opening_rows),
                                key=lambda item: item.id))
        if len({item.id for item in openings}) != len(openings):
            raise InvalidProject("layout.openings contains a duplicate identifier")
        for item in openings:
            if points.intersection(item.corners):
                raise InvalidProject(f"{item.id}.corners must have independent point identifiers")
            points.update(item.corners)
        return cls(tuple(sorted(walls, key=lambda item: item.id)),
                   tuple(sorted(rooms, key=lambda item: item.id)), continuations, openings)

    def point_ids(self) -> set[str]:
        return ({point for wall in self.walls for point in wall.inner + wall.outer}
                | {point for item in self.openings for point in item.corners})

    def equalities(self) -> list[Difference]:
        equalities = []
        for wall in self.walls:
            axis = "y" if wall.direction == "horizontal" else "x"
            for face in (wall.inner, wall.outer):
                for point in face[1:]:
                    equalities.append(
                        Difference((face[0], axis), (point, axis), Fraction(), f"{wall.id}:{axis}")
                    )
        directions = {wall.id: wall.direction for wall in self.walls}
        for item in self.continuations:
            axis = "x" if directions[item.walls[0]] == "horizontal" else "y"
            for outer in item.outer_ends:
                equalities.append(Difference((item.inner_join, axis), (outer, axis), Fraction(),
                                             "/".join(item.walls) + ":continuation"))
        walls = {wall.id: wall for wall in self.walls}
        for item in self.openings:
            equalities.extend(item.equalities(walls[item.wall]))
        return equalities

    def required_spans(self) -> list[tuple[Coordinate, Coordinate, str]]:
        spans = []
        for wall in self.walls:
            axis = "y" if wall.direction == "horizontal" else "x"
            inside, outside = (wall.inner[0], axis), (wall.outer[0], axis)
            first, second = (outside, inside) if wall.outer_side == "negative" else (inside, outside)
            spans.append((first, second, "thickness"))
        walls = {wall.id: wall for wall in self.walls}
        for item in self.openings:
            wall = walls[item.wall]
            width, depth = item.spans(wall)
            spans.append((*width, "opening_width"))
            if item.depth_mode == "independent":
                spans.append((*depth, "opening_depth"))
            spans.append(((wall.inner[0], width[0][1]), width[0], "offset"))
        return spans

    def face_refs(self, point: str) -> list[dict[str, str]]:
        return [{"wall": wall.id, "face": side}
                for wall in self.walls
                for side, face in (("inner", wall.inner), ("outer", wall.outer))
                if point in face]

    def check_measurement(self, item: Measurement) -> None:
        kind = item.source["kind"]
        if kind in ("opening_width", "opening_depth"):
            self._check_opening_measurement(item)
            return
        if kind != "thickness":
            return
        equation = item.equation
        start, axis = equation.start
        end, _ = equation.end
        for wall in self.walls:
            normal_axis = "y" if wall.direction == "horizontal" else "x"
            smaller, larger = ((wall.outer, wall.inner) if wall.outer_side == "negative"
                               else (wall.inner, wall.outer))
            if axis == normal_axis and start in smaller and end in larger:
                return
        raise InvalidProject(f"{equation.label} thickness must reference opposite faces of the "
                             "same confirmed wall in its normal direction")

    def _check_opening_measurement(self, item: Measurement) -> None:
        equation = item.equation
        start, axis = equation.start
        end, _ = equation.end
        directions = {wall.id: wall.direction for wall in self.walls}
        for opening in self.openings:
            tangent = "x" if directions[opening.wall] == "horizontal" else "y"
            sw, se, ne, nw = opening.corners
            allowed = ((sw, se), (nw, ne)) if axis == "x" else ((sw, nw), (se, ne))
            expected_axis = tangent if item.source["kind"] == "opening_width" else (
                "y" if tangent == "x" else "x"
            )
            if axis == expected_axis and (start, end) in allowed:
                return
        raise InvalidProject(f"{equation.label} must reference the measured faces of one confirmed opening")


def _opening(source: object, walls: dict[str, Wall]) -> Opening:
    row = _object(source, "opening")
    identifier = _identifier(row.get("id"), "O", "opening.id")
    wall = _identifier(row.get("wall"), "W", f"{identifier}.wall")
    if wall not in walls:
        raise InvalidProject(f"{identifier}.wall must reference a confirmed wall")
    corners = _four_ids(row.get("corners"), "P", f"{identifier}.corners")
    mode = row.get("depth_mode", "wall")
    anchor = row.get("anchor_face", "inner")
    if mode not in ("wall", "independent") or anchor not in ("inner", "outer"):
        raise InvalidProject(f"{identifier} requires a wall/independent depth and inner/outer anchor face")
    return Opening(identifier, wall, corners, mode, anchor)


def _continuation(source: object, walls: dict[str, Wall]) -> Continuation:
    row = _object(source, "continuation")
    pair = row.get("walls")
    ends = row.get("outer_ends")
    joint = _identifier(row.get("inner_join"), "P", "continuation.inner_join")
    if not isinstance(pair, list) or len(pair) != 2:
        raise InvalidProject("continuation.walls must contain two wall identifiers")
    if not isinstance(ends, list) or len(ends) != 2:
        raise InvalidProject("continuation.outer_ends must contain two endpoint identifiers")
    first_id, second_id = (_identifier(item, "W", "continuation.walls") for item in pair)
    first_end, second_end = (_identifier(item, "P", "continuation.outer_ends") for item in ends)
    if first_id == second_id or first_id not in walls or second_id not in walls:
        raise InvalidProject("continuation requires two distinct confirmed walls")
    first, second = walls[first_id], walls[second_id]
    if first.direction != second.direction or first.outer_side != second.outer_side:
        raise InvalidProject("continuation requires walls with matching directions and outer sides")
    if any(joint not in (wall.inner[0], wall.inner[-1])
           or endpoint not in (wall.outer[0], wall.outer[-1])
           for wall, endpoint in ((first, first_end), (second, second_end))):
        raise InvalidProject("continuation must use the common inner endpoint and each outer endpoint")
    return Continuation((first_id, second_id), joint, (first_end, second_end))


def _point_chain(value: object, minimum: int, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) < minimum:
        raise InvalidProject(f"{field} must contain at least {minimum} point identifiers")
    points = tuple(_identifier(point, "P", field) for point in value)
    if len(set(points)) != len(points):
        raise InvalidProject(f"{field} contains a duplicate point")
    return points


@dataclass(frozen=True)
class Project:
    shape: Rectangle | Layout
    datum: dict
    datum_values: dict[str, Fraction]
    measurements: tuple[Measurement, ...]
    weights: dict[str, Fraction]
    normal_max: Fraction
    severe_min: Fraction
    thickness_min: Fraction | None
    thickness_max: Fraction | None
    preferences: Preferences

    @classmethod
    def parse(cls, source: object) -> "Project":
        data = _object(source, "project")
        if data.get("units") != "mm":
            raise InvalidProject("units must explicitly be mm")
        if ("rectangle" in data) == ("layout" in data):
            raise InvalidProject("Provide exactly one of rectangle or layout")
        if "layout" in data:
            shape = Layout.parse(data["layout"])
        else:
            rectangle = _object(data.get("rectangle"), "rectangle")
            inner = _four_ids(rectangle.get("inner"), "P", "rectangle.inner")
            outer = _four_ids(rectangle.get("outer"), "P", "rectangle.outer")
            walls = _four_ids(rectangle.get("walls"), "W", "rectangle.walls")
            if set(inner).intersection(outer):
                raise InvalidProject("inner and outer boundary points must be distinct")
            shape = Rectangle(inner, outer, walls)
        point_ids = shape.point_ids()
        datum = _object(data.get("datum"), "datum")
        if not isinstance(datum.get("point"), str) or datum["point"] not in point_ids:
            raise InvalidProject("datum.point must reference a confirmed point")
        datum_values = {axis: _number(datum.get(axis), f"datum.{axis}") for axis in AXES}
        records = data.get("measurements")
        if not isinstance(records, list):
            raise InvalidProject("measurements must be an array")
        measurements = tuple(sorted(
            (_measurement(record, point_ids) for record in records),
            key=lambda measurement: measurement.equation.label,
        ))
        ids = {measurement.equation.label for measurement in measurements}
        if len(ids) != len(measurements):
            raise InvalidProject("measurements contain a duplicate identifier")
        if isinstance(shape, Layout):
            for item in measurements:
                shape.check_measurement(item)
        elif any(item.source["kind"] in ("opening_width", "opening_depth") for item in measurements):
            raise InvalidProject("Opening measurements require a confirmed layout opening")
        config = _object(data.get("config", {}), "config")
        weights = _object(config.get("weights", {}), "config.weights")
        effective_weights = dict(DEFAULT_WEIGHTS)
        for confidence, value in weights.items():
            if confidence not in DEFAULT_WEIGHTS:
                raise InvalidProject(f"Unknown weighted confidence: {confidence}")
            weight = _number(value, f"config.weights.{confidence}")
            if weight <= 0:
                raise InvalidProject(f"config.weights.{confidence} must be positive")
            effective_weights[confidence] = weight
        thresholds = _object(config.get("thresholds_mm", {}), "config.thresholds_mm")
        if set(thresholds) - {"normal_max", "severe_min"}:
            raise InvalidProject("Unknown threshold in config.thresholds_mm")
        normal_max = _number(thresholds.get("normal_max", 30), "thresholds_mm.normal_max")
        severe_min = _number(thresholds.get("severe_min", 100), "thresholds_mm.severe_min")
        if not 0 <= normal_max < severe_min:
            raise InvalidProject("Thresholds require 0 <= normal_max < severe_min")
        thickness = _object(config.get("wall_thickness_mm", {}), "config.wall_thickness_mm")
        low = _number(thickness["min"], "wall_thickness_mm.min") if "min" in thickness else None
        high = _number(thickness["max"], "wall_thickness_mm.max") if "max" in thickness else None
        if ((low is not None and low <= 0) or (high is not None and high <= 0)
                or (low is not None and high is not None and low > high)):
            raise InvalidProject("Wall thickness limits must be positive and ordered")
        preferences = Preferences.parse(config.get("preferences", {}))
        return cls(shape, dict(datum), datum_values, measurements, effective_weights,
                   normal_max, severe_min, low, high, preferences)

    def coordinates(self) -> set[Coordinate]:
        return {ORIGIN, *((point, axis) for point in self.shape.point_ids() for axis in AXES)}

    def geometry_equalities(self) -> list[Difference]:
        anchor = self.datum["point"]
        return [
            *self.shape.equalities(),
            *(
                Difference(ORIGIN, (anchor, axis), value, f"datum:{axis}")
                for axis, value in self.datum_values.items()
            ),
        ]


def _measurement(value: object, point_ids: set[str]) -> Measurement:
    raw = _object(value, "measurement")
    identifier = _identifier(raw.get("id"), "M", "measurement.id")
    axis = raw.get("axis")
    if axis not in AXES:
        raise InvalidProject(f"{identifier}.axis must be x or y")
    if raw.get("kind") not in ("clear", "thickness", "span", "offset", "opening_width", "opening_depth"):
        raise InvalidProject(f"{identifier}.kind is unsupported")
    start = raw.get("from")
    end = raw.get("to")
    for reference in (start, end):
        if not isinstance(reference, str) or reference not in point_ids:
            raise InvalidProject(f"{identifier} references unknown point {reference!r}")
    if start == end:
        raise InvalidProject(f"{identifier} must reference distinct points")
    length = _number(raw.get("value_mm"), f"{identifier}.value_mm")
    if length <= 0:
        raise InvalidProject(f"{identifier}.value_mm must be positive")
    confidence = raw.get("confidence", "normal")
    if confidence not in ("high", "normal", "low", "locked"):
        raise InvalidProject(f"{identifier}.confidence must be high, normal, low or locked")
    equation = Difference((start, axis), (end, axis), length, identifier)
    return Measurement(dict(raw), equation, confidence)
