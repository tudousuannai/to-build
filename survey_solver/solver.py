"""Solve confirmed rectangular topology using only dimensions and its datum."""

from fractions import Fraction

from .constraints import Conflict, ORIGIN, components
from .model import AXES, InvalidProject, Project


def invalid(message: str, *, code: str = "invalid_input", **details) -> dict:
    return {
        "status": "invalid",
        "formal_output_allowed": False,
        "diagnostics": [{"code": code, "message": message, **details}],
    }


def solve(source: object) -> dict:
    """Return an unconfirmed candidate or structured input diagnostics."""
    try:
        project = Project.parse(source)
        coordinates = project.coordinates()
        constraints = [
            *project.geometry_equalities(),
            *(item.equation for item in project.measurements),
        ]
        result = components(coordinates, constraints)
        if isinstance(result, Conflict):
            return invalid(
                "The measurements and confirmed geometry are inconsistent.",
                code="inconsistent_measurements",
                records=list(result.records),
            )
        missing = [f"{point}.{axis}" for point, axis in sorted(coordinates)
                   if result.roots[(point, axis)] != ORIGIN]
        if missing:
            return invalid(
                "Measurements do not determine the entire rectangle.",
                code="missing_measurements",
                coordinates=missing,
            )
        points, walls = _geometry(project, result.offsets)
    except (InvalidProject, OverflowError) as error:
        return invalid(str(error))

    report = []
    for item in project.measurements:
        equation = item.equation
        candidate = result.offsets[equation.end] - result.offsets[equation.start]
        report.append({
            **item.source,
            "candidate_mm": float(candidate),
            "residual_mm": float(candidate - equation.value),
        })
    return {
        "status": "candidate",
        "units": "mm",
        "datum": project.datum,
        "points": points,
        "walls": walls,
        "measurements": report,
        "formal_output_allowed": False,
        "diagnostics": [],
    }


def _geometry(project: Project, offsets: dict) -> tuple[dict, dict]:
    rectangle = project.rectangle
    points = {
        point: [_coordinate_number(offsets[point, axis]) for axis in AXES]
        for point in sorted(rectangle.inner + rectangle.outer)
    }
    rectangle_corners = []
    for ring in (rectangle.inner, rectangle.outer):
        sw, _, ne, _ = (points[point] for point in ring)
        if not (sw[0] < ne[0] and sw[1] < ne[1]):
            raise InvalidProject("Both rectangle boundaries must have positive width and height")
        rectangle_corners.append((sw, ne))
    (inner_sw, inner_ne), (outer_sw, outer_ne) = rectangle_corners
    for axis in range(2):
        if not outer_sw[axis] < inner_sw[axis] < inner_ne[axis] < outer_ne[axis]:
            raise InvalidProject("Outer boundary must surround all four inner wall faces")

    walls = {}
    for index, wall in enumerate(rectangle.walls):
        following = (index + 1) % 4
        inner = [rectangle.inner[index], rectangle.inner[following]]
        outer = [rectangle.outer[index], rectangle.outer[following]]
        axis = ("y", "x", "y", "x")[index]
        thickness = abs(offsets[inner[0], axis] - offsets[outer[0], axis])
        walls[wall] = {"inner": inner, "outer": outer, "thickness_mm": float(thickness)}
    return points, walls


def _coordinate_number(value: Fraction) -> int | float:
    if value.denominator == 1:
        return value.numerator
    public_value = float(value)
    if abs(Fraction(str(public_value)) - value) > Fraction("0.00000001"):
        raise InvalidProject("Coordinate magnitude exceeds the precision of the JSON output")
    return public_value
