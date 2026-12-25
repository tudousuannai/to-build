"""Validated input model for confirmed, orthogonal rectangle projects."""

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from .constraints import Coordinate, Difference, ORIGIN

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
class Rectangle:
    inner: tuple[str, ...]
    outer: tuple[str, ...]
    walls: tuple[str, ...]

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
class Project:
    rectangle: Rectangle
    datum: dict
    datum_values: dict[str, Fraction]
    measurements: tuple[Measurement, ...]
    weights: dict[str, Fraction]
    normal_max: Fraction
    severe_min: Fraction

    @classmethod
    def parse(cls, source: object) -> "Project":
        data = _object(source, "project")
        if data.get("units") != "mm":
            raise InvalidProject("units must explicitly be mm")
        rectangle = _object(data.get("rectangle"), "rectangle")
        inner = _four_ids(rectangle.get("inner"), "P", "rectangle.inner")
        outer = _four_ids(rectangle.get("outer"), "P", "rectangle.outer")
        walls = _four_ids(rectangle.get("walls"), "W", "rectangle.walls")
        if set(inner).intersection(outer):
            raise InvalidProject("inner and outer boundary points must be distinct")
        point_ids = set(inner + outer)
        datum = _object(data.get("datum"), "datum")
        if not isinstance(datum.get("point"), str) or datum["point"] not in point_ids:
            raise InvalidProject("datum.point must reference a rectangle point")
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
        return cls(Rectangle(inner, outer, walls), dict(datum), datum_values, measurements,
                   effective_weights, normal_max, severe_min)

    def coordinates(self) -> set[Coordinate]:
        points = self.rectangle.inner + self.rectangle.outer
        return {ORIGIN, *((point, axis) for point in points for axis in AXES)}

    def geometry_equalities(self) -> list[Difference]:
        anchor = self.datum["point"]
        return [
            *self.rectangle.equalities(),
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
    if raw.get("kind") not in ("clear", "thickness"):
        raise InvalidProject(f"{identifier}.kind must be clear or thickness")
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
